"""Unit tests configuration.

Automatically applies pytest.mark.unit to all tests in unit/ directory.
"""

from collections.abc import Callable
from typing import Any
from unittest.mock import MagicMock

import pytest


def pytest_collection_modifyitems(items):
    """Automatically add unit marker to tests in the unit/ directory."""
    for item in items:
        # Check if the test file is under tests/unit/
        if "tests/unit" in str(item.fspath) or "tests\\unit" in str(item.fspath):
            item.add_marker(pytest.mark.unit)


@pytest.fixture
def connection_kwargs_of() -> Callable[[MagicMock], dict[str, Any]]:
    """Return what the client a factory built with ``mock_class`` connects with.

    A single-node client gets it through its connection pool, a cluster client directly.
    """

    def connection_kwargs(mock_class: MagicMock) -> dict[str, Any]:
        kwargs = mock_class.call_args[1]
        if "connection_pool" not in kwargs:
            return kwargs
        pool = kwargs["connection_pool"]
        return {**pool.connection_kwargs, "connection_class": pool.connection_class}

    return connection_kwargs
