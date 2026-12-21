"""SSRF-safe outbound URL validation and DNS-rebinding-resistant IP-pinned HTTP fetch."""

from __future__ import annotations

import ipaddress
import socket
import ssl
from collections.abc import Callable, Iterable
from urllib.parse import urljoin, urlparse

import httpcore
import httpx
from httpcore._backends.sync import SyncBackend

ALLOWED_SCHEMES = frozenset({"https"})

# Special-purpose networks that Python's is_private/is_reserved may not flag across versions.
_EXTRA_FORBIDDEN_V4 = (
    ipaddress.ip_network("100.64.0.0/10"),  # RFC 6598 CGNAT
    ipaddress.ip_network("198.18.0.0/15"),  # RFC 2544 benchmarking
    ipaddress.ip_network("192.0.2.0/24"),   # TEST-NET-1
    ipaddress.ip_network("198.51.100.0/24"),  # TEST-NET-2
    ipaddress.ip_network("203.0.113.0/24"),  # TEST-NET-3
    ipaddress.ip_network("0.0.0.0/8"),      # "This network"
)


class UnsafeURLError(ValueError):
    """Raised when an outbound URL violates scheme, allowlist, or IP safety rules."""


def _is_forbidden_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return _is_forbidden_ip(ip.ipv4_mapped)
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return True
    if isinstance(ip, ipaddress.IPv4Address):
        return any(ip in net for net in _EXTRA_FORBIDDEN_V4)
    return False


def _parse_and_check_ip(addr_str: str, hostname: str) -> str:
    if "%" in addr_str:
        raise UnsafeURLError(f"Scoped IPv6 address {addr_str!r} for {hostname} is forbidden")
    try:
        ip = ipaddress.ip_address(addr_str)
    except ValueError as exc:
        raise UnsafeURLError(f"Invalid IP address {addr_str!r} for {hostname}") from exc
    if _is_forbidden_ip(ip):
        raise UnsafeURLError(f"Resolved IP {addr_str} for {hostname} is forbidden")
    return str(ip)


def resolve_and_validate_url(
    url: str,
    allowed_hosts: Iterable[str],
    *,
    resolver: Callable[[str, int | None], list[tuple]] | None = None,
    allowed_schemes: Iterable[str] = ALLOWED_SCHEMES,
    check_dns: bool = True,
) -> tuple[str, str | None]:
    """Validate URL scheme/allowlist/DNS and return (url, pinned_ip).

    Caller MUST connect to `pinned_ip` directly (via `PinnedIpBackend`) rather
    than re-resolving DNS, eliminating the DNS-rebinding TOCTOU window.
    """
    if not url or any(ch.isspace() or ord(ch) < 32 for ch in url):
        raise UnsafeURLError("URL is empty or contains control characters")

    parsed = urlparse(url)
    schemes = {s.lower() for s in allowed_schemes}
    if parsed.scheme.lower() not in schemes:
        raise UnsafeURLError(f"URL scheme {parsed.scheme!r} is not allowed")
    if parsed.username or parsed.password:
        raise UnsafeURLError("URLs with embedded credentials are not allowed")
    hostname = (parsed.hostname or "").lower().rstrip(".")
    if not hostname:
        raise UnsafeURLError("URL is missing a hostname")
    if "%" in hostname:
        raise UnsafeURLError("Scoped IPv6 zone identifiers in hostnames are not allowed")

    allow = {h.lower().rstrip(".") for h in allowed_hosts}
    if hostname not in allow:
        raise UnsafeURLError(f"Host {hostname!r} is not in the outbound allowlist")

    if not check_dns:
        return url, None

    try:
        literal_ip = ipaddress.ip_address(hostname)
    except ValueError:
        lookup = resolver or (lambda host, port: socket.getaddrinfo(host, port))
        port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
        try:
            infos = lookup(hostname, port)
        except OSError as exc:
            raise UnsafeURLError(f"DNS resolution failed for {hostname}") from exc
        if not infos:
            raise UnsafeURLError(f"DNS returned no addresses for {hostname}")
        validated_ips = [_parse_and_check_ip(info[4][0], hostname) for info in infos]
        return url, validated_ips[0]

    if _is_forbidden_ip(literal_ip):
        raise UnsafeURLError(f"Literal IP {literal_ip} is forbidden")
    return url, str(literal_ip)


