import sqlite3
conn = sqlite3.connect("ercot_prices.db")
conn.execute("DELETE FROM prices WHERE timestamp='2026-04-15 08:30:00' AND hub='HB_HOUSTON' AND price=-103.1")
conn.commit()
print("Done. Rows deleted:", conn.total_changes)
conn.close()
