"""Sending email, configured only by environment variables (never stored in the database).

    EMAIL_MODE        catch (default at home) | off (default on a shared server) | smtp
    SECURITY_HUB_URL  The address people open Security Hub at, for links in emails,
                      e.g. https://hub.example.com (required for smtp; catch mode
                      defaults to http://localhost:8000)
    SMTP_HOST         The mail server
    SMTP_PORT         Default 587 for starttls, 465 for ssl
    SMTP_SECURITY     starttls (default) | ssl | none (none only to a server on this machine)
    SMTP_USERNAME     Optional
    SMTP_PASSWORD     Optional; never logged
    SMTP_FROM         Who it's from, e.g. "Security Hub <hub@example.com>"

"catch" keeps each email in a private folder on this computer instead of sending
it (caught_emails.py). Nothing an email says is ever logged. Tests replace
current_sender() with a fake that collects messages, or use a mail server on
this machine, so they never send real email.

At home, the same settings can be in a private file instead (email_login.py,
made by `manage set-email-login`). It's used only when EMAIL_MODE isn't set.

Every email goes to exactly one address, set with address_to(), which takes only
a plain address. So nothing typed as an address can add a header or a recipient.
"""

import os
import smtplib
import ssl
from dataclasses import dataclass, field
from email.errors import MessageError
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import parseaddr
from urllib.parse import urlsplit

from . import caught_emails, email_login, tenancy
from .security import plain_email

SMTP_TIMEOUT = 10
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


CAUGHT = (
    "Email isn't set up, so emails are kept on this computer instead of being sent (EMAIL_MODE isn't smtp). "
    "To see them: python -m app.manage show-emails"
)


class EmailNotConfigured(Exception):
    """Email is off, or its settings are incomplete. The message says what's missing."""


class SendFailed(Exception):
    """The mail server didn't accept the message. The message is safe to show (no secrets).

    final: trying again won't help.
    """

    def __init__(self, message: str, final: bool = False):
        super().__init__(message)
        self.final = final


@dataclass(frozen=True)
class Settings:
    mode: str
    base_url: str
    host: str = ""
    port: int = 0
    security: str = "starttls"
    username: str = ""
    password: str = field(default="", repr=False)  # never in a log or a traceback
    sender: Address | None = None


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _base_url(value: str) -> str:
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.query or parts.fragment:
        raise EmailNotConfigured("SECURITY_HUB_URL must be a web address like https://hub.example.com")
    return f"{parts.scheme}://{parts.netloc}{parts.path.rstrip('/')}"


def _from_file() -> bool:
    return not _env("EMAIL_MODE") and not tenancy.hosted() and email_login.exists()


def mode() -> str:
    """off, catch, smtp, or whatever else was set."""
    if _from_file():
        return "smtp"
    chosen = _env("EMAIL_MODE").lower() or ("off" if tenancy.hosted() else "catch")
    return "catch" if chosen == "log" else chosen  # its old name, when it wrote them to the log


def settings() -> Settings:
    """The current settings, or EmailNotConfigured saying what's missing."""
    if _from_file():
        try:
            return smtp_settings(email_login.load())
        except email_login.EmailLoginError as error:
            raise EmailNotConfigured(str(error)) from None
    current = mode()
    if current == "off":
        raise EmailNotConfigured("Email is off on this Security Hub (EMAIL_MODE is off or isn't set).")
    if current == "catch":
        if tenancy.hosted():
            raise EmailNotConfigured("EMAIL_MODE=catch is only for a computer at home. A shared server needs smtp.")
        return Settings("catch", _base_url(_env("SECURITY_HUB_URL") or "http://localhost:8000"))
    if current != "smtp":
        raise EmailNotConfigured("EMAIL_MODE must be off, catch or smtp.")
    return smtp_settings({name: os.getenv(name, "") for name in email_login.FIELDS})


