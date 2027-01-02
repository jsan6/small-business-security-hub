"""Talking to the internet for domain checks, safely (see domain_checks.py).

Only two raw operations touch the network: looking up DNS records and making
one HTTP request to one address. They live in DomainNetwork, which tests
replace, so everything else here (the domain rules and the SSRF protection)
is the real code under test.

SSRF protection, for every connection, including after each redirect:
1. The hostname must pass validate_domain (no IP addresses, no localhost or
   reserved endings).
2. All of its addresses are looked up, and every one must be public. One
   private or reserved address refuses the whole request.
3. The socket is opened to that exact checked address, while the certificate
   is still checked against the hostname, so the name can't be switched to an
   internal address between the check and the connection (DNS rebinding).
4. Redirects are followed by hand: at most MAX_REDIRECTS, http or https only,
   on the standard port only.
Proxy settings from the environment are never used.
"""

import http.client
import ipaddress
import re
import socket
import ssl
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit

import dns.exception
import dns.resolver

USER_AGENT = "SecurityHub-Check/1.0 (+https://github.com/jsan6/small-business-security-hub)"

DNS_TIMEOUT = 3.0
CONNECT_TIMEOUT = 5.0
READ_TIMEOUT = 5.0  # for the next part of an answer
ANSWER_TIMEOUT = 10.0  # for all of it
MAX_REDIRECTS = 3
DEFAULT_PORTS = {"http": 80, "https": 443}

# Endings that are never public websites.
_RESERVED_SUFFIXES = (
    "localhost", "local", "internal", "intranet", "lan", "home", "corp", "private",
    "home.arpa", "test", "invalid", "example", "onion", "arpa",
)
_LABEL = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")


class DomainRefused(ValueError):
    """The domain, or where it leads, isn't something we'll connect to. The message says why."""


class LookupFailed(Exception):
    """DNS didn't answer (timeout or server failure). Not the same as "no such record"."""


class FetchFailed(Exception):
    """Couldn't get an HTTP response (refused, timed out, TLS failed)."""


class CertificateInvalid(FetchFailed):
    """HTTPS answered, but its certificate isn't valid for this name."""


class NoAddress(FetchFailed):
    """The name has no A or AAAA record: there's no website to request."""


# -----------------------------------------
# What a domain may be
# -----------------------------------------

def validate_domain(value: str) -> str:
    """The domain in lower-case IDNA form, or DomainRefused.

    Accepts a bare name or a pasted URL (only its hostname is kept). Refuses
    IP addresses in any form, ports, user names, single-label names and
    reserved endings.
    """
    text = (value or "").strip()
    if not text or len(text) > 300:
        raise DomainRefused("Enter a domain name, like example.com.")

    if "://" in text:
        parts = urlsplit(text)
        if parts.scheme.lower() not in DEFAULT_PORTS:
            raise DomainRefused("Enter a domain name, like example.com.")
        if parts.username or parts.password or "@" in parts.netloc:
            raise DomainRefused("Enter just the domain name, without a user name.")
        try:
            port = parts.port
        except ValueError:
            raise DomainRefused("Enter just the domain name, without a port.") from None
        if port is not None:
            raise DomainRefused("Enter just the domain name, without a port.")
        text = parts.hostname or ""
    elif any(ch in text for ch in "/@:?#[] \\"):
        raise DomainRefused("Enter just the domain name, like example.com.")

    host = text.rstrip(".").lower()
    if _is_ip(host) or _is_ip(host.strip("[]")):
        raise DomainRefused("Enter a domain name, not an IP address.")

    try:
        host = host.encode("idna").decode("ascii")
    except (UnicodeError, ValueError):
        raise DomainRefused("That isn't a valid domain name.") from None

    labels = host.split(".")
    if len(host) > 253 or len(labels) < 2 or not all(_LABEL.match(label) for label in labels):
        raise DomainRefused("That isn't a valid domain name. Use letters, digits, hyphens and dots, like example.com.")
    if labels[-1].isdigit():
        raise DomainRefused("Enter a domain name, not an IP address.")
    if any(host == s or host.endswith("." + s) for s in _RESERVED_SUFFIXES):
        raise DomainRefused("That name is for private or test networks, not a public website.")
    return host


def _is_ip(text: str) -> bool:
    try:
        ipaddress.ip_address(text)
        return True
    except ValueError:
        pass
    # Shorthand forms browsers and sockets still accept, like 127.1 or 0x7f.0.0.1.
    try:
        socket.inet_aton(text)
        return True
    except (OSError, ValueError):
        return False


