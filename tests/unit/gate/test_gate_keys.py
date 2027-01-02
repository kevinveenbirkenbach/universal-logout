import json
import logging
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import jwt
import pytest

import gate

from .test_gate import (
    REALM_KEY,
    REALM_KID,
    _jwks,
    _post,
    _route,
    clients_value,
    logout_token,
    settings,
    unsigned_token,
)

pytestmark = pytest.mark.usefixtures("no_proxy")


class _Jwks(BaseHTTPRequestHandler):
    body = b""
    hits = 0

    def do_GET(self):
        type(self).hits += 1
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(type(self).body)

    def log_message(self, *_args):
        return


@pytest.fixture
def jwks_gate():
    _Jwks.body = json.dumps(_jwks(REALM_KID, REALM_KEY)).encode()
    _Jwks.hits = 0
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Jwks)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    issuer = f"http://127.0.0.1:{server.server_port}/realms/example"
    the_gate = gate.load(
        settings(
            LOGOUT_GATE_CLIENTS=clients_value(),
            LOGOUT_GATE_ISSUER=issuer,
            LOGOUT_GATE_JWKS_URL=issuer + "/protocol/openid-connect/certs",
        )
    )
    yield the_gate, issuer
    server.shutdown()
    server.server_close()


def test_the_resolver_hands_out_the_key_bound_to_its_algorithm(jwks_gate):
    the_gate, issuer = jwks_gate
    key = the_gate.signing_key(logout_token(iss=issuer))
    assert isinstance(key, jwt.PyJWK)
    assert key.algorithm_name == "RS256"


@pytest.mark.usefixtures("forwarded")
def test_the_issuer_keys_verify_a_token_end_to_end(jwks_gate):
    the_gate, issuer = jwks_gate
    assert _post(_route(the_gate), logout_token(iss=issuer)).status_code == 200


@pytest.mark.usefixtures("forwarded")
def test_an_algorithm_other_than_the_key_s_answers_400(jwks_gate):
    the_gate, issuer = jwks_gate
    token = unsigned_token(
        {"alg": "ES256", "kid": REALM_KID, "typ": "JWT"}, {"iss": issuer}
    )
    assert _post(_route(the_gate), token).status_code == 400


@pytest.mark.parametrize("body", [b"<html>maintenance</html>", b'{"keys": []}', b"[]"])
@pytest.mark.usefixtures("forwarded")
def test_keys_the_issuer_cannot_serve_answer_503(body, jwks_gate):
    the_gate, issuer = jwks_gate
    _Jwks.body = body
    assert _post(_route(the_gate), logout_token(iss=issuer)).status_code == 503


@pytest.mark.usefixtures("forwarded")
def test_unknown_kids_answer_400_without_refetching_the_keys(jwks_gate):
    the_gate, issuer = jwks_gate
    client = _route(the_gate)
    statuses = [
        _post(client, logout_token(iss=issuer, kid=f"unknown-{number}")).status_code
        for number in range(5)
    ]
    assert statuses == [400] * 5
    assert _Jwks.hits == 1


@pytest.mark.usefixtures("forwarded")
def test_a_failed_fetch_is_not_repeated_by_the_next_token(jwks_gate):
    the_gate, issuer = jwks_gate
    _Jwks.body = b"<html>maintenance</html>"
    client = _route(the_gate)
    statuses = [_post(client, logout_token(iss=issuer)).status_code for _ in range(3)]
    assert statuses == [503] * 3
    assert _Jwks.hits == 1


@pytest.mark.usefixtures("forwarded")
def test_the_keys_are_asked_for_again_after_a_while(jwks_gate, monkeypatch):
    monkeypatch.setattr(gate, "RETRY_SECONDS", 0)
    the_gate, issuer = jwks_gate
    good, _Jwks.body = _Jwks.body, b"[]"
    client = _route(the_gate)
    assert _post(client, logout_token(iss=issuer)).status_code == 503
    _Jwks.body = good
    assert _post(client, logout_token(iss=issuer)).status_code == 200


@pytest.fixture
def silent_issuer(monkeypatch):
    """Returns: callable after which the issuer leaves every request open, and the event that one arrived."""
    asked, answer = threading.Event(), threading.Event()

    def hang(_handler):
        asked.set()
        answer.wait(30)

    def start():
        monkeypatch.setattr(_Jwks, "do_GET", hang)
        return asked

    yield start
    answer.set()


@pytest.mark.usefixtures("forwarded")
def test_a_silent_issuer_holds_one_request_and_not_the_others(
    jwks_gate, silent_issuer, monkeypatch
):
    monkeypatch.setattr(gate, "FETCH_WAIT_SECONDS", 0.1)
    the_gate, issuer = jwks_gate
    client = _route(the_gate)
    asked = silent_issuer()
    first = threading.Thread(
        target=_post, args=(_route(the_gate), logout_token(iss=issuer)), daemon=True
    )
    first.start()
    assert asked.wait(5)
    assert _post(client, logout_token(iss=issuer)).status_code == 503
    assert first.is_alive()


@pytest.mark.usefixtures("forwarded")
def test_an_unknown_kid_at_a_silent_issuer_delays_no_known_one(
    jwks_gate, silent_issuer, monkeypatch
):
    the_gate, issuer = jwks_gate
    client = _route(the_gate)
    assert _post(client, logout_token(iss=issuer)).status_code == 200
    now = time.monotonic()
    monkeypatch.setattr("jwt.jwks_client.time.monotonic", lambda: now + 60)
    asked = silent_issuer()
    unknown = threading.Thread(
        target=_post,
        args=(_route(the_gate), logout_token(iss=issuer, kid="unknown")),
        daemon=True,
    )
    unknown.start()
    assert asked.wait(5)
    assert _post(client, logout_token(iss=issuer)).status_code == 200
    assert unknown.is_alive()


@pytest.mark.usefixtures("forwarded")
def test_a_kid_with_a_line_break_forges_no_log_line(jwks_gate, caplog):
    the_gate, issuer = jwks_gate
    caplog.set_level(logging.DEBUG, logger="gate")
    response = _post(_route(the_gate), logout_token(iss=issuer, kid="x\nFORGED-LINE"))
    assert response.status_code == 400
    assert "\nFORGED-LINE" not in caplog.text
    assert "FORGED-LINE" in caplog.text
