"""Instrumented Redis clients with Prometheus metrics collection."""

from __future__ import annotations

import logging
import time
from typing import Any

from redis import BlockingConnectionPool, Redis
from redis.cluster import RedisCluster
from redis.exceptions import ConnectionError as RedisConnectionError

from ..protocols import RedisMetricsProtocol

logger = logging.getLogger(__name__)


def _translate_closed_transport(error: RuntimeError) -> RedisConnectionError | None:
    """Translate a closed-transport RuntimeError into a Redis ConnectionError.

    redis-py only handles its own ConnectionError (retry or reconnect), so the error
    is translated. Returns None for any other RuntimeError.
    """
    message = str(error).lower()
    if "the handler is closed" in message or "transport is closed" in message:
        return RedisConnectionError(str(error))
    return None


def _record_error(metrics: RedisMetricsProtocol, error: BaseException) -> None:
    """Record an error without letting the metrics backend break the command."""
    try:
        metrics.record_error(error_type=type(error).__name__)
    except Exception:
        logger.exception("Failed to record Redis error metrics")


def _pool_stats(pool: Any) -> tuple[int, int]:
    """Return the number of open connections and how many of them are in use."""
    if isinstance(pool, BlockingConnectionPool):
        # Its queue holds the idle connections, and None for each one not made yet.
        size = len(pool._connections)
        idle = sum(connection is not None for connection in pool.pool.queue.copy())
        return size, max(0, size - idle)
    in_use = len(getattr(pool, "_in_use_connections", ()))
    return len(getattr(pool, "_available_connections", ())) + in_use, in_use


class InstrumentedRedis(Redis):
    """Redis client with Prometheus metrics collection."""

    def __init__(self, *args: Any, metrics: RedisMetricsProtocol, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._metrics = metrics

    def client(self) -> InstrumentedRedis:
        """Return a single-connection client on the same pool, recording into the same metrics.

        redis-py builds it from the class with its own arguments, and ``metrics`` is not one of them.
        """
        return type(self)(connection_pool=self.connection_pool, single_connection_client=True, metrics=self._metrics)

    def execute_command(self, *args: Any, **options: Any) -> Any:
        """Execute command and record metrics."""
        command = args[0] if args else "unknown"
        start = time.perf_counter()
        status = "success"

        # Update pool metrics
        pool = self.connection_pool
        if pool:
            try:
                pool_size, checked_out = _pool_stats(pool)
                self._metrics.record_pool_stats(
                    pool_size=pool_size,
                    pool_checked_out=checked_out,
                )
            except Exception:
                logger.exception("Failed to record Redis pool metrics")

        try:
            return super().execute_command(*args, **options)
        except RuntimeError as e:
            status = "error"
            translated = _translate_closed_transport(e)
            _record_error(self._metrics, translated or e)
            if translated is not None:
                raise translated from e
            raise
        except BaseException as e:
            # Not Exception: a cancelled or interrupted command did not succeed either.
            status = "error"
            _record_error(self._metrics, e)
            raise
        finally:
            duration = time.perf_counter() - start
            try:
                self._metrics.record_command(
                    command=str(command).upper(),
                    status=status,
                    duration=duration,
                )
            except Exception:
                logger.exception("Failed to record Redis command metrics")


class InstrumentedRedisCluster(RedisCluster):
    """Redis Cluster client with Prometheus metrics collection."""

    def __init__(self, *args: Any, metrics: RedisMetricsProtocol, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._metrics = metrics

    def execute_command(self, *args: Any, **options: Any) -> Any:
        """Execute command and record metrics."""
        command = args[0] if args else "unknown"
        start = time.perf_counter()
        status = "success"

        # Pool metrics are harder for cluster, but we can still track command stats and errors

        try:
            return super().execute_command(*args, **options)
        except RuntimeError as e:
            status = "error"
            translated = _translate_closed_transport(e)
            _record_error(self._metrics, translated or e)
            if translated is not None:
                raise translated from e
            raise
        except BaseException as e:
            # Not Exception: a cancelled or interrupted command did not succeed either.
            status = "error"
            _record_error(self._metrics, e)
            raise
        finally:
            duration = time.perf_counter() - start
            try:
                self._metrics.record_command(
                    command=str(command).upper(),
                    status=status,
                    duration=duration,
                )
            except Exception:
                logger.exception("Failed to record Redis command metrics")


__all__ = ["InstrumentedRedis", "InstrumentedRedisCluster"]
