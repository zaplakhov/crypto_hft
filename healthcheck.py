import sys
import sqlite3
from datetime import datetime

DEFAULT_DB = "bot_storage.sqlite"


def check(db_path):
    try:
        conn = sqlite3.connect(db_path)
        cur = conn.cursor()
        cur.execute("SELECT ts FROM health WHERE id = 1")
        row = cur.fetchone()
        if not row:
            print("HEALTHCRIT no heartbeat")
            return 2
        ts = datetime.fromisoformat(row[0])
        age = (datetime.utcnow() - ts).total_seconds()
        if age > 60:
            print(f"HEALTHWARN heartbeat age {age:.1f}s > 60s")
            return 1
        print(f"HEALTHOK age {age:.1f}s")
        return 0
    except Exception as e:
        print(f"HEALTHCRIT {e}")
        return 2
    finally:
        try:
            conn.close()
        except Exception:
            pass


if __name__ == "__main__":
    db = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_DB
    sys.exit(check(db))
