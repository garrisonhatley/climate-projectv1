"""
Backfills ercot_prices.db with historical real-time SPP data from ERCOT's
public CDR archive. Run once; safe to re-run (skips dates already in DB).

Usage:
    python backfill.py              # backfills last 90 days
    python backfill.py 180          # backfills last N days
"""

import sqlite3
import sys
import time
from datetime import datetime, timedelta

import requests
from bs4 import BeautifulSoup

DB_FILE = "ercot_prices.db"
HUBS = ["HB_BUSAVG", "HB_HOUSTON", "HB_HUBAVG", "HB_NORTH", "HB_SOUTH", "HB_WEST"]
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

BASE_URL = "https://www.ercot.com/content/cdr/html/{date}_real_time_spp.html"


def init_db():
    conn = sqlite3.connect(DB_FILE)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS prices (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            interval  TEXT NOT NULL,
            hub       TEXT NOT NULL,
            price     REAL NOT NULL
        )
    """)
    conn.commit()
    return conn


def already_has_date(conn, date_str):
    row = conn.execute(
        "SELECT 1 FROM prices WHERE timestamp LIKE ? LIMIT 1",
        (f"{date_str}%",)
    ).fetchone()
    return row is not None


def fetch_day(date_str):
    url = BASE_URL.format(date=date_str)
    try:
        r = requests.get(url, headers=HEADERS, timeout=15)
        if r.status_code != 200:
            return None
        soup = BeautifulSoup(r.text, "html.parser")
        table = soup.find("table", {"class": "tableStyle"})
        if not table:
            return None

        headers = [th.text.strip() for th in table.find_all("th")]
        rows = table.find_all("tr")[1:]
        if not rows:
            return None

        records = []
        for row in rows:
            cells = [td.text.strip() for td in row.find_all("td")]
            if len(cells) < 2:
                continue
            interval = cells[1]
            # derive a timestamp from the date + interval (format: HH:MM)
            display_date = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:]}"
            try:
                hour, minute = interval.split(":")
                ts = f"{display_date} {int(hour):02d}:{minute}:00"
            except Exception:
                ts = f"{display_date} 00:00:00"

            for hub in HUBS:
                if hub in headers:
                    idx = headers.index(hub)
                    try:
                        price = float(cells[idx])
                        records.append((ts, interval, hub, price))
                    except (ValueError, IndexError):
                        pass
        return records
    except Exception as e:
        print(f"  Error fetching {date_str}: {e}")
        return None


def main():
    days_back = int(sys.argv[1]) if len(sys.argv) > 1 else 90
    conn = init_db()

    dates = [
        (datetime.now() - timedelta(days=i)).strftime("%Y%m%d")
        for i in range(1, days_back + 1)
    ]

    print(f"Backfilling {days_back} days of ERCOT historical data...")
    inserted_total = 0

    for date_str in dates:
        display = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:]}"
        if already_has_date(conn, display):
            print(f"  {display} — already in DB, skipping")
            continue

        records = fetch_day(date_str)
        if not records:
            print(f"  {display} — no data available")
            continue

        # convert timestamp format to match DB (YYYY-MM-DD HH:MM:SS)
        conn.executemany(
            "INSERT INTO prices (timestamp, interval, hub, price) VALUES (?, ?, ?, ?)",
            records
        )
        conn.commit()
        inserted_total += len(records)
        print(f"  {display} — inserted {len(records)} rows")
        time.sleep(0.5)  # be polite to ERCOT's servers

    print(f"\nDone. Inserted {inserted_total} total rows.")
    conn.close()


if __name__ == "__main__":
    main()
