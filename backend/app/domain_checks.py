"""Domain security checks and their score.

Basic check (any domain): DNS lookups (SPF, DMARC, common DKIM selectors,
DNSSEC) and a normal request to the homepage over https:// and http://.

Verified check (only domains this workspace has verified): also requests a
fixed list of paths (PATHS), plus one random path to tell whether the site
answers "200 OK" for everything. Response bodies are read only in memory, at
most PATH_READ_LIMIT bytes, to confirm what a path is; only the status code
and a short reason are kept.

All network access goes through domain_network, which refuses private
addresses and unsafe redirects.

Score: each check has a severity, weighted critical 10, high 5, medium 3 and
low 1. The score is the passed weight as a share of the scored weight, times
100. "Couldn't check" and information-only results don't count. Any critical
failure caps the score at 40 and any high failure at 70, so a good
percentage can't hide a serious problem.
"""

import re
import secrets
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

from .domain_network import (
    CertificateInvalid,
    DomainNetwork,
    DomainRefused,
    FetchFailed,
    FetchResult,
    LookupFailed,
    NoAddress,
    fetch,
    public_address,
)

SCAN_DEADLINE_SECONDS = 25
PATH_READ_LIMIT = 4 * 1024

WEIGHTS = {"critical": 10, "high": 5, "medium": 3, "low": 1}
CAPS = {"critical": 40, "high": 70}

DKIM_SELECTORS = ("default", "google", "selector1", "selector2", "k1", "s1", "s2", "dkim", "mail", "smtp")

CERTIFICATE_WARNING_DAYS = 21
CERTIFICATE_URGENT_DAYS = 7


@dataclass
class CheckResult:
    key: str
    title: str
    severity: str  # critical, high, medium, low, or info
    status: str  # pass, fail, unknown or info
    detail: str
    fix: str = ""


def _passed(key, title, severity, detail) -> CheckResult:
    return CheckResult(key, title, severity, "pass", detail)


def _failed(key, title, severity, detail, fix) -> CheckResult:
    return CheckResult(key, title, severity, "fail", detail, fix)


def _unknown(key, title, severity, detail) -> CheckResult:
    return CheckResult(key, title, severity, "unknown", detail)


# -----------------------------------------
# Score
# -----------------------------------------

def score(results: list[CheckResult]) -> int | None:
    scored = [r for r in results if r.status in ("pass", "fail") and r.severity in WEIGHTS]
    total = sum(WEIGHTS[r.severity] for r in scored)
    if total == 0:
        return None
    value = round(100 * sum(WEIGHTS[r.severity] for r in scored if r.status == "pass") / total)
    for severity, cap in CAPS.items():
        if any(r.status == "fail" and r.severity == severity for r in scored):
            value = min(value, cap)
    return value


# -----------------------------------------
# Email: SPF, DMARC, DKIM
# -----------------------------------------

def spf_check(records: list[str] | None, domain: str) -> CheckResult:
    title = "SPF (who may send email as this domain)"
    fix_add = (
        f'Add a TXT record at {domain} listing your email providers, ending in "-all" or "~all". '
        'For example, with Google Workspace: "v=spf1 include:_spf.google.com -all". '
        'If the domain never sends email: "v=spf1 -all".'
    )
    if records is None:
        return _unknown("spf", title, "high", "The DNS lookup didn't answer, so SPF couldn't be checked.")
    spf = [r for r in records if r.lower().startswith("v=spf1")]
    if not spf:
        return _failed("spf", title, "high", "There's no SPF record, so anyone can send email that claims to be from this domain.", fix_add)
    if len(spf) > 1:
        return _failed(
            "spf", title, "medium",
            f"There are {len(spf)} SPF records. Email servers treat that as an error and ignore them all.",
            "Merge them into one TXT record that starts with \"v=spf1\" and lists every provider.",
        )
    terms = spf[0].lower().split()
    ending = next((t for t in terms if t.lstrip("+-~?") == "all"), None)
    if ending in ("all", "+all"):
        return _failed(
            "spf", title, "high", f'The SPF record ends in "{ending}", which allows every server in the world to send as this domain.',
            'Change the ending to "-all" (reject others) or "~all" (mark others as suspicious).',
        )
    if ending == "?all":
        return _failed(
            "spf", title, "medium", 'The SPF record ends in "?all", which says nothing about other servers, so it doesn\'t stop spoofing.',
            'Change the ending to "-all" or "~all".',
        )
    if ending is None and not any(t.startswith("redirect=") for t in terms):
        return _failed(
            "spf", title, "medium", "The SPF record doesn't say what to do with other servers, so it doesn't stop spoofing.",
            'Add "-all" or "~all" at the end of the record.',
        )
    return _passed("spf", title, "high", f"SPF record found: {spf[0][:200]}")


