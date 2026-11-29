"""Route tests for the editor API in main.py, pinned to the behaviour at tag nd2-pradzia.

V2 = deleteArticle (CC 4), V1 = submitArticle (CC 12).
Test names carry the basis path id (p1, p2, ...); docstrings spell out the path.
Fixtures `client`, `q` (mocked queries) and `fs` (mocked filesystem) live in conftest.py.
Note: neither route checks session['admin'], so every test runs as an anonymous user.
"""
import base64
import os
from datetime import datetime, timedelta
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


# ---------------------------------------------------------------- V1: submitArticle (CC 12)

SUBMIT_URL = "/editor/submitArticle"
IMG_DIR = "static/images/articleImages"
IMG_BYTES = b"\x89PNG fake image bytes"
IMG_B64 = base64.b64encode(IMG_BYTES).decode()
OK = {"success": True}
FAIL = {"success": False}
ARGS = ("H", "info", "<p>C</p>", "D")  # header, type, content, description as passed to update_*


def body(**over):
  """A valid editor payload: no image, image name 'default' (the editor's 'no picture' value)."""
  data = {"articleHeader": "H", "articleContent": "<p>C</p>", "articleDescription": "D",
          "articleType": "info", "submitDate": "1999-01-01 00:00:00", "articleID": 7,
          "articleImageData": None, "articleImageName": "default"}
  data.update(over)
  return data


def without(key):
  return {k: v for k, v in body().items() if k != key}


def no_db_writes(q):
  for m in (q.update_article, q.update_article_noimage, q.post_article, q.post_article_noimage):
    m.assert_not_called()


def is_server_now(date):
  """POST ignores the client's submitDate and stamps the server time as 'YYYY-MM-DD HH:MM:SS'."""
  return (date != "1999-01-01 00:00:00"
          and abs(datetime.now() - datetime.strptime(date, "%Y-%m-%d %H:%M:%S")) < timedelta(minutes=1))


@pytest.mark.parametrize("kwargs", [{"json": {}}, {"data": "null", "content_type": "application/json"}],
                         ids=["empty-dict", "json-null"])
def test_v1_p1_no_data_returns_400(client, q, fs, kwargs):
  """Path 1: data falsy ({} or null) -> 'ERROR ARTICLE DATA FETCH INCORRECT' -> 400 {'success': False}."""
  resp = client.post(SUBMIT_URL, **kwargs)

  assert (resp.status_code, resp.json) == (400, FAIL)
  no_db_writes(q)


def test_v1_p2_post_without_image_inserts_noimage(client, q, fs):
  """Path 2: POST, imageData falsy -> post_article_noimage(header, type, server now, content, desc) -> 200."""
  resp = client.post(SUBMIT_URL, json=body())

  assert (resp.status_code, resp.json) == (200, OK)
  q.post_article_noimage.assert_called_once()
  header, typ, date, content, desc = q.post_article_noimage.call_args.args
  assert (header, typ, content, desc) == ARGS
  assert is_server_now(date)
  fs.open.assert_not_called()
  q.post_article.assert_not_called()


def test_v1_p2_post_without_image_does_not_need_image_name(client, q, fs):
  """Path 2: POST with imageData None never reads data['articleImageName'] -> missing key is fine -> 200."""
  resp = client.post(SUBMIT_URL, json=without("articleImageName"))

  assert (resp.status_code, resp.json) == (200, OK)
  q.post_article_noimage.assert_called_once()


def test_v1_p3_post_with_image_writes_file_and_inserts(client, q, fs):
  """Path 3: POST, image, name free (while runs 0x) -> open(path,'wb').write(decoded) -> post_article(..., path)."""
  path = os.path.join(IMG_DIR, "a.png")

  resp = client.post(SUBMIT_URL, json=body(articleImageData=IMG_B64, articleImageName="a.png"))

  assert (resp.status_code, resp.json) == (200, OK)
  fs.exists.assert_called_once_with(path)
  fs.open.assert_called_once_with(path, "wb")
  fs.open.return_value.write.assert_called_once_with(IMG_BYTES)
  header, typ, date, content, desc, photosrc = q.post_article.call_args.args
  assert (header, typ, content, desc, photosrc) == (*ARGS, path)
  assert is_server_now(date)
  q.post_article_noimage.assert_not_called()


