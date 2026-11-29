"""Shared pytest fixtures. Lives in the repo root so `import main` works from tests/.

No real database or filesystem is touched: every fixture below swaps the
I/O boundary (database.queries.*, os.path.exists, os.remove, builtins.open)
for a mock.
"""
from types import SimpleNamespace
from unittest.mock import DEFAULT, MagicMock, mock_open, patch

import pytest

import main


@pytest.fixture
def client():
  main.app.config.update(TESTING=True, SECRET_KEY="test-secret")
  return main.app.test_client()


@pytest.fixture
def q():
  """Mocks of every query the editor routes call (main.py looks them up on the module at call time)."""
  with patch.multiple("database.queries", get_photosrc=DEFAULT, delete_article=DEFAULT,
                      update_article=DEFAULT, update_article_noimage=DEFAULT,
                      post_article=DEFAULT, post_article_noimage=DEFAULT) as mocks:
    yield SimpleNamespace(**mocks)


@pytest.fixture
def fs():
  """Mocked filesystem: os.path.exists (default False), os.remove, builtins.open."""
  with patch("os.path.exists", return_value=False) as exists, \
       patch("os.remove") as remove, \
       patch("builtins.open", mock_open()) as opened:
    yield SimpleNamespace(exists=exists, remove=remove, open=opened)


@pytest.fixture
def db():
  """Fake MySQL for database.queries: get_db_connection() -> conn, conn.cursor() -> cursor,
  both usable as `with` context managers. queries.cache (used for cache.clear()) is a mock;
  the real Flask cache behind the @cached/@memoize decorators is emptied so every test hits the 'DB'."""
  cursor = MagicMock(name="cursor")
  cursor.__enter__.return_value = cursor
  conn = MagicMock(name="conn")
  conn.__enter__.return_value = conn
  conn.cursor.return_value = cursor
  with main.app.app_context(), \
       patch("database.queries.get_db_connection", return_value=conn) as connect, \
       patch("database.queries.cache") as cache:
    main.cache.clear()
    yield SimpleNamespace(connect=connect, conn=conn, cursor=cursor, cache=cache)
