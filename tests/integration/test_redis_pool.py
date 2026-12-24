"""What a command gets when every connection of the pool is in use, against a real Redis."""

import asyncio
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock

import pytest
from redis import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import MaxConnectionsError
from testcontainers.redis import RedisContainer

from redis_client_kit import (
    close_async_redis_client,
    close_redis_client,
    create_async_redis_client,
    create_redis_client,
)

from .conftest import FakeRedisSettings, is_docker_available

pytestmark = pytest.mark.skipif(not is_docker_available(), reason="Docker is not available")

POOL_SIZE = 2
BURST = 20
CLIENT_NAME = "pool-test"


@pytest.fixture
def settings(redis_container: RedisContainer) -> FakeRedisSettings:
    settings = FakeRedisSettings()
    settings.connection.host = redis_container.get_container_host_ip()
    settings.connection.port = int(redis_container.get_exposed_port(redis_container.port))
    settings.connection.client_name = CLIENT_NAME
    settings.pool.max_connections = POOL_SIZE
    settings.retry.enabled = False
    return settings


@pytest.fixture
def server(settings: FakeRedisSettings) -> Iterator[Redis]:
    """A client of our own to look at the server with."""
    with Redis(host=settings.connection.host, port=settings.connection.port) as client:
        yield client


def _open_connections(server: Redis) -> int:
    return sum(client["name"] == CLIENT_NAME for client in server.client_list())


def _wait_until_blocked(server: Redis, clients: int) -> None:
    deadline = time.monotonic() + 5
    while server.info("clients")["blocked_clients"] < clients:
        assert time.monotonic() < deadline, "the blocking commands never reached the server"
        time.sleep(0.01)


@pytest.mark.asyncio
async def test__async_client__burst_larger_than_the_pool__every_command_gets_a_connection(
    settings: FakeRedisSettings,
) -> None:
    """The settings object has no acquire_timeout, as one written before the field existed."""
    # Arrange
    client = create_async_redis_client(settings)

    # Act
    try:
        replies = await asyncio.gather(*(client.echo(f"message-{i}") for i in range(BURST)))
    finally:
        await close_async_redis_client(client)

    # Assert
    assert replies == [f"message-{i}" for i in range(BURST)]


def test__sync_client__burst_larger_than_the_pool__every_command_gets_a_connection(
    settings: FakeRedisSettings,
) -> None:
    # Arrange
    client = create_redis_client(settings)
    start = threading.Barrier(BURST)

    def echo(i: int) -> str:
        start.wait()
        return client.echo(f"message-{i}")

    # Act
    try:
        with ThreadPoolExecutor(BURST) as executor:
            replies = list(executor.map(echo, range(BURST)))
    finally:
        close_redis_client(client)

    # Assert
    assert replies == [f"message-{i}" for i in range(BURST)]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("acquire_timeout", "error", "at_least", "at_most"),
    [(0.3, RedisConnectionError, 0.25, 1.0), (0, MaxConnectionsError, 0.0, 0.2)],
    ids=["waits-and-gives-up", "zero-raises-at-once"],
)
async def test__async_client__every_connection_held__raises_after_acquire_timeout(
    settings: FakeRedisSettings,
    server: Redis,
    acquire_timeout: float,
    error: type[Exception],
    at_least: float,
    at_most: float,
) -> None:
    # Arrange
    settings.pool.acquire_timeout = acquire_timeout
    client = create_async_redis_client(settings)
    holders = [asyncio.create_task(client.blpop(["never-pushed"], timeout=2)) for _ in range(POOL_SIZE)]
    await asyncio.to_thread(_wait_until_blocked, server, POOL_SIZE)

    # Act
    started = time.perf_counter()
    with pytest.raises(error):
        await client.ping()
    elapsed = time.perf_counter() - started

    # Assert
    await asyncio.gather(*holders)
    await close_async_redis_client(client)
    assert at_least <= elapsed < at_most


@pytest.mark.parametrize(
    ("acquire_timeout", "error", "at_least", "at_most"),
    [(0.3, RedisConnectionError, 0.25, 1.0), (0, MaxConnectionsError, 0.0, 0.2)],
    ids=["waits-and-gives-up", "zero-raises-at-once"],
)
def test__sync_client__every_connection_held__raises_after_acquire_timeout(
    settings: FakeRedisSettings,
    server: Redis,
    acquire_timeout: float,
    error: type[Exception],
    at_least: float,
    at_most: float,
) -> None:
    # Arrange
    settings.pool.acquire_timeout = acquire_timeout
    client = create_redis_client(settings)

    with ThreadPoolExecutor(POOL_SIZE) as executor:
        for _ in range(POOL_SIZE):
            executor.submit(client.blpop, ["never-pushed"], timeout=2)
        _wait_until_blocked(server, POOL_SIZE)

        # Act
        started = time.perf_counter()
        with pytest.raises(error):
            client.ping()
        elapsed = time.perf_counter() - started

    # Assert
    close_redis_client(client)
    assert at_least <= elapsed < at_most


@pytest.mark.asyncio
async def test__async_client__closed__leaves_no_connection_on_the_server(
    settings: FakeRedisSettings, server: Redis
) -> None:
    """The kit makes the pool, so closing the client has to close it."""
    # Arrange
    client = create_async_redis_client(settings)
    await asyncio.gather(*(client.ping() for _ in range(BURST)))
    before = _open_connections(server)

    # Act
    await close_async_redis_client(client)
    await asyncio.sleep(0.1)

    # Assert
    assert before == POOL_SIZE
    assert _open_connections(server) == 0


def test__sync_client__closed__leaves_no_connection_on_the_server(settings: FakeRedisSettings, server: Redis) -> None:
    # Arrange
    client = create_redis_client(settings)
    client.ping()
    before = _open_connections(server)

    # Act
    close_redis_client(client)
    time.sleep(0.1)

    # Assert
    assert before == 1
    assert _open_connections(server) == 0


def test__sync_client__metrics_on_a_waiting_pool__report_open_and_used_connections(
    settings: FakeRedisSettings, server: Redis
) -> None:
    # Arrange
    metrics = MagicMock()
    client = create_redis_client(settings, metrics=metrics)
    client.ping()

    # Act
    with ThreadPoolExecutor(1) as executor:
        executor.submit(client.blpop, ["never-pushed"], timeout=1)
        _wait_until_blocked(server, 1)
        client.ping()
    client.ping()
    close_redis_client(client)

    # Assert - the figures are taken before each command: ping, blpop, ping, ping
    assert [call.kwargs for call in metrics.record_pool_stats.call_args_list] == [
        {"pool_size": 0, "pool_checked_out": 0},
        {"pool_size": 1, "pool_checked_out": 0},
        {"pool_size": 1, "pool_checked_out": 1},
        {"pool_size": 2, "pool_checked_out": 0},
    ]
