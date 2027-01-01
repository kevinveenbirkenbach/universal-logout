import contextlib
import http.client
import json
import os
import re
import socket
import subprocess
import sys
from pathlib import Path

import pytest

import healthcheck
import listener

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCKERFILE = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
START_SECONDS = 20
WRONG_HOSTS = [
    "",
    "nonsense",
    "localhost",
    "300.1.1.1",
    "0.0.0.0:9000",
    "[0.0.0.0]",
    "[::",
    "[::]:9000",
    "fd://3",
    "unix:/tmp/universal-logout",
    "0.0.0.0 --threads 1",
]


def _instruction(pattern):
    found = re.findall(pattern, DOCKERFILE, re.MULTILINE)
    assert found, f"the Dockerfile holds no {pattern}"
    return found[-1]


SERVE = json.loads(_instruction(r"^CMD (\[.*\])$"))
PROBE = json.loads(_instruction(r"^ +CMD (\[.*\])$"))
DEFAULT_HOST = _instruction(r"^ENV LOGOUT_BIND_HOST=(.*)$")


def _command(words):
    return [str(Path(sys.executable).with_name(words[0])), *words[1:]]


def _environment(port, host):
    return {**os.environ, "LOGOUT_PORT": str(port), "LOGOUT_BIND_HOST": host}


def _free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _ipv6():
    try:
        with socket.socket(socket.AF_INET6) as probe:
            probe.bind(("::1", 0))
    except OSError:
        return False
    return True


needs_ipv6 = pytest.mark.skipif(
    not _ipv6() and "CI" not in os.environ, reason="this machine has no IPv6 loopback"
)


def _answers(host, port):
    connection = http.client.HTTPConnection(host, port, timeout=5)
    try:
        connection.request("GET", "/")
        return connection.getresponse().status == 200
    except OSError:
        return False
    finally:
        connection.close()


@contextlib.contextmanager
def _service(host):
    port = _free_port()
    with subprocess.Popen(
        _command(SERVE),
        cwd=REPO_ROOT,
        env=_environment(port, host),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    ) as process:
        try:
            if not any("Booting worker" in line for line in process.stdout):
                pytest.fail("gunicorn ended without a worker")
            yield port
        finally:
            process.terminate()


def _probe(port, host):
    return subprocess.run(
        _command(PROBE),
        cwd=REPO_ROOT,
        env=_environment(port, host),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


@pytest.mark.parametrize(
    ("host", "reached", "refused"),
    [
        pytest.param(
            DEFAULT_HOST, ["127.0.0.1", "127.0.0.2"], ["::1"], id="the default"
        ),
        pytest.param("127.0.0.2", ["127.0.0.2"], ["127.0.0.1"], id="one IPv4 address"),
        pytest.param(
            "[::]", ["::1", "127.0.0.1"], [], id="both families", marks=needs_ipv6
        ),
        pytest.param(
            "::", ["::1", "127.0.0.1"], [], id="without brackets", marks=needs_ipv6
        ),
        pytest.param(
            "[::1]", ["::1"], ["127.0.0.1"], id="one IPv6 address", marks=needs_ipv6
        ),
    ],
)
def test_the_service_answers_where_it_binds(host, reached, refused):
    with _service(host) as port:
        assert [address for address in reached if not _answers(address, port)] == []
        assert [address for address in refused if _answers(address, port)] == []
        probe = _probe(port, host)
        assert probe.returncode == 0, probe.stderr


def test_a_browser_with_many_cookies_is_signed_out():
    with _service("127.0.0.1") as port:
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        with contextlib.closing(connection):
            connection.request(
                "GET",
                "/logout",
                headers={"Cookie": "planted=".ljust(32 * 1024, "x")},
            )
            response = connection.getresponse()
            assert response.status == 200
            assert "cookies" in response.headers["Clear-Site-Data"]


@pytest.mark.parametrize("host", WRONG_HOSTS)
def test_a_wrong_address_is_refused(host):
    with pytest.raises(ValueError, match="LOGOUT_BIND_HOST"):
        listener.bind_target(host, "8000")


@pytest.mark.parametrize("port", ["", "http", "0", "65536", "-8000", "8000 --reload"])
def test_a_wrong_port_is_refused(port):
    with pytest.raises(ValueError, match="LOGOUT_PORT"):
        listener.bind_target("0.0.0.0", port)


def test_a_port_the_runtime_lets_everybody_bind_is_accepted():
    assert listener.bind_target("0.0.0.0", "80").endswith(":80")


def test_a_wrong_address_stops_the_service_and_names_the_setting():
    result = subprocess.run(
        _command(SERVE),
        cwd=REPO_ROOT,
        env=_environment(_free_port(), "0.0.0.0 --threads 1"),
        capture_output=True,
        text=True,
        timeout=START_SECONDS,
        check=False,
    )
    assert result.returncode != 0
    assert "LOGOUT_BIND_HOST" in result.stderr


@pytest.mark.parametrize("host", ["2001:db8::1", "[2001:DB8::1]"])
def test_an_ipv6_address_is_bound_in_brackets(host):
    assert listener.bind_target(host, "8000") == "[2001:db8::1]:8000"
    assert listener.probe_hosts(host) == ("2001:db8::1",)


def test_the_health_check_fails_when_nothing_listens():
    probe = _probe(_free_port(), DEFAULT_HOST)
    assert probe.returncode == 1
    assert "127.0.0.1" in probe.stderr


def test_the_health_check_tries_ipv4_where_the_loopback_has_no_ipv6(monkeypatch):
    asked = []

    def serves(host, _port):
        asked.append(host)
        return host == "127.0.0.1"

    monkeypatch.setattr(healthcheck, "serves", serves)
    assert healthcheck.healthy("[::]", "8000")
    assert asked == ["::1", "127.0.0.1"]
