"""Route tests for the editor API in main.py, pinned to the behaviour at tag nd2-pradzia.

V2 = deleteArticle (CC 4), V1 = submitArticle (CC 12).
Test names carry the basis path id (p1, p2, ...); docstrings spell out the path.
Fixtures `client`, `q` (mocked queries) and `fs` (mocked filesystem) live in conftest.py.
Note: neither route checks session['admin'], so every test runs as an anonymous user.
"""
from unittest.mock import patch

import pytest

DELETE_URL = "/editor/deleteArticle"
PHOTO = "static/images/articleImages/old.png"


# ---------------------------------------------------------------- V2: deleteArticle (CC 4)

def test_v2_p1_photo_exists_is_removed(client, q, fs):
  """Path 1: photosrc truthy -> file exists -> os.remove(photosrc) -> delete_article -> 200 OK."""
  q.get_photosrc.return_value = PHOTO
  fs.exists.return_value = True

  resp = client.delete(DELETE_URL, json={"articleID": 7})

  assert (resp.status_code, resp.data) == (200, b"OK")
  q.get_photosrc.assert_called_once_with(7)
  fs.exists.assert_called_once_with(PHOTO)
  fs.remove.assert_called_once_with(PHOTO)
  q.delete_article.assert_called_once_with(7)


@pytest.mark.parametrize("photosrc", [None, ""])
def test_v2_p2_photosrc_falsy_skips_filesystem(client, q, fs, photosrc):
  """Path 2: photosrc falsy -> no exists/remove -> delete_article -> 200 OK."""
  q.get_photosrc.return_value = photosrc

  resp = client.delete(DELETE_URL, json={"articleID": 7})

  assert (resp.status_code, resp.data) == (200, b"OK")
  fs.exists.assert_not_called()
  fs.remove.assert_not_called()
  q.delete_article.assert_called_once_with(7)


def test_v2_p3_file_missing_on_disk_still_deletes_row(client, q, fs):
  """Path 3: photosrc truthy -> file missing -> no remove -> delete_article -> 200 OK."""
  q.get_photosrc.return_value = PHOTO
  fs.exists.return_value = False

  resp = client.delete(DELETE_URL, json={"articleID": 7})

  assert (resp.status_code, resp.data) == (200, b"OK")
  fs.exists.assert_called_once_with(PHOTO)
  fs.remove.assert_not_called()
  q.delete_article.assert_called_once_with(7)


@pytest.mark.parametrize("break_it", ["get_photosrc", "os.remove", "delete_article"])
def test_v2_p4_exception_returns_400(client, q, fs, break_it):
  """Path 4: any exception inside try -> bare except -> 400 'ERROR DELETING ARTICLE'."""
  q.get_photosrc.return_value = PHOTO
  fs.exists.return_value = True
  {"get_photosrc": q.get_photosrc, "os.remove": fs.remove,
   "delete_article": q.delete_article}[break_it].side_effect = RuntimeError("boom")

  resp = client.delete(DELETE_URL, json={"articleID": 7})

  assert (resp.status_code, resp.data) == (400, b"ERROR DELETING ARTICLE")
  if break_it != "delete_article":
    q.delete_article.assert_not_called()  # row survives when the file step fails


@pytest.mark.parametrize("kwargs", [{}, {"data": "null", "content_type": "application/json"}],
                         ids=["no-json-body", "json-null"])
def test_v2_p4_bad_body_returns_400(client, q, fs, kwargs):
  """Path 4 via request: no JSON (Flask 415 caught) or JSON null (None.get) -> bare except -> 400."""
  resp = client.delete(DELETE_URL, **kwargs)

  assert (resp.status_code, resp.data) == (400, b"ERROR DELETING ARTICLE")
  q.get_photosrc.assert_not_called()
  q.delete_article.assert_not_called()


def test_v2_missing_article_id_passes_none_through(client, q, fs):
  """Path 2 with body {}: articleID -> None is passed to the queries as-is -> 200 OK (no validation)."""
  q.get_photosrc.return_value = None

  resp = client.delete(DELETE_URL, json={})

  assert (resp.status_code, resp.data) == (200, b"OK")
  q.get_photosrc.assert_called_once_with(None)
  q.delete_article.assert_called_once_with(None)


def test_v2_bug_photosrc_none_none_tuple_returns_400(client, q):
  """Known bug (path 1 -> 4): get_photosrc returns (None, None) for a missing id; the tuple is truthy,
  the REAL os.path.exists raises TypeError -> bare except -> 400, delete_article never runs."""
  q.get_photosrc.return_value = (None, None)
  with patch("os.remove") as remove:
    resp = client.delete(DELETE_URL, json={"articleID": 999})

  assert (resp.status_code, resp.data) == (400, b"ERROR DELETING ARTICLE")
  remove.assert_not_called()
  q.delete_article.assert_not_called()
