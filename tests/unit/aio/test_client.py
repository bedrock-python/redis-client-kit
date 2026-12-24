import asyncio
from collections.abc import Callable
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from redis.asyncio.cluster import RedisCluster
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import OutOfMemoryError, ReadOnlyError, RedisError

from redis_client_kit.aio import (
    check_async_redis_health,
    close_async_redis_client,
    create_async_redis_client,
)
from redis_client_kit.utils import WRITE_PROBE_TTL_S


@pytest.mark.parametrize(
    "cluster_mode, expected_class",
    [
        (False, "InstrumentedRedis"),
        (True, "InstrumentedRedisCluster"),
    ],
    ids=["single-node", "cluster"],
)
def test__create_async_redis_client__with_metrics__creates_instrumented_client(
    mock_redis_settings: MagicMock, cluster_mode: bool, expected_class: str
) -> None:
    # Arrange
    mock_redis_settings.cluster.enabled = cluster_mode
    mock_metrics = MagicMock()

    # Act
    with patch(f"redis_client_kit.aio.factory.{expected_class}") as mock_class:
        create_async_redis_client(mock_redis_settings, metrics=mock_metrics)

        # Assert
        mock_class.assert_called_once()


def test__create_async_redis_client__cluster_with_nodes__creates_client_with_startup_nodes(
    mock_redis_settings: MagicMock,
) -> None:
    # Arrange
    mock_redis_settings.cluster.enabled = True
    mock_redis_settings.cluster.nodes = ["node1:6379", "node2:6379"]
    mock_metrics = MagicMock()

    # Act
    with patch("redis_client_kit.aio.factory.InstrumentedRedisCluster") as mock_cluster:
        create_async_redis_client(mock_redis_settings, metrics=mock_metrics)

        # Assert
        mock_cluster.assert_called_once()
        kwargs = mock_cluster.call_args[1]
        assert len(kwargs["startup_nodes"]) == 2
        assert kwargs["startup_nodes"][0].host == "node1"
        assert kwargs["startup_nodes"][1].host == "node2"


@pytest.mark.parametrize(
    "nodes_value",
    [None, []],
    ids=["none", "empty-list"],
)
def test__create_async_redis_client__cluster_without_nodes__uses_primary_host(
    mock_redis_settings: MagicMock, nodes_value: list[str] | None
) -> None:
    # Arrange
    mock_redis_settings.cluster.enabled = True
    mock_redis_settings.connection.host = "cluster-host"
    mock_redis_settings.cluster.nodes = nodes_value
    mock_metrics = MagicMock()

    # Act
    with patch("redis_client_kit.aio.factory.InstrumentedRedisCluster") as mock_cluster:
        create_async_redis_client(mock_redis_settings, metrics=mock_metrics)

        # Assert
        mock_cluster.assert_called_once()
        kwargs = mock_cluster.call_args[1]
        assert len(kwargs["startup_nodes"]) == 1
        assert kwargs["startup_nodes"][0].host == "cluster-host"


def test__create_async_redis_client__cluster_without_metrics__creates_uninstrumented_cluster(
    mock_redis_settings: MagicMock,
) -> None:
    # Arrange
    mock_redis_settings.cluster.enabled = True
    mock_redis_settings.cluster.nodes = ["node1:6379", "node2:6379"]

    # Act
    with patch("redis_client_kit.aio.factory.RedisCluster") as mock_cluster:
        create_async_redis_client(mock_redis_settings, metrics=None)

        # Assert
        mock_cluster.assert_called_once()
        kwargs = mock_cluster.call_args[1]
        assert "metrics" not in kwargs
        assert len(kwargs["startup_nodes"]) == 2


@pytest.mark.parametrize(
    "cluster_mode, expected_class",
    [
        (False, "InstrumentedRedis"),
        (True, "InstrumentedRedisCluster"),
    ],
    ids=["single-node", "cluster"],
)
def test__create_async_redis_client__retry_disabled__passes_zero_retries_to_client(
    mock_redis_settings: MagicMock,
    cluster_mode: bool,
    expected_class: str,
    connection_kwargs_of: Callable[[MagicMock], dict[str, Any]],
) -> None:
    # Arrange
    mock_redis_settings.cluster.enabled = cluster_mode
    mock_redis_settings.retry.enabled = False
    mock_metrics = MagicMock()

    # Act
    with patch(f"redis_client_kit.aio.factory.{expected_class}") as mock_class:
        create_async_redis_client(mock_redis_settings, metrics=mock_metrics)

        # Assert
        retry = connection_kwargs_of(mock_class)["retry"]
        assert isinstance(retry, Retry)
        assert retry._retries == 0
        assert isinstance(retry._backoff, NoBackoff)


@pytest.mark.parametrize(
    "cluster_mode, expected_class",
    [(False, "Redis"), (True, "RedisCluster")],
    ids=["single-node", "cluster"],
)
def test__create_async_redis_client__username_set__passes_acl_user_to_client(
    mock_redis_settings: MagicMock,
    cluster_mode: bool,
    expected_class: str,
    connection_kwargs_of: Callable[[MagicMock], dict[str, Any]],
) -> None:
    # Arrange
    mock_redis_settings.cluster.enabled = cluster_mode
    mock_redis_settings.connection.username = "app"

    # Act
    with patch(f"redis_client_kit.aio.factory.{expected_class}") as mock_class:
        create_async_redis_client(mock_redis_settings)

        # Assert
        assert connection_kwargs_of(mock_class)["username"] == "app"
        assert connection_kwargs_of(mock_class)["password"] == "password"


