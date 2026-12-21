
import streamlit as st
import pandas as pd
import numpy as np
import requests
from datetime import datetime

# =========================================================
# تنظیمات اصلی
# =========================================================

st.set_page_config(
    page_title="Crypto Futures AI Dashboard",
    page_icon="₿",
    layout="wide"
)

BASE_URL = "https://www.okx.com"
HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json"
}

INST_ID = "BTC-USDT-SWAP"

st.markdown("""
<style>
.stApp {
    background-color: #0b1120;
    color: #e5e7eb;
}
[data-testid="stMetric"] {
    background: #151e30;
    border: 1px solid #263449;
    padding: 13px;
    border-radius: 12px;
}
div[data-testid="stVerticalBlockBorderWrapper"] {
    background: #111a2b;
    border-radius: 12px;
}
h1, h2, h3 {
    color: #f1f5f9;
}
</style>
""", unsafe_allow_html=True)

# =========================================================
# توابع دریافت اطلاعات
# =========================================================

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
        raise Exception(result.get("msg", "خطای دریافت اطلاعات OKX"))

    return result.get("data", [])


@st.cache_data(ttl=10, show_spinner=False)
def get_candles(timeframe, limit=200):
    data = api_get(
        "/api/v5/market/candles",
        {
            "instId": INST_ID,
            "bar": timeframe,
            "limit": str(limit)
        }
    )

    if not data:
        raise Exception("اطلاعات کندل دریافت نشد.")

    columns = [
        "timestamp", "open", "high", "low", "close",
        "volume", "volume_currency", "volume_usdt", "confirm"
    ]

    df = pd.DataFrame(data, columns=columns)

    for col in [
        "open", "high", "low", "close",
        "volume", "volume_currency", "volume_usdt"
    ]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df["timestamp"] = pd.to_datetime(
        pd.to_numeric(df["timestamp"]),
        unit="ms"
    )

    df["confirm"] = df["confirm"].astype(str)

    # فقط کندل‌های بسته‌شده
    df = df[df["confirm"] == "1"].copy()

    df = df.sort_values("timestamp").reset_index(drop=True)
    df = df.dropna(subset=["close", "high", "low", "volume"])

    if len(df) < 60:
        raise Exception(f"تعداد کندل‌های {timeframe} کافی نیست.")

    return df


@st.cache_data(ttl=3, show_spinner=False)
def get_live_price():
    data = api_get(
        "/api/v5/market/ticker",
        {"instId": INST_ID}
    )

    if not data:
        raise Exception("قیمت لحظه‌ای دریافت نشد.")

    return float(data[0]["last"])


@st.cache_data(ttl=60, show_spinner=False)
def get_funding():
    data = api_get(
        "/api/v5/public/funding-rate",
        {"instId": INST_ID}
    )

    if not data:
        return None

    return float(data[0]["fundingRate"])


@st.cache_data(ttl=60, show_spinner=False)
def get_open_interest():
    data = api_get(
        "/api/v5/public/open-interest",
        {"instId": INST_ID}
    )

    if not data:
        return None

    return float(data[0]["oi"])


@st.cache_data(ttl=300, show_spinner=False)
def get_dominance():
    """
    دریافت BTC.D و USDT.D با یک درخواست.
    اگر CoinGecko دامیننس USDT را ارائه نکند،
    مقدار آن به‌صورت ناموجود نمایش داده می‌شود.
    """

    response = requests.get(
        "https://api.coingecko.com/api/v3/global",
        headers=HEADERS,
        timeout=15
    )

    response.raise_for_status()

    data = response.json()["data"]
    percentages = data["market_cap_percentage"]

    btc_d = percentages.get("btc")
    usdt_d = percentages.get("usdt")

    btc_d = float(btc_d) if btc_d is not None else None
    usdt_d = float(usdt_d) if usdt_d is not None else None

    return btc_d, usdt_d


@st.cache_data(ttl=300, show_spinner=False)
def get_fear_greed():
    response = requests.get(
        "https://api.alternative.me/fng/",
        timeout=15,
        headers=HEADERS
    )

    response.raise_for_status()

    data = response.json()["data"][0]

    return int(data["value"]), data["value_classification"]


# =========================================================
# محاسبه اندیکاتورها
# =========================================================

