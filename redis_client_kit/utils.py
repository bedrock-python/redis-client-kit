"""Redis infrastructure utilities."""

import base64
import binascii
from pathlib import Path
from typing import Any, Literal, overload
from urllib.parse import urlparse

from redis.asyncio.retry import Retry as AsyncRetry
from redis.backoff import ExponentialBackoff, NoBackoff
from redis.retry import Retry

from .config import RedisSettingsProtocol

WRITE_PROBE_TTL_S = 60

# How long a command waits for a free connection when settings do not say. A healthy pool
# gets one back within milliseconds, so a second drains a burst of thousands of commands.
# It stays well below the default socket_timeout (5 s): when Redis hangs, every connection
# is held for that long, and waiting as long again would only double the time to fail.
DEFAULT_ACQUIRE_TIMEOUT_S = 1.0


def parse_redis_url_node(node: str) -> tuple[str, int]:
    """Parse Redis node from host:port, [ipv6]:port or redis:// URL string."""
    normalized_node = node.strip()
    if not normalized_node:
        raise ValueError("Redis node cannot be empty")

    # If already a URL, don't prepend scheme
    url = normalized_node if normalized_node.startswith(("redis://", "rediss://")) else f"redis://{normalized_node}"

    parsed = urlparse(url)
    host = parsed.hostname
    port = parsed.port

    if host is None or port is None:
        raise ValueError(f"Invalid Redis node: {node!r}")

    # Validate port range
    if not (1 <= port <= 65535):
        raise ValueError(f"Invalid Redis port {port}: must be between 1 and 65535")

    return host, port


def build_base_redis_kwargs(settings: RedisSettingsProtocol, *, asyncio: bool = False) -> dict[str, object]:
    """Build base Redis client keyword arguments.

    ``asyncio=True`` builds them for a ``redis.asyncio`` client, whose ``retry`` has to be
    ``redis.asyncio.retry.Retry``.
    """
    if settings.ssl.enabled:
        if settings.ssl.ca_certs:
            _validate_pem_format(settings.ssl.ca_certs, "CERTIFICATE")
        if settings.ssl.certfile:
            _validate_pem_format(settings.ssl.certfile, "CERTIFICATE")
        if settings.ssl.keyfile:
            _validate_pem_format(settings.ssl.keyfile, "PRIVATE KEY")

    kwargs: dict[str, object] = {
        "username": settings.connection.username,
        "password": settings.connection.get_password(),
        "max_connections": settings.pool.max_connections,
        "socket_timeout": settings.pool.socket_timeout,
        "socket_connect_timeout": settings.pool.socket_connect_timeout,
        "socket_keepalive": settings.pool.socket_keepalive,
        "socket_keepalive_options": settings.pool.socket_keepalive_options,
        "health_check_interval": settings.health_check_interval,
        "retry": build_redis_retry(settings, asyncio=asyncio),
        "decode_responses": settings.response.decode_responses,
        "encoding": settings.response.encoding,
        "client_name": settings.connection.client_name,
        "protocol": settings.connection.protocol,
        # SSL
        "ssl": settings.ssl.enabled,
        "ssl_cert_reqs": settings.ssl.cert_reqs,
        "ssl_ca_certs": settings.ssl.ca_certs,
        "ssl_certfile": settings.ssl.certfile,
        "ssl_keyfile": settings.ssl.keyfile,
    }

    if settings.cluster.enabled:
        kwargs["require_full_coverage"] = settings.cluster.require_full_coverage
        kwargs["read_from_replicas"] = settings.cluster.read_from_replicas

    return kwargs


def get_acquire_timeout(settings: RedisSettingsProtocol) -> float:
    """Return ``pool.acquire_timeout``, or the default for a settings object without the field."""
    return getattr(settings.pool, "acquire_timeout", DEFAULT_ACQUIRE_TIMEOUT_S)


def build_blocking_pool_kwargs(
    client_kwargs: dict[str, Any], *, acquire_timeout: float, ssl_connection_class: type
) -> dict[str, Any]:
    """Turn the keyword arguments of a ``Redis`` client into those of a ``BlockingConnectionPool``.

    A client translates ``ssl`` into a connection class on its own; a pool has to be given
    the class, and a plain connection takes no ``ssl_*`` argument.
    """
    pool_kwargs = {key: value for key, value in client_kwargs.items() if not key.startswith("ssl")}
    if client_kwargs["ssl"]:
        pool_kwargs.update({key: value for key, value in client_kwargs.items() if key.startswith("ssl_")})
        pool_kwargs["connection_class"] = ssl_connection_class
    pool_kwargs["timeout"] = acquire_timeout
    return pool_kwargs


@overload
def build_redis_retry(settings: RedisSettingsProtocol, *, asyncio: Literal[False] = ...) -> Retry: ...


@overload
def build_redis_retry(settings: RedisSettingsProtocol, *, asyncio: Literal[True]) -> AsyncRetry: ...


@overload
def build_redis_retry(settings: RedisSettingsProtocol, *, asyncio: bool) -> Retry | AsyncRetry: ...


def build_redis_retry(settings: RedisSettingsProtocol, *, asyncio: bool = False) -> Retry | AsyncRetry:
    """Build Redis Retry object from settings.

    Retries are off unless both ``retry.enabled`` and ``retry.max_attempts`` are set. Off is
    still a ``Retry``, with zero retries: handed nothing, redis-py retries on its own (three
    times since 6.0, ten since 8.0, with jittered backoff).

    ``asyncio=True`` builds ``redis.asyncio.retry.Retry``, the one a ``redis.asyncio`` client
    needs: the sync class's ``call_with_retry`` does not await, so on an async client it
    never retries.
    """
    retry_class = AsyncRetry if asyncio else Retry
    if settings.retry.enabled and settings.retry.max_attempts:
        return retry_class(
            backoff=ExponentialBackoff(
                cap=settings.retry.backoff_cap,
                base=settings.retry.backoff_base,
            ),
            retries=settings.retry.max_attempts,
        )
    return retry_class(backoff=NoBackoff(), retries=0)


def _validate_pem_format(path: str | Path, file_type: str) -> None:
    """Validate that the file at path is a valid PEM file of given type.

    Checks for headers, footers, and that the content between them is valid base64.
    """
    p = Path(path)
    content_str = p.read_text().strip()
    header = f"-----BEGIN {file_type}-----"
    footer = f"-----END {file_type}-----"

    if not (content_str.startswith(header) and content_str.endswith(footer)):
        raise ValueError(f"Invalid PEM format in {p}: missing {file_type} header/footer")

    # Extract base64 content between header and footer
    inner_content = content_str[len(header) : -len(footer)].replace("\n", "").replace("\r", "").strip()
    try:
        base64.b64decode(inner_content, validate=True)
    except (ValueError, binascii.Error) as e:
        raise ValueError(f"Invalid base64 content in PEM file {p}: {e!s}") from e


def mask_redis_kwargs(kwargs: dict[str, object]) -> dict[str, object]:
    """Return a copy of Redis kwargs with sensitive data masked for logging."""
    masked = kwargs.copy()
    if masked.get("password"):
        masked["password"] = "********"
    return masked


__all__ = [
    "DEFAULT_ACQUIRE_TIMEOUT_S",
    "WRITE_PROBE_TTL_S",
    "build_base_redis_kwargs",
    "build_blocking_pool_kwargs",
    "build_redis_retry",
    "get_acquire_timeout",
    "mask_redis_kwargs",
    "parse_redis_url_node",
]