def validate_outbound_url(
    url: str,
    allowed_hosts: Iterable[str],
    *,
    resolver: Callable[[str, int | None], list[tuple]] | None = None,
    allowed_schemes: Iterable[str] = ALLOWED_SCHEMES,
    check_dns: bool = True,
) -> str:
    """Backwards-compatible wrapper returning the validated URL string."""
    validated, _ = resolve_and_validate_url(
        url,
        allowed_hosts,
        resolver=resolver,
        allowed_schemes=allowed_schemes,
        check_dns=check_dns,
    )
    return validated


class PinnedIpBackend(SyncBackend):
    """httpcore sync backend that connects TCP strictly to a pre-validated IP address.

    Original hostname is preserved by httpcore for the HTTP `Host:` header,
    TLS SNI, and certificate validation — eliminating DNS-rebinding TOCTOU.
    """

    def __init__(self, pinned_ip: str) -> None:
        self._pinned_ip = pinned_ip
        self.connected_ips: list[str] = []

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options=None,
    ):
        self.connected_ips.append(self._pinned_ip)
        return super().connect_tcp(
            self._pinned_ip,
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )


def _request_once_pinned(
    method: str,
    url: str,
    pinned_ip: str | None,
    *,
    headers: dict[str, str] | None,
    content: bytes | None = None,
    timeout_seconds: float,
    max_bytes: int,
    client: httpx.Client | None = None,
    transport: httpx.BaseTransport | None = None,
) -> tuple[int, dict[str, str], bytes]:
    if client is not None or transport is not None:
        owns = client is None
        http_client = client or httpx.Client(
            timeout=timeout_seconds, follow_redirects=False, transport=transport
        )
        try:
            with http_client.stream(
                method, url, headers=headers, content=content
            ) as response:
                resp_headers = {k.lower(): v for k, v in response.headers.items()}
                if response.status_code in {301, 302, 303, 307, 308}:
                    return response.status_code, resp_headers, b""
                if response.status_code >= 400:
                    return response.status_code, resp_headers, response.read()[:max_bytes]
                declared = resp_headers.get("content-length")
                if declared and declared.isdigit() and int(declared) > max_bytes:
                    raise ValueError(
                        f"Response Content-Length {declared} exceeds limit {max_bytes}"
                    )
                chunks: list[bytes] = []
                total = 0
                for chunk in response.iter_bytes():
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError(f"Response body exceeded limit {max_bytes} bytes")
                    chunks.append(chunk)
                return response.status_code, resp_headers, b"".join(chunks)
        finally:
            if owns:
                http_client.close()

    backend = PinnedIpBackend(pinned_ip) if pinned_ip else None
    ssl_ctx = ssl.create_default_context()
    with httpcore.ConnectionPool(
        ssl_context=ssl_ctx,
        network_backend=backend,
        max_connections=2,
        retries=0,
    ) as pool:
        req_headers = [
            (k.encode("latin-1"), v.encode("latin-1"))
            for k, v in (headers or {}).items()
        ]
        timeout_ext = {
            "connect": timeout_seconds,
            "read": timeout_seconds,
            "write": timeout_seconds,
            "pool": timeout_seconds,
        }
        with pool.stream(
            method,
            url,
            headers=req_headers,
            content=content,
            extensions={"timeout": timeout_ext},
        ) as response:
            resp_headers = {
                k.decode("latin-1").lower(): v.decode("latin-1")
                for k, v in response.headers
            }
            if response.status in {301, 302, 303, 307, 308}:
                return response.status, resp_headers, b""
            declared = resp_headers.get("content-length")
            if declared and declared.isdigit() and int(declared) > max_bytes:
                raise ValueError(
                    f"Response Content-Length {declared} exceeds limit {max_bytes}"
                )
            chunks = []
            total = 0
            for chunk in response.iter_stream():
                total += len(chunk)
                if total > max_bytes:
                    raise ValueError(f"Response body exceeded limit {max_bytes} bytes")
                chunks.append(chunk)
            return response.status, resp_headers, b"".join(chunks)