def add_indicators(df):
    df = df.copy()

    close = df["close"]
    high = df["high"]
    low = df["low"]
    volume = df["volume"]

    # EMA
    df["EMA20"] = close.ewm(span=20, adjust=False).mean()
    df["EMA50"] = close.ewm(span=50, adjust=False).mean()

    # RSI
    delta = close.diff()

    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.ewm(
        alpha=1 / 14,
        min_periods=14,
        adjust=False
    ).mean()

    avg_loss = loss.ewm(
        alpha=1 / 14,
        min_periods=14,
        adjust=False
    ).mean()

    rs = avg_gain / avg_loss.replace(0, np.nan)

    df["RSI"] = 100 - (100 / (1 + rs))
    df["RSI"] = df["RSI"].fillna(50)

    # MACD
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()

    df["MACD"] = ema12 - ema26
    df["MACD_SIGNAL"] = df["MACD"].ewm(
        span=9,
        adjust=False
    ).mean()

    df["MACD_HIST"] = df["MACD"] - df["MACD_SIGNAL"]

    # VWAP تقریبی در پنجره 20 کندلی
    typical_price = (high + low + close) / 3

    rolling_volume = volume.rolling(20).sum()

    df["VWAP"] = (
        (typical_price * volume).rolling(20).sum()
        / rolling_volume.replace(0, np.nan)
    )

    # حجم نسبی
    df["VOL_AVG"] = volume.rolling(20).mean()

    df["REL_VOL"] = (
        volume / df["VOL_AVG"].replace(0, np.nan)
    ).fillna(0)

    # میانگین گاوسی
    window = 20
    weights = np.exp(
        -0.5 * (np.linspace(-2, 2, window) ** 2)
    )
    weights = weights / weights.sum()

    df["GAUSSIAN"] = close.rolling(window).apply(
        lambda x: np.dot(x, weights),
        raw=True
    )

    # ATR
    previous_close = close.shift(1)

    tr = pd.concat(
        [
            high - low,
            (high - previous_close).abs(),
            (low - previous_close).abs()
        ],
        axis=1
    ).max(axis=1)

    df["ATR"] = tr.ewm(
        alpha=1 / 14,
        adjust=False
    ).mean()

    return df


# =========================================================
# واگرایی RSI
# =========================================================

def detect_rsi_divergence(df):
    """
    واگرایی با استفاده از دو پیوت آخر.
    برای جلوگیری از استفاده از داده آینده،
    پیوت‌ها باید در کندل‌های بسته‌شده باشند.
    """

    if len(df) < 15:
        return "نامشخص"

    lows = []
    highs = []

    for i in range(2, len(df) - 2):
        price_low = df["low"].iloc[i]
        price_high = df["high"].iloc[i]

        if (
            price_low < df["low"].iloc[i - 1]
            and price_low < df["low"].iloc[i - 2]
            and price_low < df["low"].iloc[i + 1]
            and price_low < df["low"].iloc[i + 2]
        ):
            lows.append(i)

        if (
            price_high > df["high"].iloc[i - 1]
            and price_high > df["high"].iloc[i - 2]
            and price_high > df["high"].iloc[i + 1]
            and price_high > df["high"].iloc[i + 2]
        ):
            highs.append(i)

    if len(lows) >= 2:
        a, b = lows[-2], lows[-1]

        price_a = df["low"].iloc[a]
        price_b = df["low"].iloc[b]

        rsi_a = df["RSI"].iloc[a]
        rsi_b = df["RSI"].iloc[b]

        if price_b < price_a and rsi_b > rsi_a:
            return "واگرایی مثبت"

    if len(highs) >= 2:
        a, b = highs[-2], highs[-1]

        price_a = df["high"].iloc[a]
        price_b = df["high"].iloc[b]

        rsi_a = df["RSI"].iloc[a]
        rsi_b = df["RSI"].iloc[b]

        if price_b > price_a and rsi_b < rsi_a:
            return "واگرایی منفی"

    return "واگرایی مشخصی دیده نشد"


# =========================================================
# تحلیل شکست حمایت و مقاومت
# =========================================================

