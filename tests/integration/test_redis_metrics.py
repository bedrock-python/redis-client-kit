"""Integration tests for the metrics an instrumented client records."""

import asyncio
from unittest.mock import MagicMock

import pytest
from testcontainers.redis import RedisContainer

from redis_client_kit import close_async_redis_client, create_async_redis_client

from .conftest import FakeRedisSettings, is_docker_available

# Skip all tests in this module if docker is not available
pytestmark = pytest.mark.skipif(not is_docker_available(), reason="Docker is not available")


@pytest.mark.asyncio
async def test__async_instrumented_client__command_cut_off_by_a_timeout__is_counted_as_an_error(
    redis_container: RedisContainer,
) -> None:
    # Arrange
    settings = FakeRedisSettings()
    settings.connection.host = redis_container.get_container_host_ip()
    settings.connection.port = int(redis_container.get_exposed_port(redis_container.port))
    metrics = MagicMock()
    client = create_async_redis_client(settings, metrics=metrics)

    # Act
    try:
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(client.blpop(["never-pushed"], timeout=5), 0.2)
        await client.ping()
    finally:
        await close_async_redis_client(client)

    # Assert
    recorded = [(call.kwargs["command"], call.kwargs["status"]) for call in metrics.record_command.call_args_list]
    assert recorded == [("BLPOP", "error"), ("PING", "success")]
    metrics.record_error.assert_called_once_with(error_type="CancelledError")
