import re
from urllib.parse import urljoin

import pytest

ASSETS = {
    "link": ("css/bootstrap.min.css", "href", "text/css"),
    "script": ("js/bootstrap.bundle.min.js", "src", "text/javascript"),
}


@pytest.fixture
def page(client):
    return client.get("/").get_data(as_text=True)


def test_conductor_loads_no_resource_from_jsdelivr(page):
    hosts = set(re.findall(r'(?:src|href)="https?://([^/"]+)', page))
    assert "cdn.jsdelivr.net" not in hosts


@pytest.mark.parametrize("tag", sorted(ASSETS))
def test_conductor_bootstrap_reference_is_served_by_this_app(client, page, tag):
    suffix, attribute, mimetype = ASSETS[tag]
    refs = [
        ref
        for ref in re.findall(rf'<{tag}\b[^>]*\b{attribute}="([^"]+)"', page)
        if ref.endswith(suffix)
    ]
    assert len(refs) == 1
    response = client.get(urljoin("/", refs[0]))
    assert response.status_code == 200
    assert response.mimetype == mimetype
    assert len(response.get_data()) > 10_000


@pytest.mark.parametrize(
    "address", ["https://logout.example/", "https://example.org/sso/logout/"]
)
def test_the_page_loads_every_file_from_below_its_own_address(page, address):
    refs = re.findall(
        r'<(?:link|script|img|iframe)\b[^>]*\b(?:href|src)="([^"]+)"', page
    )
    assert refs
    assert [ref for ref in refs if not urljoin(address, ref).startswith(address)] == []


def test_a_bootstrap_file_orders_no_clearing(client):
    response = client.get("/bootstrap/css/bootstrap.min.css")
    assert response.status_code == 200
    assert "Clear-Site-Data" not in response.headers


@pytest.mark.parametrize(
    "path", ["../package.json", "%2e%2e/package.json", "..%2f..%2f..%2fapp.py"]
)
def test_no_file_outside_the_bootstrap_folder_is_served(client, path):
    assert client.get(f"/bootstrap/{path}").status_code == 404