def dmarc_check(records: list[str] | None, domain: str) -> CheckResult:
    title = "DMARC (what to do with spoofed email)"
    example = f'"v=DMARC1; p=quarantine; rua=mailto:dmarc@{domain}"'
    if records is None:
        return _unknown("dmarc", title, "high", "The DNS lookup didn't answer, so DMARC couldn't be checked.")
    dmarc = [r for r in records if r.replace(" ", "").lower().startswith("v=dmarc1")]
    if not dmarc:
        return _failed(
            "dmarc", title, "high", "There's no DMARC record, so receiving servers aren't told to reject email that fails SPF and DKIM.",
            f"Add a TXT record at _dmarc.{domain}, for example {example}. Start with p=none for a few weeks to read the reports, then move to quarantine or reject.",
        )
    tags = dict(
        (part.split("=", 1)[0].strip().lower(), part.split("=", 1)[1].strip().lower())
        for part in dmarc[0].split(";") if "=" in part
    )
    policy = tags.get("p")
    if policy in ("quarantine", "reject"):
        return _passed("dmarc", title, "high", f"DMARC policy is {policy}.")
    if policy == "none":
        return _failed(
            "dmarc", title, "medium", 'DMARC policy is "none": spoofed email is reported but still delivered.',
            f'Once the reports show your own email passes, change it to "p=quarantine", then "p=reject", in the TXT record at _dmarc.{domain}.',
        )
    return _failed(
        "dmarc", title, "medium", "The DMARC record has no valid policy (p=), so it's ignored.",
        f"Set the TXT record at _dmarc.{domain} to, for example, {example}.",
    )


def dkim_check(found: list[str], all_answered: bool) -> CheckResult:
    title = "DKIM (signed email)"
    if found:
        return _passed("dkim", title, "low", f"DKIM key found for selector{'s' if len(found) > 1 else ''}: {', '.join(found)}.")
    if not all_answered:
        return _unknown("dkim", title, "low", "Some DNS lookups didn't answer, so DKIM couldn't be fully checked.")
    return _failed(
        "dkim", title, "low",
        f"No DKIM key was found at the common selectors ({', '.join(DKIM_SELECTORS)}). "
        "Your provider may use a different selector, so this may be fine.",
        "Turn on DKIM signing in your email provider (in Google Workspace: Apps › Gmail › Authenticate email; "
        "in Microsoft 365: Defender › Email authentication › DKIM) and publish the record it gives you.",
    )


def dnssec_result(signed: bool | None) -> CheckResult:
    title = "DNSSEC (signed DNS)"
    if signed is None:
        return CheckResult("dnssec", title, "info", "info", "Couldn't tell whether DNSSEC is on.")
    if signed:
        return CheckResult("dnssec", title, "info", "info", "DNSSEC is on: the domain's DNS answers are signed.")
    return CheckResult(
        "dnssec", title, "info", "info",
        "DNSSEC is off. That's common and not scored; turning it on at your DNS provider makes DNS answers harder to forge.",
    )


# -----------------------------------------
# Web: HTTPS, redirect, certificate, headers
# -----------------------------------------

def certificate_check(expires: datetime | None, now: datetime) -> CheckResult:
    title = "Certificate expiry"
    if expires is None:
        return _unknown("certificate", title, "high", "Couldn't read the certificate's expiry date.")
    days = (expires - now).days
    renew = "Renew the certificate now, or check that automatic renewal (for example Let's Encrypt with certbot) is working."
    if days < CERTIFICATE_URGENT_DAYS:
        return _failed("certificate", title, "high", f"The certificate expires in {max(days, 0)} days ({expires:%d %b %Y}).", renew)
    if days < CERTIFICATE_WARNING_DAYS:
        return _failed("certificate", title, "medium", f"The certificate expires in {days} days ({expires:%d %b %Y}).", renew)
    return _passed("certificate", title, "high", f"The certificate is valid for another {days} days ({expires:%d %b %Y}).")


