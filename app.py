
import streamlit as st
import pandas as pd
import numpy as np
import requests
from datetime import datetime, timezone

st.set_page_config(
    page_title="Bitcoin Trading Terminal",
    page_icon="₿",
    layout="wide"
)

BASE = "https://www.okx.com"
SYMBOL = "BTC-USDT-SWAP"
HEADERS = {"User-Agent": "Mozilla/5.0"}

# ---------------- CSS / DESIGN ----------------

st.markdown("""
<style>
.stApp {
    background: linear-gradient(145deg,#080d18,#101827 55%,#0b1220);
    color: #e5e7eb;
}
.block-container {
    max-width: 1450px;
    padding-top: 1.5rem;
    padding-bottom: 3rem;
}
h1,h2,h3 { color: #f8fafc !important; }
div[data-testid="stMetric"] {
    background: linear-gradient(145deg,#19263a,#111b2b);
    border: 1px solid #26364d;
    border-radius: 14px;
    padding: 15px 17px;
}
div[data-testid="stMetricLabel"] {
    color: #9caec5;
}
div[data-testid="stMetricValue"] {
    color: #f8fafc;
}
div[data-testid="stMetricDelta"] { font-size: 0.9rem; }
hr { border-color: #26364d; }
section[data-testid="stSidebar"] {
    background: #101827;
}
.stButton button {
    background: linear-gradient(90deg,#2563eb,#0ea5e9);
    color: white;
    border: 0;
    border-radius: 10px;
    font-weight: 700;
    min-height: 44px;
}
.stButton button:hover {
    border: 1px solid #60a5fa;
    color: white;
}
div[data-testid="stAlert"] {
    border-radius: 12px;
}
</style>
""", unsafe_allow_html=True)


def card(title, value, color="#e5e7eb", subtitle=""):
    st.markdown(f"""
    <div style="
        background:linear-gradient(145deg,#19263a,#111b2b);
        border:1px solid #26364d;
        border-radius:14px;
        padding:17px;
        min-height:112px;">
        <div style="color:#94a3b8;font-size:13px;">{title}</div>
        <div style="color:{color};font-size:25px;
                    font-weight:800;margin-top:10px;">
            {value}
        </div>
        <div style="color:#94a3b8;font-size:12px;margin-top:5px;">
            {subtitle}
        </div>
    </div>
    """, unsafe_allow_html=True)


# ---------------- API ----------------

def api_get(path, params=None):
    r = requests.get(
        BASE + path,
        params=params,
        headers=HEADERS,
        timeout=15
    )
    r.raise_for_status()
    result = r.json()

    if result.get("code") != "0":
        raise Exception(result.get("msg", "OKX API error"))

    return result.get("data", [])


def get_candles(bar):
    data = api_get(
        "/api/v5/market/candles",
        {"instId": SYMBOL, "bar": bar, "limit": "300"}
    )

    if not data:
        raise Exception("No candle data: " + bar)

    cols = [
        "timestamp", "open", "high", "low", "close",
        "volume", "volume_currency", "volume_quote", "confirm"
    ]

    df = pd.DataFrame(data, columns=cols)

    for col in [
        "open", "high", "low", "close",
        "volume", "volume_quote"
    ]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df["timestamp"] = pd.to_datetime(
        pd.to_numeric(df["timestamp"]),
        unit="ms",
        utc=True
    )

    df = df[df["confirm"] == "1"].copy()
    df = df.sort_values("timestamp")
    df = df.dropna(
        subset=["open", "high", "low", "close", "volume"]
    )

    if len(df) < 60:
        raise Exception("Not enough candles: " + bar)

    return df.reset_index(drop=True)


# ---------------- INDICATORS ----------------

def add_indicators(df):
    df = df.copy()

    close = df["close"]
    high = df["high"]
    low = df["low"]
    volume = df["volume"]

    df["ema20"] = close.ewm(span=20, adjust=False).mean()
    df["ema50"] = close.ewm(span=50, adjust=False).mean()

    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.ewm(
        alpha=1/14, adjust=False
    ).mean()

    avg_loss = loss.ewm(
        alpha=1/14, adjust=False
    ).mean()

    rs = avg_gain / avg_loss.replace(0, np.nan)
    df["rsi"] = (100 - 100 / (1 + rs)).fillna(50)

    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()

    df["macd"] = ema12 - ema26
    df["macd_signal"] = df["macd"].ewm(
        span=9, adjust=False
    ).mean()
    df["macd_hist"] = df["macd"] - df["macd_signal"]

    weights = np.exp(
        -0.5 * np.linspace(-2, 2, 20) ** 2
    )
    weights /= weights.sum()

    df["gaussian"] = close.rolling(20).apply(
        lambda x: np.dot(x, weights),
        raw=True
    )

    typical = (high + low + close) / 3
    pv = typical * volume

    df["vwap"] = (
        pv.rolling(20).sum()
        / volume.rolling(20).sum().replace(0, np.nan)
    )

    df["volume_avg"] = volume.rolling(20).mean()
    df["relative_volume"] = (
        volume / df["volume_avg"].replace(0, np.nan)
    )

    return df


