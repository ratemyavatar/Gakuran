"""Gakuran — a 1:1 structural replica of TikTok's web client.

Every route renders the real tiktok.com page layout (data-e2e attributes,
class-name shapes, __UNIVERSAL_DATA_FOR_REHYDRATION__ script payload) but is
backed entirely by our own SQLite database.
"""
import json
import os
import secrets
import time

from flask import (
    Flask, abort, g, redirect, render_template, request, session, url_for
)

import db as store

app = Flask(__name__, static_folder="static", template_folder="templates")
app.secret_key = os.environ.get("GAKURAN_SECRET", secrets.token_hex(32))
app.config["MAX_CONTENT_LENGTH"] = 256 * 1024 * 1024  # 256 MB uploads
app.teardown_appcontext(store.close_db)


# --------------------------------------------------------------------------
# Request hooks
# --------------------------------------------------------------------------

@app.before_request
def _ensure_db():
    conn = store.get_db()
    user_count = store.count_users(conn)
    g.user_count = user_count
    g.viewer = store.get_current_user(conn)
    # First-run gate: no users exist yet -> force setup
    if user_count == 0 and request.endpoint not in ("setup", "static"):
        return redirect(url_for("setup"))


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def rehydration(payload):
    """Exact format tiktok.com ships in its bootstrap script."""
    return json.dumps(
        {"__DEFAULT_SCOPE__": payload}, separators=(",", ":"), ensure_ascii=False
    )


def format_count(n):
    try:
        n = int(n)
    except (TypeError, ValueError):
        return "0"
    if n < 1000:
        return str(n)
    if n < 1_000_000:
        return f"{n/1000:.1f}".rstrip("0").rstrip(".") + "K"
    if n < 1_000_000_000:
        return f"{n/1_000_000:.1f}".rstrip("0").rstrip(".") + "M"
    return f"{n/1_000_000_000:.1f}".rstrip("0").rstrip(".") + "B"


app.jinja_env.filters["tt_count"] = format_count


def time_ago(ts):
    diff = int(time.time()) - int(ts)
    if diff < 60:
        return f"{diff}s ago"
    if diff < 3600:
        return f"{diff//60}m ago"
    if diff < 86400:
        return f"{diff//3600}h ago"
    if diff < 604800:
        return f"{diff//86400}d ago"
    return f"{diff//604800}w ago"


app.jinja_env.filters["time_ago"] = time_ago


def common_context():
    conn = store.get_db()
    viewer = g.viewer
    suggested = []
    trends = []
    if g.user_count > 0:
        trends = [
            dict(r) for r in conn.execute(
                "SELECT title, viewCount FROM challenge "
                "WHERE videoCount > 0 ORDER BY viewCount DESC LIMIT 6"
            ).fetchall()
        ]
        if viewer:
            suggested = [
                dict(r) for r in conn.execute(
                    "SELECT u.*, s.followerCount FROM user u "
                    "JOIN user_stats s ON s.userId=u.id WHERE u.id != ? "
                    "ORDER BY s.followerCount DESC LIMIT 5",
                    (viewer["id"],),
                ).fetchall()
            ]
        else:
            suggested = [
                dict(r) for r in conn.execute(
                    "SELECT u.*, s.followerCount FROM user u "
                    "JOIN user_stats s ON s.userId=u.id "
                    "ORDER BY s.followerCount DESC LIMIT 5"
                ).fetchall()
            ]
    return {"viewer": dict(viewer) if viewer else None,
            "trends": trends, "suggested": suggested,
            "needs_setup": g.user_count == 0}


def base_ctx(**extra):
    ctx = common_context()
    ctx.update(extra)
    return ctx


def render_caption(desc, extras):
    if not desc:
        return ""
    pieces = []
    cursor = 0
    for ex in sorted(extras or [], key=lambda e: e.get("start", 0)):
        start, end = ex.get("start", 0), ex.get("end", 0)
        if start > cursor:
            pieces.append(desc[cursor:start])
        token = desc[start:end]
        if ex.get("hashtagName"):
            pieces.append(
                f'<a data-e2e="search-common-link" class="gakuran-hashtag" '
                f'href="/tag/{ex["hashtagName"]}">{token}</a>'
            )
        elif ex.get("userId"):
            pieces.append(
                f'<a class="gakuran-mention" href="/@{ex["userId"]}">{token}</a>'
            )
        else:
            pieces.append(token)
        cursor = end
    if cursor < len(desc):
        pieces.append(desc[cursor:])
    return "".join(pieces)


