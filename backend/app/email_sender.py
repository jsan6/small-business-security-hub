"""Sending email, configured only by environment variables (never stored in the database).

    EMAIL_MODE        off (default) | log | smtp
    SECURITY_HUB_URL  The address people open Security Hub at, for links in emails,
                      e.g. https://hub.example.com (required for smtp; log mode
                      defaults to http://localhost:8000)
    SMTP_HOST         The mail server
    SMTP_PORT         Default 587 for starttls, 465 for ssl
    SMTP_SECURITY     starttls (default) | ssl | none (none only to a server on this machine)
    SMTP_USERNAME     Optional
    SMTP_PASSWORD     Optional; never logged
    SMTP_FROM         Who it's from, e.g. "Security Hub <hub@example.com>"

"log" writes each email to the server log instead of sending it, for trying
things out. Tests replace current_sender() with a fake that collects messages,
so they never send real email.
"""

import logging
import os
import smtplib
import ssl
from dataclasses import dataclass
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import parseaddr
from urllib.parse import urlsplit

logger = logging.getLogger("security_hub.email")

SMTP_TIMEOUT = 10
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class EmailNotConfigured(Exception):
    """Email is off, or its settings are incomplete. The message says what's missing."""


class SendFailed(Exception):
    """The mail server didn't accept the message. The message is safe to show (no secrets)."""


@dataclass(frozen=True)
class Settings:
    mode: str
    base_url: str
    host: str = ""
    port: int = 0
    security: str = "starttls"
    username: str = ""
    password: str = ""
    sender: Address | None = None


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _base_url(value: str) -> str:
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.query or parts.fragment:
        raise EmailNotConfigured("SECURITY_HUB_URL must be a web address like https://hub.example.com")
    return f"{parts.scheme}://{parts.netloc}{parts.path.rstrip('/')}"


def settings() -> Settings:
    """The current settings, or EmailNotConfigured saying what's missing."""
    mode = _env("EMAIL_MODE", "off").lower()
    if mode in ("", "off"):
        raise EmailNotConfigured("Email is off on this Security Hub (EMAIL_MODE isn't set).")
    if mode == "log":
        return Settings("log", _base_url(_env("SECURITY_HUB_URL", "http://localhost:8000")))
    if mode != "smtp":
        raise EmailNotConfigured("EMAIL_MODE must be off, log or smtp.")

    url = _env("SECURITY_HUB_URL")
    if not url:
        raise EmailNotConfigured("SECURITY_HUB_URL isn't set, so emails can't link back to Security Hub.")
    host = _env("SMTP_HOST")
    if not host:
        raise EmailNotConfigured("SMTP_HOST isn't set.")
    security = _env("SMTP_SECURITY", "starttls").lower()
    if security not in ("starttls", "ssl", "none"):
        raise EmailNotConfigured("SMTP_SECURITY must be starttls, ssl or none.")
    if security == "none" and host.lower() not in _LOCAL_HOSTS:
        raise EmailNotConfigured("SMTP_SECURITY=none is only allowed for a mail server on this machine.")
    try:
        port = int(_env("SMTP_PORT") or (465 if security == "ssl" else 587))
    except ValueError:
        raise EmailNotConfigured("SMTP_PORT must be a number.") from None

    name, address = parseaddr(_env("SMTP_FROM"))
    if not address or "@" not in address or any(ch in _env("SMTP_FROM") for ch in "\r\n"):
        raise EmailNotConfigured('SMTP_FROM must be an address, like "Security Hub <hub@example.com>".')
    local, _, domain = address.rpartition("@")
    return Settings(
        "smtp", _base_url(url), host, port, security,
        _env("SMTP_USERNAME"), os.getenv("SMTP_PASSWORD", ""),
        Address(display_name=name or "Security Hub", username=local, domain=domain),
    )


def status() -> dict:
    """For the Account page: whether email can be sent, and if not, why (no secrets)."""
    try:
        current = settings()
    except EmailNotConfigured as error:
        return {"available": False, "mode": _env("EMAIL_MODE", "off").lower() or "off", "problem": str(error)}
    return {"available": True, "mode": current.mode, "problem": None}


class LogSender:
    """Writes emails to the server log instead of sending them."""

    def send(self, message: EmailMessage) -> None:
        body = message.get_body(("plain",))
        # A warning, so it shows even without --verbose: this email was not really sent.
        logger.warning(
            "Not sent (EMAIL_MODE=log). Email to %s: %s\n%s",
            message["To"], message["Subject"], body.get_content() if body else "",
        )


class SmtpSender:
    def __init__(self, current: Settings):
        self.settings = current

    def send(self, message: EmailMessage) -> None:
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
        except smtplib.SMTPRecipientsRefused:
            raise SendFailed("The mail server refused the recipient's address.") from None
        except (smtplib.SMTPException, OSError, ssl.SSLError) as error:
            raise SendFailed(f"Couldn't send through {s.host} ({type(error).__name__}).") from None


def current_sender():
    """(settings, sender) for sending now, or EmailNotConfigured. Tests replace this function."""
    current = settings()
    return current, (LogSender() if current.mode == "log" else SmtpSender(current))
