"""Domain security checks: scoring, input rules, SSRF protection, verification,
rate limits and workspace isolation.

Nothing here touches the internet. FakeNetwork stands in for DomainNetwork's
four raw operations (TXT lookup, DS lookup, address lookup, one HTTP request),
so the domain rules, redirect handling and SSRF checks under test are the
real code.
"""

import http.server
import threading
import time
from datetime import datetime, timedelta, timezone

import dns.exception
import dns.resolver
import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import sessionmaker

from app import auth, backup, domain_checks, domains_api, models, tenancy
from app.database import SessionLocal, get_db
from app.domain_checks import CheckResult, certificate_check, path_check, score
from app.domain_network import (
    USER_AGENT,
    DomainNetwork,
    DomainRefused,
    FetchResult,
    LookupFailed,
    RawResponse,
    is_public_address,
    validate_domain,
)
from app.main import app
from app.security import login_limiter
from tests.conftest import make_client, owner_db, sign_in_owner, wipe_database
from tests.databases import new_database

DOMAIN = "acme-shop.com"
PUBLIC_IP = "93.184.216.34"
GOOD_HEADERS = {
    "strict-transport-security": "max-age=31536000; includeSubDomains",
    "content-security-policy": "default-src 'self'; frame-ancestors 'self'",
    "x-content-type-options": "nosniff",
    "referrer-policy": "strict-origin-when-cross-origin",
}
NOT_FOUND = RawResponse(404, {}, b"Not found")


class FakeNetwork:
    """Answers from dictionaries, and records every request it was asked to make."""

    def __init__(self):
        now = datetime.now(timezone.utc)
        self.txt_records: dict[str, list[str] | Exception] = {
            DOMAIN: ["v=spf1 include:_spf.google.com -all"],
            f"_dmarc.{DOMAIN}": ["v=DMARC1; p=reject"],
            f"google._domainkey.{DOMAIN}": ["v=DKIM1; k=rsa; p=MIIBIjANBgkq"],
        }
        self.signed = False
        self.hosts: dict[str, list[str] | Exception] = {DOMAIN: [PUBLIC_IP]}
        self.pages: dict[tuple[str, str, str], RawResponse | Exception] = {
            ("https", DOMAIN, "/"): RawResponse(200, dict(GOOD_HEADERS), b"<html>Welcome</html>", now + timedelta(days=90)),
            ("http", DOMAIN, "/"): RawResponse(301, {"location": f"https://{DOMAIN}/"}, b""),
        }
        self.default: RawResponse = NOT_FOUND  # for any page not listed
        self.requests: list[dict] = []
        self._lock = threading.Lock()

    def txt(self, name):
        value = self.txt_records.get(name, [])
        if isinstance(value, Exception):
            raise value
        return list(value)

    def has_ds(self, name):
        return self.signed

    def addresses(self, host):
        value = self.hosts.get(host, [])
        if isinstance(value, Exception):
            raise value
        return list(value)

    def request(self, address, host, scheme, path, read_limit):
        with self._lock:
            self.requests.append({"address": address, "host": host, "scheme": scheme, "path": path, "read_limit": read_limit})
        page = self.pages.get((scheme, host, path), self.default)
        if isinstance(page, Exception):
            raise page
        return RawResponse(page.status, dict(page.headers), page.body[:read_limit], page.certificate_expires_at)

    def publish_record(self, domain_json):
        self.txt_records[domain_json["name"]] = [*self.txt(domain_json["name"]), domain_json["verification_record"]]

    def paths_requested(self):
        return {r["path"] for r in self.requests}


@pytest.fixture
def network():
    fake = FakeNetwork()
    app.dependency_overrides[domains_api.get_domain_network] = lambda: fake
    yield fake
    app.dependency_overrides.pop(domains_api.get_domain_network, None)


def _reset_limits():
    login_limiter.reset()
    auth.signup_limiter.reset()
    domains_api.check_limiter.reset()
    domains_api.verify_limiter.reset()


@pytest.fixture
def owner(migrated_database, network):
    """An owner on a freshly wiped database, with no limits used up."""
    wipe_database()
    _reset_limits()
    with make_client() as client:
        yield sign_in_owner(client)
    _reset_limits()


