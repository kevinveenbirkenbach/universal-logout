# app.py
import logging
import os
import random
import sys
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import yaml
from flask import (
    Flask,
    make_response,
    render_template,
    request,
    send_from_directory,
)
from werkzeug.http import dump_cookie

import gate

app = Flask(__name__, template_folder="templates", static_folder=None)
app.jinja_env.autoescape = True

BOOTSTRAP_DIST = Path(__file__).resolve().parent / "node_modules" / "bootstrap" / "dist"

TRANSLATIONS = yaml.safe_load(
    (Path(__file__).resolve().parent / "translations.yml").read_text(encoding="utf-8")
)
FALLBACK_LANG = "en"


def negotiate_language(accept_languages, requested=None):
    """Pick a catalogue key from ?lang= or the Accept-Language header.

    :param accept_languages: werkzeug ``LanguageAccept`` from the request
    :param requested: explicit override, e.g. the ``lang`` query parameter
    :return: a key of ``TRANSLATIONS``; ``FALLBACK_LANG`` when nothing matches
    """
    for candidate in (requested,):
        if candidate and candidate.split("-")[0].lower() in TRANSLATIONS:
            return candidate.split("-")[0].lower()

    match = accept_languages.best_match(list(TRANSLATIONS))
    if match:
        return match

    for tag, _quality in accept_languages:
        base = tag.split("-")[0].lower()
        if base in TRANSLATIONS:
            return base

    return FALLBACK_LANG


HANDOFF_PARAM = "handoff"
MAX_EXPIRED_COOKIES = 600


def _url_list(raw):
    urls = []
    for part in raw.split(","):
        url = part.strip().rstrip("/")
        if url and url not in urls:
            urls.append(url)
    return urls


def parse_siblings(raw):
    """Read the conductors of the other networks a finished sweep hands off to.

    :param raw: value of ``LOGOUT_SIBLINGS``: comma-separated absolute http(s)
        base URLs of the sibling conductors; ``""`` disables the hand-off
    :return: the base URLs without trailing slash, duplicates dropped, order kept
    :raises ValueError: an entry is not an absolute http(s) URL, or carries a
        query or fragment
    """
    siblings = _url_list(raw)
    for url in siblings:
        parts = urlsplit(url)
        if (
            parts.scheme not in ("http", "https")
            or not parts.netloc
            or parts.query
            or parts.fragment
        ):
            raise ValueError(
                f"LOGOUT_SIBLINGS entry is not an http(s) base URL: {url!r}"
            )
    return siblings


def handoff_target(siblings, marker):
    """Pick the conductor the browser continues to once this sweep is done.

    :param siblings: the configured sibling conductors, as ``parse_siblings``
        returns them
    :param marker: the ``handoff`` query parameter, listing the conductors still
        to visit; ``None`` when this conductor starts the logout
    :return: URL of the next conductor, carrying the conductors left after it in
        its own ``handoff`` parameter; ``None`` when the logout ends here. Only a
        configured sibling is ever returned.
    """
    if marker is None:
        queue = siblings
    else:
        queue = [url for url in _url_list(marker) if url in siblings]
    if not queue:
        return None
    return f"{queue[0]}/?{urlencode({HANDOFF_PARAM: ','.join(queue[1:])})}"


def parse_cookie_bytes(raw):
    """Read how many bytes the ``Set-Cookie`` headers of one answer may take.

    :param raw: value of ``LOGOUT_COOKIE_BYTES``; ``""`` means 3000
    :return: the limit in bytes
    :raises ValueError: the value is not a whole number above 0
    """
    text = raw.strip() or "3000"
    if not (text.isascii() and text.isdecimal()) or int(text) == 0:
        raise ValueError(f"LOGOUT_COOKIE_BYTES is not a number above 0: {raw!r}")
    return int(text)


# Load domains from an env var (comma-separated)
DOMAINS = [d.strip() for d in os.getenv("LOGOUT_DOMAINS", "").split(",") if d.strip()]
SIBLINGS = parse_siblings(os.getenv("LOGOUT_SIBLINGS", ""))
COOKIE_HEADER_BYTES = parse_cookie_bytes(os.getenv("LOGOUT_COOKIE_BYTES", ""))
DEBUG = os.getenv("DEBUG_LOGOUT", "false").lower() in ("1", "true", "yes")

