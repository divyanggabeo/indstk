"""
db.py – SQLite persistence layer for IndStk.

Stores/retrieves winners-&-losers snapshots so the data survives
app restarts and can be served instantly when the market is closed.

Also provides NSE market-hours detection (IST-aware).
"""

import sqlite3
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

# ── Database path (sits next to app.py) ─────────────────────────────────────
DB_PATH: str = str(Path(__file__).parent / "indstk.db")

# ── IST timezone (UTC+5:30) ─────────────────────────────────────────────────
IST = timezone(timedelta(hours=5, minutes=30))


# ── Market hours helpers ────────────────────────────────────────────────────

def now_ist() -> datetime:
    """Current time in IST."""
    return datetime.now(IST)


def is_market_open() -> bool:
    """
    True if NSE is likely open right now.
    Market hours: Mon–Fri 09:15 – 15:30 IST (excluding holidays).
    We don't track holidays here — just weekdays + time window.
    """
    t = now_ist()
    # Saturday = 5, Sunday = 6
    if t.weekday() >= 5:
        return False
    market_open = t.replace(hour=9, minute=15, second=0, microsecond=0)
    market_close = t.replace(hour=15, minute=30, second=0, microsecond=0)
    return market_open <= t <= market_close


def market_status_label() -> str:
    """Human-readable market status string."""
    if is_market_open():
        return "🟢 Market Open"
    t = now_ist()
    if t.weekday() >= 5:
        return "🔴 Weekend — Market Closed"
    if t.hour < 9 or (t.hour == 9 and t.minute < 15):
        return "🟡 Pre-Market"
    return "🔴 Market Closed"


# ── Schema bootstrap ───────────────────────────────────────────────────────

def _get_conn() -> sqlite3.Connection:
    """Open (and bootstrap) the database."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS movers (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            trade_date  TEXT NOT NULL,          -- YYYY-MM-DD
            fetched_at  TEXT NOT NULL,          -- ISO timestamp (IST)
            ticker      TEXT NOT NULL,
            company     TEXT,
            price       REAL,
            change_inr  REAL,
            change_pct  REAL,
            volume      INTEGER
        )
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_movers_date
        ON movers (trade_date)
    """)
    conn.commit()
    return conn


# ── Write ───────────────────────────────────────────────────────────────────

def save_movers(df: pd.DataFrame) -> str:
    """
    Persist a movers DataFrame to SQLite.
    Replaces any existing rows for today's trade_date.
    Returns the trade_date string used.
    """
    if df.empty:
        return ""
    t = now_ist()
    trade_date = t.strftime("%Y-%m-%d")
    fetched_at = t.isoformat()

    conn = _get_conn()
    try:
        # Clear today's old snapshot
        conn.execute("DELETE FROM movers WHERE trade_date = ?", (trade_date,))

        rows = []
        for _, row in df.iterrows():
            rows.append((
                trade_date,
                fetched_at,
                row.get("Ticker", ""),
                row.get("Company", ""),
                row.get("Price (₹)", None),
                row.get("Change (₹)", None),
                row.get("Change (%)", None),
                row.get("Volume", None),
            ))
        conn.executemany(
            "INSERT INTO movers "
            "(trade_date, fetched_at, ticker, company, price, change_inr, change_pct, volume) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
        conn.commit()
        return trade_date
    finally:
        conn.close()


# ── Read ────────────────────────────────────────────────────────────────────

def load_movers(trade_date: str | None = None) -> tuple[pd.DataFrame, str, str]:
    """
    Load movers from SQLite.

    Args:
        trade_date: 'YYYY-MM-DD' or None for the latest available date.

    Returns:
        (DataFrame, trade_date, fetched_at)
        DataFrame has the same columns as get_winners_losers() output.
        Returns (empty_df, '', '') if nothing stored.
    """
    conn = _get_conn()
    try:
        if trade_date is None:
            row = conn.execute(
                "SELECT trade_date FROM movers ORDER BY trade_date DESC LIMIT 1"
            ).fetchone()
            if not row:
                return pd.DataFrame(), "", ""
            trade_date = row[0]

        cursor = conn.execute(
            "SELECT ticker, company, price, change_inr, change_pct, volume, fetched_at "
            "FROM movers WHERE trade_date = ? ORDER BY change_pct DESC",
            (trade_date,),
        )
        rows = cursor.fetchall()
        if not rows:
            return pd.DataFrame(), trade_date, ""

        fetched_at = rows[0][6]  # same for all rows
        data = [
            {
                "Ticker": r[0],
                "Company": r[1],
                "Price (₹)": r[2],
                "Change (₹)": r[3],
                "Change (%)": r[4],
                "Volume": r[5],
            }
            for r in rows
        ]
        df = pd.DataFrame(data)
        return df, trade_date, fetched_at
    finally:
        conn.close()


def get_available_dates() -> list[str]:
    """Return distinct trade_date strings in descending order."""
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT DISTINCT trade_date FROM movers ORDER BY trade_date DESC"
        ).fetchall()
        return [r[0] for r in rows]
    finally:
        conn.close()
