import re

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
    assert refs[0].startswith("/")
    response = client.get(refs[0])
    assert response.status_code == 200
    assert response.mimetype == mimetype
    assert len(response.get_data()) > 10_000