_IPV6_PUBLIC = ipaddress.ip_network("2000::/3")  # the only part that's given out for the internet
_IPV6_TO_IPV4 = ipaddress.ip_network("64:ff9b::/96")  # NAT64: the last 32 bits are an IPv4 address


def is_public_address(text: str) -> bool:
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return False
    mapped = getattr(address, "ipv4_mapped", None)
    if mapped is not None:
        address = mapped
    elif address.version == 6 and address in _IPV6_TO_IPV4:
        address = ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)
    if address.version == 6 and address not in _IPV6_PUBLIC:
        return False  # Python calls some of the rest global, such as ::127.0.0.1
    return address.is_global and not address.is_multicast


# -----------------------------------------
# The raw network (replaced in tests)
# -----------------------------------------

@dataclass
class RawResponse:
    status: int
    headers: dict[str, str]  # lower-case names; repeated headers joined with ", "
    body: bytes  # at most the read limit; kept in memory only
    certificate_expires_at: datetime | None = None


def _hang_up(sock: socket.socket, too_slow: threading.Event) -> None:
    too_slow.set()
    try:
        # Unlike close, this also ends a read that's waiting. The plain socket's version, because the
        # encrypted one's changes things the waiting read is still using.
        socket.socket.shutdown(sock, socket.SHUT_RDWR)
    except OSError:
        pass  # it had ended already


class DomainNetwork:
    """The real network: DNS with dnspython, HTTP with the standard library."""

    def __init__(self):
        self._resolver = dns.resolver.Resolver()
        self._resolver.lifetime = DNS_TIMEOUT
        self._resolver.timeout = DNS_TIMEOUT

    def txt(self, name: str) -> list[str]:
        """TXT records at a name ([] if there are none). LookupFailed if DNS didn't answer."""
        try:
            answer = self._resolver.resolve(name, "TXT", lifetime=DNS_TIMEOUT)
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
            return []
        except (dns.exception.DNSException, OSError) as error:
            raise LookupFailed(str(error) or type(error).__name__) from None
        return [b"".join(record.strings).decode("utf-8", "replace") for record in answer]

    def has_ds(self, name: str) -> bool:
        """Whether the parent zone publishes a DS record (the domain is DNSSEC-signed)."""
        try:
            self._resolver.resolve(name, "DS", lifetime=DNS_TIMEOUT)
            return True
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
            return False
        except (dns.exception.DNSException, OSError) as error:
            raise LookupFailed(str(error) or type(error).__name__) from None

    def addresses(self, host: str) -> list[str]:
        """IPv4 and IPv6 addresses for a hostname ([] if it has none)."""
        found: list[str] = []
        failures = 0
        for kind in ("A", "AAAA"):
            try:
                found += [record.address for record in self._resolver.resolve(host, kind, lifetime=DNS_TIMEOUT)]
            except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
                pass
            except (dns.exception.DNSException, OSError):
                failures += 1
        if failures == 2:
            raise LookupFailed(f"Couldn't look up {host}")
        return found

    def certificate_expires(self, address: str, host: str) -> datetime:
        """When the certificate at exactly this address runs out. A secure connection, and no request."""
        try:
            with socket.create_connection((address, DEFAULT_PORTS["https"]), timeout=CONNECT_TIMEOUT) as sock:
                sock.settimeout(READ_TIMEOUT)
                with ssl.create_default_context().wrap_socket(sock, server_hostname=host) as secure:
                    not_after = (secure.getpeercert() or {}).get("notAfter")
        except ssl.SSLCertVerificationError as error:
            raise CertificateInvalid(error.verify_message or "The certificate isn't valid") from None
        except OSError as error:  # ssl.SSLError is one too
            raise FetchFailed(f"Couldn't connect ({type(error).__name__})") from None
        if not not_after:
            raise FetchFailed("The certificate has no date")
        return datetime.fromtimestamp(ssl.cert_time_to_seconds(not_after), timezone.utc)

    def request(self, address: str, host: str, scheme: str, path: str, read_limit: int) -> RawResponse:
        """One GET to exactly this address, for this hostname. Never follows redirects."""
        port = DEFAULT_PORTS[scheme]
        expires = None
        hang_up, too_slow = None, threading.Event()
        try:
            sock = socket.create_connection((address, port), timeout=CONNECT_TIMEOUT)
        except OSError as error:
            raise FetchFailed(f"Couldn't connect ({error.strerror or type(error).__name__})") from None
        try:
            sock.settimeout(READ_TIMEOUT)
            if scheme == "https":
                context = ssl.create_default_context()
                try:
                    sock = context.wrap_socket(sock, server_hostname=host)
                except ssl.SSLCertVerificationError as error:
                    raise CertificateInvalid(error.verify_message or "The certificate isn't valid") from None
                except (ssl.SSLError, OSError) as error:
                    raise FetchFailed(f"The secure connection failed ({type(error).__name__})") from None
                not_after = (sock.getpeercert() or {}).get("notAfter")
                if not_after:
                    expires = datetime.fromtimestamp(ssl.cert_time_to_seconds(not_after), timezone.utc)

            # READ_TIMEOUT starts again with every byte, so a server that sends one now and then could
            # keep us here for hours. This limit is for everything together.
            hang_up = threading.Timer(ANSWER_TIMEOUT, _hang_up, (sock, too_slow))
            hang_up.daemon = True
            hang_up.start()
            connection = http.client.HTTPConnection(host, port, timeout=READ_TIMEOUT)
            connection.sock = sock  # already connected, to the checked address
            connection.request("GET", path, headers={
                "Host": host,
                "User-Agent": USER_AGENT,
                "Accept": "*/*",
                "Accept-Encoding": "identity",
                "Connection": "close",
            })
            response = connection.getresponse()
            headers: dict[str, str] = {}
            for name, value in response.getheaders():
                key = name.lower()
                headers[key] = f"{headers[key]}, {value}" if key in headers else value
            body = response.read(read_limit)
            if too_slow.is_set():
                raise FetchFailed("The answer took too long")  # what we have may be only a part
            return RawResponse(response.status, headers, body, expires)
        except FetchFailed:
            raise
        except (OSError, http.client.HTTPException) as error:
            if too_slow.is_set():
                raise FetchFailed("The answer took too long") from None
            raise FetchFailed(f"No usable answer ({type(error).__name__})") from None
        finally:
            if hang_up:
                hang_up.cancel()
            try:
                sock.close()
            except OSError:
                pass