app.jinja_env.filters["caption"] = lambda d, e: render_caption(d or "", e or [])


# --------------------------------------------------------------------------
# First-run account setup
# --------------------------------------------------------------------------

@app.route("/setup", methods=["GET", "POST"])
def setup():
    conn = store.get_db()
    if store.count_users(conn) > 0:
        return redirect(url_for("fyp"))
    if request.method == "POST":
        handle = (request.form.get("handle") or "").strip().lstrip("@")
        nickname = (request.form.get("nickname") or handle).strip()
        signature = (request.form.get("signature") or "").strip()
        color = request.form.get("color", "#fe2c55")
        if not handle or not handle.replace("_", "").isalnum():
            return render_template("setup.html",
                                   error="Use letters, numbers, and underscores only.",
                                   page_title="Set up Gakuran")
        existing = conn.execute(
            "SELECT id FROM user WHERE uniqueId=?", (handle,)
        ).fetchone()
        if existing:
            return render_template("setup.html", error="That username is taken.",
                                   page_title="Set up Gakuran")
        uid = store.create_user(conn, handle, nickname, signature, color)
        session["uid"] = uid
        return redirect(url_for("fyp"))
    return render_template("setup.html", page_title="Set up Gakuran",
                           rehydration=rehydration({"webapp.setup": {}}))


# --------------------------------------------------------------------------
# Auth (login / logout) — simple, no passwords (local single-user-ish app)
# --------------------------------------------------------------------------

@app.route("/login", methods=["GET", "POST"])
def login():
    conn = store.get_db()
    if g.user_count == 0:
        return redirect(url_for("setup"))
    error = None
    if request.method == "POST":
        handle = (request.form.get("handle") or "").strip().lstrip("@")
        row = conn.execute(
            "SELECT * FROM user WHERE uniqueId=?", (handle,)
        ).fetchone()
        if row:
            session["uid"] = row["id"]
            return redirect(url_for("fyp"))
        error = "No account with that username."
    users = [dict(r) for r in conn.execute(
        "SELECT uniqueId, nickname, avatarLarger FROM user ORDER BY createdAt LIMIT 12"
    ).fetchall()]
    return render_template("login.html", users=users, error=error,
                           page_title="Log in | Gakuran",
                           rehydration=rehydration({"webapp.login": {}}))


@app.route("/logout")
def logout():
    session.pop("uid", None)
    return redirect(url_for("fyp"))


# --------------------------------------------------------------------------
# Home / For You (FYP) and Following
# --------------------------------------------------------------------------

@app.route("/")
@app.route("/foryou")
def fyp():
    conn = store.get_db()
    videos = store.feed_videos(conn)
    payload = rehydration({"webapp.fyp": videos})
    return render_template(
        "feed.html",
        **base_ctx(videos=videos, active_tab="foryou",
                   page_title="For You | Gakuran",
                   rehydration=payload, feed_scope="webapp.fyp"),
    )


@app.route("/following")
def following():
    if not g.viewer:
        return redirect(url_for("login", next=request.path))
    conn = store.get_db()
    videos = store.following_videos(conn, g.viewer["id"])
    payload = rehydration({"webapp.following": videos})
    return render_template(
        "feed.html",
        **base_ctx(videos=videos, active_tab="following",
                   page_title="Following | Gakuran",
                   rehydration=payload, feed_scope="webapp.following"),
    )


# --------------------------------------------------------------------------
# Profile
# --------------------------------------------------------------------------