# ---------------- TIMEFRAME SCORE ----------------

def timeframe_analysis(df):
    last = df.iloc[-1]
    previous = df.iloc[-2]
    score = 0

    if last["close"] > last["gaussian"]:
        score += 2
    elif last["close"] < last["gaussian"]:
        score -= 2

    if last["rsi"] >= 55:
        score += 1
    elif last["rsi"] <= 45:
        score -= 1

    if last["macd_hist"] > 0:
        score += 1
    elif last["macd_hist"] < 0:
        score -= 1

    if last["close"] > last["vwap"]:
        score += 1
    elif last["close"] < last["vwap"]:
        score -= 1

    if last["relative_volume"] >= 1.5:
        if last["close"] > previous["close"]:
            score += 1
        elif last["close"] < previous["close"]:
            score -= 1

    if last["ema20"] > last["ema50"]:
        score += 1
    elif last["ema20"] < last["ema50"]:
        score -= 1

    trend = (
        "صعودی" if score >= 3
        else "نزولی" if score <= -3
        else "خنثی"
    )

    return {
        "score": score,
        "trend": trend,
        "rsi": float(last["rsi"]),
        "ema20": float(last["ema20"]),
        "ema50": float(last["ema50"]),
        "gaussian": float(last["gaussian"]),
        "vwap": float(last["vwap"]),
        "relative_volume": float(last["relative_volume"])
            if pd.notna(last["relative_volume"]) else 0,
        "macd_hist": float(last["macd_hist"])
    }


# ---------------- SIGNAL ENGINE ----------------

def direction(score):
    if score > 0:
        return "long"
    if score < 0:
        return "short"
    return "neutral"


def build_signal(t5, t15, t60, final_score):
    d5 = direction(t5["score"])
    d15 = direction(t15["score"])
    d60 = direction(t60["score"])

    aligned_entry = d5 == d15 and d5 != "neutral"
    all_aligned = aligned_entry and d15 == d60

    signal = "صبر"
    scenario = "فعلاً سناریوی مشخصی وجود ندارد"
    status = "تأیید نشده"
    warning = ""

    if aligned_entry and d5 == "long" and d60 == "short":
        scenario = "احتمال لانگ خلاف روند"
        warning = (
            "۵ و ۱۵ دقیقه صعودی‌اند، اما روند یک‌ساعته نزولی است. "
            "این وضعیت هنوز تأیید ورود نیست."
        )

    elif aligned_entry and d5 == "short" and d60 == "long":
        scenario = "احتمال شورت خلاف روند"
        warning = (
            "۵ و ۱۵ دقیقه نزولی‌اند، اما روند یک‌ساعته صعودی است. "
            "این وضعیت هنوز تأیید ورود نیست."
        )

    elif aligned_entry and d5 == "long" and d60 == "neutral":
        scenario = "احتمال لانگ با روند خنثی یک‌ساعته"

    elif aligned_entry and d5 == "short" and d60 == "neutral":
        scenario = "احتمال شورت با روند خنثی یک‌ساعته"

    elif all_aligned and d5 == "long":
        scenario = "هم‌جهتی کامل صعودی"

    elif all_aligned and d5 == "short":
        scenario = "هم‌جهتی کامل نزولی"

    # Main signal: strict score and alignment rules
    if all_aligned and d5 == "long" and final_score >= 2.5:
        signal = "لانگ قوی"
        status = "هر سه تایم‌فریم صعودی"

    elif all_aligned and d5 == "short" and final_score <= -2.5:
        signal = "شورت قوی"
        status = "هر سه تایم‌فریم نزولی"

    elif aligned_entry and d5 == "long" and d60 != "short":
        if final_score >= 1.5:
            signal = "لانگ ضعیف"
            status = "۵ و ۱۵ دقیقه صعودی"

    elif aligned_entry and d5 == "short" and d60 != "long":
        if final_score <= -1.5:
            signal = "شورت ضعیف"
            status = "۵ و ۱۵ دقیقه نزولی"

    if not aligned_entry:
        warning = "تایم‌فریم ورود ۵ و ۱۵ دقیقه هم‌جهت نیستند."

    elif signal == "صبر" and not warning:
        warning = "امتیاز ترکیبی برای تأیید ورود کافی نیست."

    return signal, scenario, status, warning


# ---------------- OTHER DATA ----------------

def get_funding():
    data = api_get(
        "/api/v5/public/funding-rate",
        {"instId": SYMBOL}
    )
    return float(data[0]["fundingRate"]) * 100