@pytest.mark.parametrize("taken, final", [(["a.png"], "a(1).png"),
                                          (["a.png", "a(1).png"], "a(2).png")])
def test_v1_p4_post_existing_name_gets_counter_suffix(client, q, fs, taken, final):
  """Path 4: POST, image, name already on disk -> while loop adds (1), (2)... until free."""
  fs.exists.side_effect = lambda p: p in {os.path.join(IMG_DIR, n) for n in taken}
  path = os.path.join(IMG_DIR, final)

  resp = client.post(SUBMIT_URL, json=body(articleImageData=IMG_B64, articleImageName="a.png"))

  assert (resp.status_code, resp.json) == (200, OK)
  assert fs.exists.call_count == len(taken) + 1
  fs.open.assert_called_once_with(path, "wb")
  assert q.post_article.call_args.args[5] == path


def test_v1_p5_put_reset_default_removes_old_photo(client, q, fs):
  """Path 5: PUT, imageData None and name 'default' -> photosrc truthy -> file exists -> os.remove
  -> update_article(..., id, None)."""
  q.get_photosrc.return_value = PHOTO
  fs.exists.return_value = True

  resp = client.put(SUBMIT_URL, json=body())

  assert (resp.status_code, resp.json) == (200, OK)
  q.get_photosrc.assert_called_once_with(7)
  fs.remove.assert_called_once_with(PHOTO)
  q.update_article.assert_called_once_with(*ARGS, 7, None)
  fs.open.assert_not_called()
  q.update_article_noimage.assert_not_called()


def test_v1_p6_put_reset_default_without_stored_photo(client, q, fs):
  """Path 6: PUT reset to default, photosrc falsy -> no exists/remove -> update_article(..., id, None)."""
  q.get_photosrc.return_value = None

  resp = client.put(SUBMIT_URL, json=body())

  assert (resp.status_code, resp.json) == (200, OK)
  fs.exists.assert_not_called()
  fs.remove.assert_not_called()
  q.update_article.assert_called_once_with(*ARGS, 7, None)


def test_v1_p7_put_reset_default_photo_missing_on_disk(client, q, fs):
  """Path 7: PUT reset to default, photosrc truthy but file missing -> no remove -> update_article(..., None)."""
  q.get_photosrc.return_value = PHOTO

  resp = client.put(SUBMIT_URL, json=body())

  assert (resp.status_code, resp.json) == (200, OK)
  fs.exists.assert_called_once_with(PHOTO)
  fs.remove.assert_not_called()
  q.update_article.assert_called_once_with(*ARGS, 7, None)


def test_v1_p8_put_with_image_writes_file_and_updates(client, q, fs):
  """Path 8: PUT, image -> elif articleImageSource -> write file -> update_article(..., id, path).
  The previous photo file is NOT deleted and get_photosrc is never called."""
  path = os.path.join(IMG_DIR, "new.png")

  resp = client.put(SUBMIT_URL, json=body(articleImageData=IMG_B64, articleImageName="new.png"))

  assert (resp.status_code, resp.json) == (200, OK)
  fs.open.assert_called_once_with(path, "wb")
  fs.open.return_value.write.assert_called_once_with(IMG_BYTES)
  q.update_article.assert_called_once_with(*ARGS, 7, path)
  q.get_photosrc.assert_not_called()
  fs.remove.assert_not_called()
  q.update_article_noimage.assert_not_called()


def test_v1_p9_put_existing_name_gets_counter_suffix(client, q, fs):
  """Path 9: PUT, image whose name is taken -> while loop -> update_article(..., id, 'new(1).png')."""
  fs.exists.side_effect = lambda p: p == os.path.join(IMG_DIR, "new.png")

  resp = client.put(SUBMIT_URL, json=body(articleImageData=IMG_B64, articleImageName="new.png"))

  assert (resp.status_code, resp.json) == (200, OK)
  q.update_article.assert_called_once_with(*ARGS, 7, os.path.join(IMG_DIR, "new(1).png"))