logging.basicConfig(
    level=logging.DEBUG if DEBUG else logging.INFO,
    format="[%(asctime)s] %(levelname)s in %(module)s: %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)

app.register_blueprint(
    gate.blueprint(gate.load({name: os.getenv(name, "") for name in gate.SETTINGS}))
)

# Strict anti-cache headers applied to every response
NO_STORE_HEADERS = {
    "Cache-Control": "no-store, no-cache, must-revalidate, proxy-revalidate, max-age=0, private",
    "Pragma": "no-cache",
    "Expires": "0",
    # Clear-Site-Data is the ONLY path-agnostic cookie deletion mechanism
    "Clear-Site-Data": '"cache","cookies","storage"',
    "Referrer-Policy": "no-referrer",
}

SIGN_OUT_DESTINATIONS = {None, "document", "empty", "frame", "iframe"}


def is_embedded(headers):
    """Tell whether a page asks for the response as one of its own resources."""
    return (
        headers.get("Sec-Fetch-Mode") == "no-cors"
        or headers.get("Sec-Fetch-Dest") not in SIGN_OUT_DESTINATIONS
    )


@app.after_request
def add_no_store(resp):
    if request.endpoint == "bootstrap_asset":
        return resp
    for k, v in NO_STORE_HEADERS.items():
        resp.headers.setdefault(k, v)
    if is_embedded(request.headers):
        del resp.headers["Clear-Site-Data"]
    return resp


@app.route("/")
def conductor():
    """Render the conductor UI that triggers per-domain logout calls."""
    lang = negotiate_language(request.accept_languages, request.args.get("lang"))
    catalogue = TRANSLATIONS[lang]
    return render_template(
        "conductor.html.j2",
        domains=DOMAINS,
        t=catalogue,
        lang=lang,
        text_direction=catalogue["dir"],
        siblings=SIBLINGS,
        handoff=handoff_target(SIBLINGS, request.args.get(HANDOFF_PARAM)),
    )


@app.route("/bootstrap/<path:asset>")
def bootstrap_asset(asset):
    return send_from_directory(BOOTSTRAP_DIST, asset)


def names_to_expire(cookie_header):
    """Read the cookie names ``/logout`` expires.

    :param cookie_header: value of the ``Cookie`` header
    :return: every name once in random order, at most ``MAX_EXPIRED_COOKIES`` of them
    """
    pairs = (part.partition("=") for part in cookie_header.split(";"))
    names = {name.strip() for name, separator, _value in pairs if separator} - {""}
    return random.sample(sorted(names), min(len(names), MAX_EXPIRED_COOKIES))


def header_bytes(lines):
    """Count what ``Set-Cookie`` headers take up in an answer.

    :param lines: their values
    :return: size in bytes, with name, separator and line end of each
    """
    return sum(len(f"Set-Cookie: {line}\r\n".encode()) for line in lines)


def expirations(names, domains, secure):
    """Expire cookies on ``Path=/``, as many as one answer holds.

    :param names: names of the cookies
    :param domains: the scopes each name expires on, ``None`` for the host itself
    :param secure: whether the browser came over HTTPS
    :return: values for ``Set-Cookie``, and how many names did not fit
    """
    fitting = []
    left = COOKIE_HEADER_BYTES
    skipped = 0
    for name in names:
        # Trip-wire: response.set_cookie always adds Expires, a third of the line.
        lines = [
            dump_cookie(
                name,
                max_age=0,
                sync_expires=False,
                domain=domain,
                path="/",
                secure=secure,
                httponly=True,
                # Exception: Python keeps each distinct warning text, here with the name, forever.
                max_size=0,
            )
            for domain in domains
        ]
        # Trip-wire: a reverse proxy answers 502 when the headers outgrow its
        # buffer, and Clear-Site-Data is lost with them.
        size = header_bytes(lines)
        if size > left:
            skipped += 1
        else:
            left -= size
            fitting += lines
    return fitting, skipped


@app.route("/logout", methods=["GET", "POST"])
def logout():
    """
    Logout endpoint with ZERO path special-casing.

    Guarantees:
    - HTTPS + Clear-Site-Data => full cookie deletion (path-agnostic, browser-managed)
    - HTTP (or any non-secure context, e.g. http://.onion outside Tor Browser)
      => Set-Cookie deletions still clear Path=/ cookies, because this endpoint
      returns a committed 200 document. A 205 (or any non-committed navigation
      response) makes the browser drop Set-Cookie on a top-level navigation, so
      the plain-http fallback would never fire when a user navigates straight to
      /logout. 200 keeps both the conductor's fetch() sweep and direct
      navigation working.

    Important constraints (by design, not by choice):
    - Cookies can only be deleted via Set-Cookie if name+domain+path match.
    - There is NO wildcard or path-agnostic Set-Cookie deletion.
    - Therefore we ONLY delete Path=/ cookies and rely on Clear-Site-Data
      for full correctness in secure contexts.
    """
    if is_embedded(request.headers):
        return make_response("An embedded resource logs nobody out.", 403)

    host = request.host.split(":")[0]
    parts = host.split(".")
    parent_domain = "." + ".".join(parts[-2:]) if len(parts) >= 2 else host

    scheme = request.headers.get("X-Forwarded-Proto", request.scheme)
    is_https = scheme == "https"

    if DEBUG:
        logger.debug(f"Incoming host: {host}")
        logger.debug(f"Derived parent domain: {parent_domain}")
        logger.debug(f"Scheme: {scheme}")

    # Extract cookie names visible to this request
    cookie_names = names_to_expire(request.headers.get("Cookie", ""))

    if DEBUG:
        logger.debug(f"Cookies to expire: {cookie_names}")

    # 200 (committed document) so the browser applies the Set-Cookie deletions
    # below even on a direct top-level navigation to /logout — a 205 would be
    # dropped by the navigation and defeat the plain-http fallback.
    response = make_response("You have been logged out.", 200)

    # Enforce no-store headers explicitly
    for k, v in NO_STORE_HEADERS.items():
        response.headers[k] = v

    expired, skipped = expirations(cookie_names, (parent_domain, host, None), is_https)
    for line in expired:
        response.headers.add("Set-Cookie", line)

    if skipped:
        logger.warning(
            "%d of %d cookies got no Set-Cookie expiration: LOGOUT_COOKIE_BYTES is %d",
            skipped,
            len(cookie_names),
            COOKIE_HEADER_BYTES,
        )
        if not is_https:
            response.status_code = 431
            response.set_data("Some cookies are left. Please sign out again.")

    return response