@pytest.mark.asyncio
async def test__close_async_redis_client__valid_client__calls_aclose() -> None:
    # Arrange
    mock_client = AsyncMock()

    # Act
    await close_async_redis_client(mock_client)

    # Assert
    mock_client.aclose.assert_called_once()


@pytest.mark.asyncio
async def test__close_async_redis_client__timeout__logs_warning_without_raising() -> None:
    # Arrange
    mock_client = AsyncMock()

    # Act
    with patch("asyncio.wait_for", side_effect=TimeoutError()):
        await close_async_redis_client(mock_client)

    # Assert
    # Should not raise


@pytest.mark.asyncio
async def test__close_async_redis_client__generic_exception__logs_warning_without_raising() -> None:
    # Arrange
    mock_client = AsyncMock()
    mock_client.aclose.side_effect = Exception("Unexpected error")

    # Act
    await close_async_redis_client(mock_client)

    # Assert
    # Should not raise


@pytest.mark.asyncio
async def test__close_async_redis_client__cancelled_error__reraises_exception() -> None:
    # Arrange
    mock_client = AsyncMock()
    mock_client.aclose.side_effect = asyncio.CancelledError()

    # Act & Assert
    with pytest.raises(asyncio.CancelledError):
        await close_async_redis_client(mock_client)


@pytest.mark.asyncio
async def test__check_async_redis_health__successful_ping__returns_true() -> None:
    # Arrange
    mock_client = AsyncMock()
    mock_client.ping.return_value = True

    # Act
    result = await check_async_redis_health(mock_client)

    # Assert
    assert result is True


@pytest.mark.asyncio
async def test__check_async_redis_health__cluster_all_nodes_healthy__returns_true() -> None:
    # Arrange
    mock_client = AsyncMock(spec=RedisCluster)
    mock_client.ping = AsyncMock(return_value={"node1": True, "node2": True})

    # Act
    result = await check_async_redis_health(mock_client)

    # Assert
    assert result is True


@pytest.mark.asyncio
async def test__check_async_redis_health__cluster_partial_failure__returns_false() -> None:
    # Arrange
    mock_client = AsyncMock(spec=RedisCluster)
    mock_client.ping = AsyncMock(return_value={"node1": True, "node2": False})

    # Act
    result = await check_async_redis_health(mock_client)

    # Assert
    assert result is False


@pytest.mark.parametrize(
    "exception",
    [RedisError("redis error"), Exception("generic error")],
    ids=["redis-error", "generic-exception"],
)
@pytest.mark.asyncio
async def test__check_async_redis_health__exception_raised__returns_false(exception: Exception) -> None:
    # Arrange
    mock_client = AsyncMock()
    mock_client.ping.side_effect = exception

    # Act
    result = await check_async_redis_health(mock_client)

    # Assert
    assert result is False


@pytest.mark.asyncio
async def test__check_async_redis_health__cancelled_error__reraises_exception() -> None:
    # Arrange
    mock_client = AsyncMock()
    mock_client.ping.side_effect = asyncio.CancelledError()

    # Act & Assert
    with pytest.raises(asyncio.CancelledError):
        await check_async_redis_health(mock_client)


@pytest.mark.asyncio
async def test__check_async_redis_health__no_write_key__pings_only() -> None:
    # Arrange
    mock_client = AsyncMock()
    mock_client.ping.return_value = True

    # Act
    result = await check_async_redis_health(mock_client)

    # Assert
    assert result is True
    mock_client.set.assert_not_awaited()


@pytest.mark.asyncio
async def test__check_async_redis_health__write_key__sets_it_with_a_ttl_after_the_ping() -> None:
    # Arrange
    mock_client = AsyncMock()
    mock_client.ping.return_value = True
    mock_client.set.return_value = True

    # Act
    result = await check_async_redis_health(mock_client, write_key="myapp:health")

    # Assert
    assert result is True
    mock_client.ping.assert_awaited_once()
    mock_client.set.assert_awaited_once_with("myapp:health", "1", ex=WRITE_PROBE_TTL_S)


@pytest.mark.parametrize(
    "exception",
    [
        ReadOnlyError("You can't write against a read only replica."),
        OutOfMemoryError("command not allowed when used memory > 'maxmemory'."),
    ],
    ids=["read-only-replica", "out-of-memory"],
)
@pytest.mark.asyncio
async def test__check_async_redis_health__write_refused__returns_false(exception: Exception) -> None:
    # Arrange
    mock_client = AsyncMock()
    mock_client.ping.return_value = True
    mock_client.set.side_effect = exception

    # Act
    result = await check_async_redis_health(mock_client, write_key="myapp:health")

    # Assert
    assert result is False


@pytest.mark.asyncio
async def test__check_async_redis_health__failed_ping_with_write_key__does_not_write() -> None:
    # Arrange
    mock_client = AsyncMock()
    mock_client.ping.return_value = False

    # Act
    result = await check_async_redis_health(mock_client, write_key="myapp:health")

    # Assert
    assert result is False
    mock_client.set.assert_not_awaited()


@pytest.mark.asyncio
async def test__check_async_redis_health__cluster_with_write_key__pings_every_node_then_writes() -> None:
    # Arrange
    mock_client = AsyncMock(spec=RedisCluster)
    mock_client.ping = AsyncMock(return_value={"node1": True, "node2": True})
    mock_client.set = AsyncMock(return_value=True)

    # Act
    result = await check_async_redis_health(mock_client, write_key="myapp:health")

    # Assert
    assert result is True
    mock_client.set.assert_awaited_once_with("myapp:health", "1", ex=WRITE_PROBE_TTL_S)