def https_check(result: FetchResult | Exception) -> CheckResult:
    title = "HTTPS"
    if isinstance(result, CertificateInvalid):
        return _failed(
            "https", title, "high", f"The site's certificate isn't valid: {result}. Browsers show a warning.",
            "Install a valid certificate for this exact name (Let's Encrypt is free), including the www. name if you use it.",
        )
    if isinstance(result, FetchFailed):
        return _failed(
            "https", title, "high", f"The site doesn't load over HTTPS ({result}).",
            "Turn on HTTPS at your web host, with a certificate for this domain (Let's Encrypt is free).",
        )
    if isinstance(result, Exception):
        return _unknown("https", title, "high", "Couldn't check HTTPS.")
    if not result.url.startswith("https://"):
        return _failed(
            "https", title, "high", "Loading the site over HTTPS ends up back on plain HTTP.",
            "Remove the redirect from HTTPS to HTTP in your web server or host settings.",
        )
    return _passed("https", title, "high", f"The site loads over HTTPS ({result.status}).")


def http_redirect_check(result: FetchResult | Exception) -> CheckResult:
    title = "HTTP redirects to HTTPS"
    fix = (
        "Redirect every http:// request to https:// with a 301. Most hosts have a \"Force HTTPS\" setting; "
        'in nginx: "return 301 https://$host$request_uri;".'
    )
    if isinstance(result, FetchFailed):
        return _passed("http_redirect", title, "medium", "Plain HTTP isn't served at all, so nothing can be read over it.")
    if isinstance(result, Exception):
        return _unknown("http_redirect", title, "medium", "Couldn't check the HTTP redirect.")
    if result.url.startswith("https://"):
        return _passed("http_redirect", title, "medium", "http:// requests are redirected to https://.")
    return _failed("http_redirect", title, "medium", "The site still answers over plain http:// without redirecting to https://.", fix)


def header_checks(result: FetchResult) -> list[CheckResult]:
    headers = result.headers
    checks = []

    hsts = headers.get("strict-transport-security", "")
    match = re.search(r"max-age\s*=\s*\"?(\d+)", hsts, re.I)
    if match and int(match.group(1)) > 0:
        checks.append(_passed("hsts", "HSTS (always use HTTPS)", "medium", f"Strict-Transport-Security: {hsts[:120]}"))
    else:
        checks.append(_failed(
            "hsts", "HSTS (always use HTTPS)", "medium",
            "Browsers aren't told to always use HTTPS, so a first visit over plain HTTP can be intercepted.",
            'Add the header "Strict-Transport-Security: max-age=31536000; includeSubDomains". '
            "In nginx: add_header Strict-Transport-Security \"max-age=31536000; includeSubDomains\" always;",
        ))

    csp = headers.get("content-security-policy", "")
    if csp:
        checks.append(_passed("csp", "Content Security Policy", "medium", "A Content-Security-Policy header is set."))
    else:
        checks.append(_failed(
            "csp", "Content Security Policy", "medium",
            "There's no Content-Security-Policy, which limits the damage if someone manages to inject a script.",
            "Add a Content-Security-Policy header. Start with \"Content-Security-Policy-Report-Only: default-src 'self'\" "
            "to see what would break, then switch to Content-Security-Policy.",
        ))

    frame = headers.get("x-frame-options", "").strip().lower()
    if frame in ("deny", "sameorigin") or "frame-ancestors" in csp.lower():
        checks.append(_passed("framing", "Clickjacking protection", "medium", "Other sites can't show this site inside a frame."))
    else:
        checks.append(_failed(
            "framing", "Clickjacking protection", "medium",
            "Other sites can show this site inside a hidden frame and trick visitors into clicking things.",
            'Add "X-Frame-Options: DENY" (or SAMEORIGIN), or "frame-ancestors \'self\'" in your Content-Security-Policy.',
        ))

    if headers.get("x-content-type-options", "").strip().lower() == "nosniff":
        checks.append(_passed("nosniff", "X-Content-Type-Options", "low", "X-Content-Type-Options: nosniff is set."))
    else:
        checks.append(_failed(
            "nosniff", "X-Content-Type-Options", "low",
            "Browsers may guess file types, which can turn an uploaded file into a script.",
            'Add the header "X-Content-Type-Options: nosniff".',
        ))

    referrer = headers.get("referrer-policy", "").strip().lower()
    if referrer and referrer != "unsafe-url":
        checks.append(_passed("referrer", "Referrer-Policy", "low", f"Referrer-Policy: {referrer[:80]}"))
    else:
        checks.append(_failed(
            "referrer", "Referrer-Policy", "low",
            "Full page addresses, which can include private details, may be sent to other sites.",
            'Add the header "Referrer-Policy: strict-origin-when-cross-origin".',
        ))
    return checks


