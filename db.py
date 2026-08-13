"""Gakuran database layer.

Mirrors the shape of TikTok's __UNIVERSAL_DATA_FOR_REHYDRATION__ payloads so
every page can hand the templates a real `itemStruct` / `userInfo` object.
"""
import os
import sqlite3
import time
from flask import g

DB_PATH = os.path.join(os.path.dirname(__file__), "gakuran.db")
SCHEMA = os.path.join(os.path.dirname(__file__), "schema.sql")


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_e=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    with open(SCHEMA, "r", encoding="utf-8") as f:
        db.executescript(f.read())
    db.commit()
    return db


# --------------------------------------------------------------------------
# Serializers: convert DB rows into the exact dict shapes tiktok.com embeds.
# --------------------------------------------------------------------------

def user_to_author(row, stats_row=None):
    """Return an `author` object matching itemStruct.author."""
    return {
        "id": row["id"],
        "uniqueId": row["uniqueId"],
        "nickname": row["nickname"],
        "avatarLarger": row["avatarLarger"],
        "avatarThumb": row["avatarThumb"],
        "signature": row["signature"],
        "verified": bool(row["verified"]),
        "secUid": row["secUid"],
        "region": row["region"],
        **({"stats": user_stats(stats_row)} if stats_row else {}),
    }


def user_stats(row):
    if row is None:
        return {}
    return {
        "followerCount": row["followerCount"],
        "followingCount": row["followingCount"],
        "heart": row["heartCount"],
        "heartCount": row["heartCount"],
        "videoCount": row["videoCount"],
        "diggCount": row["diggCount"],
    }


def user_info(row, stats_row):
    """Mirrors webapp.user-detail -> userInfo."""
    user = user_to_author(row)
    user.pop("stats", None)
    return {
        "user": user,
        "stats": user_stats(stats_row),
    }


def video_item_struct(v_row, a_row, a_stats, extras, challenge_rows):
    return {
        "id": v_row["id"],
        "desc": v_row["desc"],
        "createTime": v_row["createTime"],
        "video": {
            "id": v_row["id"],
            "duration": v_row["duration"],
            "ratio": v_row["ratio"],
            "cover": v_row["cover"],
            "originCover": v_row["originCover"],
            "dynamicCover": v_row["dynamicCover"],
            "playAddr": v_row["playAddr"],
            "downloadAddr": v_row["downloadAddr"],
            "width": v_row["width"],
            "height": v_row["height"],
        },
        "author": user_to_author(a_row, a_stats),
        "music": {
            "id": v_row["musicId"] or v_row["id"],
            "title": v_row["musicTitle"],
            "authorName": v_row["musicAuthor"] or a_row["nickname"],
            "playUrl": v_row["musicPlayUrl"],
            "original": bool(v_row["musicOriginal"]),
        },
        "stats": {
            "playCount": v_row["playCount"],
            "diggCount": v_row["diggCount"],
            "commentCount": v_row["commentCount"],
            "shareCount": v_row["shareCount"],
            "collectCount": v_row["collectCount"],
        },
        "authorStats": user_stats(a_stats),
        "textExtra": extras,
        "challenges": [
            {"id": c["id"], "title": c["title"], "desc": c["desc"]}
            for c in challenge_rows
        ],
    }


# --------------------------------------------------------------------------
# Query helpers
# --------------------------------------------------------------------------

def _extras_for(db, video_id):
    return [
        dict(r)
        for r in db.execute(
            "SELECT * FROM video_text_extra WHERE videoId=? ORDER BY id",
            (video_id,),
        ).fetchall()
    ]


def _challenges_for(db, extra_rows):
    ids = [e["hashtagId"] for e in extra_rows if e["hashtagId"]]
    if not ids:
        return []
    q = ",".join("?" * len(ids))
    return db.execute(
        f"SELECT * FROM challenge WHERE id IN ({q})", ids
    ).fetchall()


