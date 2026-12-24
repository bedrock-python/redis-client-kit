"""Tests for exception handling in sync InstrumentedRedis."""

from unittest.mock import MagicMock, patch

import pytest

from redis_client_kit.protocols import RedisMetricsProtocol
from redis_client_kit.sync.instrumented import InstrumentedRedis, InstrumentedRedisCluster


@pytest.fixture
def mock_metrics() -> MagicMock:
    """Create a mock metrics instance."""
    return MagicMock(spec=RedisMetricsProtocol)


def test__instrumented_redis__non_uvloop_runtime_error__reraises(mock_metrics: MagicMock) -> None:
    # Arrange
    client = InstrumentedRedis(metrics=mock_metrics)

    # Act & Assert
    with patch("redis.Redis.execute_command") as mock_execute:
        mock_execute.side_effect = RuntimeError("Some other runtime error")
        with pytest.raises(RuntimeError, match="Some other runtime error"):
            client.execute_command("GET", "key")


def test__instrumented_redis_cluster__non_uvloop_runtime_error__reraises(mock_metrics: MagicMock) -> None:
    # Arrange
    with patch("redis.cluster.RedisCluster.__init__", return_value=None):
        client = InstrumentedRedisCluster(metrics=mock_metrics, host="localhost", port=6379)

    # Act & Assert
    with patch("redis.cluster.RedisCluster.execute_command") as mock_execute:
        mock_execute.side_effect = RuntimeError("Some other runtime error")
        with pytest.raises(RuntimeError, match="Some other runtime error"):
            client.execute_command("GET", "key")


@pytest.mark.parametrize(
    ("client_class", "base"),
    [(InstrumentedRedis, "redis.Redis"), (InstrumentedRedisCluster, "redis.cluster.RedisCluster")],
    ids=["single-node", "cluster"],
)
def test__sync_instrumented_clients__command_interrupted__is_counted_as_an_error(
    mock_metrics: MagicMock, client_class: type, base: str
) -> None:
    # Arrange
    with patch(f"{base}.__init__", return_value=None):
        client = client_class(metrics=mock_metrics)
        client.connection_pool = None

    # Act
    with patch(f"{base}.execute_command", side_effect=KeyboardInterrupt), pytest.raises(KeyboardInterrupt):
        client.execute_command("GET", "key")

    # Assert
    assert mock_metrics.record_command.call_args.kwargs["status"] == "error"
    mock_metrics.record_error.assert_called_once_with(error_type="KeyboardInterrupt")