@app.route("/@<handle>")
def profile(handle):
    conn = store.get_db()
    user_row = store.get_user(conn, handle)
    if not user_row:
        abort(404)
    stats = store.get_user_stats(conn, user_row["id"])
    info = store.user_info(user_row, stats)
    videos = store.list_videos(conn, author_id=user_row["id"])
    payload = rehydration({"webapp.user-detail": info})
    return render_template(
        "profile.html",
        **base_ctx(profile_user=dict(user_row), stats=dict(stats),
                   info=info, videos=videos,
                   page_title=f"{user_row['nickname']} (@{handle}) | Gakuran",
                   rehydration=payload),
    )


# --------------------------------------------------------------------------
# Video / watch page
# --------------------------------------------------------------------------

@app.route("/@<handle>/video/<video_id>")
def video(handle, video_id):
    conn = store.get_db()
    item = store.get_video(conn, video_id)
    if not item or item["author"]["uniqueId"] != handle:
        abort(404)
    comments = store.list_comments(conn, video_id)
    related = store.feed_videos(conn, limit=20)
    payload = rehydration({
        "webapp.video-detail": {"itemInfo": {"itemStruct": item}},
    })
    return render_template(
        "video.html",
        **base_ctx(item=item, comments=comments, related=related,
                   page_title=f"{item['author']['nickname']} on Gakuran",
                   rehydration=payload),
    )


# --------------------------------------------------------------------------
# Hashtag / challenge
# --------------------------------------------------------------------------

@app.route("/tag/<title>")
def hashtag(title):
    conn = store.get_db()
    ch = store.get_challenge(conn, title)
    if not ch:
        abort(404)
    videos = store.list_videos(conn, hashtag_title=title)
    payload = rehydration({"webapp.challenge": dict(ch)})
    return render_template(
        "hashtag.html",
        **base_ctx(challenge=dict(ch), videos=videos,
                   page_title=f"#{title} | Gakuran",
                   rehydration=payload),
    )


# --------------------------------------------------------------------------
# Search
# --------------------------------------------------------------------------

@app.route("/search")
def search():
    q = request.args.get("q", "").strip()
    conn = store.get_db()
    tab = request.args.get("t", "top")
    results = store.search(conn, q) if q else {"videos": [], "users": [], "challenges": []}
    payload = rehydration({"webapp.search": {"keyword": q, "tab": tab}})
    return render_template(
        "search.html",
        **base_ctx(query=q, tab=tab, results=results,
                   page_title=f"{q} | Search" if q else "Search | Gakuran",
                   rehydration=payload),
    )


# --------------------------------------------------------------------------
# Explore / Discover
# --------------------------------------------------------------------------

@app.route("/explore")
def explore():
    conn = store.get_db()
    videos = store.feed_videos(conn, limit=24)
    trending = store.list_challenges(conn)
    payload = rehydration({"webapp.explore": {"items": videos}})
    return render_template(
        "explore.html",
        **base_ctx(videos=videos, trending=[dict(c) for c in trending],
                   page_title="Explore | Gakuran", rehydration=payload),
    )


@app.route("/discover")
def discover_redirect():
    return redirect(url_for("explore"))


@app.route("/discover/<slug>")
def discover(slug):
    conn = store.get_db()
    phrase = slug.replace("-", " ")
    results = store.search(conn, phrase)
    payload = rehydration({"webapp.discover": {"keyword": phrase}})
    return render_template(
        "discover.html",
        **base_ctx(slug=slug, phrase=phrase, results=results,
                   page_title=f"Discover videos related to '{phrase}'",
                   rehydration=payload),
    )


# --------------------------------------------------------------------------
# Live
# --------------------------------------------------------------------------

@app.route("/live")
def live():
    conn = store.get_db()
    hosts = [
        dict(r) for r in conn.execute(
            "SELECT u.*, (SELECT cover FROM video v WHERE v.authorId=u.id "
            "ORDER BY createTime DESC LIMIT 1) AS cover FROM user u "
            "ORDER BY RANDOM() LIMIT 8"
        ).fetchall()
    ]
    payload = rehydration({"webapp.live": {"rooms": hosts}})
    return render_template(
        "live.html",
        **base_ctx(hosts=hosts, page_title="LIVE | Gakuran",
                   rehydration=payload),
    )


