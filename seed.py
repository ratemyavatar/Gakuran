"""Populate gakuran.db with our own users, videos, comments, and hashtags.

No data is fetched from tiktok.com -- all content is original. The SHAPE of
every row matches what real TikTok pages embed so the replica is 1:1 at the
HTML/JSON level.
"""
import os
import random
import sqlite3
import time

from db import DB_PATH, SCHEMA, init_db

random.seed(7319)

# ---- media: we generate our own SVG posters so no external assets needed --
AVATAR_COLORS = [
    "#ff0050", "#00f2ea", "#25f4ee", "#fe2c55", "#70d6ff",
    "#ff70a6", "#ff9770", "#ffd670", "#e9ff70", "#9bf6ff",
]
POSTER_GRADIENTS = [
    ("#ff0050", "#00f2ea"),
    ("#8338ec", "#fb5607"),
    ("#3a86ff", "#ff006e"),
    ("#06ffa5", "#4d6dff"),
    ("#f72585", "#7209b7"),
    ("#ffbe0b", "#fb5607"),
    ("#00b4d8", "#03045e"),
    ("#ef476f", "#ffd166"),
    ("#118ab2", "#06d6a0"),
    ("#9d4edd", "#c77dff"),
]


def _svg_bytes(w, h, c1, c2, label):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
        f'viewBox="0 0 {w} {h}">'
        f'<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0" stop-color="{c1}"/>'
        f'<stop offset="1" stop-color="{c2}"/></linearGradient></defs>'
        f'<rect width="{w}" height="{h}" fill="url(#g)"/>'
        f'<text x="50%" y="50%" fill="white" font-family="Arial,Helvetica,sans-serif" '
        f'font-size="{int(w*0.10)}" font-weight="bold" text-anchor="middle" '
        f'dominant-baseline="middle">{label}</text>'
        f'</svg>'
    ).encode()


def _avatar_bytes(color, initials):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="300" height="300" '
        f'viewBox="0 0 300 300">'
        f'<rect width="300" height="300" fill="{color}"/>'
        f'<text x="50%" y="50%" fill="white" font-family="Arial,Helvetica,sans-serif" '
        f'font-size="130" font-weight="bold" text-anchor="middle" '
        f'dominant-baseline="central">{initials}</text>'
        f'</svg>'
    ).encode()


STATIC_DIR = os.path.join(os.path.dirname(__file__), "static", "media")
os.makedirs(STATIC_DIR, exist_ok=True)


def write_media():
    """Generate avatar + poster SVG files; return path maps."""
    paths = {"avatars": {}, "posters": {}}
    for i, c in enumerate(AVATAR_COLORS):
        initials = chr(65 + i) + chr(66 + i)
        fn = f"avatar_{i}.svg"
        with open(os.path.join(STATIC_DIR, fn), "wb") as f:
            f.write(_avatar_bytes(c, initials))
        paths["avatars"][i] = f"/static/media/{fn}"
    for i, (c1, c2) in enumerate(POSTER_GRADIENTS * 2):
        fn = f"poster_{i}.svg"
        with open(os.path.join(STATIC_DIR, fn), "wb") as f:
            f.write(_svg_bytes(720, 1280, c1, c2, f"Gakuran #{i}"))
        paths["posters"][i] = f"/static/media/{fn}"
    return paths


# --------------------------------------------------------------------------
USERS = [
    # id, uniqueId, nickname, signature, avatar_idx, verified, region
    ("6710000000000000001", "gakuran_official", "Gakuran",
     "The 1:1 web replica. Built with Flask + SQLite. · #fyp",
     0, 1, "US"),
    ("6710000000000000002", "mira.codes", "Mira",
     "backend girlie · she/her · coffee → code → repeat",
     1, 0, "US"),
    ("6710000000000000003", "theo.studio", "Theo Studio",
     "filmmaker · Tokyo → Detroit · inquiries in bio",
     2, 1, "JP"),
    ("6710000000000000004", "luna_bakes", "Luna",
     "sourdough enthusiast 🍞 · new recipe every friday",
     3, 0, "US"),
    ("6710000000000000005", "kai.skates", "Kai",
     "street skate · detroit represent · sponsors ↓",
     4, 0, "US"),
    ("6710000000000000006", "nova_beats", "NOVA",
     "producer · lo-fi & drum & bass · link in bio for stems",
     5, 1, "GB"),
    ("6710000000000000007", "pixelpete", "Pete",
     "pixel art · game dev · currently shipping a roguelike",
     6, 0, "CA"),
    ("6710000000000000008", "dr.fern", "Dr. Fern, MD",
     "emergency medicine · medical education only, not advice",
     7, 1, "US"),
    ("6710000000000000009", "sora.travels", "Sora",
     "47 countries and counting ✈️ · travel tips that actually work",
     8, 0, "DE"),
    ("6710000000000000010", "jax_fitness", "Jax",
     "certified trainer · no-BS home workouts · form > weight",
     9, 0, "US"),
]

