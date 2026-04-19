from __future__ import annotations

import psycopg2


def main() -> None:
    conn = psycopg2.connect(host="localhost", port=5432, user="postgres", password="sentinel", dbname="postgres")
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM pg_database WHERE datname = 'sentinelmark'")
    exists = cur.fetchone()
    if not exists:
        cur.execute("CREATE DATABASE sentinelmark")
        print("Created database sentinelmark")
    else:
        print("Database sentinelmark already exists")
    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
