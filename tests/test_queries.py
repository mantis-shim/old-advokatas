"""Unit tests for database/queries.py, pinned to the behaviour at tag nd2-pradzia.

M1 = the 13 functions that open get_db_connection(); M2 = exact INSERT/UPDATE SQL,
photosrc NULL vs omitted, type/id passing. The `db` fixture (conftest.py)
fakes the connection/cursor and queries.cache; no MySQL is needed.
All calls are positional, exactly as main.py makes them.
"""
from datetime import datetime

import pytest

from database import queries
from database.models import Article

DATE = datetime(2026, 1, 2, 10, 30)
NOW = "2026-01-02 10:30:00"
BOOM = RuntimeError("execute failed")

# Every M1 function with the positional arguments main.py passes.
CALLS = {
  "check_lawyer_article_count": (),
  "post_article": ("H", "info", NOW, "<p>C</p>", "D", "p.png"),
  "post_article_noimage": ("H", "info", NOW, "<p>C</p>", "D"),
  "get_latest_info_articles": (),
  "get_all_info_articles": (),
  "get_lawyer_articles": (),
  "get_article_info": (5,),
  "get_article_info_full": (5,),
  "update_article": ("H", "info", "<p>C</p>", "D", 5, "p.png"),
  "update_article_noimage": ("H", "info", "<p>C</p>", "D", 5),
  "delete_article": (5,),
  "get_photosrc": (5,),
  "get_list_of_article_ids": (),
}
SWALLOWS = {"update_article": "ERROR UPDATING ARTICLE", "update_article_noimage": "ERROR UPDATING ARTICLE",
            "delete_article": "ERROR DELETING ARTICLE"}
RAISES = [name for name in CALLS if name not in SWALLOWS]


def call(name):
  return getattr(queries, name)(*CALLS[name])


def executed(db):
  """Args of the single cursor.execute() call: (sql,) or (sql, params)."""
  db.cursor.execute.assert_called_once()
  return db.cursor.execute.call_args.args


def assert_written(db):
  db.cache.clear.assert_called_once_with()
  db.conn.commit.assert_called_once_with()


def assert_not_written(db):
  db.cache.clear.assert_not_called()
  db.conn.commit.assert_not_called()


# ---------------------------------------------------------------- shared exception paths

@pytest.mark.parametrize("name", RAISES)
def test_m1_exception_path_propagates(db, name):
  """Exception path (no try in the function): cursor.execute raises -> the error reaches the caller,
  nothing is committed and the cache is not cleared."""
  db.cursor.execute.side_effect = BOOM

  with pytest.raises(RuntimeError, match="execute failed"):
    call(name)
  assert_not_written(db)


@pytest.mark.parametrize("name", SWALLOWS)
def test_m1_exception_path_swallowed_returns_none(db, capsys, name):
  """Exception path (bare except): cursor.execute raises -> `return print(...)` -> None,
  no commit, no cache.clear(); main.py therefore still answers 200."""
  db.cursor.execute.side_effect = BOOM

  assert call(name) is None
  assert SWALLOWS[name] in capsys.readouterr().out
  assert_not_written(db)


@pytest.mark.parametrize("name", CALLS)
def test_m1_connection_error_propagates(db, name):
  """Connection path: get_db_connection() raises before any try -> propagates for all 13,
  including update_*/delete_article that swallow execute errors."""
  db.connect.side_effect = ConnectionError("mysql down")

  with pytest.raises(ConnectionError):
    call(name)


# ---------------------------------------------------------------- check_lawyer_article_count (CC 1)

@pytest.mark.parametrize("row, count", [((3,), 3), ((0,), 0)])
def test_m1_check_lawyer_article_count_success(db, row, count):
  """Success path: COUNT row -> returns data[0] (0 included)."""
  db.cursor.fetchone.return_value = row

  assert queries.check_lawyer_article_count() == count
  assert executed(db) == ("SELECT COUNT(id) FROM article WHERE type='lawyer';",)


