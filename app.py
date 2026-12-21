
import streamlit as st
import pandas as pd
import numpy as np
import requests
from datetime import datetime, timezone

# ==========================================
# CONFIG
# ==========================================

st.set_page_config(
    page_title="Crypto Futures Analyzer",
    page_icon="📊",
    layout="wide"
)

BASE_URL = "https://www.okx.com"
SYMBOL = "BTC-USDT-SWAP"
TIMEFRAMES = ["5m", "15m", "1H"]

HEADERS = {
    "User-Agent": "Mozilla/5.0"
}

# ==========================================
# API HELPERS
# ==========================================

def api_get(path, params=None):
    url = BASE_URL + path
    response = requests.get(
        url,
        params=params,
        headers=HEADERS,
        timeout=15
    )
    response.raise_for_status()

    result = response.json()

    if result.get("code") != "0":
        raise Exception(result.get("msg", "OKX API error"))

    return result.get("data", [])


def get_candles(bar):
    data = api_get(
        "/api/v5/market/candles",
        {
            "instId": SYMBOL,
            "bar": bar,
            "limit": "300"
        }
    )

    if not data:
        raise Exception(f"No candle data for {bar}")

    columns = [
        "timestamp", "open", "high", "low", "close",
        "volume", "volume_currency", "volume_quote", "confirm"
    ]

    df = pd.DataFrame(data, columns=columns)

    numeric_columns = [
        "open", "high", "low", "close",
        "volume", "volume_quote"
    ]

    for col in numeric_columns:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df["timestamp"] = pd.to_datetime(
        pd.to_numeric(df["timestamp"]),
        unit="ms",
        utc=True
    )

    df = df[df["confirm"] == "1"].copy()
    df = df.sort_values("timestamp")
    df = df.dropna(subset=["close", "high", "low", "volume"])

    if len(df) < 60:
        raise Exception(f"Not enough closed candles for {bar}")

    return df.reset_index(drop=True)


# ==========================================
# INDICATORS
# ==========================================

def add_indicators(df):
    df = df.copy()

    close = df["close"]
    high = df["high"]
    low = df["low"]
    volume = df["volume"]

    # EMA
    df["ema20"] = close.ewm(span=20, adjust=False).mean()
    df["ema50"] = close.ewm(span=50, adjust=False).mean()

    # RSI
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.ewm(alpha=1/14, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1/14, adjust=False).mean()

    rs = avg_gain / avg_loss.replace(0, np.nan)
    df["rsi"] = 100 - (100 / (1 + rs))
    df["rsi"] = df["rsi"].fillna(50)

    # MACD
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()

    df["macd"] = ema12 - ema26
    df["macd_signal"] = df["macd"].ewm(
        span=9, adjust=False
    ).mean()

    df["macd_hist"] = df["macd"] - df["macd_signal"]

    # Gaussian weighted moving average
    weights = np.exp(
        -0.5 * (np.linspace(-2, 2, 20) ** 2)
    )
    weights = weights / weights.sum()

    df["gaussian"] = close.rolling(20).apply(
        lambda x: np.dot(x, weights),
        raw=True
    )

    # Rolling VWAP approximation
    typical_price = (high + low + close) / 3
    pv = typical_price * volume

    df["vwap"] = (
        pv.rolling(20).sum()
        / volume.rolling(20).sum().replace(0, np.nan)
    )

    # Relative volume
    df["volume_avg"] = volume.rolling(20).mean()
    df["relative_volume"] = (
        volume / df["volume_avg"].replace(0, np.nan)
    )

    return df


# ==========================================
# TIMEFRAME ANALYSIS
# ==========================================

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

    if score >= 3:
        trend = "صعودی"
    elif score <= -3:
        trend = "نزولی"
    else:
        trend = "خنثی"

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


# ==========================================
# FIBONACCI
# ==========================================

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


# ==========================================
# DERIVATIVES
# ==========================================

def get_funding():
    data = api_get(
        "/api/v5/public/funding-rate",
        {"instId": SYMBOL}
    )
    return float(data[0]["fundingRate"]) * 100


def get_open_interest():
    data = api_get(
        "/api/v5/public/open-interest",
        {
            "instId": SYMBOL,
            "instType": "SWAP"
        }
    )

    return float(data[0]["oi"])


# ==========================================
# BTC.D / USDT.D
# ==========================================

