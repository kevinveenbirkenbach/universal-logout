import pytest

APP = "https://app.test.local"
CLEAR_ALL = '"cache","cookies","storage"'


@pytest.fixture
def signed_in(client):
    client.set_cookie("sid", "abc", domain="app.test.local")
    return client


def _get(client, path, mode):
    return client.get(path, base_url=APP, headers={"Sec-Fetch-Mode": mode})


@pytest.mark.parametrize("path", ["/", "/logout", "/no-such-page"])
def test_an_embedded_resource_keeps_every_cookie(signed_in, path):
    response = _get(signed_in, path, "no-cors")
    assert "Clear-Site-Data" not in response.headers
    assert response.headers.get_all("Set-Cookie") == []
    assert "no-store" in response.headers["Cache-Control"]


def test_an_embedded_logout_is_answered_with_403(signed_in):
    assert _get(signed_in, "/logout", "no-cors").status_code == 403


@pytest.mark.parametrize("mode", ["cors", "navigate", "same-origin"])
def test_a_sweep_and_a_navigation_expire_the_cookies(signed_in, mode):
    response = _get(signed_in, "/logout", mode)
    assert response.status_code == 200
    assert response.headers["Clear-Site-Data"] == CLEAR_ALL
    assert len(response.headers.get_all("Set-Cookie")) == 3
