"""The public view (Tailscale Funnel): visitors have no Tailscale identity header and must stay read-only.

The app is imported with the server's settings. No lifespan runs here, so no database is opened: every request below
is answered by the middleware or by routes that do not touch the database.
"""
import os

os.environ.update(PHARMALENS_REQUIRE_OWNER="1", PHARMALENS_OWNERS="owner@example.com", PHARMALENS_PUBLIC_RPM="5",
                  PHARMALENS_SCHEDULER="0")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from pharmalens.api import main  # noqa: E402

OWNER = {"tailscale-user-login": "owner@example.com"}


@pytest.fixture()
def client():
    main._hits.clear()
    return TestClient(main.app)


def test_visitor_is_public(client):
    me = client.get("/api/v1/me").json()
    assert me == {"login": None, "name": None, "owner": False, "public": True}


def test_owner_is_not_public(client):
    me = client.get("/api/v1/me", headers=OWNER).json()
    assert me["owner"] is True and me["public"] is False


def test_another_tailnet_user_is_a_guest_not_public(client):
    me = client.get("/api/v1/me", headers={"tailscale-user-login": "friend@example.com"}).json()
    assert me["owner"] is False and me["public"] is False


@pytest.mark.parametrize("method,path", [
    ("POST", "/api/v1/admin/connectors/health_watch/run"),
    ("POST", "/api/v1/admin/relay/upmscl_debarments"),
    ("PUT", "/api/v1/watchlist"),
    ("DELETE", "/api/v1/watchlist/g:sun"),
    ("POST", "/api/v1/alerts/subscriptions"),
])
def test_visitors_cannot_write(client, method, path):
    assert client.request(method, path, json={}).status_code == 403


def test_visitors_cannot_export_csv(client):
    r = client.get("/api/v1/invest/companies", params={"format": "csv"})
    assert r.status_code == 403 and "exports" in r.json()["detail"]


def test_visitors_cannot_page_past_500_rows(client):
    assert client.get("/api/v1/products", params={"limit": 501}).status_code == 400


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_api_docs_are_hidden_from_visitors(client, path):
    assert client.get(path).status_code == 404


def test_owner_still_sees_api_docs(client):
    assert client.get("/openapi.json", headers=OWNER).status_code == 200


def test_owner_only_paths_refuse_tailnet_guests(client):
    r = client.post("/api/v1/admin/connectors/health_watch/run", headers={"tailscale-user-login": "friend@example.com"})
    assert r.status_code == 403 and r.json()["detail"] == "owner only"


def test_visitor_responses_ask_not_to_be_indexed(client):
    assert client.get("/api/v1/me").headers["x-robots-tag"] == "noindex, nofollow"
    assert "x-robots-tag" not in client.get("/api/v1/me", headers=OWNER).headers


def test_robots_txt_disallows_everything(client):
    assert client.get("/robots.txt").text == "User-agent: *\nDisallow: /\n"


def test_rate_limit_is_per_address(client):
    a, b = {"x-forwarded-for": "203.0.113.9"}, {"x-forwarded-for": "198.51.100.7"}
    codes = [client.get("/api/v1/me", headers=a).status_code for _ in range(6)]
    assert codes == [200] * 5 + [429]
    assert client.get("/api/v1/me", headers=b).status_code == 200
    assert client.get("/api/v1/me", headers={**a, **OWNER}).status_code == 200   # the owner is never limited


GUEST = {"tailscale-user-login": "friend@example.com"}


@pytest.mark.parametrize("path,params", [
    ("/api/v1/invest/companies", {"format": "csv"}),
    ("/api/v1/invest/companies", {"format": "xlsx"}),
    ("/api/v1/export/xlsx", {"metric": "fda.inspections"}),
    ("/api/v1/books", {}),
])
def test_exports_are_the_owners_only(client, path, params):
    assert client.get(path, params=params).status_code == 403                  # public visitor
    assert client.get(path, params=params, headers=GUEST).status_code == 403   # a tailnet guest


def test_visitors_cannot_pin_charts(client):
    assert client.post("/api/v1/dashboard", json={"title": "x", "params": "metric=fda.oai"}).status_code == 403
    assert client.get("/api/v1/dashboard").json() == {"data": [], "signed_in": False}