def detect_breakout(df):
    if len(df) < 30:
        return "داده کافی نیست", None, None

    last = df.iloc[-1]

    # محدوده کندل‌های قبل از کندل فعلی
    previous = df.iloc[-21:-1]

    resistance = float(previous["high"].max())
    support = float(previous["low"].min())

    close = float(last["close"])
    high = float(last["high"])
    low = float(last["low"])
    rel_vol = float(last["REL_VOL"])

    # شکست مقاومت
    if close > resistance:
        if rel_vol >= 1.2:
            return "شکست صعودی با حجم", support, resistance
        return "شکست صعودی ضعیف", support, resistance

    # شکست فیک مقاومت
    if high > resistance and close < resistance:
        return "احتمال شکست فیک مقاومت", support, resistance

    # شکست حمایت
    if close < support:
        if rel_vol >= 1.2:
            return "شکست نزولی با حجم", support, resistance
        return "شکست نزولی ضعیف", support, resistance

    # شکست فیک حمایت
    if low < support and close > support:
        return "احتمال شکست فیک حمایت", support, resistance

    return "قیمت داخل محدوده است", support, resistance


# =========================================================
# تحلیل هر تایم‌فریم
# =========================================================

def timeframe_analysis(df, name):
    last = df.iloc[-1]

    score = 0

    price = float(last["close"])
    rsi = float(last["RSI"])
    macd_hist = float(last["MACD_HIST"])
    ema20 = float(last["EMA20"])
    ema50 = float(last["EMA50"])
    vwap = float(last["VWAP"]) if pd.notna(last["VWAP"]) else price
    gaussian = (
        float(last["GAUSSIAN"])
        if pd.notna(last["GAUSSIAN"])
        else price
    )
    rel_vol = float(last["REL_VOL"])
    atr = float(last["ATR"])

    # روند گاوسی
    if price > gaussian:
        score += 1
    else:
        score -= 1

    # RSI
    if rsi > 55:
        score += 1
    elif rsi < 45:
        score -= 1

    # MACD
    if macd_hist > 0:
        score += 1
    elif macd_hist < 0:
        score -= 1

    # VWAP
    if price > vwap:
        score += 1
    else:
        score -= 1

    # EMA
    if ema20 > ema50:
        score += 1
    else:
        score -= 1

    # حجم
    if rel_vol >= 1.5:
        if price > float(df["close"].iloc[-2]):
            score += 1
        elif price < float(df["close"].iloc[-2]):
            score -= 1

    if score >= 2:
        direction = "صعودی"
    elif score <= -2:
        direction = "نزولی"
    else:
        direction = "خنثی"

    divergence = detect_rsi_divergence(df)

    breakout, support, resistance = detect_breakout(df)

    return {
        "name": name,
        "score": score,
        "direction": direction,
        "price": price,
        "rsi": rsi,
        "macd": macd_hist,
        "ema20": ema20,
        "ema50": ema50,
        "vwap": vwap,
        "gaussian": gaussian,
        "rel_vol": rel_vol,
        "atr": atr,
        "divergence": divergence,
        "breakout": breakout,
        "support": support,
        "resistance": resistance
    }


# =========================================================
# ساخت سیگنال چندتایم‌فریمی
# =========================================================

def build_signal(a5, a15, a1h):
    weighted_score = (
        a5["score"] * 0.25
        + a15["score"] * 0.35
        + a1h["score"] * 0.40
    )

    same_short = (
        a5["direction"] == a15["direction"]
        and a5["direction"] != "خنثی"
    )

    all_same = (
        same_short
        and a15["direction"] == a1h["direction"]
    )

    if all_same and weighted_score >= 2:
        signal = "لانگ"
        scenario = "هم‌جهتی سه تایم‌فریم"
        confirmed = True

    elif all_same and weighted_score <= -2:
        signal = "شورت"
        scenario = "هم‌جهتی سه تایم‌فریم"
        confirmed = True

    elif same_short and a5["direction"] == "صعودی":
        signal = "صبر"
        scenario = "احتمال لانگ خلاف روند یک‌ساعته"
        confirmed = False

    elif same_short and a5["direction"] == "نزولی":
        signal = "صبر"
        scenario = "احتمال شورت خلاف روند یک‌ساعته"
        confirmed = False

    else:
        signal = "صبر"
        scenario = "عدم توافق تایم‌فریم‌ها"
        confirmed = False

    return {
        "score": weighted_score,
        "signal": signal,
        "scenario": scenario,
        "confirmed": confirmed
    }


# =========================================================
# محدوده ورود، حد ضرر و اهداف
# =========================================================

