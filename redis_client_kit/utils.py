"""Redis infrastructure utilities."""

import base64
import binascii
import re
from pathlib import Path
from typing import Literal, overload
from urllib.parse import urlparse

from redis.asyncio.retry import Retry as AsyncRetry
from redis.backoff import ExponentialBackoff, NoBackoff
from redis.retry import Retry

from .config import RedisSettingsProtocol

WRITE_PROBE_TTL_S = 60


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


# PKCS#8 has the bare label, the older formats name the algorithm. An ENCRYPTED key is left
# out: there is no setting for its password, and OpenSSL would ask for it on the terminal.
_PRIVATE_KEY_LABEL = "(?:RSA |EC )?PRIVATE KEY"


def _validate_pem_format(path: str | Path, file_type: str) -> None:
    """Validate that the file at path holds PEM blocks of the given type, "CERTIFICATE" or "PRIVATE KEY".

    Every such block has to be complete and valid base64. As for OpenSSL, there may be
    several of them (a CA bundle, a chain), and what is around them (comments, blocks of
    another type) is ignored.
    """
    p = Path(path)
    content = p.read_text(encoding="utf-8", errors="replace")
    label = _PRIVATE_KEY_LABEL if file_type == "PRIVATE KEY" else re.escape(file_type)
    blocks = re.findall(f"-----BEGIN ({label})-----(.*?)-----END \\1-----", content, re.DOTALL)
    if not blocks or len(blocks) != len(re.findall(f"-----BEGIN {label}-----", content)):
        raise ValueError(f"Invalid PEM format in {p}: missing {file_type} header/footer")

    for _, body in blocks:
        try:
            base64.b64decode("".join(body.split()), validate=True)
        except (ValueError, binascii.Error) as e:
            raise ValueError(f"Invalid base64 content in PEM file {p}: {e!s}") from e


def mask_redis_kwargs(kwargs: dict[str, object]) -> dict[str, object]:
    """Return a copy of Redis kwargs with sensitive data masked for logging."""
    masked = kwargs.copy()
    if masked.get("password"):
        masked["password"] = "********"
    return masked


__all__ = [
    "WRITE_PROBE_TTL_S",
    "build_base_redis_kwargs",
    "build_redis_retry",
    "mask_redis_kwargs",
    "parse_redis_url_node",
]