@app.route("/@<handle>/live")
def user_live(handle):
    conn = store.get_db()
    user_row = store.get_user(conn, handle)
    if not user_row:
        abort(404)
    v = conn.execute(
        "SELECT cover FROM video WHERE authorId=? ORDER BY createTime DESC LIMIT 1",
        (user_row["id"],),
    ).fetchone()
    payload = rehydration({
        "webapp.live-room": {"ownerUserId": user_row["id"],
                             "cover": v["cover"] if v else None}
    })
    return render_template(
        "live_room.html",
        **base_ctx(host=dict(user_row), cover=v["cover"] if v else None,
                   page_title=f"{user_row['nickname']} is LIVE | Gakuran",
                   rehydration=payload),
    )


# --------------------------------------------------------------------------
# Upload (writes to our own database)
# --------------------------------------------------------------------------

@app.route("/upload", methods=["GET", "POST"])
def upload():
    if not g.viewer:
        return redirect(url_for("login", next=request.path))
    if request.method == "POST":
        conn = store.get_db()
        caption = (request.form.get("caption") or "").strip()
        video_file = request.files.get("video")
        cover_file = request.files.get("cover")
        if not video_file or not video_file.filename:
            return render_template("upload.html",
                                   error="Please choose a video file.",
                                   page_title="Upload | Gakuran",
                                   rehydration=rehydration({"webapp.upload": {}}))
        play_url = store.save_upload(video_file, "video")
        # cover: uploaded image, otherwise a generated SVG poster
        if cover_file and cover_file.filename:
            cover_url = store.save_upload(cover_file, "image")
        else:
            cover_url = store.generate_poster_svg(
                play_url.split("/")[-1].rsplit(".", 1)[0]
            )
        duration = int(request.form.get("duration") or 15)
        vid = store.create_video(
            conn, g.viewer["id"], caption, cover_url, play_url, duration
        )
        return redirect(url_for(
            "video", handle=g.viewer["uniqueId"], video_id=vid
        ))
    return render_template(
        "upload.html",
        **base_ctx(page_title="Upload | Gakuran",
                   rehydration=rehydration({"webapp.upload": {}})),
    )


# --------------------------------------------------------------------------
# Interactions (like / save / follow / comment) — write to our own DB
# --------------------------------------------------------------------------

@app.route("/api/like/<video_id>", methods=["POST"])
def api_like(video_id):
    conn = store.get_db()
    row = conn.execute("SELECT id FROM video WHERE id=?", (video_id,)).fetchone()
    if not row:
        return {"ok": False, "error": "not found"}, 404
    store.increment_count(conn, "video", "diggCount", video_id)
    n = conn.execute("SELECT diggCount FROM video WHERE id=?", (video_id,)).fetchone()
    return {"ok": True, "count": n["diggCount"]}


@app.route("/api/save/<video_id>", methods=["POST"])
def api_save(video_id):
    conn = store.get_db()
    row = conn.execute("SELECT id FROM video WHERE id=?", (video_id,)).fetchone()
    if not row:
        return {"ok": False}, 404
    store.increment_count(conn, "video", "collectCount", video_id)
    n = conn.execute("SELECT collectCount FROM video WHERE id=?", (video_id,)).fetchone()
    return {"ok": True, "count": n["collectCount"]}


@app.route("/api/follow/<user_id>", methods=["POST"])
def api_follow(user_id):
    if not g.viewer:
        return {"ok": False, "error": "login required"}, 401
    conn = store.get_db()
    exists = conn.execute(
        "SELECT 1 FROM follow WHERE followerId=? AND followeeId=?",
        (g.viewer["id"], user_id),
    ).fetchone()
    if exists:
        conn.execute("DELETE FROM follow WHERE followerId=? AND followeeId=?",
                     (g.viewer["id"], user_id))
        conn.execute("UPDATE user_stats SET followerCount = followerCount - 1 WHERE userId=?",
                     (user_id,))
        following = False
    else:
        conn.execute("INSERT INTO follow (followerId, followeeId, createdAt) VALUES (?,?,?)",
                     (g.viewer["id"], user_id, int(time.time())))
        conn.execute("UPDATE user_stats SET followerCount = followerCount + 1 WHERE userId=?",
                     (user_id,))
        following = True
    conn.commit()
    return {"ok": True, "following": following}