# -----------------------------------------
# Safe fetching on top of it
# -----------------------------------------

@dataclass
class FetchResult:
    url: str  # where we ended up
    status: int
    headers: dict[str, str]
    body: bytes
    certificate_expires_at: datetime | None  # of the first hop
    hops: list[str] = field(default_factory=list)  # every URL requested, in order


def public_address(network: DomainNetwork, host: str) -> str:
    """The address to connect to, once every address for host is known to be public."""
    try:
        found = network.addresses(host)
    except LookupFailed as error:
        raise FetchFailed(str(error)) from None
    if not found:
        raise NoAddress(f"{host} has no address")
    for address in found:
        if not is_public_address(address):
            raise DomainRefused(f"{host} points to a private or reserved address, so it isn't checked.")
    ipv4 = [a for a in found if ":" not in a]
    return (ipv4 or found)[0]


def fetch(
    network: DomainNetwork,
    host: str,
    scheme: str,
    path: str = "/",
    *,
    follow_redirects: bool = True,
    read_limit: int = 64 * 1024,
) -> FetchResult:
    """GET scheme://host/path with every protection above. DomainRefused or FetchFailed on failure."""
    url = f"{scheme}://{host}{path}"
    hops: list[str] = []
    first_expiry = None
    for hop in range(MAX_REDIRECTS + 1):
        hops.append(url)
        raw = network.request(public_address(network, host), host, scheme, path, read_limit)
        if hop == 0:
            first_expiry = raw.certificate_expires_at
        location = raw.headers.get("location")
        if not (follow_redirects and raw.status in (301, 302, 303, 307, 308) and location):
            return FetchResult(url, raw.status, raw.headers, raw.body, first_expiry, hops)
        if hop == MAX_REDIRECTS:
            break
        scheme, host, path, url = _next_hop(url, location)
    raise FetchFailed(f"More than {MAX_REDIRECTS} redirects")


def _next_hop(current: str, location: str) -> tuple[str, str, str, str]:
    target = urlsplit(urljoin(current, location.strip()))
    scheme = target.scheme.lower()
    if scheme not in DEFAULT_PORTS:
        raise DomainRefused("It redirects to something other than a web page, so that isn't followed.")
    try:
        port = target.port
    except ValueError:
        raise DomainRefused("It redirects to an address that doesn't exist, so that isn't followed.") from None
    if port not in (None, DEFAULT_PORTS[scheme]):
        raise DomainRefused("It redirects to a non-standard port, so that isn't followed.")
    if target.username or target.password:
        raise DomainRefused("It redirects to an address with a user name, so that isn't followed.")
    try:
        host = validate_domain(target.hostname or "")
    except DomainRefused:
        raise DomainRefused("It redirects to an address that isn't a public website, so that isn't followed.") from None
    path = (target.path or "/") + (f"?{target.query}" if target.query else "")
    return scheme, host, path, f"{scheme}://{host}{path}"
