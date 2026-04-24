#!/usr/bin/env python3
"""
fetch_nse_tickers.py — Download all NSE-listed equities and save as nse_tickers.csv.

Usage:  python fetch_nse_tickers.py
Output: nse_tickers.csv  (symbol, company_name)
"""

import csv
import json
import os
import sys
import time


def _out_path():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "nse_tickers.csv")


def fetch_via_nse_api():
    """Download equity list from NSE India's API (requires session cookies)."""
    import requests

    session = requests.Session()
    ua = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    )
    session.headers.update({"User-Agent": ua, "Accept-Language": "en-US,en;q=0.9"})

    # Step 1: visit homepage to get cookies
    print("  → Getting session cookies from nseindia.com ...")
    session.get("https://www.nseindia.com/", timeout=15)
    time.sleep(2)

    tickers: dict[str, str] = {}

    # Step 2: hit multiple index endpoints to collect as many tickers as possible
    indices = [
        "NIFTY 50", "NIFTY NEXT 50", "NIFTY MIDCAP 150",
        "NIFTY SMLCAP 250", "NIFTY 500", "NIFTY MICROCAP 250",
        "NIFTY TOTAL MARKET",
        "SECURITIES IN F&O",
    ]
    for idx in indices:
        try:
            url = f"https://www.nseindia.com/api/equity-stockIndices?index={requests.utils.quote(idx)}"
            r = session.get(url, headers={"Referer": "https://www.nseindia.com/"}, timeout=15)
            if r.status_code == 200:
                data = r.json().get("data", [])
                for item in data:
                    sym = item.get("symbol", "").strip()
                    name = item.get("companyName", sym).strip()
                    if sym and sym not in tickers:
                        tickers[sym] = name
                print(f"  → {idx}: {len(data)} stocks")
            else:
                print(f"  → {idx}: HTTP {r.status_code}")
            time.sleep(1.5)
        except Exception as e:
            print(f"  → {idx}: {e}")
            time.sleep(2)

    return tickers


def fetch_via_archives():
    """Fallback: old NSE archives CSV."""
    import requests

    print("  → Trying NSE archives CSV ...")
    r = requests.get(
        "https://archives.nseindia.com/content/equities/EQUITY_L.csv",
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=15,
    )
    if r.status_code != 200:
        return {}
    import io

    reader = csv.DictReader(io.StringIO(r.text))
    tickers = {}
    for row in reader:
        sym = row.get("SYMBOL", "").strip()
        name = row.get("NAME OF COMPANY", "").strip()
        if sym:
            tickers[sym] = name
    return tickers


def main():
    out = _out_path()
    print("Fetching NSE tickers ...\n")

    tickers: dict[str, str] = {}

    # Try NSE API first
    try:
        tickers = fetch_via_nse_api()
    except Exception as e:
        print(f"  NSE API failed: {e}")

    # Fallback to archives
    if len(tickers) < 100:
        try:
            archive = fetch_via_archives()
            tickers.update(archive)
        except Exception as e:
            print(f"  Archives failed: {e}")

    if not tickers:
        print("\n❌  Could not fetch tickers. Check your internet connection.")
        sys.exit(1)

    # Write CSV
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["symbol", "company_name"])
        for sym in sorted(tickers):
            w.writerow([sym, tickers[sym]])

    print(f"\n✅  Saved {len(tickers)} tickers → {out}")


if __name__ == "__main__":
    main()
