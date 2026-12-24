"""Factory functions for creating sync Redis clients."""

from __future__ import annotations

import logging
from typing import Any

from redis import BlockingConnectionPool, Redis, SSLConnection
from redis.cluster import ClusterNode, RedisCluster

from ..config import RedisSettingsProtocol
from ..protocols import RedisMetricsProtocol
from ..utils import (
    build_base_redis_kwargs,
    build_blocking_pool_kwargs,
    get_acquire_timeout,
    parse_redis_url_node,
)
from .instrumented import InstrumentedRedis, InstrumentedRedisCluster
from .types import SyncRedisClient

logger = logging.getLogger(__name__)


def create_redis_client(
    settings: RedisSettingsProtocol, metrics: RedisMetricsProtocol | None = None
) -> SyncRedisClient:
    """Create sync Redis client with connection pool.

    Returns redis-py client (Redis or RedisCluster) with optional metrics instrumentation.
    - If metrics is None: returns plain Redis/RedisCluster (zero overhead)
    - If metrics provided: returns InstrumentedRedis/InstrumentedRedisCluster

    Automatically selects single or cluster mode based on settings.

    Args:
        settings: Redis configuration
        metrics: Optional Prometheus metrics collector (None = no instrumentation)

    Returns:
        Redis, RedisCluster, InstrumentedRedis, or InstrumentedRedisCluster instance
    """
    if settings.cluster.enabled:
        return _create_cluster_client(settings, metrics=metrics)

    return _create_single_client(settings, metrics=metrics)


def _create_single_client(
    settings: RedisSettingsProtocol, metrics: RedisMetricsProtocol | None = None
) -> Redis | InstrumentedRedis:
    """Create single-instance sync Redis client with connection pool.

    When every connection is in use, a command waits ``pool.acquire_timeout`` seconds for a
    free one and then raises ``ConnectionError``. With ``0`` redis-py's own pool is used, which
    raises ``MaxConnectionsError`` at once.
    """
    logger.info(
        "Creating single Redis client",
        extra={"host": settings.connection.host, "port": settings.connection.port},
    )

    client_kwargs: dict[str, Any] = build_base_redis_kwargs(settings)
    client_kwargs.update(
        {
            "host": settings.connection.host,
            "port": settings.connection.port,
            "db": settings.connection.db,
        }
    )

    acquire_timeout = get_acquire_timeout(settings)
    if acquire_timeout > 0:
        pool_kwargs = build_blocking_pool_kwargs(
            client_kwargs, acquire_timeout=acquire_timeout, ssl_connection_class=SSLConnection
        )
        client_kwargs = {"connection_pool": BlockingConnectionPool(**pool_kwargs)}

    client = Redis(**client_kwargs) if metrics is None else InstrumentedRedis(metrics=metrics, **client_kwargs)
    # A client handed a pool leaves it open when it is closed; this pool is nobody else's.
    client.auto_close_connection_pool = True
    return client


def _create_cluster_client(
    settings: RedisSettingsProtocol, metrics: RedisMetricsProtocol | None = None
) -> RedisCluster | InstrumentedRedisCluster:
    """Create sync Redis Cluster client with connection pool."""
    if settings.cluster.nodes:
        startup_nodes = [
            ClusterNode(host=host, port=port)
            for host, port in [parse_redis_url_node(node) for node in settings.cluster.nodes]
        ]
    else:
        startup_nodes = [ClusterNode(host=settings.connection.host, port=settings.connection.port)]

    logger.info(
        "Creating Redis Cluster client",
        extra={
            "host": settings.connection.host,
            "port": settings.connection.port,
            "startup_nodes": [str(node) for node in startup_nodes],
        },
    )

    cluster_kwargs: dict[str, Any] = build_base_redis_kwargs(settings)
    cluster_kwargs.update(
        {
            "startup_nodes": startup_nodes,
        }
    )

    if metrics is None:
        return RedisCluster(**cluster_kwargs)

    cluster_kwargs["metrics"] = metrics
    return InstrumentedRedisCluster(**cluster_kwargs)


__all__ = ["create_redis_client"]