def add(client, name=DOMAIN):
    response = client.post("/domains", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()


def scan(client, domain, kind="basic"):
    return client.post(f"/domains/{domain['id']}/scans", json={"kind": kind})


def verified(owner, network, name=DOMAIN):
    domain = add(owner, name)
    network.publish_record(domain)
    response = owner.post(f"/domains/{domain['id']}/verify")
    assert response.status_code == 200, response.text
    return response.json()


def results_by_key(scan_json):
    return {r["key"]: r for r in scan_json["results"]}


def actions():
    with SessionLocal() as db, tenancy.unscoped(db):
        return [e.action for e in db.scalars(select(models.AuditEvent).order_by(models.AuditEvent.id))]


def saved_scans():
    with SessionLocal() as db, tenancy.unscoped(db):
        return db.scalars(select(models.DomainScan)).all()


def result(severity, status, key="x"):
    return CheckResult(key, key, severity, status, "")


# -----------------------------------------
# Score
# -----------------------------------------

def test_score_is_the_share_of_weight_that_passed():
    assert score([result("high", "pass"), result("medium", "pass")]) == 100
    # high 5 passed, low 1 failed: 5 / 6
    assert score([result("high", "pass"), result("low", "fail")]) == 83
    # medium 3 passed, medium 3 failed, low 1 failed: 3 / 7
    assert score([result("medium", "pass"), result("medium", "fail"), result("low", "fail")]) == 43


def test_a_critical_failure_caps_the_score_at_40_and_a_high_one_at_70():
    many_passes = [result("high", "pass") for _ in range(20)]
    assert score(many_passes + [result("critical", "fail")]) == 40
    assert score(many_passes + [result("high", "fail")]) == 70
    assert score(many_passes + [result("critical", "fail"), result("high", "fail")]) == 40
    # A cap never raises a lower score.
    assert score([result("high", "pass"), result("critical", "fail")]) == 33


def test_unknown_and_information_results_are_not_scored():
    assert score([result("high", "pass"), result("critical", "unknown"), result("info", "info")]) == 100
    assert score([result("critical", "unknown"), result("info", "info")]) is None


def test_the_certificate_warns_within_21_days_and_is_urgent_within_7():
    now = datetime(2026, 12, 22, tzinfo=timezone.utc)
    assert certificate_check(now + timedelta(days=30), now).status == "pass"
    soon = certificate_check(now + timedelta(days=20), now)
    assert (soon.status, soon.severity) == ("fail", "medium") and "20 days" in soon.detail and soon.fix
    urgent = certificate_check(now + timedelta(days=3), now)
    assert (urgent.status, urgent.severity) == ("fail", "high")
    assert certificate_check(None, now).status == "unknown"


# -----------------------------------------
# Input rules
# -----------------------------------------

@pytest.mark.parametrize("value, expected", [
    ("Acme-Shop.com", "acme-shop.com"),
    ("  acme-shop.com.  ", "acme-shop.com"),
    ("https://www.acme-shop.com/contact?x=1", "www.acme-shop.com"),
    ("bücher.de", "xn--bcher-kva.de"),
])
def test_valid_domains_are_normalised(value, expected):
    assert validate_domain(value) == expected


@pytest.mark.parametrize("value", [
    "", "   ", "shop", "a..b.com", "-bad.com", "bad-.com", "x" * 64 + ".com", "shop.123",
    # IP addresses in every form
    "127.0.0.1", "10.0.0.5", "8.8.8.8", "::1", "[::1]", "http://[::1]/", "127.1", "0x7f.0.0.1", "2130706433",
    "http://169.254.169.254/latest/meta-data",
    # Private or reserved names
    "localhost", "LOCALHOST.", "api.localhost", "printer.local", "db.internal", "nas.lan", "site.test",
    "example", "x.onion", "1.0.0.127.in-addr.arpa", "router.home.arpa",
    # Ports, user names, other schemes, paths without a scheme
    "acme-shop.com:8080", "https://acme-shop.com:8443/", "user@acme-shop.com", "https://user:pw@acme-shop.com/",
    "ftp://acme-shop.com", "file:///etc/passwd", "acme-shop.com/admin", "acme shop.com",
])
def test_invalid_or_private_domains_are_refused(value):
    with pytest.raises(DomainRefused):
        validate_domain(value)


@pytest.mark.parametrize("address, public", [
    (PUBLIC_IP, True), ("2606:2800:220:1:248:1893:25c8:1946", True),
    ("127.0.0.1", False), ("10.1.2.3", False), ("172.16.0.1", False), ("192.168.1.1", False),
    ("169.254.169.254", False), ("100.64.0.1", False), ("0.0.0.0", False), ("224.0.0.1", False),
    ("::1", False), ("fd00::1", False), ("fe80::1", False), ("::ffff:127.0.0.1", False), ("::ffff:10.0.0.1", False),
    # IPv6 that carries an IPv4 address inside. A NAT64 network would connect to that one.
    ("64:ff9b::127.0.0.1", False), ("64:ff9b::10.0.0.1", False), ("64:ff9b::169.254.169.254", False),
    ("64:ff9b::93.184.215.14", True), ("2002:a00:1::", False), ("::127.0.0.1", False), ("::ffff:0:10.0.0.1", False),
    ("fec0::1", False), ("5f00::1", False),
    ("not an address", False),
])
def test_only_public_addresses_count_as_public(address, public):
    assert is_public_address(address) is public


def test_adding_a_refused_domain_saves_nothing(owner):
    response = owner.post("/domains", json={"name": "127.0.0.1"})
    assert response.status_code == 422
    assert "IP address" in response.json()["detail"]
    assert owner.get("/domains").json() == []


def test_a_domain_can_only_be_added_once(owner):
    add(owner)
    response = owner.post("/domains", json={"name": "HTTPS://ACME-SHOP.COM/"})
    assert response.status_code == 409


def test_domains_are_limited_per_workspace(owner, monkeypatch):
    monkeypatch.setattr(domains_api, "MAX_DOMAINS", 2)
    add(owner, "one-shop.com")
    add(owner, "two-shop.com")
    assert owner.post("/domains", json={"name": "three-shop.com"}).status_code == 422


# -----------------------------------------
# The basic check
# -----------------------------------------

def test_a_well_set_up_domain_scores_100(owner, network):
    domain = add(owner)
    response = scan(owner, domain)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["score"] == 100
    found = results_by_key(body)
    assert {"spf", "dmarc", "dkim", "dnssec", "https", "http_redirect", "certificate",
            "hsts", "csp", "framing", "nosniff", "referrer"} <= set(found)
    assert all(r["status"] in ("pass", "info") for r in found.values())
    assert body["certificate_expires_at"] is not None

    listed = owner.get("/domains").json()[0]
    assert listed["latest_scan"]["score"] == 100
    assert [point["score"] for point in listed["history"]] == [100]


def test_each_failure_explains_itself_and_gives_the_fix(owner, network):
    network.txt_records = {f"_dmarc.{DOMAIN}": ["v=DMARC1; p=none"]}
    network.pages[("https", DOMAIN, "/")] = RawResponse(
        200, {}, b"<html></html>", datetime.now(timezone.utc) + timedelta(days=10),
    )
    network.pages[("http", DOMAIN, "/")] = RawResponse(200, {}, b"<html></html>")
    body = scan(owner, add(owner)).json()
    found = results_by_key(body)

    for key in ("spf", "dmarc", "dkim", "http_redirect", "certificate", "hsts", "csp", "framing", "nosniff", "referrer"):
        assert found[key]["status"] == "fail", key
        assert found[key]["detail"] and found[key]["fix"], key
    assert found["dmarc"]["severity"] == "medium" and '"none"' in found["dmarc"]["detail"]
    assert found["certificate"]["severity"] == "medium"
    assert body["score"] <= 70  # SPF missing is a high failure


def test_the_basic_check_only_requests_the_homepage(owner, network):
    domain = add(owner)
    assert scan(owner, domain).status_code == 201
    assert network.paths_requested() == {"/"}
    assert {r["scheme"] for r in network.requests} == {"https", "http"}
    # Every connection goes to the address that was checked, for the right name.
    assert {(r["address"], r["host"]) for r in network.requests} == {(PUBLIC_IP, DOMAIN)}


def test_a_domain_without_a_website_still_gets_its_email_checks(owner, network):
    network.hosts = {}
    body = scan(owner, add(owner)).json()
    found = results_by_key(body)
    assert found["https"]["status"] == "info"
    assert "certificate" not in found and "hsts" not in found
    assert found["spf"]["status"] == "pass"
    assert network.requests == []


def test_dns_that_does_not_answer_is_unknown_not_a_failure(owner, network):
    network.txt_records = {name: LookupFailed("timeout") for name in network.txt_records}
    found = results_by_key(scan(owner, add(owner)).json())
    assert found["spf"]["status"] == "unknown"
    assert found["dmarc"]["status"] == "unknown"


def test_a_slow_check_is_cut_off_at_the_deadline():
    started = time.monotonic()
    got = domain_checks._gather({"slow": lambda: time.sleep(1), "fast": lambda: 1}, deadline=0.1)
    assert time.monotonic() - started < 0.9
    assert isinstance(got["slow"], TimeoutError) and got["fast"] == 1


# -----------------------------------------
# SSRF protection
# -----------------------------------------

def _refused(owner, network):
    domain = add(owner)
    response = scan(owner, domain)
    assert response.status_code == 422, response.text
    assert saved_scans() == []
    assert actions()[-1] == "domain.check_refused"
    return response


@pytest.mark.parametrize("addresses", [
    ["127.0.0.1"], ["10.0.0.8"], ["192.168.1.20"], ["169.254.169.254"], ["::1"], ["fd12::1"],
    ["::ffff:127.0.0.1"], [PUBLIC_IP, "10.0.0.8"],
])
def test_a_domain_that_resolves_to_a_private_address_is_refused(owner, network, addresses):
    network.hosts[DOMAIN] = addresses
    response = _refused(owner, network)
    assert "private or reserved address" in response.json()["detail"]
    assert network.requests == []  # refused before any connection


@pytest.mark.parametrize("location", [
    "http://127.0.0.1/", "http://169.254.169.254/latest/meta-data/", "http://[::1]/", "http://localhost/",
    "https://intranet.corp/", f"https://{DOMAIN}:8443/", "gopher://acme-shop.com/", f"https://admin:pw@{DOMAIN}/",
])
def test_a_redirect_to_somewhere_private_is_refused(owner, network, location):
    network.pages[("https", DOMAIN, "/")] = RawResponse(302, {"location": location}, b"")
    _refused(owner, network)
    assert all(r["address"] == PUBLIC_IP for r in network.requests)


def test_a_redirect_to_a_name_that_resolves_privately_is_refused(owner, network):
    network.hosts["inside.acme-shop.com"] = ["10.0.0.1"]
    network.pages[("https", DOMAIN, "/")] = RawResponse(301, {"location": "https://inside.acme-shop.com/"}, b"")
    _refused(owner, network)
    assert all(r["address"] == PUBLIC_IP for r in network.requests)


def test_redirects_are_limited_to_three(owner, network):
    for hop in range(5):
        network.pages[("https", DOMAIN, f"/{hop}" if hop else "/")] = RawResponse(302, {"location": f"/{hop + 1}"}, b"")
    found = results_by_key(scan(owner, add(owner)).json())
    assert found["https"]["status"] == "fail"
    assert "More than 3 redirects" in found["https"]["detail"]
    # The first request plus 3 redirects (/1, /2, /3); /4 is never requested.
    assert {"/1", "/2", "/3"} <= network.paths_requested() and "/4" not in network.paths_requested()


def test_a_redirect_to_another_public_site_is_followed(owner, network):
    network.hosts["www.acme-shop.com"] = ["93.184.216.35"]
    network.pages[("https", DOMAIN, "/")] = RawResponse(301, {"location": "https://www.acme-shop.com/"}, b"")
    network.pages[("https", "www.acme-shop.com", "/")] = RawResponse(200, dict(GOOD_HEADERS), b"")
    assert scan(owner, add(owner)).status_code == 201
    assert {"address": "93.184.216.35", "host": "www.acme-shop.com", "scheme": "https", "path": "/",
            "read_limit": 64 * 1024} in network.requests


# -----------------------------------------
# Verification
# -----------------------------------------

def test_each_domain_gets_its_own_random_verification_record(owner):
    one, two = add(owner, "one-shop.com"), add(owner, "two-shop.com")
    for domain in (one, two):
        assert domain["verification_record"].startswith("securityhub-verify=")
        assert len(domain["verification_record"]) == len("securityhub-verify=") + 32
    assert one["verification_record"] != two["verification_record"]


def test_verification_passes_when_the_txt_record_is_there(owner, network):
    domain = add(owner)
    network.txt_records[DOMAIN] = ["v=spf1 -all", f"  {domain['verification_record']}  "]
    response = owner.post(f"/domains/{domain['id']}/verify")
    assert response.status_code == 200, response.text
    assert response.json()["verified_at"] is not None
    assert "domain.verify" in actions()


def test_verification_fails_without_the_record(owner, network):
    domain = add(owner)
    network.txt_records[DOMAIN] = ["securityhub-verify=someone-elses-code"]
    response = owner.post(f"/domains/{domain['id']}/verify")
    assert response.status_code == 422
    assert domain["verification_record"] in response.json()["detail"]
    assert owner.get("/domains").json()[0]["verified_at"] is None
    assert "domain.verify" not in actions()


def test_a_dns_failure_does_not_verify_or_unverify(owner, network):
    domain = verified(owner, network)
    network.txt_records[DOMAIN] = LookupFailed("timeout")
    assert owner.post(f"/domains/{domain['id']}/verify").status_code == 503
    assert scan(owner, domain, "verified").status_code == 503
    assert owner.get("/domains").json()[0]["verified_at"] is not None
    assert "domain.verification_lost" not in actions()


def test_verification_is_dropped_when_the_record_disappears(owner, network):
    domain = verified(owner, network)
    network.txt_records[DOMAIN] = ["v=spf1 -all"]
    response = scan(owner, domain, "verified")
    assert response.status_code == 409
    assert owner.get("/domains").json()[0]["verified_at"] is None
    assert actions()[-1] == "domain.verification_lost"
    assert not any(r["path"] != "/" for r in network.requests)


def test_verifying_again_without_the_record_drops_verification(owner, network):
    domain = verified(owner, network)
    network.txt_records[DOMAIN] = []
    assert owner.post(f"/domains/{domain['id']}/verify").status_code == 422
    assert owner.get("/domains").json()[0]["verified_at"] is None
    assert actions()[-1] == "domain.verification_lost"


# -----------------------------------------
# The verified check (fixed path list)
# -----------------------------------------

def test_path_checks_are_refused_for_an_unverified_domain(owner, network):
    domain = add(owner)
    response = scan(owner, domain, "verified")
    assert response.status_code == 403
    assert network.requests == []
    assert saved_scans() == []


def test_the_verified_check_requests_only_the_fixed_paths(owner, network):
    domain = verified(owner, network)
    response = scan(owner, domain, "verified")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["kind"] == "verified" and body["score"] == 100

    fixed = {rule.path for rule in domain_checks.PATHS}
    extra = network.paths_requested() - fixed - {"/"}
    assert len(extra) == 1 and next(iter(extra)).startswith("/securityhub-check-")  # the random probe
    assert fixed <= network.paths_requested()
    for request in network.requests:
        if request["path"] != "/":
            assert request["read_limit"] == 4096 and request["scheme"] == "https"
    assert all(results_by_key(body)["path:" + path]["status"] == "pass" for path in fixed)


def test_the_path_list_cannot_be_changed_by_the_request(owner, network):
    domain = verified(owner, network)
    response = owner.post(f"/domains/{domain['id']}/scans", json={"kind": "verified", "paths": ["/secret"]})
    assert response.status_code == 422  # unknown fields are rejected outright
    assert "/secret" not in network.paths_requested()
    assert saved_scans() == []


def test_an_exposed_env_file_is_critical_and_its_contents_are_not_kept(owner, network):
    network.pages[("https", DOMAIN, "/.env")] = RawResponse(200, {}, b"APP_KEY=base64:abc\nDB_PASSWORD=hunter2\n")
    network.pages[("https", DOMAIN, "/.git/HEAD")] = RawResponse(200, {}, b"ref: refs/heads/main\n")
    domain = verified(owner, network)
    body = scan(owner, domain, "verified").json()
    found = results_by_key(body)
    assert found["path:/.env"]["status"] == "fail" and found["path:/.env"]["severity"] == "critical"
    assert found["path:/.git/HEAD"]["status"] == "fail" and found["path:/.git/HEAD"]["severity"] == "critical"
    assert "change every password" in found["path:/.env"]["fix"]
    assert body["score"] <= 40

    saved = str([s.results for s in saved_scans()])
    assert "hunter2" not in saved and "APP_KEY" not in saved


def test_a_site_that_answers_every_address_is_not_a_false_alarm(owner, network):
    network.default = RawResponse(200, {}, b"<html><h1>Page not found</h1></html>")
    body = scan(owner, verified(owner, network), "verified").json()
    found = results_by_key(body)
    for rule in domain_checks.PATHS:
        assert found["path:" + rule.path]["status"] == "pass", rule.path
    assert body["score"] == 100


def test_without_a_catch_all_an_open_admin_page_fails(owner, network):
    network.pages[("https", DOMAIN, "/admin")] = RawResponse(200, {}, b"<html><h1>Orders</h1></html>")
    network.pages[("https", DOMAIN, "/wp-admin")] = RawResponse(200, {}, b'<form><input type="password"></form>')
    network.pages[("https", DOMAIN, "/phpmyadmin")] = RawResponse(302, {"location": "/login"}, b"")
    body = scan(owner, verified(owner, network), "verified").json()
    found = results_by_key(body)
    assert (found["path:/admin"]["status"], found["path:/admin"]["severity"]) == ("fail", "high")
    assert (found["path:/wp-admin"]["status"], found["path:/wp-admin"]["severity"]) == ("fail", "low")
    assert found["path:/phpmyadmin"]["status"] == "pass"  # redirects are not followed
    assert body["score"] <= 70


def test_a_file_that_does_not_match_its_signature_is_unknown():
    rule = next(r for r in domain_checks.PATHS if r.path == "/backup.zip")
    page = FetchResult("https://acme-shop.com/backup.zip", 200, {}, b"<html>shop</html>", None)
    assert path_check(rule, page, catch_all=False).status == "unknown"
    archive = FetchResult("https://acme-shop.com/backup.zip", 200, {}, b"PK\x03\x04rest", None)
    assert path_check(rule, archive, catch_all=True).status == "fail"


# -----------------------------------------
# Rate limits
# -----------------------------------------

def test_basic_checks_are_limited_per_person(owner, network):
    domain = add(owner)
    for _ in range(10):
        assert scan(owner, domain).status_code == 201
    response = scan(owner, domain)
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0
    assert len(saved_scans()) == 10


def test_basic_checks_are_limited_per_workspace(owner, network):
    domain = add(owner)
    with owner_db() as db:
        workspace_id = db.scalar(select(models.User.workspace_id))
    for person in range(30):
        domains_api.check_limiter.record_failure(f"user:other-{person}", f"workspace:{workspace_id}")
    assert scan(owner, domain).status_code == 429


def test_refused_checks_count_towards_the_limit(owner, network):
    network.hosts[DOMAIN] = ["127.0.0.1"]
    domain = add(owner)
    for _ in range(10):
        assert scan(owner, domain).status_code == 422
    assert scan(owner, domain).status_code == 429


def test_a_verified_check_runs_at_most_once_an_hour_per_domain(owner, network):
    domain = verified(owner, network)
    assert scan(owner, domain, "verified").status_code == 201
    again = scan(owner, domain, "verified")
    assert again.status_code == 429
    assert "once an hour" in again.json()["detail"]
    assert owner.get("/domains").json()[0]["next_verified_scan_at"] is not None

    with owner_db() as db:
        db.execute(update(models.DomainScan).values(run_at=models.utc_now() - timedelta(minutes=61)))
        db.commit()
    assert scan(owner, domain, "verified").status_code == 201


def test_verification_attempts_are_limited(owner, network):
    domain = add(owner)
    for _ in range(20):
        assert owner.post(f"/domains/{domain['id']}/verify").status_code == 422
    assert owner.post(f"/domains/{domain['id']}/verify").status_code == 429


# -----------------------------------------
# Audit, removal and roles
# -----------------------------------------

def test_adding_checking_and_removing_are_audited(owner, network):
    domain = verified(owner, network)
    scan(owner, domain)
    scan(owner, domain, "verified")
    assert owner.delete(f"/domains/{domain['id']}").status_code == 204
    domain_actions = [a for a in actions() if a.startswith("domain.")]
    assert domain_actions == ["domain.add", "domain.verify", "domain.check", "domain.check", "domain.remove"]

    audit = owner.get("/audit", params={"category": "domain"})
    assert audit.status_code == 200, audit.text
    assert {item["action"] for item in audit.json()["items"]} == set(domain_actions)


def test_removing_a_domain_removes_its_results(owner, network):
    domain = add(owner)
    scan(owner, domain)
    owner.delete(f"/domains/{domain['id']}")
    assert saved_scans() == []
    assert owner.get("/domains").json() == []


MEMBER = {"name": "Sam Member", "email": "sam@example.com", "temporary_password": "temporary pass 123"}


def test_members_can_read_results_but_not_run_or_change_anything(owner, network):
    domain = verified(owner, network)
    scan(owner, domain)
    assert owner.post("/users", json=MEMBER).status_code == 201
    with make_client() as member:
        member.post("/auth/login", json={"email": MEMBER["email"], "password": MEMBER["temporary_password"]})
        member.post("/auth/change-password", json={
            "current_password": MEMBER["temporary_password"], "new_password": "sam's own long passphrase",
        })
        listed = member.get("/domains")
        assert listed.status_code == 200
        assert listed.json()[0]["latest_scan"]["score"] == 100

        requests_before = len(network.requests)
        assert member.post("/domains", json={"name": "other-shop.com"}).status_code == 403
        assert member.post(f"/domains/{domain['id']}/verify").status_code == 403
        assert scan(member, domain).status_code == 403
        assert scan(member, domain, "verified").status_code == 403
        assert member.delete(f"/domains/{domain['id']}").status_code == 403
        assert len(network.requests) == requests_before


def test_signed_out_visitors_get_nothing(owner):
    with make_client() as visitor:
        assert visitor.get("/domains").status_code == 401


# -----------------------------------------
# Workspace isolation
# -----------------------------------------

@pytest.fixture
def two_workspaces(network, monkeypatch):
    """Owners A and B in separate workspaces, each with the same domain added.
    On a database of their own, like test_isolation.py, so the shared test
    database keeps a single workspace."""
    engine = new_database()
    IsolatedSession = sessionmaker(bind=engine, autoflush=False)

    def isolated_db():
        db = IsolatedSession()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setenv("SECURITY_HUB_HOSTED", "1")
    monkeypatch.setenv("SIGNUP_MODE", "open")  # these tests sign up freely
    app.dependency_overrides[get_db] = isolated_db
    _reset_limits()
    try:
        with make_client() as a, make_client() as b:
            for letter, client in (("a", a), ("b", b)):
                account = {"name": f"Owner {letter}", "email": f"owner.{letter}@example.com", "password": "a long and unusual passphrase"}
                assert client.post("/auth/signup", json=account).status_code == 201
            yield a, b, add(a), add(b)
    finally:
        app.dependency_overrides.pop(get_db, None)
        _reset_limits()
        engine.dispose()


def test_the_same_domain_gets_a_different_code_in_each_workspace(two_workspaces):
    _, _, a_domain, b_domain = two_workspaces
    assert a_domain["verification_record"] != b_domain["verification_record"]


def test_a_domain_verified_by_another_workspace_is_not_verified_for_you(two_workspaces, network):
    a, b, a_domain, b_domain = two_workspaces
    network.publish_record(b_domain)  # only B's record is published
    assert b.post(f"/domains/{b_domain['id']}/verify").status_code == 200

    assert a.post(f"/domains/{a_domain['id']}/verify").status_code == 422
    assert a.get("/domains").json()[0]["verified_at"] is None
    assert scan(a, a_domain, "verified").status_code == 403


def test_another_workspaces_domains_and_results_are_invisible(two_workspaces, network):
    a, b, a_domain, b_domain = two_workspaces
    assert scan(b, b_domain).status_code == 201

    listed = a.get("/domains").json()
    assert [d["id"] for d in listed] == [a_domain["id"]]
    assert listed[0]["latest_scan"] is None
    assert b_domain["verification_record"] not in a.get("/domains").text


@pytest.mark.parametrize("method, suffix, body", [
    ("DELETE", "", None),
    ("POST", "/verify", None),
    ("POST", "/scans", {"kind": "basic"}),
    ("POST", "/scans", {"kind": "verified"}),
])
def test_another_workspaces_domain_cannot_be_checked_verified_or_removed(two_workspaces, network, method, suffix, body):
    a, b, _, b_domain = two_workspaces
    network.publish_record(b_domain)
    response = a.request(method, f"/domains/{b_domain['id']}{suffix}", json=body)
    assert response.status_code == 404
    missing = a.request(method, f"/domains/999999{suffix}", json=body)
    assert missing.json() == response.json()
    assert network.requests == []
    assert b.get("/domains").json()[0]["verified_at"] is None


# -----------------------------------------
# The real network class, without the internet
# -----------------------------------------

def test_dns_answers_are_told_apart_from_dns_failures(monkeypatch):
    real = DomainNetwork()

    def answer(error):
        def resolve(*args, **kwargs):
            raise error
        return resolve

    monkeypatch.setattr(real._resolver, "resolve", answer(dns.resolver.NXDOMAIN()))
    assert real.txt(DOMAIN) == [] and real.has_ds(DOMAIN) is False and real.addresses(DOMAIN) == []
    monkeypatch.setattr(real._resolver, "resolve", answer(dns.exception.Timeout()))
    for lookup in (real.txt, real.has_ds, real.addresses):
        with pytest.raises(LookupFailed):
            lookup(DOMAIN)


def test_requests_name_themselves_and_read_only_a_little():
    """One request to a server on this computer, calling the raw method directly
    (fetch would refuse the address): checks the User-Agent, the Host and the read limit."""
    seen = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.update(path=self.path, host=self.headers["Host"], agent=self.headers["User-Agent"])
            self.send_response(200)
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(b"x" * 10_000)

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.handle_request, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        real = DomainNetwork()
        import app.domain_network as network_module
        original = dict(network_module.DEFAULT_PORTS)
        network_module.DEFAULT_PORTS["http"] = port
        try:
            response = real.request("127.0.0.1", DOMAIN, "http", "/.env", 100)
        finally:
            network_module.DEFAULT_PORTS.clear()
            network_module.DEFAULT_PORTS.update(original)
    finally:
        thread.join(timeout=5)
        server.server_close()

    assert seen == {"path": "/.env", "host": DOMAIN, "agent": USER_AGENT}
    assert USER_AGENT.startswith("SecurityHub-Check/")
    assert response.status == 200 and response.headers["x-frame-options"] == "DENY"
    assert len(response.body) == 100


# -----------------------------------------
# Certificate reminder
# -----------------------------------------

def _certificate_reminders(client):
    today = datetime.now(timezone.utc).date().isoformat()
    body = client.get("/reminders", params={"today": today})
    assert body.status_code == 200, body.text
    return [item for item in body.json()["items"] if item["kind"] == "domain_certificate"]


@pytest.mark.parametrize("days, severity", [(40, None), (15, "warning"), (3, "urgent"), (-2, "urgent")])
def test_owners_are_reminded_when_a_certificate_is_about_to_expire(owner, network, days, severity):
    expires = datetime.now(timezone.utc) + timedelta(days=days, hours=1)
    network.pages[("https", DOMAIN, "/")] = RawResponse(200, dict(GOOD_HEADERS), b"", expires)
    scan(owner, add(owner))
    found = _certificate_reminders(owner)
    if severity is None:
        assert found == []
        return
    assert len(found) == 1
    assert found[0]["severity"] == severity and found[0]["page"] == "Domain check"
    assert DOMAIN in found[0]["title"]
    assert ("expired" in found[0]["title"]) is (days < 0)


def test_the_certificate_reminder_follows_the_latest_check(owner, network):
    domain = add(owner)
    network.pages[("https", DOMAIN, "/")] = RawResponse(200, dict(GOOD_HEADERS), b"", datetime.now(timezone.utc) + timedelta(days=5))
    scan(owner, domain)
    assert len(_certificate_reminders(owner)) == 1
    network.pages[("https", DOMAIN, "/")] = RawResponse(200, dict(GOOD_HEADERS), b"", datetime.now(timezone.utc) + timedelta(days=90))
    scan(owner, domain)
    assert _certificate_reminders(owner) == []


def test_members_do_not_get_the_certificate_reminder(owner, network):
    network.pages[("https", DOMAIN, "/")] = RawResponse(200, dict(GOOD_HEADERS), b"", datetime.now(timezone.utc) + timedelta(days=5))
    scan(owner, add(owner))
    assert owner.post("/users", json=MEMBER).status_code == 201
    with make_client() as member:
        member.post("/auth/login", json={"email": MEMBER["email"], "password": MEMBER["temporary_password"]})
        member.post("/auth/change-password", json={
            "current_password": MEMBER["temporary_password"], "new_password": "sam's own long passphrase",
        })
        assert _certificate_reminders(member) == []
