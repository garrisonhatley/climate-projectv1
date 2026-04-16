import sqlite3
from datetime import datetime, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

DB_FILE = "ercot_prices.db"
ALERT_THRESHOLD = 25.0
HUBS = ["HB_BUSAVG", "HB_HOUSTON", "HB_HUBAVG", "HB_NORTH", "HB_SOUTH", "HB_WEST"]
REFRESH_SECONDS = 300


def load_all_prices(hub: str, max_days: int = 90) -> pd.DataFrame:
    since = (datetime.now() - timedelta(days=max_days)).strftime("%Y-%m-%d %H:%M:%S")
    conn = sqlite3.connect(DB_FILE)
    df = pd.read_sql_query(
        "SELECT timestamp, price FROM prices WHERE hub = ? AND timestamp >= ? ORDER BY timestamp",
        conn,
        params=(hub, since),
    )
    conn.close()
    df["timestamp"] = pd.to_datetime(df["timestamp"], format="mixed")
    return df


def load_statewide_events(max_days: int = 90, threshold: float = 75.0) -> pd.DataFrame:
    since = (datetime.now() - timedelta(days=max_days)).strftime("%Y-%m-%d %H:%M:%S")
    conn = sqlite3.connect(DB_FILE)
    df = pd.read_sql_query("""
        SELECT timestamp, AVG(price) as avg_price, MAX(price) as peak_price, COUNT(DISTINCT hub) as hub_count
        FROM prices
        WHERE timestamp >= ?
        GROUP BY timestamp
        HAVING hub_count >= 5 AND avg_price >= ?
        ORDER BY timestamp
    """, conn, params=(since, threshold))
    conn.close()
    if df.empty:
        return df
    df["timestamp"] = pd.to_datetime(df["timestamp"], format="mixed")

    # group consecutive intervals into events
    df["gap"] = df["timestamp"].diff() > pd.Timedelta(minutes=30)
    df["event_id"] = df["gap"].cumsum()
    events = df.groupby("event_id").agg(
        start=("timestamp", "first"),
        end=("timestamp", "last"),
        peak_price=("peak_price", "max"),
        avg_price=("avg_price", "mean"),
    ).reset_index(drop=True)
    events["duration"] = (events["end"] - events["start"]).dt.total_seconds() / 60
    events["duration"] = events["duration"].apply(lambda m: f"{int(m//60)}h {int(m%60)}m" if m >= 60 else f"{int(m)}m")
    events = events.sort_values("start", ascending=False).reset_index(drop=True)
    return events


def load_latest_prices() -> dict:
    conn = sqlite3.connect(DB_FILE)
    result = {}
    for hub in HUBS:
        row = conn.execute(
            "SELECT price FROM prices WHERE hub = ? ORDER BY timestamp DESC LIMIT 1",
            (hub,),
        ).fetchone()
        if row:
            result[hub] = row[0]
    conn.close()
    return result


st.set_page_config(page_title="ERCOT Price Tracker", layout="wide")
st.title("ERCOT Real-Time Wholesale Price Monitor")

st.caption(f"Auto-refreshes every {REFRESH_SECONDS // 60} minutes. Run `ercot_prices.py` in the background to keep data current.")

col_hub, col_range = st.columns([2, 1])
selected_hub = col_hub.selectbox("Hub", HUBS, index=HUBS.index("HB_HOUSTON"))
day_options = {"24 Hours": 1, "7 Days": 7, "30 Days": 30, "90 Days": 90}
selected_range = col_range.selectbox("Time Range", list(day_options.keys()), index=1)
selected_days = day_options[selected_range]

latest = load_latest_prices()
current_price = latest.get(selected_hub)

if current_price is not None:
    color = "red" if current_price > ALERT_THRESHOLD else "green"
    st.markdown(
        f"<h1 style='color:{color}; font-size:72px;'>${current_price:.2f} <span style='font-size:28px;'>/MWh</span></h1>",
        unsafe_allow_html=True,
    )
    if current_price >= ALERT_THRESHOLD:
        st.warning(f"PRICE ALERT: {selected_hub} exceeds ${ALERT_THRESHOLD:.0f}/MWh threshold!")