# hashtag title, description
CHALLENGES = [
    ("7000000000000000001", "fyp", "For You Page content."),
    ("7000000000000000002", "gakuran", "The Gakuran replica project."),
    ("7000000000000000003", "learnontiktok", "Learn something new every day."),
    ("7000000000000000004", "coding", "Developer & programming content."),
    ("7000000000000000005", "foodtok", "All things food."),
    ("7000000000000000006", "skate", "Skateboarding clips."),
    ("7000000000000000007", "lofi", "Lo-fi beats and chill vibes."),
    ("7000000000000000008", "pixelart", "Pixel art creations."),
    ("7000000000000000009", "travel", "Travel the world."),
    ("7000000000000000010", "fitness", "Workouts and training."),
]

# video captions; hashtags referenced by title
VIDEOS = [
    # author_index, desc, hashtags, duration
    (0, "how the for you page actually renders (1:1 replica breakdown)",
     ["fyp", "gakuran", "coding", "learnontiktok"], 18),
    (1, "POV: you finally fix the production bug at 3am",
     ["fyp", "coding", "learnontiktok"], 12),
    (1, "5 python one-liners that feel illegal to know",
     ["coding", "learnontiktok", "fyp"], 24),
    (2, "golden hour in shibuya, shot on a phone. no color grade.",
     ["fyp"], 15),
    (2, "detroit at night. the city sleeps, the lights don't.",
     ["fyp"], 21),
    (3, "the sourdough crumb that made me cry (78% hydration)",
     ["foodtok", "fyp"], 28),
    (3, "3 mistakes new sourdough bakers make",
     ["foodtok", "learnontiktok", "fyp"], 33),
    (4, "first try kickflip down the 5-stair. yes, i screamed.",
     ["skate", "fyp"], 9),
    (4, "detroit plaza line — thoughts?",
     ["skate", "fyp"], 14),
    (5, "made a beat in 60 seconds. lofi edition.",
     ["lofi", "fyp"], 60),
    (5, "drum & bass flip of a nursery rhyme. don't ask.",
     ["lofi", "fyp"], 42),
    (6, "drawing a slime in 8 colors. pixel by pixel.",
     ["pixelart", "fyp", "learnontiktok"], 45),
    (6, "my roguelike just got a boss. name him?",
     ["pixelart", "coding", "fyp"], 19),
    (7, "why you shouldn't hold in a sneeze (ER doctor explains)",
     ["learnontiktok", "fyp"], 38),
    (7, "the 4 signs a cut needs stitches",
     ["learnontiktok", "fyp"], 31),
    (8, "this $3 street food in bangkok changed my life",
     ["travel", "foodtok", "fyp"], 26),
    (8, "how i pack for 2 weeks in a carry-on",
     ["travel", "learnontiktok", "fyp"], 22),
    (9, "5-minute core finisher. no equipment.",
     ["fitness", "fyp"], 35),
    (9, "form check: the only squat cue you need",
     ["fitness", "learnontiktok", "fyp"], 27),
    (0, "every data-e2e selector on a real tiktok page, explained",
     ["gakuran", "coding", "learnontiktok", "fyp"], 41),
]

COMMENTS = [
    "wait this actually works??",
    "bookmarked for later",
    "the algorithm finally gave me something useful",
    "part 2 please 🙏",
    "i needed this today",
    "how is this free",
    "came for the thumbnail, stayed for the explanation",
    "this is so well explained",
    "showing this to my whole team",
    "first!",
    "the accuracy is killing me",
    "nobody: me at 3am: 👁️👄👁️",
    "underrated account fr",
    "you've earned a follow",
    "can you do one for beginners?",
]


