import pytest

APP = "https://app.test.local"
CLEAR_ALL = '"cache","cookies","storage"'


@pytest.fixture
def signed_in(client):
    client.set_cookie("sid", "abc", domain="app.test.local")
    return client


def _get(client, path, mode, **more):
    return client.get(path, base_url=APP, headers={"Sec-Fetch-Mode": mode, **more})


@pytest.mark.parametrize("path", ["/", "/logout", "/no-such-page"])
def test_an_embedded_resource_keeps_every_cookie(signed_in, path):
    response = _get(signed_in, path, "no-cors")
    assert "Clear-Site-Data" not in response.headers
    assert response.headers.get_all("Set-Cookie") == []
    assert "no-store" in response.headers["Cache-Control"]


def test_an_embedded_logout_is_answered_with_403(signed_in):
    assert _get(signed_in, "/logout", "no-cors").status_code == 403


@pytest.mark.parametrize("path", ["/", "/logout"])
@pytest.mark.parametrize(
    ("mode", "destination"),
    [
        ("cors", "image"),
        ("cors", "style"),
        ("cors", "script"),
        ("cors", "font"),
        ("navigate", "object"),
        ("navigate", "embed"),
    ],
)
def test_no_embedded_type_signs_out_in_any_mode(signed_in, path, mode, destination):
    response = _get(signed_in, path, mode, **{"Sec-Fetch-Dest": destination})
    assert response.status_code == (403 if path == "/logout" else 200)
    assert "Clear-Site-Data" not in response.headers
    assert response.headers.get_all("Set-Cookie") == []


@pytest.mark.parametrize(
    ("mode", "destination"),
    [("cors", "empty"), ("navigate", "document"), ("navigate", "iframe")],
)
def test_a_fetch_a_page_and_a_frame_sign_out(signed_in, mode, destination):
    response = _get(signed_in, "/logout", mode, **{"Sec-Fetch-Dest": destination})
    assert response.status_code == 200
    assert response.headers["Clear-Site-Data"] == CLEAR_ALL


@pytest.mark.parametrize("mode", ["cors", "navigate", "same-origin"])
def test_a_sweep_and_a_navigation_expire_the_cookies(signed_in, mode):
    response = _get(signed_in, "/logout", mode)
    assert response.status_code == 200
    assert response.headers["Clear-Site-Data"] == CLEAR_ALL
    assert len(response.headers.get_all("Set-Cookie")) == 3