def build_trade_plan(signal, price, atr, support, resistance):
    if signal not in ["لانگ", "شورت"] or atr <= 0:
        return None

    if signal == "لانگ":
        entry_low = price - (0.20 * atr)
        entry_high = price + (0.10 * atr)

        entry_mid = (entry_low + entry_high) / 2

        stop_loss = min(
            entry_low - (1.5 * atr),
            support - (0.15 * atr)
        )

        risk = entry_mid - stop_loss

        if risk <= 0:
            return None

        target1 = entry_mid + risk
        target2 = entry_mid + (2 * risk)

    else:
        entry_low = price - (0.10 * atr)
        entry_high = price + (0.20 * atr)

        entry_mid = (entry_low + entry_high) / 2

        stop_loss = max(
            entry_high + (1.5 * atr),
            resistance + (0.15 * atr)
        )

        risk = stop_loss - entry_mid

        if risk <= 0:
            return None

        target1 = entry_mid - risk
        target2 = entry_mid - (2 * risk)

    return {
        "entry_low": entry_low,
        "entry_high": entry_high,
        "stop_loss": stop_loss,
        "target1": target1,
        "target2": target2
    }


# =========================================================
# نمایش کارت‌ها
# =========================================================

def show_metric(title, value, help_text=None):
    st.metric(
        label=title,
        value=value,
        help=help_text
    )


def show_timeframe_card(result):
    with st.container(border=True):
        st.subheader(result["name"])

        if result["direction"] == "صعودی":
            st.success(result["direction"])
        elif result["direction"] == "نزولی":
            st.error(result["direction"])
        else:
            st.warning(result["direction"])

        c1, c2 = st.columns(2)

        c1.metric("امتیاز", result["score"])
        c2.metric("RSI", f'{result["rsi"]:.2f}')

        c1.metric("EMA 20", f'{result["ema20"]:,.2f}')
        c2.metric("EMA 50", f'{result["ema50"]:,.2f}')

        c1.metric("حجم نسبی", f'{result["rel_vol"]:.2f}x')
        c2.metric("ATR", f'{result["atr"]:.2f}')

        st.caption("واگرایی RSI: " + result["divergence"])
        st.caption("وضعیت شکست: " + result["breakout"])


# =========================================================
# سربرگ داشبورد
# =========================================================

st.title("₿ داشبورد هوشمند تحلیل فیوچرز بیت‌کوین")

st.caption(
    "منبع قیمت و کندل: OKX | بازار: BTC-USDT-SWAP | "
    "تایم‌فریم اصلی تصمیم: ۵ دقیقه"
)

col_refresh, col_time = st.columns([1, 3])