def get_user(db, handle):
    return db.execute(
        "SELECT * FROM user WHERE uniqueId=?", (handle,)
    ).fetchone()


def get_user_stats(db, user_id):
    return db.execute(
        "SELECT * FROM user_stats WHERE userId=?", (user_id,)
    ).fetchone()


def get_video(db, video_id):
    v = db.execute("SELECT * FROM video WHERE id=?", (video_id,)).fetchone()
    if not v:
        return None
    a = db.execute(
        "SELECT * FROM user WHERE id=?", (v["authorId"],)
    ).fetchone()
    a_stats = get_user_stats(db, a["id"])
    extras = _extras_for(db, v["id"])
    challenges = _challenges_for(db, extras)
    return video_item_struct(v, a, a_stats, extras, challenges)


def list_videos(db, limit=30, offset=0, author_id=None, hashtag_title=None):
    sql = "SELECT * FROM video"
    params = []
    joins = ""
    if hashtag_title:
        joins = (
            " JOIN video_text_extra te ON te.videoId=video.id"
            " JOIN challenge c ON c.id=te.hashtagId"
        )
        sql += joins + " WHERE c.title=?"
        params.append(hashtag_title)
    if author_id:
        sql += (" WHERE " if not hashtag_title else " AND ") + "authorId=?"
        params.append(author_id)
    sql += " ORDER BY createTime DESC LIMIT ? OFFSET ?"
    params += [limit, offset]
    rows = db.execute(sql, params).fetchall()
    return [get_video(db, r["id"]) for r in rows]


def feed_videos(db, limit=15):
    """FYP: newest first (a stand-in for the algorithm)."""
    return list_videos(db, limit=limit)


def following_videos(db, viewer_id, limit=15):
    rows = db.execute(
        """
        SELECT v.* FROM video v
        WHERE v.authorId IN (
            SELECT followeeId FROM follow WHERE followerId=?
        ) OR v.authorId=?
        ORDER BY v.createTime DESC LIMIT ?
        """,
        (viewer_id, viewer_id, limit),
    ).fetchall()
    return [get_video(db, r["id"]) for r in rows]


def get_challenge(db, title):
    return db.execute(
        "SELECT * FROM challenge WHERE title=?", (title,)
    ).fetchone()


def list_challenges(db, limit=20):
    return db.execute(
        "SELECT * FROM challenge ORDER BY viewCount DESC LIMIT ?", (limit,)
    ).fetchall()


def list_comments(db, video_id, limit=50):
    rows = db.execute(
        """
        SELECT c.*, u.uniqueId, u.nickname, u.avatarLarger, u.avatarThumb, u.verified
        FROM comment c JOIN user u ON u.id=c.userId
        WHERE c.videoId=? ORDER BY c.diggCount DESC, c.createTime DESC LIMIT ?
        """,
        (video_id, limit),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["user"] = {
            "id": d.pop("userId"),
            "uniqueId": d.pop("uniqueId"),
            "nickname": d.pop("nickname"),
            "avatarLarger": d.pop("avatarLarger"),
            "avatarThumb": d.pop("avatarThumb"),
            "verified": bool(d.pop("verified")),
        }
        out.append(d)
    return out


def search(db, q):
    like = f"%{q}%"
    videos = [
        get_video(db, r["id"])
        for r in db.execute(
            "SELECT id FROM video WHERE desc LIKE ? ORDER BY playCount DESC LIMIT 30",
            (like,),
        ).fetchall()
    ]
    users = [
        dict(r)
        for r in db.execute(
            "SELECT * FROM user WHERE uniqueId LIKE ? OR nickname LIKE ? LIMIT 20",
            (like, like),
        ).fetchall()
    ]
    challenges = [
        dict(r)
        for r in db.execute(
            "SELECT * FROM challenge WHERE title LIKE ? LIMIT 20", (like,)
        ).fetchall()
    ]
    return {"videos": videos, "users": users, "challenges": challenges}