def fetch_allowlisted_bytes(
    url: str,
    *,
    allowed_hosts: Iterable[str],
    headers: dict[str, str] | None = None,
    timeout_seconds: float = 30.0,
    max_bytes: int = 5 * 1024 * 1024,
    max_redirects: int = 3,
    client: httpx.Client | None = None,
    resolver: Callable[[str, int | None], list[tuple]] | None = None,
    check_dns: bool = True,
) -> tuple[bytes, str, dict[str, str]]:
    """Fetch a URL using DNS-validated, IP-pinned connections with per-hop redirect checks."""
    current, pinned_ip = resolve_and_validate_url(
        url, allowed_hosts, resolver=resolver, check_dns=check_dns
    )
    for _ in range(max_redirects + 1):
        status, resp_headers, body = _request_once_pinned(
            "GET",
            current,
            pinned_ip,
            headers=headers,
            timeout_seconds=timeout_seconds,
            max_bytes=max_bytes,
            client=client,
        )
        if status in {301, 302, 303, 307, 308}:
            location = resp_headers.get("location")
            if not location:
                raise UnsafeURLError("Redirect response missing Location header")
            next_url = urljoin(current, location)
            current, pinned_ip = resolve_and_validate_url(
                next_url, allowed_hosts, resolver=resolver, check_dns=check_dns
            )
            continue
        if status >= 400:
            httpx_req = httpx.Request("GET", current)
            httpx_resp = httpx.Response(status, headers=resp_headers, request=httpx_req)
            raise httpx.HTTPStatusError(
                f"HTTP {status} for {current}",
                request=httpx_req,
                response=httpx_resp,
            )
        return body, current, resp_headers

    raise UnsafeURLError(f"Exceeded maximum redirects ({max_redirects})")


def post_allowlisted_json(
    url: str,
    *,
    payload_bytes: bytes,
    allowed_hosts: Iterable[str],
    headers: dict[str, str] | None = None,
    timeout_seconds: float = 20.0,
    max_bytes: int = 65536,
    transport: httpx.BaseTransport | None = None,
    resolver: Callable[[str, int | None], list[tuple]] | None = None,
    check_dns: bool = True,
) -> tuple[int, dict[str, str], bytes]:
    """POST JSON via IP-pinned transport and refuse ALL redirects so credentials never leak."""
    current, pinned_ip = resolve_and_validate_url(
        url, allowed_hosts, resolver=resolver, check_dns=check_dns
    )
    status, resp_headers, body = _request_once_pinned(
        "POST",
        current,
        pinned_ip,
        headers=headers,
        content=payload_bytes,
        timeout_seconds=timeout_seconds,
        max_bytes=max_bytes,
        transport=transport,
    )
    if status in {301, 302, 303, 307, 308}:
        location = resp_headers.get("location", "")
        if location:
            # Validate target solely to surface a clear UnsafeURLError, still refuse forwarding credentials.
            resolve_and_validate_url(
                urljoin(current, location),
                allowed_hosts,
                resolver=resolver,
                check_dns=check_dns,
            )
        raise UnsafeURLError("Refusing redirect on authenticated POST request")
    return status, resp_headers, body


def is_safe_display_url(url: str | None) -> bool:
    """Only allow https:// or http:// links for UI rendering (never javascript:/data:)."""
    if not url:
        return False
    parsed = urlparse(url)
    return parsed.scheme.lower() in {"https", "http"} and bool(parsed.hostname)
