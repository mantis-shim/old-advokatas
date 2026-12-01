from flask_caching import Cache
from flask import current_app, flash, redirect, url_for
from . import get_db_connection
from .models import Article
from database.cache_instance import cache


def _fetchone(sql, params=None):
  with get_db_connection() as db, db.cursor() as cursor:
    cursor.execute(*((sql,) if params is None else (sql, params)))
    return cursor.fetchone()


def _fetchall(sql, params=None):
  with get_db_connection() as db, db.cursor() as cursor:
    cursor.execute(*((sql,) if params is None else (sql, params)))
    return cursor.fetchall()


def _execute_write(sql, params, error_msg=None):
  with get_db_connection() as db, db.cursor() as cursor:
    try:
      cursor.execute(sql, params)
      db.commit()
    except Exception:
      if error_msg is None:
        raise
      print(error_msg)
      return False
  cache.clear()
  return True

def check_lawyer_article_count():
  data = _fetchone("SELECT COUNT(id) FROM article WHERE type='lawyer';")
  count: int = data[0]
  print("LAWYER ARTICLE COUNT: ", data[0])
  return count


def post_article(header, type, date, content, description, photosrc):
  _execute_write("INSERT INTO article (name, type, date, html, description, photosrc) VALUES (%s, %s, %s, %s, %s, %s)", (header, type, date, content, description, photosrc))
  return "Inserted", 200


def post_article_noimage(header, type, date, content, description):
  _execute_write("INSERT INTO article (name, type, date, html, description) VALUES (%s, %s, %s, %s, %s)", (header, type, date, content, description))
  return "Inserted", 200


@cache.cached(timeout=600, key_prefix="latest_articles")
def get_latest_info_articles():
  rows = _fetchall("SELECT id, name, date, description,photosrc FROM article WHERE type = 'info' ORDER BY date DESC LIMIT 3")
  return [Article(id=row[0], header=row[1], date=row[2].strftime("%Y-%m-%d"), description=row[3], photosrc=row[4])
          for row in rows]


@cache.cached(timeout=600, key_prefix="all_articles")
def get_all_info_articles():
  rows = _fetchall("SELECT id, name, date, description, photosrc FROM article WHERE type='info' ORDER BY date DESC")
  return [Article(id=row[0], header=row[1], date=row[2].strftime("%Y-%m-%d"), description=row[3], photosrc=row[4])
          for row in rows]


@cache.cached(timeout=600, key_prefix="lawyer_articles")
def get_lawyer_articles():
  rows = _fetchall("SELECT id, name FROM article WHERE type='lawyer'")
  return [Article(id=row[0], header=row[1]) for row in rows]


@cache.memoize(timeout=600)
def get_article_info(id):
  data = _fetchone("SELECT name, date, html, description FROM article WHERE id=%s", (id,))
  if data:
    return Article(header=data[0], date=data[1].strftime("%Y-%m-%d"), content=data[2], description=data[3])
  return print("ERROR")


def get_article_info_full(id):
  data = _fetchone("SELECT name, date, html, description, type, photosrc FROM article WHERE id=%s;", (id,))
  if data:
    return Article(header=data[0], date=data[1].strftime("%Y-%m-%d"), content=data[2], description=data[3], type=data[4], id=id, photosrc=data[5])
  return print("ERROR RETRIEVING FULL ARTICLE INFO")


def update_article(header, type, content, description, id, photosrc):
  if not _execute_write("UPDATE article SET name=%s, type=%s, html=%s, description=%s, photosrc=%s WHERE id=%s;", (header, type, content, description, photosrc, id), "ERROR UPDATING ARTICLE"):
    return None
  print("ARTICLE SUCCESSFULLY UPDATED")
  return "Updated", "200"


def update_article_noimage(header, type, content, description, id):
  if not _execute_write("UPDATE article SET name=%s, type=%s, html=%s, description=%s WHERE id=%s;", (header, type, content, description, id), "ERROR UPDATING ARTICLE"):
    return None
  print("ARTICLE SUCCESSFULLY UPDATED")
  return "Updated", "200"


def delete_article(articleID):
  if not _execute_write("DELETE FROM article WHERE id=%s;", (str(articleID),), "ERROR DELETING ARTICLE"):
    return None
  print("ARTICLE SUCCESSFULLY DELETED")
  return "DELETED", "200"


def get_photosrc(id):
  data = _fetchone("SELECT photosrc FROM article WHERE id=%s;", (id,))
  if data:
    return data[0]
  return None, print("ERROR RETRIEVING FULL ARTICLE INFO")


def get_list_of_article_ids():
  rows = _fetchall("SELECT id FROM article")
  if rows:  # fetchall grazina tuple, reik konvertuoti i gryna id
    return [row[0] for row in rows]
  return None, print("ERROR RETRIEVING ARTICLE IDS")
