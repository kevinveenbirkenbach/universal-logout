import http.client
import os
import sys

from listener import bind_port, probe_hosts

TIMEOUT_SECONDS = 4


def serves(host, port):
    """Ask the service for its start page.

    :param host: the IP address to connect to
    :param port: the port to connect to
    :return: ``True`` when it answers 200
    """
    connection = http.client.HTTPConnection(host, port, timeout=TIMEOUT_SECONDS)
    try:
        connection.request("GET", "/")
        status = connection.getresponse().status
    except (OSError, http.client.HTTPException) as error:
        print(f"{host} port {port}: {error!r}", file=sys.stderr)
        return False
    finally:
        connection.close()
    if status != 200:
        print(f"{host} port {port}: HTTP {status}", file=sys.stderr)
    return status == 200


def healthy(host, port):
    """Tell whether the service answers on the address it binds.

    :param host: value of ``LOGOUT_BIND_HOST``
    :param port: value of ``LOGOUT_PORT``
    :return: ``True`` as soon as one of its addresses answers
    """
    return any(serves(address, bind_port(port)) for address in probe_hosts(host))


if __name__ == "__main__":
    healthy_now = healthy(os.environ["LOGOUT_BIND_HOST"], os.environ["LOGOUT_PORT"])
    sys.exit(0 if healthy_now else 1)
