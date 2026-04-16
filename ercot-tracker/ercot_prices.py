import requests
import sqlite3
import time
from bs4 import BeautifulSoup
from datetime import datetime

URL = "https://www.ercot.com/content/cdr/html/real_time_spp.html"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
ALERT_THRESHOLD = 100.0
INTERVAL = 300  # 5 minutes
DB_FILE = "ercot_prices.db"

HUBS = ["HB_BUSAVG", "HB_HOUSTON", "HB_HUBAVG", "HB_NORTH", "HB_SOUTH", "HB_WEST"]

daily_high = {hub: float("-inf") for hub in HUBS}
daily_low  = {hub: float("inf")  for hub in HUBS}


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


def save_prices(conn, timestamp, interval, prices):
    rows = [(timestamp, interval, hub, price) for hub, price in prices.items()]
    conn.executemany(
        "INSERT INTO prices (timestamp, interval, hub, price) VALUES (?, ?, ?, ?)",
        rows
    )
    conn.commit()


def load_daily_extremes(conn):
    today = datetime.now().strftime("%Y-%m-%d")
    for hub in HUBS:
        row = conn.execute("""
            SELECT MIN(price), MAX(price) FROM prices
            WHERE hub = ? AND timestamp LIKE ?
        """, (hub, f"{today}%")).fetchone()
        if row and row[0] is not None:
            daily_low[hub]  = row[0]
            daily_high[hub] = row[1]


def fetch_prices():
    r = requests.get(URL, headers=HEADERS, timeout=15)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")

    table = soup.find("table", {"class": "tableStyle"})
    headers = [th.text.strip() for th in table.find_all("th")]

    rows = table.find_all("tr")[1:]
    latest_row = rows[-1]
    cells = [td.text.strip() for td in latest_row.find_all("td")]

    interval = cells[1]
    prices = {}
    for hub in HUBS:
        if hub in headers:
            idx = headers.index(hub)
            prices[hub] = float(cells[idx])

    last_updated = soup.find("div", {"class": "schedTime"})
    updated_str = last_updated.text.strip() if last_updated else "Unknown"

    return prices, interval, updated_str


def print_prices(prices, interval, updated_str):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"\n{'='*52}")
    print(f"  ERCOT Real-Time Wholesale Prices")
    print(f"  Fetched : {now}")
    print(f"  {updated_str}  |  Interval: {interval}")
    print(f"{'='*52}")
    print(f"  {'Hub':<14} {'Current':>10}  {'Daily Low':>10}  {'Daily High':>10}")
    print(f"  {'-'*46}")

    alerts = []
    for hub, price in prices.items():
        daily_high[hub] = max(daily_high[hub], price)
        daily_low[hub]  = min(daily_low[hub],  price)

        alert = " *** ALERT ***" if price > ALERT_THRESHOLD else ""
        print(f"  {hub:<14} {price:>9.2f}  {daily_low[hub]:>10.2f}  {daily_high[hub]:>10.2f}{alert}")

        if price > ALERT_THRESHOLD:
            alerts.append((hub, price))

    print(f"{'='*52}")

    if alerts:
        print(f"\n  !!! PRICE ALERT !!!")
        for hub, price in alerts:
            print(f"  {hub} is ${price:.2f}/MWh — exceeds ${ALERT_THRESHOLD:.0f}/MWh threshold")
        print()


def main():
    conn = init_db()
    load_daily_extremes(conn)

    print("ERCOT Wholesale Price Monitor (refreshes every 5 min)")
    print(f"Storing history in: {DB_FILE}")
    print("Tracking hubs:", ", ".join(HUBS))
    print("Press Ctrl+C to stop.\n")

    while True:
        try:
            prices, interval, updated_str = fetch_prices()
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            save_prices(conn, timestamp, interval, prices)
            print_prices(prices, interval, updated_str)
        except Exception as e:
            print(f"[{datetime.now().strftime('%H:%M:%S')}] Error: {e}")

        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