def smtp_settings(values: dict[str, str]) -> Settings:
    """Checks them all, wherever they came from."""
    def get(name: str) -> str:
        return values.get(name, "").strip()

    url = get("SECURITY_HUB_URL")
    if not url:
        raise EmailNotConfigured("SECURITY_HUB_URL isn't set, so emails can't link back to Security Hub.")
    host = get("SMTP_HOST")
    if not host:
        raise EmailNotConfigured("SMTP_HOST isn't set.")
    security = (get("SMTP_SECURITY") or "starttls").lower()
    if security not in ("starttls", "ssl", "none"):
        raise EmailNotConfigured("SMTP_SECURITY must be starttls, ssl or none.")
    if security == "none" and host.lower() not in _LOCAL_HOSTS:
        raise EmailNotConfigured("SMTP_SECURITY=none is only allowed for a mail server on this machine.")
    try:
        port = int(get("SMTP_PORT") or (465 if security == "ssl" else 587))
    except ValueError:
        raise EmailNotConfigured("SMTP_PORT must be a number.") from None

    name, address = parseaddr(get("SMTP_FROM"))
    if not plain_email(address) or any(ch in get("SMTP_FROM") for ch in "\r\n"):
        raise EmailNotConfigured('SMTP_FROM must be an address, like "Security Hub <hub@example.com>".')
    local, _, domain = address.rpartition("@")
    return Settings(
        "smtp", _base_url(url), host, port, security,
        get("SMTP_USERNAME"), values.get("SMTP_PASSWORD", ""),
        Address(display_name=name or "Security Hub", username=local, domain=domain),
    )


def status() -> dict:
    """For the Account page: whether email can really be sent, and if not, why (no secrets)."""
    try:
        current = settings()
    except EmailNotConfigured as error:
        return {"available": False, "mode": mode(), "problem": str(error)}
    if current.mode == "catch":
        return {"available": False, "mode": "catch", "problem": CAUGHT}
    return {"available": True, "mode": current.mode, "problem": None}


def catching() -> bool:
    """Whether emails are kept on this computer instead of being sent."""
    try:
        return settings().mode == "catch"
    except EmailNotConfigured:
        return False


def delivery() -> str:
    """For pages: sent, caught (kept on this computer) or unavailable."""
    return "caught" if catching() else "sent" if status()["available"] else "unavailable"


def address_to(message: EmailMessage, email: str) -> None:
    """Who it's for: one plain address, or SendFailed. An older account may have one that isn't."""
    if not plain_email(email):
        raise SendFailed("The email address on this account can't be sent to.", final=True)
    del message["To"]
    local, _, domain = email.rpartition("@")
    message["To"] = Address(username=local, domain=domain)


def _check_one_recipient(message: EmailMessage) -> None:
    """The last look before anything is sent, however the message was made."""
    found = [address for name in ("To", "Cc", "Bcc") for header in message.get_all(name, []) for address in header.addresses]
    if len(found) != 1 or not plain_email(found[0].addr_spec):
        raise SendFailed("The email isn't addressed to exactly one plain address, so it wasn't sent.", final=True)


class CatchSender:
    """Keeps emails on this computer instead of sending them."""

    def send(self, message: EmailMessage) -> None:
        _check_one_recipient(message)
        try:
            caught_emails.catch(message)
        except OSError as error:
            raise SendFailed(f"Couldn't keep the email on this computer ({type(error).__name__}).") from None


class SmtpSender:
    def __init__(self, current: Settings):
        self.settings = current

    def send(self, message: EmailMessage) -> None:
        _check_one_recipient(message)
        s = self.settings
        context = ssl.create_default_context()
        try:
            if s.security == "ssl":
                server = smtplib.SMTP_SSL(s.host, s.port, timeout=SMTP_TIMEOUT, context=context)
            else:
                server = smtplib.SMTP(s.host, s.port, timeout=SMTP_TIMEOUT)
            with server:
                if s.security == "starttls":
                    server.starttls(context=context)
                if s.username:
                    server.login(s.username, s.password)
                server.send_message(message)
        except smtplib.SMTPAuthenticationError:
            raise SendFailed("The mail server refused the user name or password.") from None
        except smtplib.SMTPRecipientsRefused as error:
            # 5xx is "never"; 4xx is "not now", as for a full mailbox.
            final = all(code >= 500 for code, _ in error.recipients.values())
            raise SendFailed("The mail server refused the recipient's address.", final) from None
        except smtplib.SMTPNotSupportedError:
            raise SendFailed("The mail server can't send this email.", final=True) from None
        except (smtplib.SMTPException, OSError, MessageError, ValueError) as error:
            raise SendFailed(f"Couldn't send through {s.host} ({type(error).__name__}).") from None


def current_sender():
    """(settings, sender) for sending now, or EmailNotConfigured. Tests replace this function."""
    current = settings()
    return current, (CatchSender() if current.mode == "catch" else SmtpSender(current))
