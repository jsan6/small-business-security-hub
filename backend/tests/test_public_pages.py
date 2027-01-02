"""The pages with an address of their own open for anyone, straight from a link."""

import pytest
from fastapi.testclient import TestClient

from app.web import create_app


@pytest.mark.parametrize("address", ["/privacy", "/help", "/hacked", "/check", "/trust"])
def test_public_pages_open_without_signing_in(tmp_path, address):
    (tmp_path / "index.html").write_text("<title>Security Hub</title>")
    visitor = TestClient(create_app(tmp_path, auto_backup=False))

    page = visitor.get(address)

    assert page.status_code == 200
    assert "Security Hub" in page.text
    assert "set-cookie" not in page.headers
    assert page.headers["cache-control"] == "no-cache"
    assert visitor.get("/something-else").status_code == 404