def seed():
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    db = init_db()
    paths = write_media()
    now = int(time.time())

    # ---- users + stats
    for i, (uid, handle, nick, sig, av, verified, region) in enumerate(USERS):
        avatar = paths["avatars"][av]
        db.execute(
            """INSERT INTO user
               (id, uniqueId, nickname, signature, avatarLarger, avatarThumb,
                verified, privateAccount, region, secUid, createdAt)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                uid, handle, nick, sig, avatar, avatar, verified, 0, region,
                f"MS4wLjABAAAAsecuid_{uid[-6:]}", now - random.randint(0, 10_000_000),
            ),
        )
        db.execute(
            """INSERT INTO user_stats
               (userId, followerCount, followingCount, heartCount, videoCount, diggCount)
               VALUES (?,?,?,?,?,?)""",
            (
                uid,
                random.randint(1_200, 9_400_000),
                random.randint(80, 1_500),
                random.randint(50_000, 180_000_000),
                sum(1 for v in VIDEOS if v[0] == i),
                random.randint(100, 9_000),
            ),
        )

    # ---- follows: every user follows the official account + a few others
    for i, (uid, *_rest) in enumerate(USERS):
        for j in range(len(USERS)):
            if i == j:
                continue
            if j == 0 or random.random() < 0.35:
                db.execute(
                    "INSERT OR IGNORE INTO follow (followerId, followeeId, createdAt) "
                    "VALUES (?,?,?)",
                    (uid, USERS[j][0], now - random.randint(0, 5_000_000)),
                )

    # ---- challenges
    for cid, title, desc in CHALLENGES:
        db.execute(
            "INSERT INTO challenge (id, title, desc, viewCount, videoCount) "
            "VALUES (?,?,?,?,0)",
            (cid, title, desc, random.randint(10_000_000, 90_000_000_000)),
        )

    # ---- videos
    challenge_by_title = {t: (cid, t, d) for cid, t, d in CHALLENGES}
    for idx, (author_idx, desc, tags, duration) in enumerate(VIDEOS):
        author_id = USERS[author_idx][0]
        vid = f"72{now % 1000000000:010d}{idx:07d}"
        poster = paths["posters"][idx % len(paths["posters"])]
        play_addr = poster  # our "video" plays the SVG poster (no real media)
        ctime = now - random.randint(3600, 60 * 86400 * 90)
        db.execute(
            """INSERT INTO video
               (id, authorId, desc, createTime, duration, ratio, cover,
                originCover, dynamicCover, playAddr, downloadAddr, width, height,
                musicId, musicTitle, musicAuthor, musicPlayUrl, musicOriginal,
                playCount, diggCount, commentCount, shareCount, collectCount)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                vid, author_id, desc, ctime, duration, "720p", poster, poster,
                poster, play_addr, play_addr, 720, 1280,
                f"music_{vid}", f"original sound - {USERS[author_idx][2]}",
                USERS[author_idx][2], "", 1,
                random.randint(5_000, 12_000_000),
                random.randint(500, 2_000_000),
                random.randint(20, 80_000),
                random.randint(10, 40_000),
                random.randint(50, 300_000),
            ),
        )
        # textExtra: one row per hashtag (and a couple of mentions)
        pos = 0
        for tag in tags:
            cid = challenge_by_title[tag][0]
            # find the hashtag position in desc
            token = f"#{tag}"
            start = desc.lower().find(token)
            if start < 0:
                start = pos
                pos += len(token) + 1
            db.execute(
                """INSERT INTO video_text_extra
                   (videoId, hashtagId, hashtagName, userId, start, end, type)
                   VALUES (?,?,?,?,?,?,?)""",
                (vid, cid, tag, None, start, start + len(token), "HASHTAG"),
            )

        # comments
        n_comments = random.randint(3, 8)
        for c_i in range(n_comments):
            commenter = random.choice(USERS)[0]
            db.execute(
                """INSERT INTO comment
                   (id, videoId, userId, text, createTime, diggCount, replyCount)
                   VALUES (?,?,?,?,?,?,?)""",
                (
                    f"comment_{vid}_{c_i}", vid, commenter,
                    random.choice(COMMENTS),
                    ctime + random.randint(60, 200_000),
                    random.randint(0, 4_000), random.randint(0, 20),
                ),
            )

    # ---- denormalized challenge counters
    db.execute(
        """UPDATE challenge SET videoCount =
              (SELECT COUNT(DISTINCT videoId) FROM video_text_extra te
               WHERE te.hashtagId = challenge.id)"""
    )
    # refresh user heartCount / videoCount from real video totals
    db.execute(
        """UPDATE user_stats SET videoCount =
              (SELECT COUNT(*) FROM video WHERE video.authorId=user_stats.userId),
            heartCount =
              (SELECT COALESCE(SUM(diggCount),0) FROM video
               WHERE video.authorId=user_stats.userId)"""
    )

    db.commit()
    db.close()
    print(f"Seeded {len(USERS)} users, {len(VIDEOS)} videos, {len(CHALLENGES)} hashtags.")
    print(f"Database: {DB_PATH}")


if __name__ == "__main__":
    seed()