def test_m1_check_lawyer_article_count_no_row_raises(db):
  """Empty path: fetchone() None -> None[0] -> TypeError (no guard)."""
  db.cursor.fetchone.return_value = None

  with pytest.raises(TypeError):
    queries.check_lawyer_article_count()


# ---------------------------------------------------------------- post_article / post_article_noimage (CC 1)

@pytest.mark.parametrize("name", ["post_article", "post_article_noimage"])
def test_m1_post_success_commits_and_clears_cache(db, name):
  """Success path: one INSERT, cache.clear() and commit() each called once."""
  call(name)

  executed(db)
  assert_written(db)


# ---------------------------------------------------------------- list queries (CC 2: comprehension)

INFO_ROWS = [(1, "H", DATE, "D", "p.png"), (2, "H2", DATE, "D2", None)]
INFO_ARTICLES = [Article(id=1, header="H", date="2026-01-02", description="D", photosrc="p.png"),
                 Article(id=2, header="H2", date="2026-01-02", description="D2", photosrc=None)]
INFO_SQL = {
  "get_latest_info_articles":
    "SELECT id, name, date, description,photosrc FROM article WHERE type = 'info' ORDER BY date DESC LIMIT 3",
  "get_all_info_articles":
    "SELECT id, name, date, description, photosrc FROM article WHERE type='info' ORDER BY date DESC",
}


@pytest.mark.parametrize("name", INFO_SQL)
def test_m1_info_articles_rows_to_articles(db, name):
  """Success path (loop body runs): rows -> Article(id, header, date as 'YYYY-MM-DD', description, photosrc)."""
  db.cursor.fetchall.return_value = INFO_ROWS

  assert call(name) == INFO_ARTICLES
  assert executed(db) == (INFO_SQL[name],)
  assert_not_written(db)


@pytest.mark.parametrize("name", [*INFO_SQL, "get_lawyer_articles"])
def test_m1_list_queries_empty_result(db, name):
  """Empty path (loop body skipped): no rows -> []."""
  db.cursor.fetchall.return_value = []

  assert call(name) == []


def test_m1_get_lawyer_articles_rows_to_articles(db):
  """Success path: (id, name) rows -> Article(id, header), other fields default."""
  db.cursor.fetchall.return_value = [(1, "H"), (2, "H2")]

  assert queries.get_lawyer_articles() == [Article(id=1, header="H"), Article(id=2, header="H2")]
  assert executed(db) == ("SELECT id, name FROM article WHERE type='lawyer'",)


@pytest.mark.parametrize("name", [*INFO_SQL, "get_lawyer_articles"])
def test_m1_list_queries_are_cached(db, name):
  """Cache path (@cache.cached, 600 s): a second call is served from the Flask cache, no 2nd DB hit."""
  db.cursor.fetchall.return_value = []

  call(name)
  call(name)
  assert db.connect.call_count == 1


# ---------------------------------------------------------------- get_article_info (CC 2)

def test_m1_get_article_info_found(db):
  """Found path: row -> Article(header, date str, content, description); id is NOT set (stays 0)."""
  db.cursor.fetchone.return_value = ("H", DATE, "<p>C</p>", "D")

  assert queries.get_article_info(5) == Article(header="H", date="2026-01-02", content="<p>C</p>", description="D")
  assert executed(db) == ("SELECT name, date, html, description FROM article WHERE id=%s", (5,))


def test_m1_get_article_info_not_found(db, capsys):
  """Not-found path: fetchone() None -> `return print('ERROR')` -> None."""
  db.cursor.fetchone.return_value = None

  assert queries.get_article_info(5) is None
  assert "ERROR" in capsys.readouterr().out


def test_m1_get_article_info_is_memoized_per_id(db):
  """Cache path (@cache.memoize): same id -> served from cache; another id -> new DB hit."""
  db.cursor.fetchone.return_value = ("H", DATE, "<p>C</p>", "D")

  queries.get_article_info(5)
  queries.get_article_info(5)
  assert db.connect.call_count == 1
  queries.get_article_info(6)
  assert db.connect.call_count == 2


