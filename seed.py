"""Initialize an EMPTY gakuran.db.

No demo users or videos are created -- the first account is made through the
in-app /setup screen (or you can insert users/videos yourself via the upload
page once logged in as that first user).
"""
import os

from db import DB_PATH, init_db


def seed(force=False):
    if os.path.exists(DB_PATH) and not force:
        print(f"Database already exists: {DB_PATH}")
        print("Delete it first if you want a fresh empty DB:  rm gakuran.db")
        return
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    init_db()
    print(f"Initialized empty database: {DB_PATH}")
    print("Run the app and visit http://localhost:5000/ to create your account.")


if __name__ == "__main__":
    seed(force="--force" in os.sys.argv)
