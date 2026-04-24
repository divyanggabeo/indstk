"""
data.py – yfinance data-fetching layer with caching and graceful error handling.
All stock data access is routed through this module.
"""

from __future__ import annotations

import streamlit as st
import yfinance as yf
import pandas as pd


# ── Helpers ─────────────────────────────────────────────────────────────────

def normalize_ticker(symbol: str) -> str:
    """Ensure the ticker ends with .NS (NSE) if no exchange suffix is present."""
    symbol = symbol.strip().upper()
    if not symbol:
        return symbol
    if "." not in symbol:
        return f"{symbol}.NS"
    return symbol


def strip_suffix(ticker: str) -> str:
    """Remove .NS / .BO suffix for use in Screener.in URLs etc."""
    return ticker.split(".")[0]


def _safe_get(info: dict, key: str, fallback="N/A"):
    """Return info[key] if it exists and is not None, else fallback."""
    val = info.get(key)
    return val if val is not None else fallback


def _format_crores(value) -> str:
    """Convert a raw number to ₹ Cr representation."""
    if value is None or value == "N/A":
        return "N/A"
    try:
        return f"₹{value / 1e7:,.0f} Cr"
    except (TypeError, ValueError):
        return "N/A"


# ── Quote (live / near-live) ────────────────────────────────────────────────

@st.cache_data(ttl=120, show_spinner=False)
def get_quote(ticker: str) -> dict:
    """
    Fetch a live-ish quote for a single ticker.
    Returns dict with keys: price, change, change_pct, volume, name.
    """
    t = normalize_ticker(ticker)
    try:
        info = yf.Ticker(t).info
        price = _safe_get(info, "currentPrice")
        prev = _safe_get(info, "previousClose")
        if isinstance(price, (int, float)) and isinstance(prev, (int, float)) and prev:
            change = round(price - prev, 2)
            change_pct = round((change / prev) * 100, 2)
        else:
            change = "N/A"
            change_pct = "N/A"
        return {
            "price": price,
            "change": change,
            "change_pct": change_pct,
            "volume": _safe_get(info, "volume"),
            "name": _safe_get(info, "shortName", ticker),
        }
    except Exception:
        return {"price": "N/A", "change": "N/A", "change_pct": "N/A",
                "volume": "N/A", "name": ticker}


# ── Fundamentals ────────────────────────────────────────────────────────────

@st.cache_data(ttl=300, show_spinner=False)
def get_fundamentals(ticker: str) -> dict:
    """
    Fetch key fundamental metrics for a single ticker.
    Gracefully returns 'N/A' for any metric that is unavailable.
    """
    t = normalize_ticker(ticker)
    _NA_KEYS = [
        "Name", "Current Price", "P/E", "Forward P/E", "P/B", "ROE",
        "Debt/Equity", "Book Value", "Market Cap", "Market Cap (₹ Cr)",
        "Dividend Yield", "EPS (TTM)", "Revenue Growth", "Profit Margin",
        "Operating Margin", "Current Ratio", "52w High", "52w Low",
        "Beta", "Promoter Holding",
    ]
    try:
        info = yf.Ticker(t).info
        # Percentage fields
        roe_raw = _safe_get(info, "returnOnEquity")
        roe = round(roe_raw * 100, 2) if isinstance(roe_raw, (int, float)) else "N/A"
        dy_raw = _safe_get(info, "dividendYield")
        dy = round(dy_raw * 100, 2) if isinstance(dy_raw, (int, float)) else "N/A"
        rg_raw = _safe_get(info, "revenueGrowth")
        rg = round(rg_raw * 100, 2) if isinstance(rg_raw, (int, float)) else "N/A"
        pm_raw = _safe_get(info, "profitMargins")
        pm = round(pm_raw * 100, 2) if isinstance(pm_raw, (int, float)) else "N/A"
        om_raw = _safe_get(info, "operatingMargins")
        om = round(om_raw * 100, 2) if isinstance(om_raw, (int, float)) else "N/A"

        price = _safe_get(info, "currentPrice")
        high52 = _safe_get(info, "fiftyTwoWeekHigh")
        low52 = _safe_get(info, "fiftyTwoWeekLow")

        return {
            "Name": _safe_get(info, "shortName", ticker),
            "Current Price": price,
            "P/E": _safe_get(info, "trailingPE"),
            "Forward P/E": _safe_get(info, "forwardPE"),
            "P/B": _safe_get(info, "priceToBook"),
            "ROE": roe,
            "Debt/Equity": _safe_get(info, "debtToEquity"),
            "Book Value": _safe_get(info, "bookValue"),
            "Market Cap": _safe_get(info, "marketCap"),
            "Market Cap (₹ Cr)": _format_crores(_safe_get(info, "marketCap")),
            "Dividend Yield": dy,
            "EPS (TTM)": _safe_get(info, "trailingEps"),
            "Revenue Growth": rg,
            "Profit Margin": pm,
            "Operating Margin": om,
            "Current Ratio": _safe_get(info, "currentRatio"),
            "52w High": high52,
            "52w Low": low52,
            "Beta": _safe_get(info, "beta"),
            "Promoter Holding": _safe_get(info, "heldPercentInsiders"),
        }
    except Exception:
        return {k: "N/A" for k in _NA_KEYS}