else:
    st.info("No data yet. Start ercot_prices.py to begin collecting prices.")

st.divider()
st.subheader(f"{selected_range} — {selected_hub}")

df = load_all_prices(selected_hub, max_days=90)
view_start = datetime.now() - timedelta(days=selected_days)

if not df.empty:
    spikes = df[df["price"] > ALERT_THRESHOLD]

    fig = go.Figure()

    fig.add_trace(go.Scatter(
        x=df["timestamp"],
        y=df["price"],
        mode="lines",
        name="Price",
        line=dict(color="#1f77b4", width=2),
    ))

    if not spikes.empty:
        fig.add_trace(go.Scatter(
            x=spikes["timestamp"],
            y=spikes["price"],
            mode="markers",
            name=f"Spike (>${ALERT_THRESHOLD:.0f})",
            marker=dict(color="red", size=8, symbol="circle"),
        ))

    fig.add_hline(
        y=ALERT_THRESHOLD,
        line_dash="dash",
        line_color="red",
        annotation_text=f"Alert threshold ${ALERT_THRESHOLD:.0f}",
        annotation_position="top left",
    )

    # shade statewide events on chart
    all_events = load_statewide_events(max_days=90, threshold=75.0)
    for _, ev in all_events.iterrows():
        if ev["end"] >= pd.Timestamp(view_start):
            fig.add_vrect(
                x0=ev["start"], x1=ev["end"],
                fillcolor="orange", opacity=0.15, line_width=0,
                annotation_text="Statewide", annotation_position="top left",
                annotation=dict(font_size=10, font_color="darkorange"),
            )

    view_df = df[df["timestamp"] >= view_start]
    y_min = max(0, view_df["price"].min() - 5) if not view_df.empty else 0
    y_max = (view_df["price"].max() + 5) if not view_df.empty else ALERT_THRESHOLD + 10

    fig.update_layout(
        xaxis_title="Time",
        yaxis_title="Price ($/MWh)",
        xaxis=dict(range=[view_start, datetime.now()]),
        yaxis=dict(range=[y_min, y_max]),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        margin=dict(l=20, r=20, t=40, b=20),
        height=400,
    )

    st.plotly_chart(fig, use_container_width=True)

    col1, col2, col3 = st.columns(3)
    col1.metric(f"{selected_range} High", f"${view_df['price'].max():.2f}" if not view_df.empty else "N/A")
    col2.metric(f"{selected_range} Low", f"${view_df['price'].min():.2f}" if not view_df.empty else "N/A")
    col3.metric(f"{selected_range} Avg", f"${view_df['price'].mean():.2f}" if not view_df.empty else "N/A")
else:
    st.info("Not enough data for a chart yet.")

st.divider()
st.subheader("Statewide Price Events (all hubs avg > $75/MWh)")
events = load_statewide_events(max_days=90, threshold=75.0)
if events.empty:
    st.info("No statewide events detected in the last 90 days.")
else:
    st.caption(f"{len(events)} event(s) detected where average price across all hubs exceeded $75/MWh.")
    display = events.copy()
    display["start"] = display["start"].dt.strftime("%b %d %Y  %H:%M")
    display["end"] = display["end"].dt.strftime("%b %d %Y  %H:%M")
    display["peak_price"] = display["peak_price"].apply(lambda x: f"${x:.2f}")
    display["avg_price"] = display["avg_price"].apply(lambda x: f"${x:.2f}")
    display.columns = ["Start", "End", "Peak Price", "Avg Price", "Duration"]
    st.dataframe(display, use_container_width=True, hide_index=True)

st.divider()
st.subheader("Current Prices — All Hubs")
if latest:
    rows = []
    for hub in HUBS:
        price = latest.get(hub)
        if price is not None:
            rows.append({"Hub": hub, "Price ($/MWh)": round(price, 2), "Alert": "⚠️" if price > ALERT_THRESHOLD else ""})
    if rows:
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

st.markdown(
    f"<meta http-equiv='refresh' content='{REFRESH_SECONDS}'>",
    unsafe_allow_html=True,
)
