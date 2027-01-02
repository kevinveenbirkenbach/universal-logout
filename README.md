# Universal Logout 🍪

[![GitHub Sponsors](https://img.shields.io/badge/Sponsor-GitHub%20Sponsors-blue?logo=github)](https://github.com/sponsors/kevinveenbirkenbach) [![Patreon](https://img.shields.io/badge/Support-Patreon-orange?logo=patreon)](https://www.patreon.com/c/kevinveenbirkenbach) [![Buy Me a Coffee](https://img.shields.io/badge/Buy%20me%20a%20Coffee-Funding-yellow?logo=buymeacoffee)](https://buymeacoffee.com/kevinveenbirkenbach) [![PayPal](https://img.shields.io/badge/Donate-PayPal-blue?logo=paypal)](https://s.veen.world/paypaldonate) [![MIT License](https://img.shields.io/badge/license-MIT-green.svg)](./LICENSE)

---

## Overview

Logging out across multiple OIDC-connected applications is hard because **sessions and cookies are origin-bound**.
Universal Logout provides a central **Front Channel Logout** endpoint (e.g. for Keycloak) that triggers per-domain logout calls and applies browser-safe cache/cookie clearing headers.

This repository also includes **E2E tests** (Playwright) to validate behavior across **Chromium, Firefox, and WebKit**.

---

## What exactly gets deleted?

Universal Logout uses **two mechanisms**:

1. **Clear-Site-Data (browser-managed, path-agnostic)**
2. **Set-Cookie expirations (server-managed, best-effort, path-sensitive)**

### 1) Clear-Site-Data (primary mechanism)

Every response except the Bootstrap files of the page includes:

```text
Clear-Site-Data: "cache","cookies","storage"
```

**On HTTPS**, modern browsers are expected to honor this header and clear:

- cookies for the current origin
- storage (localStorage/sessionStorage/IndexedDB)
- cache

A resource that a page embeds, such as an image or a stylesheet, gets its
response without this header, and `/logout` answers it with **403 Forbidden**
and expires nothing. The browser marks such a request with
`Sec-Fetch-Mode: no-cors`, or names in `Sec-Fetch-Dest` what it wants the
response for. Only a page, a frame and a `fetch` sign out.

This keeps an image or a stylesheet that somebody puts into a page from signing
its readers out. It is no protection against a page that is built to sign them
out: signing out asks for no confirmation. A request without both headers signs
out; older browsers send none, and over plain HTTP browsers usually leave them
out.

✅ **This is the only path-agnostic and wildcard-like deletion mechanism available in browsers.**

### 2) Set-Cookie expirations (fallback / best-effort)

In addition, `/logout` expires cookies via `Set-Cookie` for:

- the derived parent domain (eTLD+1)
- the exact host
- host-only cookies (no Domain attribute)

However:

- **Set-Cookie can only delete cookies if `name + domain + path` match.**
- There is **no wildcard path deletion** with Set-Cookie.

So Universal Logout **only expires cookies for `Path=/`** as a best-effort fallback.

---

## HTTPS vs HTTP behavior (important)

### ✅ HTTPS (recommended / correct mode)

When Universal Logout is served via **HTTPS**:

- **Clear-Site-Data** is processed by browsers reliably (in practice: Chromium/Firefox/WebKit)
- cookies + storage are cleared **fully** for the current origin
- Set-Cookie expirations are applied as additional best-effort cleanup

**Result on HTTPS:**

- ✅ Cookies are reliably cleared (browser-managed)
- ✅ Storage is cleared
- ✅ Works cross-browser (validated via E2E tests)

### ⚠️ HTTP (best-effort only, not guaranteed)

When served via **HTTP**:

- Browsers may **ignore Clear-Site-Data** (varies by engine and policy)
- You fall back to Set-Cookie expirations only
- Since Set-Cookie deletion is **path-sensitive**, cookies set on paths like `/api` may remain

**Result on HTTP:**

- ❌ Clear-Site-Data may be ignored
- ⚠️ Only cookies visible to the request and matching `Path=/` are deleted best-effort
- ⚠️ Cookies on other paths (e.g. `/api`) and some host-only/domain variants may remain depending on how they were set

**Bottom line:** HTTP logout is **not a security contract**. If you need reliable cleanup, use HTTPS.

---

## What `/logout` does

`GET /logout` and `POST /logout`:

- return **200 OK**
- send strict anti-cache headers
- always send `Clear-Site-Data: "cache","cookies","storage"`
- additionally send best-effort `Set-Cookie` expirations (Path=/ only), for each
  cookie name once, for at most 600 names and at most `LOGOUT_COOKIE_BYTES`
  bytes (3000 unless set)

One exception is a sign-out over plain HTTP that leaves cookies behind, see
below. The other is a request for a resource that a page embeds. The browser marks
it with `Sec-Fetch-Mode: no-cors`, or with a `Sec-Fetch-Dest` other than
`document`, `iframe`, `frame` or `empty`: the answer is **403 Forbidden**
without `Clear-Site-Data`, and nothing expires.

`LOGOUT_COOKIE_BYTES` keeps the answer inside the header buffer of a reverse
proxy, 4k in many nginx installations: an answer that outgrows it becomes a
502 and signs nobody out. The preset holds about 15 cookies with very short names,
fewer with longer names or a long host. A cookie that no longer fits is left to
`Clear-Site-Data`, and the log counts it. Over plain HTTP, where browsers may
ignore that header, such a cookie can stay. The answer is then
**431 Request Header Fields Too Large**, still with the expirations that fit,
and the page marks the application as failed. Each answer picks its cookies at
random, so signing out again gets to the others, even when some cookies belong to
a path or domain that no expiration reaches. A cookie whose name alone is too long
needs a higher limit, and larger buffers of the proxy with it. A value that is not
a whole number above 0 stops the start.

A request may carry up to 32 KiB of cookies. The proxy in front has to let as
much through, in nginx with `large_client_header_buffers`: it refuses a longer
`Cookie` header before this service can sign the browser out.

---

## Usage

1. Configure your logout domains in `.env`, e.g.:

   ```dotenv
   LOGOUT_DOMAINS=https://app.example.com,https://nextcloud.example.com,https://mastodon.example.com
   ```

2. Deploy the logout proxy (Docker/Gunicorn).

3. Configure this service URL as **Front Channel Logout URL** in your IdP (e.g. Keycloak).

4. Ensure each application has a `/logout` endpoint that invalidates its own session.

### Several networks, one conductor each

A deployment that serves the same applications on more than one network, for
example on clearnet over HTTPS and as Tor onion services over HTTP, runs one
conductor per network. A page served over HTTPS cannot fetch HTTP hosts, so the
browser travels instead: once a conductor's sweep is done it hands off to the
conductor of the next network.

Configure every conductor with the base URLs of the other networks' conductors:

```dotenv
# clearnet conductor
LOGOUT_SIBLINGS=http://logout.example.onion
# onion conductor
LOGOUT_SIBLINGS=https://logout.example.com
```

- `LOGOUT_SIBLINGS` is a comma-separated list of absolute `http(s)` base URLs
  without query or fragment. An invalid entry stops the service from starting.
  Empty or unset disables the hand-off and leaves the page unchanged.
- The conductor that starts a logout visits its siblings in the configured
  order. The hand-off URL carries the conductors still to visit in its `handoff`
  query parameter, so every conductor sweeps once and the last one ends on its
  own page.
- A conductor only ever hands off to a URL from its own `LOGOUT_SIBLINGS`;
  entries of the `handoff` parameter that are not configured there are dropped.
- Before it hands off, the conductor checks with a credential-less `no-cors`
  request (4 s) that the browser can reach the next sibling. A browser that
  cannot, such as one without Tor for an onion sibling or one that blocks the
  plain-HTTP sibling as mixed content, ends on the current conductor's page.
- Loaded top-level, the conductor navigates to the next sibling itself and no
  longer warns about the missing iframe. Loaded in an iframe, it cannot navigate
  the top-level page, so after `done` it posts
  `{ source: "universal-logout", type: "handoff", url }` to the framing page,
  which performs the navigation.

### Back-channel logout gate

Some applications ship an OIDC back-channel logout receiver that checks the
logout token only partly. The gate checks the token for them and forwards only a
token that passes every check. Point the IdP's back-channel logout URL of such
an application at `POST /backchannel/<application id>` and configure:

```dotenv
LOGOUT_GATE_ISSUER=https://auth.example.com/realms/example
LOGOUT_GATE_JWKS_URL=https://auth.example.com/realms/example/protocol/openid-connect/certs
LOGOUT_GATE_CLIENTS={"web-app-xwiki": {"audience": "xwiki", "receiver": "https://xwiki.example.com/oidc/authenticator/backchannel_logout", "key": "<gate key>"}}
```

- `LOGOUT_GATE_CLIENTS` maps each application id to an object of exactly three
  strings: its client id (`audience`), the absolute `http(s)` URL of its own
  receiver (`receiver`) and the gate key its proxy expects (`key`). Client id
  and key are printable ASCII without spaces. Empty or unset disables the gate,
  and every `/backchannel/...` request answers `404`.
- `LOGOUT_GATE_ISSUER` is the absolute `http(s)` URL the tokens carry as `iss`,
  and `LOGOUT_GATE_JWKS_URL` is the issuer's JWKS URL on the same origin. A
  malformed value, a receiver with an invalid port, or clients without both
  URLs stop the service from starting.
- The token passes when the key of `LOGOUT_GATE_JWKS_URL` that its `kid` names
  verifies it with that key's own asymmetric algorithm (RS, PS or ES), it names
  `LOGOUT_GATE_ISSUER` as `iss` and the application's client as its only `aud`,
  carries `iat`, `exp`, `jti` and the
  `http://schemas.openid.net/event/backchannel-logout` event, was issued at most
  120 seconds ago and at most 30 seconds ahead of the gate's clock, has not
  passed its `exp`, carries no `nonce` and names `sub`, `sid` or both. This is
  section 2.6 of OpenID Connect Back-Channel Logout 1.0. A `jti` passes once:
  the gate remembers it for 150 seconds, at most 4096 of them, in the memory of
  its process. The keys are cached for 300 seconds and fetched again for an
  unknown `kid` at most every 30 seconds. One request at a time fetches them;
  another one that needs them waits at most 2 seconds, and after a failed fetch
  the gate asks again after 5 seconds.
- The gate answers `400` to a token that fails a check or comes again, `404` to
  an application it does not serve, `413` to a body over 16 KiB, `503` while the
  issuer's keys cannot be fetched or hold no usable key, and `502` when the
  receiver answers anything but `2xx`, cannot be reached or answers no valid
  HTTP response. A token that passes goes to the receiver unchanged as the
  `logout_token` form field with the application's key in the
  `X-Logout-Gate-Key` header, and the gate answers `200` once the receiver
  answered `2xx`. After a `502` the caller needs a new token, because the `jti`
  of the old one has passed. The gate follows no redirect and forwards without an
  HTTP proxy, so the key reaches only the configured receiver; only the fetch of
  the issuer's keys honours `http_proxy` and `https_proxy`. It logs why it
  refused a token, without the key and with control characters escaped.
- The proxy in front of each application must refuse every request to the
  receiver that does not carry the application's key, and must strip the header
  before it passes the request on. Otherwise the gate adds nothing, because the
  receiver can still be reached directly.
- The certificates of the issuer and of every receiver are checked as strictly as
  Python 3.13 does by default. A private CA has to follow RFC 5280: a critical
  `basicConstraints`, a `keyUsage` and a subject key identifier in the CA
  certificate, and an authority key identifier in every certificate it issues.
  Otherwise the gate answers `503` or `502`.

---

## Docker Image

The image is published to GitHub Container Registry:

`ghcr.io/kevinveenbirkenbach/universal-logout`

Tags:

- Every release tag `vX.Y.Z` is published for `linux/amd64` and `linux/arm64`.
- `latest` follows the highest release tag.

The container runs as the unprivileged user `10001` and serves through one
gunicorn process with eight threads, so the gate's `jti` memory covers every
request. `LOGOUT_PORT` must stay above 1023. `LOGOUT_BIND_HOST` is the address
gunicorn binds, `0.0.0.0` unless set; `[::]` serves IPv4 and IPv6 on one
socket, because gunicorn leaves `IPV6_V6ONLY` at the kernel default. Where
`net.ipv6.bindv6only` is `1`, `[::]` serves IPv6 alone. Any value but an IPv4 or
IPv6 address, a hostname or an empty value included, stops the service from
starting. The health check asks the address the service binds.

Bootstrap ships inside the image, so the page loads no file from another host.
It does send a request to every host in `LOGOUT_DOMAINS` while it signs the
visitor out, and to the next host in `LOGOUT_SIBLINGS`. A proxy in front of the
conductor has to pass `/bootstrap/` on as well as `/` and `/logout`.

A content security policy in front of the page has to allow these requests, the
page's own files and its inline script and style:

```text
Content-Security-Policy: default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src https://app.example.com https://nextcloud.example.com https://mastodon.example.com
```

`connect-src` names the origin of every entry in `LOGOUT_DOMAINS` and
`LOGOUT_SIBLINGS`, and every origin the `/logout` of a domain or the start page
of a sibling redirects to. A policy that sets `frame-ancestors` also has to name
the origin of the IdP, because its logout page frames this one.

### Docker Run

```bash
docker run --rm -p 8000:8000 \
  -e LOGOUT_DOMAINS="https://app.example.com,https://nextcloud.example.com,https://mastodon.example.com" \
  ghcr.io/kevinveenbirkenbach/universal-logout:latest
```

### Docker Compose

```yaml
services:
  universal-logout:
    image: ghcr.io/kevinveenbirkenbach/universal-logout:latest
    ports:
      - "8000:8000"
    environment:
      - LOGOUT_DOMAINS=https://app.example.com,https://nextcloud.example.com,https://mastodon.example.com
```

---

## E2E Tests

This repository includes a Playwright-based E2E suite validating:

- Clear-Site-Data behavior on HTTP vs HTTPS
- Set-Cookie deletion behavior
- Combined strategy behavior across Chromium/Firefox/WebKit

Run:

```bash
make test-e2e
```

`make test-e2e` builds the service image as `universal-logout:e2e` first.
`make test-e2e-run` skips that build and tests whatever image carries the tag.

CI builds the image once per architecture on native amd64 and arm64 runners and
runs the E2E suite against exactly that image on the same architecture. A
release tag publishes those tested images under one multi-architecture tag
without building them again.

---

## Lint

```bash
make lint
```

Each linter runs from its own container image, so Docker is the only local
requirement:

| Target | Checks |
| --- | --- |
| `lint-python` | ruff check and ruff format |
| `lint-javascript` | ESLint |
| `lint-json` | JSON syntax |
| `lint-yaml` | yamllint |
| `lint-toml` | TOML syntax of `pyproject.toml` |
| `lint-docker` | hadolint on every Dockerfile |
| `lint-markdown` | markdownlint-cli2 |
| `lint-actions` | actionlint, including shellcheck on the workflow scripts |
| `lint-html` | djlint on the Jinja templates |
| `lint-nginx` | `nginx -t` on the E2E proxy config |
| `lint-compose` | `docker compose config` on the E2E stack |

---

## License

This project is licensed under the **MIT License** — see [LICENSE](./LICENSE) for details.

---

## Author & Project Info

Developed by **Kevin Veen-Birkenbach** ([veen.world](https://veen.world))  
As part of the [Infinito.Nexus](https://infinito.nexus) project — aiming to provide a unified, service-spanning logout for OIDC-connected applications.

---

## Links

- [GitHub Repository](https://github.com/kevinveenbirkenbach/universal-logout)  
- [CyMaIS Project](https://cymais.cloud)  
- [Author Website](https://veen.world)
- [Demo](https://logout.cymais.cloud/)
- [Ansible Role](https://github.com/kevinveenbirkenbach/cymais/tree/master/roles/web-svc-logout)

---

Thanks for using Universal Logout! 🍪🚀
