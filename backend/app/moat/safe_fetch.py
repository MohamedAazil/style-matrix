"""Fetching images from URLs that API clients send, without opening an SSRF hole.

Rules, checked again on every redirect hop:
- https only, default port only, no user:password@ in the URL;
- the host must resolve only to public addresses (no loopback, private, link-local,
  reserved, multicast or unspecified ranges, so cloud metadata services are out);
- the connection goes to the address that was checked (the hostname is kept for TLS
  and the Host header), so a DNS answer that changes between check and connect
  cannot redirect the request;
- optional allow-list of hosts via B2B_ALLOWED_IMAGE_HOSTS (comma separated; a
  leading "." allows subdomains);
- at most MAX_REDIRECTS redirects, MAX_IMAGE_BYTES of body, and an image content type;
- a total deadline across all hops and body chunks (TOTAL_TIMEOUT_SECONDS by default),
  so a server trickling bytes cannot hold the request open indefinitely.

Our own Supabase storage URLs (wardrobe_routes.is_allowed_image_url) are always allowed
through the same checks.
"""
import ipaddress
import os
import socket
import time
from urllib.parse import urljoin, urlsplit

import httpx

MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_REDIRECTS = 3
TIMEOUT_SECONDS = 10.0
# Whole download, every redirect hop and body chunk included
TOTAL_TIMEOUT_SECONDS = 20.0
MAX_URL_LENGTH = 2048


class UnsafeUrl(ValueError):
    """The URL points somewhere the API must not fetch from."""


class FetchFailed(Exception):
    """The image could not be downloaded or is not an image."""


class FetchTimeout(FetchFailed):
    """The download ran past its total deadline."""


def _clock() -> float:
    return time.monotonic()


def _allowed_hosts() -> list[str]:
    raw = os.getenv("B2B_ALLOWED_IMAGE_HOSTS", "")
    return [host.strip().lower() for host in raw.split(",") if host.strip()]


def _host_allowed(host: str, url: str, use_allow_list: bool = True) -> bool:
    allowed = _allowed_hosts() if use_allow_list else []
    if not allowed:
        return True
    try:
        from app.routes.wardrobe_routes import is_allowed_image_url

        if is_allowed_image_url(url):
            return True
    except Exception:
        pass
    for entry in allowed:
        if entry.startswith(".") and (host.endswith(entry) or host == entry[1:]):
            return True
        if host == entry:
            return True
    return False


def is_public_address(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not (
        ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified
    )


def default_resolver(host: str) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except socket.gaierror as error:
        raise UnsafeUrl("Image host could not be resolved") from error
    return list(dict.fromkeys(info[4][0] for info in infos))


def validate_url(url: str, resolver=default_resolver, *, use_allow_list: bool = True) -> tuple[str, str]:
    """Returns (hostname, checked IP address) or raises UnsafeUrl.
    `use_allow_list=False` skips B2B_ALLOWED_IMAGE_HOSTS (for fetches that are not B2B calls)."""
    if not isinstance(url, str) or len(url) > MAX_URL_LENGTH:
        raise UnsafeUrl("Image URL is too long")
    parts = urlsplit(url)
    if parts.scheme != "https":
        raise UnsafeUrl("Image URL must use https")
    if parts.username or parts.password:
        raise UnsafeUrl("Image URL must not contain credentials")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise UnsafeUrl("Image URL has no host")
    try:
        port = parts.port
    except ValueError as error:
        raise UnsafeUrl("Image URL has an invalid port") from error
    if port not in (None, 443):
        raise UnsafeUrl("Image URL must use the default https port")
    if host == "localhost" or host.endswith(".localhost") or host.endswith(".internal") or host.endswith(".local"):
        raise UnsafeUrl("Image host is not allowed")
    if not _host_allowed(host, url, use_allow_list):
        raise UnsafeUrl("Image host is not on the allow-list")

    try:
        literal = ipaddress.ip_address(host.strip("[]"))
        addresses = [str(literal)]
    except ValueError:
        addresses = resolver(host)
    if not addresses:
        raise UnsafeUrl("Image host could not be resolved")
    for address in addresses:
        if not is_public_address(address):
            raise UnsafeUrl("Image host resolves to a private address")
    return host, addresses[0]


def _pinned_request(url: str, host: str, address: str) -> tuple[str, dict, dict]:
    parts = urlsplit(url)
    ip_host = f"[{address}]" if ":" in address else address
    pinned = parts._replace(netloc=ip_host).geturl()
    return pinned, {"Host": host, "Accept": "image/*"}, {"sni_hostname": host}


def fetch_image_bytes(url: str, *, client: httpx.Client | None = None, resolver=default_resolver,
                      deadline: float | None = None, max_bytes: int | None = None,
                      use_allow_list: bool = True) -> bytes:
    """Downloads an image from a public https URL. Raises UnsafeUrl or FetchFailed
    (FetchTimeout once `deadline`, a time.monotonic() value, has passed)."""
    if deadline is None:
        deadline = _clock() + TOTAL_TIMEOUT_SECONDS
    if max_bytes is None:
        max_bytes = MAX_IMAGE_BYTES

    def check_deadline():
        if _clock() >= deadline:
            raise FetchTimeout("Downloading the image took too long")

    own_client = client is None
    client = client or httpx.Client(timeout=TIMEOUT_SECONDS, follow_redirects=False)
    try:
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            check_deadline()
            host, address = validate_url(current, resolver, use_allow_list=use_allow_list)
            pinned, headers, extensions = _pinned_request(current, host, address)
            # Never wait on a single read longer than the time left overall
            remaining = max(0.1, deadline - _clock())
            extensions = {**extensions, "timeout": {key: min(TIMEOUT_SECONDS, remaining)
                                                    for key in ("connect", "read", "write", "pool")}}
            try:
                with client.stream("GET", pinned, headers=headers, extensions=extensions) as response:
                    if response.status_code in (301, 302, 303, 307, 308):
                        location = response.headers.get("location")
                        if not location:
                            raise FetchFailed("Redirect without a location")
                        current = urljoin(current, location)
                        continue
                    if response.status_code != 200:
                        raise FetchFailed(f"Image URL answered {response.status_code}")
                    content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
                    if content_type and not content_type.startswith("image/"):
                        raise FetchFailed("URL does not point to an image")
                    declared = response.headers.get("content-length")
                    if declared and declared.isdigit() and int(declared) > max_bytes:
                        raise FetchFailed("Image is too large")
                    body = bytearray()
                    for chunk in response.iter_bytes():
                        body.extend(chunk)
                        if len(body) > max_bytes:
                            raise FetchFailed("Image is too large")
                        check_deadline()
                    return bytes(body)
            except httpx.TimeoutException as error:
                raise FetchTimeout("Downloading the image took too long") from error
            except httpx.HTTPError as error:
                raise FetchFailed("Could not download the image") from error
        raise FetchFailed("Too many redirects")
    finally:
        if own_client:
            client.close()