with col_refresh:
    if st.button("🔄 بروزرسانی اطلاعات", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

with col_time:
    st.caption(
        "زمان دریافت: " + datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    )


# =========================================================
# دریافت و تحلیل اصلی
# =========================================================

try:
    with st.spinner("در حال دریافت اطلاعات بازار..."):

        price = get_live_price()

        df5 = add_indicators(get_candles("5m"))
        df15 = add_indicators(get_candles("15m"))
        df1h = add_indicators(get_candles("1H"))

        a5 = timeframe_analysis(df5, "۵ دقیقه")
        a15 = timeframe_analysis(df15, "۱۵ دقیقه")
        a1h = timeframe_analysis(df1h, "۱ ساعت")

        final = build_signal(a5, a15, a1h)

except Exception as e:
    st.error("خطا در دریافت یا تحلیل اطلاعات بازار:")
    st.code(str(e))
    st.info(
        "اتصال اینترنت، دسترسی به OKX یا محدودیت API را بررسی کن. "
        "سپس دوباره بروزرسانی را بزن."
    )
    st.stop()


# =========================================================
# قیمت و سیگنال اصلی
# =========================================================

st.divider()

st.subheader("قیمت و تصمیم بازار")

c1, c2, c3 = st.columns(3)

with c1:
    show_metric("قیمت لحظه‌ای BTC", f"${price:,.2f}")

with c2:
    if final["signal"] == "لانگ":
        st.success("سیگنال: لانگ")
    elif final["signal"] == "شورت":
        st.error("سیگنال: شورت")
    else:
        st.warning("سیگنال: صبر")

with c3:
    show_metric("امتیاز ترکیبی", f'{final["score"]:+.2f}')

st.info("سناریوی بازار: " + final["scenario"])

if not final["confirmed"]:
    st.warning(
        "ورود تأییدشده نداریم. تا هم‌جهتی تایم‌فریم‌ها و تأیید شرایط ورود صبر کن."
    )


# =========================================================
# تحلیل سه تایم‌فریم
# =========================================================

st.divider()
st.subheader("تحلیل چندتایم‌فریمی")

c1, c2, c3 = st.columns(3)

with c1:
    show_timeframe_card(a5)

with c2:
    show_timeframe_card(a15)

with c3:
    show_timeframe_card(a1h)


# =========================================================
# بررسی واگرایی و شکست‌ها
# =========================================================

st.divider()
st.subheader("واگرایی RSI و شکست حمایت و مقاومت")

for result in [a5, a15, a1h]:
    with st.container(border=True):
        st.markdown(f"**{result['name']}**")

        if result["divergence"] == "واگرایی مثبت":
            st.success(result["divergence"])
        elif result["divergence"] == "واگرایی منفی":
            st.error(result["divergence"])
        else:
            st.caption(result["divergence"])

        breakout = result["breakout"]

        if "فیک" in breakout:
            st.warning(breakout)
        elif "شکست" in breakout:
            st.info(breakout)
        else:
            st.caption(breakout)


# =========================================================
# اطلاعات فیوچرز
# =========================================================

st.divider()
st.subheader("اطلاعات بازار فیوچرز")

f1, f2 = st.columns(2)

try:
    funding = get_funding()

    if funding is not None:
        with f1:
            show_metric(
                "Funding Rate",
                f"{funding * 100:.5f}%"
            )
    else:
        f1.metric("Funding Rate", "ناموجود")

except Exception:
    f1.metric("Funding Rate", "ناموجود")


try:
    oi = get_open_interest()

    if oi is not None:
        with f2:
            show_metric(
                "Open Interest",
                f"{oi:,.2f}"
            )
    else:
        f2.metric("Open Interest", "ناموجود")

except Exception:
    f2.metric("Open Interest", "ناموجود")


st.caption(
    "Funding مثبت معمولاً به معنی پرداخت فاندینگ از سوی لانگ‌ها به شورت‌هاست؛ "
    "اما به‌تنهایی سیگنال خرید یا فروش نیست."
)


# =========================================================
# دامیننس BTC و USDT
# =========================================================

st.divider()
st.subheader("دامیننس بازار")

d1, d2 = st.columns(2)

try:
    btc_d, usdt_d = get_dominance()

    with d1:
        if btc_d is not None:
            show_metric("BTC Dominance", f"{btc_d:.2f}%")
        else:
            st.metric("BTC Dominance", "ناموجود")

    with d2:
        if usdt_d is not None:
            show_metric("USDT Dominance", f"{usdt_d:.2f}%")
        else:
            st.metric("USDT Dominance", "ناموجود")

    if btc_d is not None and usdt_d is not None:
        st.caption(
            "افزایش USDT.D می‌تواند نشانه افزایش تمایل بازار به نقدینگی دلاری باشد؛ "
            "اما جهت بازار را به‌تنهایی مشخص نمی‌کند."
        )

except Exception as e:
    d1.metric("BTC Dominance", "ناموجود")
    d2.metric("USDT Dominance", "ناموجود")

    st.caption(
        "اطلاعات دامیننس دریافت نشد. ممکن است محدودیت درخواست CoinGecko فعال شده باشد. "
        "اطلاعات ناموجود به‌عنوان صفر در تحلیل استفاده نمی‌شود."
    )


# =========================================================
# شاخص ترس و طمع
# =========================================================

st.divider()
st.subheader("شاخص ترس و طمع بازار")

try:
    fg_value, fg_text = get_fear_greed()

    g1, g2 = st.columns(2)

    with g1:
        show_metric("Fear & Greed", fg_value)

    with g2:
        st.metric("وضعیت بازار", fg_text)

except Exception:
    st.warning("شاخص ترس و طمع در حال حاضر در دسترس نیست.")


# =========================================================
# حمایت، مقاومت و فیبوناچی
# =========================================================

st.divider()
st.subheader("سطوح مهم قیمت")

recent = df1h.tail(100)

support = float(recent["low"].min())
resistance = float(recent["high"].max())

if resistance > support:
    fib_range = resistance - support

    fib_236 = resistance - fib_range * 0.236
    fib_382 = resistance - fib_range * 0.382
    fib_500 = resistance - fib_range * 0.500
    fib_618 = resistance - fib_range * 0.618
    fib_786 = resistance - fib_range * 0.786

    x1, x2, x3 = st.columns(3)

    x1.metric("حمایت تقریبی ۱ ساعته", f"${support:,.2f}")
    x2.metric("مقاومت تقریبی ۱ ساعته", f"${resistance:,.2f}")
    x3.metric("قیمت فعلی", f"${price:,.2f}")

    with st.expander("مشاهده سطوح فیبوناچی"):
        fib_df = pd.DataFrame({
            "سطح": ["23.6%", "38.2%", "50%", "61.8%", "78.6%"],
            "قیمت": [
                fib_236,
                fib_382,
                fib_500,
                fib_618,
                fib_786
            ]
        })

        st.dataframe(
            fib_df.style.format({"قیمت": "${:,.2f}"}),
            use_container_width=True,
            hide_index=True
        )


# =========================================================
# محدوده ورود و حد ضرر و اهداف
# =========================================================

st.divider()
st.subheader("برنامه احتمالی معامله")

if final["confirmed"] and final["signal"] in ["لانگ", "شورت"]:

    # برای برنامه معامله از ATR تایم‌فریم ۵ دقیقه استفاده می‌شود.
    plan = build_trade_plan(
        final["signal"],
        price,
        a5["atr"],
        support,
        resistance
    )

    if plan is not None:

        st.caption(
            "این محدوده‌ها بر اساس قیمت فعلی و ATR محاسبه شده‌اند؛ "
            "سفارش واقعی ثبت نمی‌کنند."
        )

        p1, p2, p3 = st.columns(3)

        p1.metric(
            "محدوده ورود",
            f'{plan["entry_low"]:,.2f} تا {plan["entry_high"]:,.2f}'
        )

        p2.metric(
            "حد ضرر",
            f'{plan["stop_loss"]:,.2f}'
        )

        p3.metric(
            "هدف اول",
            f'{plan["target1"]:,.2f}'
        )

        st.success(
            f'هدف دوم: ${plan["target2"]:,.2f}'
        )

    else:
        st.warning("برای محاسبه برنامه معامله، داده کافی وجود ندارد.")

else:
    st.warning(
        "تا زمانی که تایم‌فریم‌های ۵، ۱۵ دقیقه و ۱ ساعت هم‌جهت نشوند، "
        "محدوده ورود تأییدشده نمایش داده نمی‌شود."
    )


# =========================================================
# نمودار قیمت
# =========================================================

st.divider()
st.subheader("نمودار BTC - تایم‌فریم ۵ دقیقه")

chart_df = df5.tail(100).copy()

chart_df = chart_df.set_index("timestamp")

chart_data = chart_df[
    ["close", "EMA20", "EMA50", "GAUSSIAN"]
].rename(
    columns={
        "close": "قیمت",
        "EMA20": "EMA 20",
        "EMA50": "EMA 50",
        "GAUSSIAN": "میانگین گاوسی"
    }
)

st.line_chart(
    chart_data,
    use_container_width=True,
    height=400
)


# =========================================================
# اطلاعات آخرین کندل‌ها
# =========================================================

with st.expander("مشاهده اطلاعات آخرین کندل‌ها"):

    st.markdown("**۵ دقیقه**")
    st.dataframe(
        df5.tail(10).sort_values("timestamp", ascending=False),
        use_container_width=True,
        hide_index=True
    )

    st.markdown("**۱۵ دقیقه**")
    st.dataframe(
        df15.tail(10).sort_values("timestamp", ascending=False),
        use_container_width=True,
        hide_index=True
    )

    st.markdown("**۱ ساعت**")
    st.dataframe(
        df1h.tail(10).sort_values("timestamp", ascending=False),
        use_container_width=True,
        hide_index=True
    )


# =========================================================
# توضیحات و محدودیت‌ها
# =========================================================

st.divider()

st.caption("""
منابع فعلی:
- کندل، قیمت، Funding و Open Interest: OKX
- BTC Dominance و USDT Dominance: CoinGecko
- Fear & Greed: Alternative.me

نکته:
این نسخه هنوز به داده‌های ETF، تراکنش نهنگ‌ها، داده‌های آن‌چین،
اخبار لحظه‌ای و تقویم اقتصاد کلان متصل نیست.
VWAP در این نسخه تقریبی و مبتنی بر پنجره ۲۰ کندلی است.
سیگنال‌ها ابزار کمکی تحلیل هستند و تضمین سود یا پیش‌بینی قطعی نیستند.
""")
