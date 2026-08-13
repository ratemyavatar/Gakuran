"""Gakuran — a 1:1 structural replica of TikTok's web client.

Every route renders the real tiktok.com page layout (data-e2e attributes,
class-name shapes, __UNIVERSAL_DATA_FOR_REHYDRATION__ script payload) but is
backed entirely by our own SQLite database.
"""
import json
import math
import time

from flask import (
    Flask, abort, g, redirect, render_template, request, url_for
)

import db as store

app = Flask(__name__, static_folder="static", template_folder="templates")
app.teardown_appcontext(store.close_db)

VIEWER_ID = "6710000000000000001"  # act as the official account


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def rehydration(payload):
    """Exact format tiktok.com ships in its bootstrap script."""
    return json.dumps(
        {"__DEFAULT_SCOPE__": payload}, separators=(",", ":"), ensure_ascii=False
    )


def format_count(n):
    """Match TikTok's compact number formatting (1.2M, 34.5K)."""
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
    viewer = conn.execute(
        "SELECT * FROM user WHERE id=?", (VIEWER_ID,)
    ).fetchone()
    trends = [
        dict(r) for r in conn.execute(
            "SELECT title, viewCount FROM challenge ORDER BY viewCount DESC LIMIT 6"
        ).fetchall()
    ]
    suggested = [
        dict(r)
        for r in conn.execute(
            "SELECT u.*, s.followerCount FROM user u "
            "JOIN user_stats s ON s.userId=u.id WHERE u.id != ? "
            "ORDER BY s.followerCount DESC LIMIT 5",
            (VIEWER_ID,),
        ).fetchall()
    ]
    return {"viewer": dict(viewer) if viewer else None, "trends": trends,
            "suggested": suggested}


def base_ctx(**extra):
    ctx = common_context()
    ctx.update(extra)
    return ctx


def render_caption(desc, extras):
    """Turn a caption + textExtra into HTML with hashtag/mention links.

    Mirrors how tiktok.com splits desc via the textExtra offsets.
    """
    if not desc:
        return ""
    pieces = []
    cursor = 0
    for ex in sorted(extras, key=lambda e: e.get("start", 0)):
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
                f'<a class="gakuran-mention" '
                f'href="/@{ex["userId"]}">{token}</a>'
            )
        else:
            pieces.append(token)
        cursor = end
    if cursor < len(desc):
        pieces.append(desc[cursor:])
    return "".join(pieces)


app.jinja_env.filters["caption"] = lambda d, e: render_caption(d or "", e or [])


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
    conn = store.get_db()
    videos = store.following_videos(conn, VIEWER_ID)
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
    liked = videos[: max(0, len(videos) // 2)]  # demo "liked" tab
    payload = rehydration({"webapp.user-detail": info})
    return render_template(
        "profile.html",
        **base_ctx(profile_user=dict(user_row), stats=dict(stats),
                   info=info, videos=videos, liked=liked,
                   active_tab="posts", page_title=f"{user_row['nickname']} (@{handle}) | Gakuran",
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
    # sibling feed for the side-scroll column
    related = store.feed_videos(conn, limit=20)
    payload = rehydration({
        "webapp.video-detail": {"itemInfo": {"itemStruct": item}},
    })
    return render_template(
        "video.html",
        **base_ctx(item=item, comments=comments, related=related,
                   page_title=f"{item['author']['nickname']} on Gakuran: \"{item['desc'][:60]}\"",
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
                   page_title=f"{q} | Search | Gakuran" if q else "Search | Gakuran",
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
    # Discover pages are SEO collections around a phrase; map slug -> search.
    phrase = slug.replace("-", " ")
    results = store.search(conn, phrase)
    payload = rehydration({"webapp.discover": {"keyword": phrase}})
    return render_template(
        "discover.html",
        **base_ctx(slug=slug, phrase=phrase, results=results,
                   page_title=f"Discover videos related to '{phrase}' | Gakuran",
                   rehydration=payload),
    )


# --------------------------------------------------------------------------
# Live
# --------------------------------------------------------------------------

@app.route("/live")
def live():
    conn = store.get_db()
    # pick a few users as "live" using their latest video as the cover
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
# Upload, inbox, messages (UI shells — exact real-estate, no private data)
# --------------------------------------------------------------------------

@app.route("/upload")
def upload():
    return render_template(
        "upload.html",
        **base_ctx(page_title="Upload | Gakuran",
                   rehydration=rehydration({"webapp.upload": {}})),
    )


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
# JSON + oEmbed parity endpoints (so the replica responds like tiktok.com)
# --------------------------------------------------------------------------

@app.route("/oembed")
def oembed():
    """Mirrors https://www.tiktok.com/oembed?url=..."""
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
    """Mirrors the real /api/post/item_list XHR used for infinite scroll."""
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