# ---------------------------------------------------------------- get_article_info_full (CC 2)

def test_m1_get_article_info_full_found(db):
  """Found path: row -> full Article incl. type, photosrc and id = the argument."""
  db.cursor.fetchone.return_value = ("H", DATE, "<p>C</p>", "D", "info", "p.png")

  assert queries.get_article_info_full(5) == Article(header="H", date="2026-01-02", content="<p>C</p>",
                                                     description="D", type="info", id=5, photosrc="p.png")
  assert executed(db) == ("SELECT name, date, html, description, type, photosrc FROM article WHERE id=%s;", (5,))


def test_m1_get_article_info_full_not_found(db, capsys):
  """Not-found path: fetchone() None -> `return print(...)` -> None."""
  db.cursor.fetchone.return_value = None

  assert queries.get_article_info_full(5) is None
  assert "ERROR RETRIEVING FULL ARTICLE INFO" in capsys.readouterr().out


# ---------------------------------------------------------------- update_article / update_article_noimage (CC 2)

@pytest.mark.parametrize("name", ["update_article", "update_article_noimage"])
def test_m1_update_success(db, name):
  """Success path (try ok): one UPDATE, cache.clear() + commit(), returns ('Updated', '200') - a STRING 200."""
  assert call(name) == ("Updated", "200")
  executed(db)
  assert_written(db)


# ---------------------------------------------------------------- delete_article (CC 2)

def test_m1_delete_article_success(db):
  """Success path (try ok): DELETE with id converted to str, cache.clear() + commit(), returns ('DELETED', '200')."""
  assert queries.delete_article(5) == ("DELETED", "200")
  assert executed(db) == ("DELETE FROM article WHERE id=%s;", ("5",))
  assert_written(db)


# ---------------------------------------------------------------- get_photosrc (CC 2)

@pytest.mark.parametrize("row, expected", [(("p.png",), "p.png"), ((None,), None)], ids=["path", "NULL"])
def test_m1_get_photosrc_found(db, row, expected):
  """Found path: row -> data[0] (a stored NULL comes back as plain None)."""
  db.cursor.fetchone.return_value = row

  assert queries.get_photosrc(5) == expected
  assert executed(db) == ("SELECT photosrc FROM article WHERE id=%s;", (5,))


def test_m1_get_photosrc_not_found_returns_tuple(db):
  """Not-found path: fetchone() None -> `return None, print(...)` -> the TUPLE (None, None), which is truthy."""
  db.cursor.fetchone.return_value = None

  assert queries.get_photosrc(5) == (None, None)


# ---------------------------------------------------------------- get_list_of_article_ids (CC 3)

def test_m1_get_list_of_article_ids_rows(db):
  """Found path (if + loop body): [(1,), (2,)] -> [1, 2]."""
  db.cursor.fetchall.return_value = [(1,), (2,)]

  assert queries.get_list_of_article_ids() == [1, 2]
  assert executed(db) == ("SELECT id FROM article",)


def test_m1_get_list_of_article_ids_empty_returns_tuple(db):
  """Empty path: no rows -> `return None, print(...)` -> (None, None), not []."""
  db.cursor.fetchall.return_value = []

  assert queries.get_list_of_article_ids() == (None, None)


# ---------------------------------------------------------------- M2: exact INSERT/UPDATE SQL, photosrc, type/id

POST_SQL = "INSERT INTO article (name, type, date, html, description, photosrc) VALUES (%s, %s, %s, %s, %s, %s)"
POST_NOIMAGE_SQL = "INSERT INTO article (name, type, date, html, description) VALUES (%s, %s, %s, %s, %s)"
UPDATE_SQL = "UPDATE article SET name=%s, type=%s, html=%s, description=%s, photosrc=%s WHERE id=%s;"
UPDATE_NOIMAGE_SQL = "UPDATE article SET name=%s, type=%s, html=%s, description=%s WHERE id=%s;"