def test_v1_p10_put_without_image_keeps_photo(client, q, fs):
  """Path 10: PUT, imageData None, name != 'default' (2nd operand of `and` False)
  -> elif source None -> else -> update_article_noimage(header, type, content, desc, id)."""
  resp = client.put(SUBMIT_URL, json=body(articleImageName="old.png"))

  assert (resp.status_code, resp.json) == (200, OK)
  q.update_article_noimage.assert_called_once_with(*ARGS, 7)
  q.get_photosrc.assert_not_called()
  q.update_article.assert_not_called()
  fs.open.assert_not_called()


def test_v1_p11_put_empty_string_image_with_default_name_keeps_photo(client, q, fs):
  """Path 11: PUT, imageData '' (falsy but != None) + name 'default' -> 1st operand of `and` False
  -> no reset -> update_article_noimage; the stored photo is kept."""
  resp = client.put(SUBMIT_URL, json=body(articleImageData=""))

  assert (resp.status_code, resp.json) == (200, OK)
  q.update_article_noimage.assert_called_once_with(*ARGS, 7)
  q.get_photosrc.assert_not_called()
  q.update_article.assert_not_called()


@pytest.mark.parametrize("method, data", [
    ("post", without("articleImageData")),                                    # KeyError
    ("put", without("articleImageName")),                                     # KeyError in the reset check
    ("post", body(articleImageData="%%%not-base64", articleImageName="a.png")),  # binascii.Error
], ids=["missing-imageData", "put-missing-imageName", "bad-base64"])
def test_v1_p12_exception_returns_400(client, q, fs, method, data):
  """Path 12: exception inside try -> bare except -> 'ERROR INSERTING INTO DATABASE' -> 400 {'success': False}."""
  resp = getattr(client, method)(SUBMIT_URL, json=data)

  assert (resp.status_code, resp.json) == (400, FAIL)
  no_db_writes(q)
  fs.open.assert_not_called()


@pytest.mark.parametrize("method, query, data", [
    ("post", "post_article_noimage", body()),
    ("put", "update_article", body()),
    ("put", "update_article_noimage", body(articleImageName="x.png")),
])
def test_v1_p12_db_error_returns_400(client, q, fs, method, query, data):
  """Path 12: the query itself raises -> bare except -> 400 {'success': False}."""
  getattr(q, query).side_effect = RuntimeError("db down")

  resp = getattr(client, method)(SUBMIT_URL, json=data)

  assert (resp.status_code, resp.json) == (400, FAIL)
  getattr(q, query).assert_called_once()


def test_v1_p12_db_error_after_file_write_leaves_file(client, q, fs):
  """Path 3 -> 12: the image is written BEFORE post_article runs; the insert raises -> 400,
  and the written file is not cleaned up."""
  q.post_article.side_effect = RuntimeError("db down")

  resp = client.post(SUBMIT_URL, json=body(articleImageData=IMG_B64, articleImageName="a.png"))

  assert (resp.status_code, resp.json) == (400, FAIL)
  fs.open.return_value.write.assert_called_once_with(IMG_BYTES)
  fs.remove.assert_not_called()


def test_v1_p12_file_write_error_skips_db(client, q, fs):
  """Path 8 -> 12: open() raises -> 400 and update_article is never called."""
  fs.open.side_effect = OSError("disk full")

  resp = client.put(SUBMIT_URL, json=body(articleImageData=IMG_B64, articleImageName="a.png"))

  assert (resp.status_code, resp.json) == (400, FAIL)
  no_db_writes(q)


def test_v1_bug_put_reset_with_none_none_tuple_returns_400(client, q):
  """Known bug (path 5 -> 12): get_photosrc returns (None, None) for a missing id; the tuple is truthy,
  the REAL os.path.exists raises TypeError -> 400, update_article never runs."""
  q.get_photosrc.return_value = (None, None)
  with patch("os.remove") as remove:
    resp = client.put(SUBMIT_URL, json=body(articleID=999))

  assert (resp.status_code, resp.json) == (400, FAIL)
  remove.assert_not_called()
  no_db_writes(q)