def get_dominance():
    global_data = requests.get(
        "https://api.coingecko.com/api/v3/global",
        timeout=15,
        headers=HEADERS
    )
    global_data.raise_for_status()

    global_json = global_data.json()["data"]
    total_market = global_json["total_market_cap"]["usd"]

    btc_data = requests.get(
        "https://api.coingecko.com/api/v3/coins/markets",
        params={
            "vs_currency": "usd",
            "ids": "bitcoin,tether"
        },
        timeout=15,
        headers=HEADERS
    )
    btc_data.raise_for_status()

    coins = {
        item["id"]: item["market_cap"]
        for item in btc_data.json()
    }

    btc_d = coins["bitcoin"] / total_market * 100
    usdt_d = coins["tether"] / total_market * 100

    return btc_d, usdt_d


# ==========================================
# SENTIMENT
# ==========================================

def get_fear_greed():
    response = requests.get(
        "https://api.alternative.me/fng/",
        timeout=12,
        headers=HEADERS
    )
    response.raise_for_status()

    item = response.json()["data"][0]

    return int(item["value"]), item["value_classification"]


# ==========================================
# SIGNAL LOGIC
# ==========================================

def direction(score):
    if score > 0:
        return "long"
    elif score < 0:
        return "short"
    return "neutral"


def build_signal(t5, t15, t60, final_score):
    s5 = t5["score"]
    s15 = t15["score"]
    s60 = t60["score"]

    d5 = direction(s5)
    d15 = direction(s15)
    d60 = direction(s60)

    entry_aligned = (
        d5 == d15 and d5 != "neutral"
    )

    all_aligned = (
        entry_aligned and d15 == d60
    )

    signal = "صبر"
    status = "تأیید نشده"
    warning = ""

    if not entry_aligned:
        warning = "۵ و ۱۵ دقیقه هم‌جهت نیستند."

    elif d5 == "long" and final_score >= 1.5:
        signal = "لانگ ضعیف"
        status = "۵ و ۱۵ دقیقه صعودی"

        if all_aligned and final_score >= 2.5:
            signal = "لانگ قوی"
            status = "هر سه تایم‌فریم صعودی"

        elif d60 == "short":
            warning = "هشدار: روند ۱ ساعته مخالف لانگ است."

        elif d60 == "neutral":
            warning = "هشدار: روند ۱ ساعته خنثی است."

    elif d5 == "short" and final_score <= -1.5:
        signal = "شورت ضعیف"
        status = "۵ و ۱۵ دقیقه نزولی"

        if all_aligned and final_score <= -2.5:
            signal = "شورت قوی"
            status = "هر سه تایم‌فریم نزولی"

        elif d60 == "long":
            warning = "هشدار: روند ۱ ساعته مخالف شورت است."

        elif d60 == "neutral":
            warning = "هشدار: روند ۱ ساعته خنثی است."

    elif entry_aligned:
        warning = "امتیاز ترکیبی برای ورود کافی نیست."

    return signal, status, warning


# ==========================================
# MAIN APP
# ==========================================

st.title("📊 داشبورد تحلیل و پیش‌بینی بیت‌کوین")
st.caption("OKX Futures | تحلیل 5m + 15m + 1H")

st.info(
    "این داشبورد ابزار کمکی تحلیل تکنیکال است؛ "
    "سیگنال‌ها قطعی نیستند و باید با مدیریت ریسک بررسی شوند."
)

if st.button("🔄 دریافت و ارزیابی مجدد بازار", type="primary"):
    st.rerun()

