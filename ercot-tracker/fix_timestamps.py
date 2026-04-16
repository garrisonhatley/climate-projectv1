"""One-time migration: fix malformed timestamps from the original backfill run."""
import sqlite3

conn = sqlite3.connect("ercot_prices.db")

bad_count = conn.execute(
    "SELECT COUNT(*) FROM prices WHERE timestamp NOT LIKE '____-__-__%'"
).fetchone()[0]
print(f"Found {bad_count} rows with malformed timestamps. Fixing...")

conn.execute("""
    UPDATE prices
    SET timestamp =
        substr(timestamp, 1, 4) || '-' ||
        substr(timestamp, 5, 2) || '-' ||
        substr(timestamp, 7, 2) || ' ' ||
        substr(interval, 1, 2) || ':' ||
        substr(interval, 3, 2) || ':00'
    WHERE timestamp NOT LIKE '____-__-__%'
""")
conn.execute("UPDATE prices SET timestamp = replace(timestamp, ' 24:', ' 23:59:') WHERE timestamp LIKE '% 24:%'")
conn.commit()

remaining = conn.execute(
    "SELECT COUNT(*) FROM prices WHERE timestamp NOT LIKE '____-__-__%'"
).fetchone()[0]
print(f"Done. {remaining} malformed rows remaining.")
conn.close()