def test_m2_post_article_sql_and_param_order(db):
  """post_article(header, type, date, content, description, photosrc) -> 6 params in that order."""
  queries.post_article("H", "info", NOW, "<p>C</p>", "D", "p.png")

  assert executed(db) == (POST_SQL, ("H", "info", NOW, "<p>C</p>", "D", "p.png"))


def test_m2_post_article_photosrc_none_inserts_null(db):
  """post_article(..., photosrc=None): the column is still listed and None is sent -> explicit NULL."""
  queries.post_article("H", "info", NOW, "<p>C</p>", "D", None)

  assert executed(db) == (POST_SQL, ("H", "info", NOW, "<p>C</p>", "D", None))


def test_m2_post_article_noimage_omits_photosrc_column(db):
  """post_article_noimage: photosrc is NOT in the INSERT at all (DB default applies), 5 params."""
  queries.post_article_noimage("H", "info", NOW, "<p>C</p>", "D")

  assert executed(db) == (POST_NOIMAGE_SQL, ("H", "info", NOW, "<p>C</p>", "D"))


@pytest.mark.parametrize("name", ["post_article", "post_article_noimage"])
def test_m2_post_returns_inserted_int_200(db, name):
  """Return value: ('Inserted', 200) with an INT 200 (update_*/delete_article return the STRING '200')."""
  result = call(name)

  assert result == ("Inserted", 200)
  assert type(result[1]) is int


def test_m2_update_article_sql_photosrc_before_id(db):
  """update_article(header, type, content, description, id, photosrc): id is 5th arg but LAST SQL param."""
  queries.update_article("H", "info", "<p>C</p>", "D", 5, "p.png")

  assert executed(db) == (UPDATE_SQL, ("H", "info", "<p>C</p>", "D", "p.png", 5))


def test_m2_update_article_photosrc_none_clears_photo(db):
  """update_article(..., photosrc=None) WRITES photosrc=NULL -> the stored photo is cleared."""
  queries.update_article("H", "info", "<p>C</p>", "D", 5, None)

  assert executed(db) == (UPDATE_SQL, ("H", "info", "<p>C</p>", "D", None, 5))


def test_m2_update_article_noimage_keeps_photo(db):
  """update_article_noimage never mentions photosrc -> the stored photo is kept
  (NOT equivalent to update_article(photosrc=None))."""
  queries.update_article_noimage("H", "info", "<p>C</p>", "D", 5)

  sql, params = executed(db)
  assert (sql, params) == (UPDATE_NOIMAGE_SQL, ("H", "info", "<p>C</p>", "D", 5))
  assert "photosrc" not in sql


@pytest.mark.parametrize("name, args, params", [
  ("post_article", ("H", "lawyer", NOW, "C", "D", None), ("H", "lawyer", NOW, "C", "D", None)),
  ("post_article_noimage", ("H", "lawyer", NOW, "C", "D"), ("H", "lawyer", NOW, "C", "D")),
  ("update_article", ("H", "lawyer", "C", "D", "5", None), ("H", "lawyer", "C", "D", None, "5")),
  ("update_article_noimage", ("H", "lawyer", "C", "D", "5"), ("H", "lawyer", "C", "D", "5")),
  ("get_article_info", ("5",), ("5",)),
  ("get_article_info_full", ("5",), ("5",)),
  ("get_photosrc", ("5",), ("5",)),
  ("delete_article", (5,), ("5",)),
])
def test_m2_type_and_id_passed_positionally_as_given(db, name, args, params):
  """type/id parameters: taken positionally and sent unchanged (a str id from the URL stays str);
  only delete_article casts id with str()."""
  db.cursor.fetchone.return_value = None

  getattr(queries, name)(*args)

  assert executed(db)[1] == params


def test_m2_get_article_info_full_keeps_id_and_type_as_given(db):
  """get_article_info_full(id): Article.id is the argument itself (str '5' from the route), type comes from the row."""
  db.cursor.fetchone.return_value = ("H", DATE, "C", "D", "lawyer", None)

  article = queries.get_article_info_full("5")

  assert (article.id, article.type, article.photosrc) == ("5", "lawyer", None)