@app.route("/api/comment/<video_id>", methods=["POST"])
def api_comment(video_id):
    if not g.viewer:
        return {"ok": False, "error": "login required"}, 401
    text = (request.form.get("text") or "").strip()
    if not text:
        return {"ok": False, "error": "empty"}, 400
    conn = store.get_db()
    import uuid as _uuid
    cid = "comment_" + _uuid.uuid4().hex[:16]
    conn.execute(
        "INSERT INTO comment (id, videoId, userId, text, createTime, diggCount, replyCount) "
        "VALUES (?,?,?,?,?,0,0)",
        (cid, video_id, g.viewer["id"], text, int(time.time())),
    )
    store.increment_count(conn, "video", "commentCount", video_id)
    conn.commit()
    return {
        "ok": True,
        "comment": {
            "id": cid, "text": text,
            "user": {"uniqueId": g.viewer["uniqueId"],
                     "nickname": g.viewer["nickname"],
                     "avatarLarger": g.viewer["avatarLarger"]},
            "createTime": int(time.time()),
        },
    }


# --------------------------------------------------------------------------
# Inbox / messages (shells)
# --------------------------------------------------------------------------

@app.route("/inbox")
def inbox():
    return render_template(
        "inbox.html",
        **base_ctx(page_title="Inbox | Gakuran",
                   rehydration=rehydration({"webapp.inbox": {}})),
    )


@app.route("/messages")
def messages():
    return render_template(
        "messages.html",
        **base_ctx(page_title="Messages | Gakuran",
                   rehydration=rehydration({"webapp.messages": {}})),
    )


# --------------------------------------------------------------------------
# JSON + oEmbed parity endpoints
# --------------------------------------------------------------------------

@app.route("/oembed")
def oembed():
    url = request.args.get("url", "")
    video_id = url.rstrip("/").split("/")[-1] if url else ""
    conn = store.get_db()
    item = store.get_video(conn, video_id)
    if not item:
        return {"error": "video not found"}, 404
    embed_url = url_for("video", handle=item["author"]["uniqueId"],
                        video_id=item["id"], _external=True)
    return {
        "version": "1.0",
        "type": "video",
        "title": item["desc"],
        "author_url": url_for("profile", handle=item["author"]["uniqueId"],
                              _external=True),
        "author_name": item["author"]["nickname"],
        "html": render_template("_oembed.html", item=item, embed_url=embed_url),
        "thumbnail_url": item["video"]["cover"],
        "width": 325,
        "height": 739,
    }


@app.route("/embed/v2/<video_id>")
@app.route("/embed/v3/<video_id>")
def embed(video_id):
    conn = store.get_db()
    item = store.get_video(conn, video_id)
    if not item:
        abort(404)
    return render_template("embed.html", item=item)


@app.route("/api/post/item_list/")
def api_item_list():
    conn = store.get_db()
    sec_uid = request.args.get("secUid", "")
    count = int(request.args.get("count", "30"))
    cursor = int(request.args.get("cursor", "0"))
    user_row = conn.execute(
        "SELECT * FROM user WHERE secUid=?", (sec_uid,)
    ).fetchone()
    if not user_row:
        return {"statusCode": 0, "itemList": [], "hasMore": False, "cursor": cursor}
    total = conn.execute(
        "SELECT COUNT(*) AS c FROM video WHERE authorId=?", (user_row["id"],)
    ).fetchone()["c"]
    rows = conn.execute(
        "SELECT id FROM video WHERE authorId=? ORDER BY createTime DESC LIMIT ? OFFSET ?",
        (user_row["id"], count, cursor),
    ).fetchall()
    items = [store.get_video(conn, r["id"]) for r in rows]
    next_cursor = cursor + count
    return {
        "statusCode": 0,
        "itemList": items,
        "hasMore": next_cursor < total,
        "cursor": next_cursor,
    }


@app.errorhandler(404)
def not_found(_e):
    return render_template(
        "404.html", **base_ctx(page_title="Page Not Found | Gakuran",
                               rehydration=rehydration({}))
    ), 404


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