def get_open_interest():
    data = api_get(
        "/api/v5/public/open-interest",
        {"instId": SYMBOL, "instType": "SWAP"}
    )
    return float(data[0]["oi"])


def get_dominance():
    r = requests.get(
        "https://api.coingecko.com/api/v3/global",
        timeout=15,
        headers=HEADERS
    )
    r.raise_for_status()

    g = r.json()["data"]
    total = g["total_market_cap"]["usd"]
    btc_d = g["market_cap_percentage"]["btc"]

    r2 = requests.get(
        "https://api.coingecko.com/api/v3/coins/markets",
        params={
            "vs_currency": "usd",
            "ids": "tether"
        },
        timeout=15,
        headers=HEADERS
    )
    r2.raise_for_status()

    tether_cap = r2.json()[0]["market_cap"]
    usdt_d = tether_cap / total * 100

    return btc_d, usdt_d


def get_fear_greed():
    r = requests.get(
        "https://api.alternative.me/fng/",
        timeout=12,
        headers=HEADERS
    )
    r.raise_for_status()

    item = r.json()["data"][0]
    return int(item["value"]), item["value_classification"]


def fibonacci_levels(df):
    recent = df.tail(100)
    high = recent["high"].max()
    low = recent["low"].min()
    diff = high - low

    return {
        "0.382": high - diff * 0.382,
        "0.500": high - diff * 0.500,
        "0.618": high - diff * 0.618,
        "0.786": high - diff * 0.786
    }


# ---------------- HEADER ----------------

st.markdown("""
<div style="
    background:linear-gradient(110deg,#14233c,#172d4a,#102b32);
    border:1px solid #29425d;
    border-radius:18px;
    padding:23px 25px;
    margin-bottom:20px;">
    <div style="color:#60a5fa;font-size:12px;
                letter-spacing:2px;font-weight:700;">
        CRYPTO FUTURES INTELLIGENCE
    </div>
    <div style="font-size:30px;font-weight:900;color:white;
                margin-top:7px;">
        ₿ BITCOIN TRADING TERMINAL
    </div>
    <div style="color:#a8b9cc;font-size:13px;margin-top:6px;">
        OKX FUTURES · MULTI TIMEFRAME ANALYSIS
    </div>
</div>
""", unsafe_allow_html=True)

st.caption("تحلیل تکنیکال بیت‌کوین | ۵ دقیقه، ۱۵ دقیقه و یک ساعت")

if st.button("🔄 به‌روزرسانی و تحلیل مجدد", type="primary"):
    st.rerun()


# ---------------- MAIN ----------------

