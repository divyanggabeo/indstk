"""
app.py – IndStk · Indian Stock Market Screener
A premium Streamlit dashboard with 5 watchlists, interactive charts,
fundamentals, 13 screener filters, and today's winners & losers.
"""

import streamlit as st
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import pandas as pd

from config import (
    DEFAULT_WATCHLISTS,
    NIFTY_50_TICKERS,
    SCREENER_PRESETS,
    CHART_PERIODS,
    MATERIAL_CSS,
    ALL_SYMBOLS,
)
from data import (
    normalize_ticker,
    strip_suffix,
    get_quote,
    get_fundamentals,
    get_history_for_chart,
    run_screener,
    get_winners_losers,
    build_autocomplete_options,
)

# ── Page config ─────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="IndStk · Indian Stock Screener",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Inject premium CSS
st.markdown(MATERIAL_CSS, unsafe_allow_html=True)

# ── Build autocomplete labels once ──────────────────────────────────────────
AC_LABELS, AC_MAP = build_autocomplete_options()

# ── Initialise session-state watchlists ─────────────────────────────────────
if "watchlists" not in st.session_state:
    st.session_state.watchlists = {
        name: list(tickers) for name, tickers in DEFAULT_WATCHLISTS.items()
    }

# ── Sidebar ─────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("# 📈 IndStk")
    st.markdown("**Indian Stock Market Screener**")
    st.divider()
    st.markdown(
        """
        **How to use:**
        1. **Dashboard** — 5 watchlists, live quotes
        2. **Analysis** — deep dive on any stock
        3. **Screener** — Nifty 50 or All NSE
        4. **Winners/Losers** — daily movers

        Data: [Yahoo Finance](https://finance.yahoo.com)
        Universe: **756 NSE stocks**
        """
    )
    st.divider()
    st.caption("IndStk v1.5 · Built with Streamlit")


# ══════════════════════════════════════════════════════════════════════════════
#  TABS
# ══════════════════════════════════════════════════════════════════════════════

tab_dashboard, tab_analysis, tab_screener, tab_movers = st.tabs(
    ["📊 Dashboard", "🔍 Ticker Analysis", "🎯 Screener", "🏆 Winners & Losers"]
)


# ── Helper: render compact watchlist chips ──────────────────────────────────

def _render_watchlist_chips(symbols: list[str]):
    """Render a list of ticker chips in a compact flex grid."""
    if not symbols:
        st.caption("Empty watchlist — add tickers below.")
        return
    chips_html = '<div class="wl-grid">'
    for sym in symbols:
        q = get_quote(sym)
        price = f"₹{q['price']:,.1f}" if isinstance(q["price"], (int, float)) else "—"
        if isinstance(q["change_pct"], (int, float)):
            cls = "chg-pos" if q["change_pct"] > 0 else ("chg-neg" if q["change_pct"] < 0 else "chg-flat")
            chg = f"{q['change_pct']:+.1f}%"
        else:
            cls = "chg-flat"
            chg = "—"
        chips_html += (
            f'<div class="wl-chip">'
            f'<span class="sym">{sym}</span>'
            f'<span class="price">{price}</span>'
            f'<span class="{cls}">{chg}</span>'
            f'</div>'
        )
    chips_html += '</div>'
    st.markdown(chips_html, unsafe_allow_html=True)


# ── TAB 1: Dashboard ────────────────────────────────────────────────────────