# -----------------------------------------
# Verified only: the fixed path list
# -----------------------------------------

def _is_login_page(body: bytes) -> bool:
    return re.search(rb"type\s*=\s*[\"']?password", body, re.I) is not None


def _looks_like_env(body: bytes) -> bool:
    text = body.lstrip()
    if text[:1] == b"<":
        return False
    return re.search(rb"(?m)^[A-Z][A-Z0-9_]*\s*=", body) is not None


def _looks_like_git_head(body: bytes) -> bool:
    text = body.strip()
    return text.startswith(b"ref: refs/") or re.fullmatch(rb"[0-9a-f]{40}", text) is not None


@dataclass(frozen=True)
class PathRule:
    path: str
    title: str
    severity: str
    kind: str  # "file" (exposed only if the content matches) or "page" (an admin area)
    signature: object  # bytes -> bool
    fix: str


PATHS = (
    PathRule("/.env", "Environment file (/.env)", "critical", "file", _looks_like_env,
             "Remove .env from the web root, or block it: in nginx \"location ~ /\\.env { deny all; }\". "
             "Then change every password and key it contained: assume they've been copied."),
    PathRule("/.git/HEAD", "Git repository (/.git)", "critical", "file", _looks_like_git_head,
             "Block /.git at the web server (nginx: \"location ~ /\\.git { deny all; }\") or deploy without the .git folder. "
             "Anyone can download your source code and its history, including any secrets ever committed."),
    PathRule("/backup.zip", "Backup archive (/backup.zip)", "high", "file", lambda b: b.startswith(b"PK\x03\x04"),
             "Delete the archive from the web root and keep backups somewhere that isn't served to the public."),
    PathRule("/phpmyadmin", "phpMyAdmin", "high", "page", lambda b: b"phpmyadmin" in b.lower(),
             "Don't expose phpMyAdmin to the internet: remove it, or allow it only from your own network or a VPN."),
    PathRule("/admin", "Admin area (/admin)", "high", "page", None,
             "Make sure the admin area requires a sign-in, and limit it to your own network or a VPN where you can."),
    PathRule("/wp-admin", "WordPress admin (/wp-admin)", "high", "page", None,
             "Make sure the admin area requires a sign-in, and limit it to your own network or a VPN where you can."),
    PathRule("/wp-login.php", "WordPress sign-in page", "low", "page", None,
             "Limit who can reach the sign-in page (by IP address or a VPN), turn on two-step sign-in, and use a plugin that limits sign-in tries."),
    PathRule("/server-status", "Apache server status", "medium", "file",
             lambda b: b"server status" in b.lower() or b"server uptime" in b.lower(),
             "Turn off mod_status or allow it only from localhost (\"Require local\")."),
    PathRule("/.DS_Store", "macOS folder index (/.DS_Store)", "low", "file", lambda b: b"Bud1" in b[:16],
             "Delete .DS_Store files from the web root; they list the folder's files."),
)


def path_check(rule: PathRule, response: FetchResult | Exception, catch_all: bool) -> CheckResult:
    """Classify one path. catch_all: the site answered 200 for a random path that can't exist."""
    key = "path:" + rule.path
    if isinstance(response, Exception):
        return _unknown(key, rule.title, rule.severity, "Couldn't request this path.")
    status = response.status
    if status in (401, 403):
        return _passed(key, rule.title, rule.severity, f"Asks for a sign-in or is blocked ({status}).")
    if status in (404, 410):
        return _passed(key, rule.title, rule.severity, f"Not found ({status}).")
    if 300 <= status < 400:
        return _passed(key, rule.title, rule.severity, f"Redirects elsewhere ({status}), usually to a sign-in page.")
    if status != 200:
        return _unknown(key, rule.title, rule.severity, f"Answered {status}, which doesn't show either way.")

    body = response.body
    if rule.kind == "file":
        if rule.signature(body):
            return _failed(key, rule.title, rule.severity, f"{rule.path} can be downloaded by anyone (200).", rule.fix)
        if catch_all:
            return _passed(key, rule.title, rule.severity, "The site answers every address; this one isn't the real file.")
        return _unknown(key, rule.title, rule.severity, f"Answered 200, but the content didn't look like {rule.path}. Check it by hand.")

    # An admin page: a sign-in form is expected; anything else is open.
    if _is_login_page(body):
        return _failed(
            key, rule.title, "low",
            f"{rule.path} shows a sign-in page to anyone. That's normal, but it lets people try passwords.",
            "Limit who can reach it (by IP address or a VPN), turn on two-step sign-in, and limit sign-in tries.",
        )
    if catch_all and not (rule.signature and rule.signature(body)):
        return _passed(key, rule.title, rule.severity, "The site answers every address; this isn't an admin page.")
    return _failed(key, rule.title, rule.severity, f"{rule.path} opens without asking for a sign-in (200).", rule.fix)