# ── Historical OHLCV ───────────────────────────────────────────────────────

@st.cache_data(ttl=300, show_spinner=False)
def get_history(ticker: str, period: str = "1y", interval: str = "1d") -> pd.DataFrame:
    """Fetch OHLCV history for charting. Returns an empty DataFrame on failure."""
    t = normalize_ticker(ticker)
    try:
        df = yf.Ticker(t).history(period=period, interval=interval)
        if df.empty:
            return pd.DataFrame()
        df.index = pd.to_datetime(df.index)
        return df
    except Exception:
        return pd.DataFrame()


# Map user-facing periods to how many trading days they roughly cover
_PERIOD_TRADING_DAYS = {
    "1mo": 22, "3mo": 66, "6mo": 132, "1y": 252, "5y": 1260,
}


@st.cache_data(ttl=300, show_spinner=False)
def get_history_for_chart(
    ticker: str, display_period: str = "1y",
    need_sma50: bool = False, need_sma200: bool = False,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Fetch enough historical data so that SMA-50 / SMA-200 are fully
    computed over the visible display range.

    Returns (display_df, full_df_with_smas).
    - display_df: trimmed to the user's chosen period, with SMA columns
    - full_df: the extended fetch (for reference)
    """
    display_days = _PERIOD_TRADING_DAYS.get(display_period, 252)
    extra = 0
    if need_sma200:
        extra = 200
    elif need_sma50:
        extra = 50
    total_days_needed = display_days + extra

    # Pick smallest yfinance period that covers total_days_needed
    if total_days_needed <= 66:
        fetch_period = "3mo"
    elif total_days_needed <= 132:
        fetch_period = "6mo"
    elif total_days_needed <= 252:
        fetch_period = "1y"
    elif total_days_needed <= 504:
        fetch_period = "2y"
    else:
        fetch_period = "5y"

    full = get_history(ticker, period=fetch_period)
    if full.empty:
        return pd.DataFrame(), pd.DataFrame()

    # Compute SMAs on full data
    if need_sma50:
        full["SMA_50"] = full["Close"].rolling(50).mean()
    if need_sma200:
        full["SMA_200"] = full["Close"].rolling(200).mean()

    # Trim to display window
    display = full.iloc[-display_days:] if len(full) > display_days else full
    return display, full


# ── Screener engine ────────────────────────────────────────────────────────

@st.cache_data(ttl=600, show_spinner="Running screener…")
def run_screener(tickers: list[str], preset_name: str) -> pd.DataFrame:
    """
    Fetch fundamentals for *tickers* and apply *filter_fn*.
    Returns a DataFrame of passing stocks.
    """
    from config import SCREENER_PRESETS

    preset = SCREENER_PRESETS[preset_name]
    filter_fn = preset["filter"]

    rows: list[dict] = []
    for sym in tickers:
        fund = get_fundamentals(sym)
        # Only include if we have meaningful data and it passes the filter
        try:
            if filter_fn(fund):
                fund["Ticker"] = sym
                fund["Screener.in"] = (
                    f"https://www.screener.in/company/{strip_suffix(normalize_ticker(sym))}/consolidated/"
                )
                rows.append(fund)
        except Exception:
            continue  # skip stocks with missing data

    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows)
    # Reorder columns nicely
    col_order = ["Ticker", "Name", "Current Price", "P/E", "ROE",
                 "Debt/Equity", "Book Value", "Market Cap (₹ Cr)",
                 "Dividend Yield", "Screener.in"]
    col_order = [c for c in col_order if c in df.columns]
    df = df[col_order].reset_index(drop=True)
    # Coerce numeric columns to float so Arrow doesn't choke on mixed str/float
    numeric_cols = ["Current Price", "P/E", "ROE", "Debt/Equity",
                    "Book Value", "Dividend Yield"]
    for c in numeric_cols:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


# ── Winners & Losers ───────────────────────────────────────────────────────

@st.cache_data(ttl=180, show_spinner="Fetching today's movers…")
def get_winners_losers(tickers: list[str]) -> pd.DataFrame:
    """
    Fetch quotes for all *tickers* and return a DataFrame sorted by
    daily % change (descending). Includes both winners and losers.
    For small lists (<=60), uses individual yf.Ticker calls.
    For large lists (>60), uses fast batch yf.download.
    """
    if len(tickers) > 60:
        return _batch_movers(tickers)

    rows: list[dict] = []
    for sym in tickers:
        q = get_quote(sym)
        if isinstance(q["change_pct"], (int, float)):
            rows.append({
                "Ticker": sym,
                "Company": q["name"],
                "Price (₹)": q["price"],
                "Change (₹)": q["change"],
                "Change (%)": q["change_pct"],
                "Volume": q["volume"],
            })
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    df = df.sort_values("Change (%)", ascending=False).reset_index(drop=True)
    return df


def _batch_movers(tickers: list[str]) -> pd.DataFrame:
    """
    Fast batch-fetch movers using yf.download() — fetches ALL tickers
    in one parallel API call. Much faster than individual calls for 756 stocks.
    """
    from config import ALL_NSE_TICKERS

    # Build .NS suffixed tickers for yfinance
    yf_tickers = [normalize_ticker(t) for t in tickers]

    try:
        # Download 2 most recent days so we can compute daily change
        data = yf.download(
            yf_tickers,
            period="2d",
            interval="1d",
            group_by="ticker",
            auto_adjust=True,
            threads=True,
            progress=False,
        )
    except Exception:
        return pd.DataFrame()

    if data.empty:
        return pd.DataFrame()

    rows: list[dict] = []
    for sym, yf_sym in zip(tickers, yf_tickers):
        try:
            if len(yf_tickers) == 1:
                ticker_data = data
            else:
                ticker_data = data[yf_sym]

            if ticker_data.empty or len(ticker_data) < 1:
                continue

            # Get the most recent row
            latest = ticker_data.iloc[-1]
            close = latest.get("Close")
            volume = latest.get("Volume")

            if pd.isna(close) or close is None:
                continue

            close = float(close)

            # Compute change from previous day
            if len(ticker_data) >= 2:
                prev_close = ticker_data.iloc[-2].get("Close")
                if pd.notna(prev_close) and prev_close and float(prev_close) > 0:
                    prev_close = float(prev_close)
                    change = round(close - prev_close, 2)
                    change_pct = round((change / prev_close) * 100, 2)
                else:
                    change = 0.0
                    change_pct = 0.0
            else:
                change = 0.0
                change_pct = 0.0

            # Get company name from our ticker directory
            company = ALL_NSE_TICKERS.get(sym, sym)

            rows.append({
                "Ticker": sym,
                "Company": company,
                "Price (₹)": close,
                "Change (₹)": change,
                "Change (%)": change_pct,
                "Volume": int(volume) if pd.notna(volume) else 0,
            })
        except Exception:
            continue

    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows)
    df = df.sort_values("Change (%)", ascending=False).reset_index(drop=True)
    return df


# ── Autocomplete helpers ───────────────────────────────────────────────────

def build_autocomplete_options() -> tuple[list[str], dict[str, str]]:
    """
    Build autocomplete option list from ALL_NSE_TICKERS (full NSE universe).
    Returns (display_labels, label_to_ticker_map).
    Each label is 'SYMBOL — Company Name' for easy search by either.
    """
    from config import ALL_NSE_TICKERS

    labels: list[str] = []
    mapping: dict[str, str] = {}
    for sym, name in sorted(ALL_NSE_TICKERS.items()):
        label = f"{sym}  —  {name}"
        labels.append(label)
        mapping[label] = sym
    return labels, mapping