with tab_dashboard:
    st.markdown(
        '<div class="page-header">'
        '<h2>📊 Real-Time Dashboard</h2>'
        '<div class="subtitle">5 watchlists · live quotes · add or remove from any list '
        '<span class="status-badge live">LIVE</span></div>'
        '</div>',
        unsafe_allow_html=True,
    )

    # Refresh all button
    col_r, _ = st.columns([1, 5])
    with col_r:
        if st.button("🔄 Refresh All", key="refresh_all"):
            st.cache_data.clear()
            st.rerun()

    # Render each watchlist in an expander
    for wl_name in list(st.session_state.watchlists.keys()):
        wl_tickers = st.session_state.watchlists[wl_name]
        with st.expander(f"{wl_name}  ·  {len(wl_tickers)} stocks", expanded=True):
            _render_watchlist_chips(wl_tickers)

            # Add / Remove controls
            col_add, col_remove = st.columns(2)
            with col_add:
                add_syms = st.multiselect(
                    "➕ Add tickers",
                    options=[s for s in ALL_SYMBOLS if s not in wl_tickers],
                    default=[],
                    key=f"add_{wl_name}",
                    placeholder="Search 756 NSE stocks…",
                )
                if add_syms:
                    st.session_state.watchlists[wl_name].extend(add_syms)
                    st.rerun()
            with col_remove:
                rm_syms = st.multiselect(
                    "➖ Remove tickers",
                    options=wl_tickers,
                    default=[],
                    key=f"rm_{wl_name}",
                    placeholder="Select to remove…",
                )
                if rm_syms:
                    st.session_state.watchlists[wl_name] = [
                        t for t in wl_tickers if t not in rm_syms
                    ]
                    st.rerun()


# ── TAB 2: Ticker Analysis ─────────────────────────────────────────────────