try:
    with st.spinner("در حال دریافت داده‌های بازار و تحلیل..."):

        raw5 = get_candles("5m")
        raw15 = get_candles("15m")
        raw60 = get_candles("1H")

        df5 = add_indicators(raw5)
        df15 = add_indicators(raw15)
        df60 = add_indicators(raw60)

        # Scores must be calculated before signal
        t5 = timeframe_analysis(df5)
        t15 = timeframe_analysis(df15)
        t60 = timeframe_analysis(df60)

        final_score = (
            t5["score"] * 0.25
            + t15["score"] * 0.35
            + t60["score"] * 0.40
        )

        live_price = float(
            api_get(
                "/api/v5/market/ticker",
                {"instId": SYMBOL}
            )[0]["last"]
        )

        signal, scenario, status, warning = build_signal(
            t5, t15, t60, final_score
        )

    # ---------------- TOP CARDS ----------------

    st.markdown("### نمای کلی بازار")

    p1, p2, p3 = st.columns(3)

    with p1:
        card("BTC LIVE PRICE", f"${live_price:,.2f}", "#ffffff")

    with p2:
        signal_color = (
            "#4ade80" if "لانگ" in signal
            else "#f87171" if "شورت" in signal
            else "#fbbf24"
        )
        card("MAIN SIGNAL", signal, signal_color, status)

    with p3:
        card(
            "COMBINED SCORE",
            f"{final_score:+.2f}",
            "#60a5fa",
            "Weighted 5m / 15m / 1H"
        )

    # ---------------- SCENARIO ----------------

    st.markdown("### سناریوی احتمالی بازار")

    scenario_color = (
        "#4ade80" if "لانگ" in scenario
        else "#f87171" if "شورت" in scenario
        else "#60a5fa"
    )

    st.markdown(f"""
    <div style="
        background:linear-gradient(110deg,#19263a,#172d40);
        border:1px solid #30445f;
        border-right:5px solid {scenario_color};
        border-radius:14px;
        padding:18px 20px;">
        <div style="color:#94a3b8;font-size:12px;">
            MARKET SCENARIO
        </div>
        <div style="color:{scenario_color};font-size:24px;
                    font-weight:800;margin-top:7px;">
            {scenario}
        </div>
        <div style="color:#cbd5e1;font-size:13px;margin-top:8px;">
            این سناریو به‌تنهایی مجوز ورود به معامله نیست.
        </div>
    </div>
    """, unsafe_allow_html=True)

    if warning:
        st.warning(warning)

    st.caption(
        "آخرین به‌روزرسانی: "
        + datetime.now(timezone.utc).strftime(
            "%Y-%m-%d %H:%M:%S UTC"
        )
    )

    # ---------------- TIMEFRAMES ----------------

    st.markdown("---")
    st.markdown("### قدرت روند در تایم‌فریم‌ها")

    tf_cols = st.columns(3)

    tf_items = [
        ("5 MINUTES", t5),
        ("15 MINUTES", t15),
        ("1 HOUR", t60)
    ]

    for col, (name, item) in zip(tf_cols, tf_items):
        color = (
            "#4ade80" if item["score"] > 0
            else "#f87171" if item["score"] < 0
            else "#fbbf24"
        )

        with col:
            card(
                name,
                item["trend"],
                color,
                f'Score: {item["score"]:+}'
            )
            st.metric("RSI", f'{item["rsi"]:.2f}')
            st.metric("EMA 20", f'{item["ema20"]:,.2f}')
            st.metric("EMA 50", f'{item["ema50"]:,.2f}')
            st.metric(
                "Relative Volume",
                f'{item["relative_volume"]:.2f}x'
            )

    # ---------------- MARKET DATA ----------------

    st.markdown("---")
    st.markdown("### اطلاعات فیوچرز")

    futures_cols = st.columns(2)

    try:
        funding = get_funding()
        futures_cols[0].metric(
            "Funding Rate", f"{funding:.5f}%"
        )
    except Exception as e:
        futures_cols[0].metric("Funding Rate", "Unavailable")
        funding_error = str(e)
        st.caption("Funding error: " + funding_error)

    try:
        oi = get_open_interest()
        futures_cols[1].metric(
            "Open Interest", f"{oi:,.2f}"
        )
    except Exception as e:
        futures_cols[1].metric("Open Interest", "Unavailable")
        st.caption("OI error: " + str(e))

    # ---------------- DOMINANCE ----------------

    st.markdown("---")
    st.markdown("### دامیننس بازار")

    dc1, dc2 = st.columns(2)

    try:
        btc_d, usdt_d = get_dominance()
        dc1.metric("BTC Dominance", f"{btc_d:.2f}%")
        dc2.metric("USDT Dominance", f"{usdt_d:.2f}%")
    except Exception as e:
        dc1.metric("BTC Dominance", "Unavailable")
        dc2.metric("USDT Dominance", "Unavailable")
        st.caption("CoinGecko error: " + str(e))

    st.caption(
        "دامیننس از CoinGecko دریافت می‌شود؛ "
        "این داده‌ها الزاماً در مقیاس ۵ دقیقه به‌روزرسانی نمی‌شوند."
    )

    # ---------------- SENTIMENT ----------------

    st.markdown("---")
    st.markdown("### احساسات بازار")

    try:
        fg, fg_label = get_fear_greed()
        st.metric("Fear & Greed Index", f"{fg} · {fg_label}")
    except Exception as e:
        st.info("Fear & Greed در دسترس نیست: " + str(e))

    # ---------------- FIBONACCI ----------------

    st.markdown("---")
    st.markdown("### سطوح فیبوناچی")

    fib = fibonacci_levels(df5)

    fib_df = pd.DataFrame([
        {"Level": key, "Price": value}
        for key, value in fib.items()
    ])

    st.dataframe(
        fib_df.style.format({"Price": "{:,.2f}"}),
        use_container_width=True,
        hide_index=True
    )

    # ---------------- SUPPORT / RESISTANCE ----------------

    st.markdown("### حمایت و مقاومت")

    recent = df5.tail(100)

    sr1, sr2 = st.columns(2)

    sr1.metric(
        "Support",
        f'${recent["low"].min():,.2f}'
    )
    sr2.metric(
        "Resistance",
        f'${recent["high"].max():,.2f}'
    )

    # ---------------- CHART ----------------

    st.markdown("---")
    st.markdown("### نمودار تکنیکال BTC")

    chart = df5.tail(100).set_index("timestamp")

    st.line_chart(
        chart[["close", "ema20", "ema50", "gaussian"]],
        use_container_width=True
    )

    st.caption(
        "منابع: OKX، CoinGecko و Alternative.me. "
        "ETF، داده‌های آن‌چین، اخبار و معاملات نهنگ‌ها "
        "هنوز مستقیماً به این نسخه متصل نیستند."
    )

except Exception as e:
    st.error("خطا در دریافت یا تحلیل بازار")
    st.code(str(e))
    st.info(
        "اتصال API یا محدودیت سرویس داده را بررسی کن."
    )
