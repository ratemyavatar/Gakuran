-- Gakuran: own database mirroring TikTok's webapp.* JSON shapes.
-- Tables are named after the keys found inside
-- __UNIVERSAL_DATA_FOR_REHYDRATION__ -> __DEFAULT_SCOPE__ on real tiktok.com.

DROP TABLE IF EXISTS follow;
DROP TABLE IF EXISTS user_stats;
DROP TABLE IF EXISTS challenge;
DROP TABLE IF EXISTS comment;
DROP TABLE IF EXISTS video_text_extra;
DROP TABLE IF EXISTS video;
DROP TABLE IF EXISTS user;

CREATE TABLE user (
    id              TEXT PRIMARY KEY,          -- numeric author id
    uniqueId        TEXT NOT NULL UNIQUE,      -- handle (no @)
    nickname        TEXT NOT NULL,             -- display name
    signature       TEXT DEFAULT '',
    avatarLarger    TEXT NOT NULL,             -- url or /static avatar path
    avatarThumb     TEXT NOT NULL,
    verified        INTEGER NOT NULL DEFAULT 0,
    privateAccount  INTEGER NOT NULL DEFAULT 0,
    region          TEXT DEFAULT 'US',
    secUid          TEXT NOT NULL,             -- mirrors real secUid field
    createdAt       INTEGER NOT NULL
);

CREATE TABLE user_stats (
    userId        TEXT PRIMARY KEY REFERENCES user(id),
    followerCount INTEGER NOT NULL DEFAULT 0,
    followingCount INTEGER NOT NULL DEFAULT 0,
    heartCount    INTEGER NOT NULL DEFAULT 0,  -- total likes received
    videoCount    INTEGER NOT NULL DEFAULT 0,
    diggCount     INTEGER NOT NULL DEFAULT 0   -- videos this user has liked
);

CREATE TABLE challenge (
    id            TEXT PRIMARY KEY,
    title         TEXT NOT NULL UNIQUE,        -- hashtag without #
    desc          TEXT DEFAULT '',
    viewCount     INTEGER NOT NULL DEFAULT 0,
    videoCount    INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE video (
    id            TEXT PRIMARY KEY,            -- 19-digit snowflake-style id
    authorId      TEXT NOT NULL REFERENCES user(id),
    desc          TEXT DEFAULT '',
    createTime    INTEGER NOT NULL,            -- unix epoch
    duration      INTEGER NOT NULL DEFAULT 15, -- seconds
    ratio         TEXT DEFAULT '720p',
    cover         TEXT NOT NULL,               -- poster image
    originCover   TEXT NOT NULL,
    dynamicCover  TEXT NOT NULL,
    playAddr      TEXT NOT NULL,               -- "video" file (we use an svg)
    downloadAddr  TEXT NOT NULL,
    width         INTEGER NOT NULL DEFAULT 720,
    height        INTEGER NOT NULL DEFAULT 1280,
    musicId       TEXT,
    musicTitle    TEXT DEFAULT 'original sound',
    musicAuthor   TEXT DEFAULT '',
    musicPlayUrl  TEXT DEFAULT '',
    musicOriginal INTEGER NOT NULL DEFAULT 1,
    playCount     INTEGER NOT NULL DEFAULT 0,
    diggCount     INTEGER NOT NULL DEFAULT 0,  -- likes
    commentCount  INTEGER NOT NULL DEFAULT 0,
    shareCount    INTEGER NOT NULL DEFAULT 0,
    collectCount  INTEGER NOT NULL DEFAULT 0   -- bookmarks
);

CREATE TABLE video_text_extra (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    videoId     TEXT NOT NULL REFERENCES video(id),
    hashtagId   TEXT REFERENCES challenge(id),
    hashtagName TEXT,
    userId      TEXT REFERENCES user(id),      -- for @mentions
    start       INTEGER NOT NULL DEFAULT 0,
    end         INTEGER NOT NULL DEFAULT 0,
    type        TEXT NOT NULL DEFAULT 'HASHTAG' -- HASHTAG | MENTION
);

CREATE TABLE comment (
    id          TEXT PRIMARY KEY,
    videoId     TEXT NOT NULL REFERENCES video(id),
    userId      TEXT NOT NULL REFERENCES user(id),
    text        TEXT NOT NULL,
    createTime  INTEGER NOT NULL,
    diggCount   INTEGER NOT NULL DEFAULT 0,
    replyCount  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE follow (
    followerId TEXT NOT NULL REFERENCES user(id),
    followeeId TEXT NOT NULL REFERENCES user(id),
    createdAt  INTEGER NOT NULL,
    PRIMARY KEY (followerId, followeeId)
);

CREATE INDEX idx_video_author ON video(authorId);
CREATE INDEX idx_comment_video ON comment(videoId);
CREATE INDEX idx_extra_video ON video_text_extra(videoId);
