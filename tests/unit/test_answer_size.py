"""Guarantees the answer of /logout fits the header buffer of a reverse proxy."""

from collections import Counter

import pytest

PROXY_BUFFER = 4096


def _logout_at(app, cookie_header, base_url):
    return app.test_client(use_cookies=False).get(
        "/logout", base_url=base_url, headers={"Cookie": cookie_header}
    )


def _logout(app, cookie_header, host="app.test.local"):
    return _logout_at(app, cookie_header, f"https://{host}")


def _head_bytes(response):
    lines = [f"HTTP/1.1 {response.status}"]
    lines += [f"{name}: {value}" for name, value in response.headers]
    return len("\r\n".join([*lines, "", ""]).encode())


def _expired(response):
    return {line.partition("=")[0] for line in response.headers.getlist("Set-Cookie")}


@pytest.mark.parametrize(
    "cookie_header",
    [
        "; ".join(f"cookie{number}=1" for number in range(180)),
        "; ".join(f"{number:x}=" for number in range(20_000)),
        f"{'n' * 6000}=1",
        "; ".join(f"{'n' * 900}{number}=1" for number in range(8)),
    ],
)
def test_the_answer_fits_the_buffer_and_clears_the_site(app, cookie_header):
    response = _logout(app, cookie_header)
    assert _head_bytes(response) < PROXY_BUFFER
    assert response.headers["Clear-Site-Data"] == '"cache","cookies","storage"'


def test_a_long_host_cannot_blow_up_the_answer(app):
    host = f"{'h' * 60}." * 4 + "test.local"
    response = _logout(app, "; ".join(f"c{n}=1" for n in range(12)), host)
    assert _head_bytes(response) < PROXY_BUFFER


def test_a_cookie_that_does_not_fit_keeps_no_other_from_expiring(app):
    response = _logout(app, f"{'n' * 6000}=1; sid=1")
    assert _expired(response) == {"sid"}


def test_a_long_name_leaves_no_warning_behind_in_the_process(app, recwarn):
    _logout(app, f"{'n' * 6000}=1")
    assert [str(warning.message)[:80] for warning in recwarn] == []


def test_every_name_expires_on_all_three_scopes_or_not_at_all(app):
    response = _logout(app, "; ".join(f"cookie{number}=1" for number in range(180)))
    names = Counter(
        line.partition("=")[0] for line in response.headers.getlist("Set-Cookie")
    )
    assert len(names) >= 10
    assert set(names.values()) == {3}


def test_the_log_counts_the_cookies_that_did_not_fit(app, caplog):
    _logout(app, f"{'n' * 6000}=1; sid=1")
    assert "1 of 2 cookies" in caplog.text


@pytest.mark.parametrize(
    ("scheme", "cookie_header", "status"),
    [
        ("http", "sid=1", 200),
        ("http", f"{'n' * 6000}=1; sid=1", 431),
        ("https", f"{'n' * 6000}=1; sid=1", 200),
    ],
)
def test_a_cookie_left_over_plain_http_is_no_success(
    app, scheme, cookie_header, status
):
    response = _logout_at(app, cookie_header, f"{scheme}://app.test.local")
    assert response.status_code == status
    assert _expired(response) == {"sid"}


def test_signing_out_again_over_plain_http_gets_to_every_cookie(app):
    left = {f"cookie{number}" for number in range(40)}
    for _ in range(10):
        cookies = "; ".join(f"{name}=1" for name in sorted(left))
        response = _logout_at(app, cookies, "http://app.test.local")
        left -= _expired(response)
        if response.status_code == 200:
            break
        assert response.status_code == 431
    assert left == set()
    assert response.status_code == 200


def test_cookies_that_never_expire_do_not_keep_the_last_one_from_expiring(app):
    cookies = "; ".join([*(f"stays{number}=1" for number in range(30)), "sid=1"])
    answers = (_logout_at(app, cookies, "http://app.test.local") for _ in range(100))
    assert any("sid" in _expired(response) for response in answers)


@pytest.mark.parametrize("raw", ["0", "-1", "3k", "abc", "1.5"])
def test_a_limit_that_is_no_number_above_0_is_refused(module, raw):
    with pytest.raises(ValueError, match="LOGOUT_COOKIE_BYTES"):
        module.parse_cookie_bytes(raw)


def test_an_empty_limit_means_the_preset(module):
    assert module.parse_cookie_bytes(" ") == module.parse_cookie_bytes("")
    assert module.parse_cookie_bytes(" 8000 ") == 8000