with tab_analysis:
    st.markdown(
        '<div class="page-header">'
        '<h2>🔍 Ticker Analysis</h2>'
        '<div class="subtitle">Deep dive into any NSE stock · fundamentals · interactive charts</div>'
        '</div>',
        unsafe_allow_html=True,
    )

    # ── Free-text search with autocomplete ──────────────────────────────
    col_search, col_ac, col_period = st.columns([2, 2, 1])

    with col_search:
        free_text = st.text_input(
            "Type any ticker symbol",
            value="",
            placeholder="e.g. HDFCBANK, RELIANCE, TCS…",
            key="free_text_ticker",
        )

    with col_ac:
        default_idx = next(
            (i for i, lbl in enumerate(AC_LABELS) if lbl.startswith("HDFCBANK")), 0
        )
        selected_label = st.selectbox(
            "Or pick from directory (756 stocks)",
            options=AC_LABELS,
            index=default_idx,
            key="analysis_ticker_ac",
        )

    with col_period:
        period_label = st.selectbox(
            "Chart period",
            options=list(CHART_PERIODS.keys()),
            index=3,
            key="chart_period",
        )

    # Free-text takes priority if non-empty
    if free_text.strip():
        ticker = strip_suffix(free_text.strip().upper())
    else:
        ticker = AC_MAP.get(selected_label, "HDFCBANK")

    full_ticker = normalize_ticker(ticker)

    # ── Screener.in deep-dive ───────────────────────────────────────────
    screener_url = f"https://www.screener.in/company/{ticker}/consolidated/"
    st.link_button("🔗 Deep Dive on Screener.in", screener_url, type="primary")

    # ── Fundamentals ────────────────────────────────────────────────────
    st.markdown("#### Key Fundamentals")
    fund = get_fundamentals(ticker)

    fund_items = [
        ("Current Price", f"₹{fund['Current Price']:,.2f}" if isinstance(fund["Current Price"], (int, float)) else "N/A"),
        ("P/E Ratio", f"{fund['P/E']:.2f}" if isinstance(fund["P/E"], (int, float)) else "N/A"),
        ("ROE", f"{fund['ROE']:.2f}%" if isinstance(fund["ROE"], (int, float)) else "N/A"),
        ("Debt / Equity", f"{fund['Debt/Equity']:.2f}" if isinstance(fund["Debt/Equity"], (int, float)) else "N/A"),
        ("Book Value", f"₹{fund['Book Value']:,.2f}" if isinstance(fund["Book Value"], (int, float)) else "N/A"),
        ("Market Cap", fund["Market Cap (₹ Cr)"]),
    ]

    # Render as styled HTML cards (2 rows × 3 cols)
    for row_start in range(0, len(fund_items), 3):
        cols = st.columns(3)
        for i, col in enumerate(cols):
            idx = row_start + i
            if idx >= len(fund_items):
                break
            label, value = fund_items[idx]
            col.markdown(
                f"""
                <div class="fund-card">
                    <div class="label">{label}</div>
                    <div class="value">{value}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.markdown("")  # spacer

    # ── Interactive candlestick chart ───────────────────────────────────
    st.markdown("#### Price Chart")

    col_sma1, col_sma2, _ = st.columns([1, 1, 3])
    with col_sma1:
        show_sma50 = st.checkbox("50-day SMA", value=True, key="sma50")
    with col_sma2:
        show_sma200 = st.checkbox("200-day SMA", value=False, key="sma200")

    yf_period = CHART_PERIODS[period_label]

    # Fetch extended history so SMAs are computed over enough data points
    hist, _ = get_history_for_chart(
        ticker,
        display_period=yf_period,
        need_sma50=show_sma50,
        need_sma200=show_sma200,
    )

    if hist.empty:
        st.error(f"No historical data available for **{ticker}**.")
    else:
        fig = make_subplots(
            rows=2, cols=1,
            shared_xaxes=True,
            vertical_spacing=0.03,
            row_heights=[0.75, 0.25],
        )

        # Candlestick
        fig.add_trace(
            go.Candlestick(
                x=hist.index,
                open=hist["Open"],
                high=hist["High"],
                low=hist["Low"],
                close=hist["Close"],
                name="OHLC",
                increasing_line_color="#3fb950",
                decreasing_line_color="#f85149",
            ),
            row=1, col=1,
        )

        # Moving averages — pre-computed in the DataFrame
        if show_sma50 and "SMA_50" in hist.columns:
            fig.add_trace(
                go.Scatter(
                    x=hist.index, y=hist["SMA_50"], name="SMA 50",
                    line=dict(color="#58a6ff", width=1.5),
                ),
                row=1, col=1,
            )
        if show_sma200 and "SMA_200" in hist.columns:
            fig.add_trace(
                go.Scatter(
                    x=hist.index, y=hist["SMA_200"], name="SMA 200",
                    line=dict(color="#d29922", width=1.5),
                ),
                row=1, col=1,
            )

        # Volume bars
        colors = [
            "#3fb950" if c >= o else "#f85149"
            for o, c in zip(hist["Open"], hist["Close"])
        ]
        fig.add_trace(
            go.Bar(x=hist.index, y=hist["Volume"], name="Volume",
                   marker_color=colors, opacity=0.45),
            row=2, col=1,
        )

        # Dark-themed chart layout
        fig.update_layout(
            height=600,
            margin=dict(l=0, r=0, t=30, b=0),
            template="plotly_dark",
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="#0d1117",
            xaxis_rangeslider_visible=False,
            showlegend=True,
            legend=dict(
                orientation="h", y=1.02, x=0.5, xanchor="center",
                font=dict(color="#8b949e", size=11),
                bgcolor="rgba(0,0,0,0)",
            ),
            font=dict(family="Inter, sans-serif", color="#8b949e"),
        )
        fig.update_xaxes(
            gridcolor="rgba(139,148,158,0.08)",
            zerolinecolor="rgba(139,148,158,0.08)",
        )
        fig.update_yaxes(
            gridcolor="rgba(139,148,158,0.08)",
            zerolinecolor="rgba(139,148,158,0.08)",
            title_font=dict(color="#8b949e"),
        )
        fig.update_yaxes(title_text="Price (₹)", row=1, col=1)
        fig.update_yaxes(title_text="Volume", row=2, col=1)

        st.plotly_chart(fig, use_container_width=True)


# ── TAB 3: Screener ────────────────────────────────────────────────────────

with tab_screener:
    st.markdown(
        '<div class="page-header">'
        '<h2>🎯 Stock Screener</h2>'
        '<div class="subtitle">13 pre-built strategies inspired by Screener.in</div>'
        '</div>',
        unsafe_allow_html=True,
    )

    col_preset, col_universe = st.columns([3, 1])

    with col_preset:
        preset_name = st.selectbox(
            "Choose a screener preset",
            options=list(SCREENER_PRESETS.keys()),
            key="screener_preset",
        )

    with col_universe:
        screener_universe = st.selectbox(
            "Universe",
            options=["Nifty 50 (fast)", "All 756 NSE (slower)"],
            index=0,
            key="screener_universe",
        )

    _screener_tickers = NIFTY_50_TICKERS if "Nifty" in screener_universe else ALL_SYMBOLS
    _uni_label = "Nifty 50" if "Nifty" in screener_universe else f"{len(_screener_tickers)} NSE stocks"

    st.markdown(
        f'<div class="preset-info"><strong>{preset_name}</strong> — '
        f'{SCREENER_PRESETS[preset_name]["description"]}'
        f' · scanning <strong>{_uni_label}</strong></div>',
        unsafe_allow_html=True,
    )

    if st.button("🚀 Run Screener", type="primary", key="run_screener"):
        results = run_screener(_screener_tickers, preset_name)
        if results.empty:
            st.warning("No stocks matched this filter. Try a different preset or universe.")
        else:
            st.success(f"**{len(results)}** stocks matched across {_uni_label}!")
            st.dataframe(
                results,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Screener.in": st.column_config.LinkColumn(
                        "Screener.in",
                        display_text="Open →",
                    ),
                },
            )
    else:
        st.caption(f"Click **Run Screener** to scan {_uni_label}.")


# ── TAB 4: Winners & Losers ────────────────────────────────────────────────

with tab_movers:
    from db import (
        is_market_open,
        market_status_label,
        save_movers,
        load_movers,
        get_available_dates,
        now_ist,
    )

    _market_open = is_market_open()
    _status = market_status_label()

    st.markdown(
        '<div class="page-header">'
        '<h2>🏆 Today\'s Winners & Losers</h2>'
        '<div class="subtitle">Ranked by daily % change · click any column to sort'
        f'&nbsp;&nbsp;<span class="status-badge {"live" if _market_open else ""}">'
        f'{_status}</span></div>'
        '</div>',
        unsafe_allow_html=True,
    )

    # ── Determine data source ───────────────────────────────────────────
    movers_df = pd.DataFrame()
    data_source = ""
    data_time = ""

    # Controls row
    col_universe_m, col_fetch, col_hist, col_info = st.columns([1, 1, 1, 2])

    with col_universe_m:
        movers_universe = st.selectbox(
            "Universe",
            options=["Nifty 50 (fast)", "All 756 NSE (batch)"],
            index=0,
            key="movers_universe",
        )

    _movers_tickers = NIFTY_50_TICKERS if "Nifty" in movers_universe else ALL_SYMBOLS
    _movers_uni_label = "Nifty 50" if "Nifty" in movers_universe else f"{len(_movers_tickers)} NSE stocks"

    with col_fetch:
        fetch_clicked = st.button(
            "📡 Refresh from Market" if _market_open else "📡 Fetch Latest",
            type="primary",
            key="fetch_movers",
        )

    with col_hist:
        available_dates = get_available_dates()
        if available_dates:
            selected_date = st.selectbox(
                "Browse history",
                options=["Latest"] + available_dates,
                index=0,
                key="hist_date",
            )
        else:
            selected_date = "Latest"
            st.caption("No historical data yet.")

    # ── Fetch live or load from DB ──────────────────────────────────────
    if fetch_clicked:
        # Always fetch live and save
        movers_df = get_winners_losers(_movers_tickers)
        if not movers_df.empty:
            saved_date = save_movers(movers_df)
            data_source = "live"
            data_time = now_ist().strftime("%H:%M IST")
            st.toast(f"✅ Saved {len(movers_df)} stocks ({_movers_uni_label}) to DB ({saved_date})")
        else:
            st.warning("Could not fetch live data. Falling back to DB…")
            movers_df, db_date, db_time = load_movers()
            if not movers_df.empty:
                data_source = "db"
                data_time = db_time

    elif selected_date != "Latest" and selected_date in available_dates:
        # User picked a historical date
        movers_df, db_date, db_time = load_movers(selected_date)
        data_source = "db"
        data_time = db_time

    else:
        # Auto-load: when market is closed, load from DB automatically
        movers_df, db_date, db_time = load_movers()
        if not movers_df.empty:
            data_source = "db"
            data_time = db_time

    # ── Show data source info ───────────────────────────────────────────
    with col_info:
        if data_source == "live":
            st.markdown(
                f'<div class="preset-info">📡 <strong>Live data</strong> fetched at {data_time}</div>',
                unsafe_allow_html=True,
            )
        elif data_source == "db" and data_time:
            try:
                friendly = data_time[:16].replace("T", " ")
            except Exception:
                friendly = data_time
            st.markdown(
                f'<div class="preset-info">💾 <strong>Cached data</strong> · last saved {friendly}</div>',
                unsafe_allow_html=True,
            )
        elif not fetch_clicked:
            if _market_open:
                st.caption("Click **Refresh from Market** to fetch live data.")
            else:
                st.caption("No cached data yet. Click **Fetch Latest** to populate.")

    # ── Render movers table ─────────────────────────────────────────────
    if not movers_df.empty:
        winners = movers_df[movers_df["Change (%)"] > 0].reset_index(drop=True)
        losers = movers_df[movers_df["Change (%)"] < 0].sort_values(
            "Change (%)", ascending=True
        ).reset_index(drop=True)
        flat_stocks = movers_df[movers_df["Change (%)"] == 0].reset_index(drop=True)

        col_w, col_l = st.columns(2)

        with col_w:
            st.markdown(
                f'<div class="wl-banner-win">'
                f'<span>▲ Winners ({len(winners)})</span></div>',
                unsafe_allow_html=True,
            )
            if not winners.empty:
                st.dataframe(
                    winners,
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "Change (%)": st.column_config.NumberColumn(format="%.2f%%"),
                        "Change (₹)": st.column_config.NumberColumn(format="₹%.2f"),
                        "Price (₹)": st.column_config.NumberColumn(format="₹%.2f"),
                        "Volume": st.column_config.NumberColumn(format="%d"),
                    },
                )
            else:
                st.info("No gainers today.")

        with col_l:
            st.markdown(
                f'<div class="wl-banner-lose">'
                f'<span>▼ Losers ({len(losers)})</span></div>',
                unsafe_allow_html=True,
            )
            if not losers.empty:
                st.dataframe(
                    losers,
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "Change (%)": st.column_config.NumberColumn(format="%.2f%%"),
                        "Change (₹)": st.column_config.NumberColumn(format="₹%.2f"),
                        "Price (₹)": st.column_config.NumberColumn(format="₹%.2f"),
                        "Volume": st.column_config.NumberColumn(format="%d"),
                    },
                )
            else:
                st.info("No losers today.")

        if not flat_stocks.empty:
            st.markdown("#### ⚪ Unchanged")
            st.dataframe(flat_stocks, use_container_width=True, hide_index=True)

        # Full sortable table
        st.divider()
        st.markdown("#### 📋 Full Ranking (sort by any column)")
        st.dataframe(
            movers_df,
            use_container_width=True,
            hide_index=True,
            column_config={
                "Change (%)": st.column_config.NumberColumn(format="%.2f%%"),
                "Change (₹)": st.column_config.NumberColumn(format="₹%.2f"),
                "Price (₹)": st.column_config.NumberColumn(format="₹%.2f"),
                "Volume": st.column_config.NumberColumn(format="%d"),
            },
        )

