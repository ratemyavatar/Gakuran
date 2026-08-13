"""Gakuran database layer.

Mirrors the shape of TikTok's __UNIVERSAL_DATA_FOR_REHYDRATION__ payloads so
every page can hand the templates a real `itemStruct` / `userInfo` object.
"""
import json
import os
import sqlite3
import time
import uuid
from flask import g, session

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


# --------------------------------------------------------------------------
# Write helpers (setup + upload)
# --------------------------------------------------------------------------

def count_users(db):
    return db.execute("SELECT COUNT(*) AS c FROM user").fetchone()["c"]


def get_current_user(db):
    uid = session.get("uid")
    if not uid:
        return None
    return db.execute("SELECT * FROM user WHERE id=?", (uid,)).fetchone()


def _new_id(prefix="671"):
    """19-digit snowflake-style id, matching TikTok id formatting."""
    ts = int(time.time())
    tail = uuid.uuid4().int % 10_000_000_000  # 10 digits
    raw = f"{ts}{tail:010d}"
    return (prefix + raw)[:19]


def create_user(db, unique_id, nickname, signature, avatar_color="#fe2c55"):
    uid = _new_id("671")
    # generate an initials avatar svg
    initials = "".join([p[0] for p in (nickname or unique_id).split()[:2]]).upper()
    avatar_path = _write_avatar_svg(uid, initials, avatar_color)
    db.execute(
        """INSERT INTO user
           (id, uniqueId, nickname, signature, avatarLarger, avatarThumb,
            verified, privateAccount, region, secUid, createdAt)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (
            uid, unique_id.strip().lstrip("@"), nickname, signature,
            avatar_path, avatar_path, 0, 0, "US",
            f"MS4wLjABAAAA{uuid.uuid4().hex[:24]}", int(time.time()),
        ),
    )
    db.execute(
        "INSERT INTO user_stats (userId) VALUES (?)", (uid,)
    )
    db.commit()
    return uid


def create_video(db, author_id, desc, cover_path, play_path, duration,
                 width=720, height=1280, hashtags=None):
    vid = _new_id("72")
    author = db.execute(
        "SELECT nickname FROM user WHERE id=?", (author_id,)
    ).fetchone()
    now = int(time.time())
    db.execute(
        """INSERT INTO video
           (id, authorId, desc, createTime, duration, ratio, cover,
            originCover, dynamicCover, playAddr, downloadAddr, width, height,
            musicId, musicTitle, musicAuthor, musicPlayUrl, musicOriginal,
            playCount, diggCount, commentCount, shareCount, collectCount)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            vid, author_id, desc, now, duration, f"{width}p", cover_path,
            cover_path, cover_path, play_path, play_path, width, height,
            f"music_{vid}", f"original sound - {author['nickname']}",
            author["nickname"], "", 1,
            0, 0, 0, 0, 0,
        ),
    )
    # parse hashtags from the caption
    tags = hashtags or [
        t.lstrip("#") for t in (desc or "").split() if t.startswith("#")
    ]
    pos = 0
    for tag in tags:
        clean = tag.strip().lstrip("#").lower()
        if not clean:
            continue
        row = db.execute(
            "SELECT id FROM challenge WHERE title=?", (clean,)
        ).fetchone()
        if not row:
            cid = _new_id("700")
            db.execute(
                "INSERT INTO challenge (id, title, desc) VALUES (?,?,?)",
                (cid, clean, ""),
            )
        else:
            cid = row["id"]
        token = f"#{clean}"
        start = desc.lower().find(token, pos)
        if start < 0:
            start = pos
        pos = start + len(token)
        db.execute(
            """INSERT INTO video_text_extra
               (videoId, hashtagId, hashtagName, start, end, type)
               VALUES (?,?,?,?,?,?)""",
            (vid, cid, clean, start, start + len(token), "HASHTAG"),
        )
    # refresh challenge videoCount + user stats
    db.execute(
        """UPDATE challenge SET videoCount =
              (SELECT COUNT(DISTINCT videoId) FROM video_text_extra te
               WHERE te.hashtagId = challenge.id)"""
    )
    db.execute(
        """UPDATE user_stats SET videoCount =
              (SELECT COUNT(*) FROM video WHERE video.authorId=user_stats.userId),
            heartCount =
              (SELECT COALESCE(SUM(diggCount),0) FROM video
               WHERE video.authorId=user_stats.userId)"""
    )
    db.commit()
    return vid


def increment_count(db, table, col, row_id, amount=1):
    db.execute(
        f"UPDATE {table} SET {col} = {col} + ? WHERE id=?", (amount, row_id)
    )
    db.commit()


# --------------------------------------------------------------------------
# Local media helpers (generated avatars / poster fallbacks)
# --------------------------------------------------------------------------

_MEDIA_DIR = os.path.join(os.path.dirname(__file__), "static", "media")
os.makedirs(_MEDIA_DIR, exist_ok=True)


def _write_avatar_svg(uid, initials, color):
    path = os.path.join(_MEDIA_DIR, f"avatar_{uid}.svg")
    with open(path, "w", encoding="utf-8") as f:
        f.write(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="300" height="300" '
            f'viewBox="0 0 300 300"><rect width="300" height="300" fill="{color}"/>'
            f'<text x="50%" y="50%" fill="white" font-family="Arial,Helvetica,sans-serif" '
            f'font-size="130" font-weight="bold" text-anchor="middle" '
            f'dominant-baseline="central">{initials[:2]}</text></svg>'
        )
    return f"/static/media/avatar_{uid}.svg"


def save_upload(file_storage, kind="video"):
    """Persist an uploaded Werkzeug file to /static/media. Returns URL path."""
    ext = os.path.splitext(file_storage.filename or "")[1].lower() or ""
    if kind == "image" and not ext:
        ext = ".jpg"
    if kind == "video" and not ext:
        ext = ".mp4"
    name = f"{kind}_{uuid.uuid4().hex}{ext}"
    dest = os.path.join(_MEDIA_DIR, name)
    file_storage.save(dest)
    return f"/static/media/{name}"


def generate_poster_svg(video_id, label="Gakuran"):
    """Fallback poster (when user doesn't upload a cover image)."""
    path = os.path.join(_MEDIA_DIR, f"poster_{video_id}.svg")
    with open(path, "w", encoding="utf-8") as f:
        f.write(
            '<svg xmlns="http://www.w3.org/2000/svg" width="720" height="1280" '
            'viewBox="0 0 720 1280"><defs><linearGradient id="g" x1="0" y1="0" '
            'x2="1" y2="1"><stop offset="0" stop-color="#fe2c55"/>'
            '<stop offset="1" stop-color="#25f4ee"/></linearGradient></defs>'
            f'<rect width="720" height="1280" fill="url(#g)"/>'
            f'<text x="50%" y="50%" fill="white" font-family="Arial" '
            f'font-size="64" font-weight="bold" text-anchor="middle">{label}</text>'
            '</svg>'
        )
    return f"/static/media/poster_{video_id}.svg"