# -----------------------------------------
# Running a scan
# -----------------------------------------

def _gather(tasks: dict, deadline: float) -> dict:
    """Run tasks side by side; anything unfinished by the deadline is a TimeoutError."""
    results: dict = {}
    pool = ThreadPoolExecutor(max_workers=8)
    try:
        futures = {pool.submit(task): key for key, task in tasks.items()}
        done, _ = wait(futures, timeout=deadline)
        for future, key in futures.items():
            if future in done:
                try:
                    results[key] = future.result()
                except Exception as error:  # each task reports its own failure
                    results[key] = error
            else:
                results[key] = TimeoutError("Took too long")
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return results


def _txt_or_none(network: DomainNetwork, name: str) -> list[str] | None:
    try:
        return network.txt(name)
    except LookupFailed:
        return None


def check_web_safety(network: DomainNetwork, domain: str) -> None:
    """Before any web request: refuse a domain that resolves to a private address (DomainRefused)."""
    try:
        public_address(network, domain)
    except FetchFailed:
        pass  # no website, or DNS didn't answer: the web checks will say so


def run_scan(network: DomainNetwork, domain: str, *, verified: bool, now: datetime | None = None) -> tuple[list[CheckResult], datetime | None]:
    """All checks for one domain. DomainRefused if it (or a redirect) leads somewhere private."""
    now = now or datetime.now(timezone.utc)
    check_web_safety(network, domain)

    tasks = {
        "spf": lambda: _txt_or_none(network, domain),
        "dmarc": lambda: _txt_or_none(network, f"_dmarc.{domain}"),
        "dnssec": lambda: network.has_ds(domain),
        "https": lambda: fetch(network, domain, "https"),
        "http": lambda: fetch(network, domain, "http"),
    }
    for selector in DKIM_SELECTORS:
        tasks[f"dkim:{selector}"] = (lambda s: lambda: _txt_or_none(network, f"{s}._domainkey.{domain}"))(selector)
    if verified:
        probe = f"/securityhub-check-{secrets.token_hex(8)}"
        tasks["probe"] = lambda: fetch(network, domain, "https", probe, follow_redirects=False, read_limit=PATH_READ_LIMIT)
        for rule in PATHS:
            tasks["path:" + rule.path] = (lambda p: lambda: fetch(
                network, domain, "https", p, follow_redirects=False, read_limit=PATH_READ_LIMIT
            ))(rule.path)

    got = _gather(tasks, SCAN_DEADLINE_SECONDS)
    for value in got.values():
        if isinstance(value, DomainRefused):
            raise value  # a redirect led somewhere private: refuse the whole scan

    results = [
        spf_check(got["spf"] if not isinstance(got["spf"], Exception) else None, domain),
        dmarc_check(got["dmarc"] if not isinstance(got["dmarc"], Exception) else None, domain),
    ]
    dkim = {s: got[f"dkim:{s}"] for s in DKIM_SELECTORS}
    found = [s for s, records in dkim.items() if isinstance(records, list) and any("p=" in r.lower() for r in records)]
    results.append(dkim_check(found, all(isinstance(r, list) for r in dkim.values())))
    dnssec = got["dnssec"]
    results.append(dnssec_result(dnssec if isinstance(dnssec, bool) else None))

    https = got["https"]
    no_website = isinstance(https, NoAddress)
    expires = None
    if no_website:
        results.append(CheckResult(
            "https", "Website", "info", "info",
            "This domain has no website address (no A or AAAA record), so the web checks were skipped.",
        ))
    else:
        results.append(https_check(https))
        results.append(http_redirect_check(got["http"]))
        if isinstance(https, FetchResult):
            expires = https.certificate_expires_at
            results.append(certificate_check(expires, now))
            results += header_checks(https)

    if verified:
        probe = got["probe"]
        catch_all = isinstance(probe, FetchResult) and probe.status == 200
        results += [path_check(rule, got["path:" + rule.path], catch_all) for rule in PATHS]

    return results, expires


def as_dicts(results: list[CheckResult]) -> list[dict]:
    return [asdict(r) for r in results]