try:
    with st.spinner("در حال دریافت اطلاعات بازار..."):

        # Fetch candles first
        raw5 = get_candles("5m")
        raw15 = get_candles("15m")
        raw60 = get_candles("1H")

        # Calculate indicators
        df5 = add_indicators(raw5)
        df15 = add_indicators(raw15)
        df60 = add_indicators(raw60)

        # Calculate timeframe scores BEFORE signal
        t5 = timeframe_analysis(df5)
        t15 = timeframe_analysis(df15)
        t60 = timeframe_analysis(df60)

        # Weighted combined score
        final_score = (
            t5["score"] * 0.25
            + t15["score"] * 0.35
            + t60["score"] * 0.40
        )

        # Current price
        live_price = float(
            api_get(
                "/api/v5/market/ticker",
                {"instId": SYMBOL}
            )[0]["last"]
        )

        # Signal calculation
        signal, signal_status, signal_warning = build_signal(
            t5, t15, t60, final_score
        )

        # Other market data
        fib = fibonacci_levels(df5)

        try:
            funding = get_funding()
        except Exception:
            funding = None

        try:
            open_interest = get_open_interest()
        except Exception:
            open_interest = None

        try:
            btc_d, usdt_d = get_dominance()
        except Exception:
            btc_d, usdt_d = None, None

        try:
            fear_value, fear_label = get_fear_greed()
        except Exception:
            fear_value, fear_label = None, None

    # ======================================
    # DASHBOARD
    # ======================================

    st.success("اطلاعات بازار دریافت شد.")

    a, b, c, d = st.columns(4)

    a.metric("BTC لحظه‌ای", f"${live_price:,.2f}")
    b.metric("سیگنال نهایی", signal)
    c.metric("امتیاز ترکیبی", f"{final_score:+.2f}")
    d.metric("وضعیت تایم‌فریم‌ها", signal_status)

    if signal_warning:
        st.warning(signal_warning)

    st.caption(
        "آخرین به‌روزرسانی: "
        + datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    )

    # ======================================
    # TIMEFRAME DETAILS
    # ======================================

    st.subheader("تحلیل چند تایم‌فریمی")

    cols = st.columns(3)

    timeframe_results = [
        ("۵ دقیقه", t5),
        ("۱۵ دقیقه", t15),
        ("۱ ساعت", t60)
    ]

    for col, (name, result) in zip(cols, timeframe_results):
        with col:
            st.markdown(f"### {name}")
            st.metric("روند", result["trend"])
            st.metric("امتیاز", f'{result["score"]:+}')
            st.metric("RSI", f'{result["rsi"]:.2f}')
            st.metric("EMA 20", f'{result["ema20"]:,.2f}')
            st.metric("EMA 50", f'{result["ema50"]:,.2f}')
            st.metric(
                "حجم نسبی",
                f'{result["relative_volume"]:.2f}x'
            )

    # ======================================
    # DOMINANCE
    # ======================================

    st.subheader("دامیننس بازار")

    dom1, dom2 = st.columns(2)

    if btc_d is not None:
        dom1.metric("BTC Dominance", f"{btc_d:.2f}%")
    else:
        dom1.metric("BTC Dominance", "داده ناموجود")

    if usdt_d is not None:
        dom2.metric("USDT Dominance", f"{usdt_d:.2f}%")
    else:
        dom2.metric("USDT Dominance", "داده ناموجود")

    st.caption(
        "دامیننس از داده‌های CoinGecko محاسبه می‌شود و "
        "ممکن است با تأخیر به‌روزرسانی شود."
    )

    # ======================================
    # FUTURES DATA
    # ======================================

    st.subheader("اطلاعات بازار فیوچرز")

    f1, f2 = st.columns(2)

    if funding is not None:
        f1.metric("Funding Rate", f"{funding:.5f}%")
    else:
        f1.metric("Funding Rate", "داده ناموجود")

    if open_interest is not None:
        f2.metric("Open Interest", f"{open_interest:,.2f}")
    else:
        f2.metric("Open Interest", "داده ناموجود")

    # ======================================
    # FEAR AND GREED
    # ======================================

    st.subheader("احساسات بازار")

    if fear_value is not None:
        st.metric(
            "Fear & Greed Index",
            f"{fear_value} - {fear_label}"
        )
    else:
        st.write("اطلاعات Fear & Greed در دسترس نیست.")

    # ======================================
    # FIBONACCI
    # ======================================

    st.subheader("سطوح فیبوناچی ۵ دقیقه")

    fib_df = pd.DataFrame(
        [
            {"سطح": level, "قیمت": price}
            for level, price in fib.items()
        ]
    )

    st.dataframe(
        fib_df.style.format({"قیمت": "{:,.2f}"}),
        use_container_width=True,
        hide_index=True
    )

    # ======================================
    # SUPPORT / RESISTANCE
    # ======================================

    st.subheader("حمایت و مقاومت")

    recent = df5.tail(100)

    support = recent["low"].min()
    resistance = recent["high"].max()

    sr1, sr2 = st.columns(2)

    sr1.metric("حمایت تقریبی", f"${support:,.2f}")
    sr2.metric("مقاومت تقریبی", f"${resistance:,.2f}")

    # ======================================
    # PRICE CHART
    # ======================================

    st.subheader("نمودار قیمت بیت‌کوین")

    chart_df = df5.tail(100).set_index("timestamp")

    st.line_chart(
        chart_df[["close", "ema20", "ema50", "gaussian"]],
        use_container_width=True
    )

    st.caption(
        "این نسخه از داده‌های عمومی OKX و CoinGecko استفاده می‌کند. "
        "جریان ETF، اخبار، داده‌های آن‌چین و معاملات نهنگ‌ها "
        "هنوز به‌صورت مستقیم به سیستم متصل نشده‌اند."
    )

except Exception as e:
    st.error("خطا در دریافت یا تحلیل اطلاعات بازار")
    st.code(str(e))
    st.info(
        "اتصال اینترنت، محدودیت API یا پاسخ سرویس داده را بررسی کن "
        "و دوباره دکمه دریافت اطلاعات را بزن."
    )
