import ipaddress

ANY_ADDRESS_PROBES = {"0.0.0.0": ("127.0.0.1",), "::": ("::1", "127.0.0.1")}
PORTS = range(1024, 65536)


def _address(host):
    try:
        if host.startswith("[") and host.endswith("]"):
            return ipaddress.IPv6Address(host[1:-1])
        return ipaddress.ip_address(host)
    except ValueError as error:
        raise ValueError(f"LOGOUT_BIND_HOST is no IP address: {host!r}") from error


def bind_port(port):
    """Read the port the service listens on.

    :param port: value of ``LOGOUT_PORT``
    :return: the port as a number
    :raises ValueError: the value is no port an unprivileged process may bind
    """
    if not (port.isascii() and port.isdigit()) or int(port) not in PORTS:
        raise ValueError(f"LOGOUT_PORT is no port from 1024 to 65535: {port!r}")
    return int(port)


def bind_target(host, port):
    """Build the address gunicorn binds.

    :param host: value of ``LOGOUT_BIND_HOST``: an IPv4 or IPv6 address, the
        latter with or without brackets
    :param port: value of ``LOGOUT_PORT``
    :return: ``host:port``, an IPv6 host in brackets
    :raises ValueError: the host is no IP address or the port is invalid
    """
    address = _address(host)
    netloc = f"[{address}]" if address.version == 6 else str(address)
    return f"{netloc}:{bind_port(port)}"


def probe_hosts(host):
    """Name the addresses under which the service answers inside its container.

    :param host: value of ``LOGOUT_BIND_HOST``
    :return: the bound address itself; the loopback addresses, in the order to
        try them, when the service binds every address
    :raises ValueError: the host is no IP address
    """
    address = str(_address(host))
    return ANY_ADDRESS_PROBES.get(address, (address,))
