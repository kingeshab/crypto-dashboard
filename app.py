
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import requests
import streamlit as st

st.set_page_config(
    page_title="Crypto Signal Desk",
    page_icon="₿",
    layout="wide"
)

st.markdown("""
<style>
.stApp {background:#0b1220;color:#e8eef8}
[data-testid="stMetric"] {
    background:#172338;
    padding:14px;
    border-radius:12px
}
.block-container {padding-top:1.2rem}
</style>
""", unsafe_allow_html=True)

OKX = "https://www.okx.com"
CG = "https://api.coingecko.com/api/v3"
INST = "BTC-USDT-SWAP"
HEADERS = {"User-Agent": "CryptoSignalDesk/3.0"}


def request_json(url, params=None):
    r = requests.get(
        url, params=params,
        headers=HEADERS, timeout=15
    )
    r.raise_for_status()
    return r.json()


def okx_data(path, params):
    data = request_json(OKX + path, params)
    if data.get("code") != "0":
        raise ValueError(data.get("msg", "OKX error"))
    return data.get("data", [])


@st.cache_data(ttl=15, show_spinner=False)
def get_candles(bar):
    raw = okx_data(
        "/api/v5/market/candles",
        {"instId": INST, "bar": bar, "limit": "220"}
    )

    closed = [x for x in raw if x[8] == "1"]
    closed.reverse()

    if len(closed) < 50:
        raise ValueError(f"کندل کافی برای {bar} وجود ندارد")

    df = pd.DataFrame(
        closed,
        columns=[
            "time", "open", "high", "low",
            "close", "volume", "vol_coin",
            "vol_quote", "confirm"
        ]
    )

    for col in [
        "open", "high", "low", "close",
        "volume", "vol_coin", "vol_quote"
    ]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df["time"] = pd.to_numeric(df["time"])
    df = df.dropna().reset_index(drop=True)
    return df


def add_indicators(df):
    df = df.copy()

    close = df["close"]
    high = df["high"]
    low = df["low"]
    volume = df["vol_coin"].replace(0, np.nan)

    # RSI
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(
        alpha=1/14, adjust=False
    ).mean()
    loss = (-delta.clip(upper=0)).ewm(
        alpha=1/14, adjust=False
    ).mean()

    rs = gain / loss.replace(0, np.nan)
    df["rsi"] = 100 - (100 / (1 + rs))

    # MACD
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    df["macd"] = ema12 - ema26
    df["macd_signal"] = df["macd"].ewm(
        span=9, adjust=False
    ).mean()
    df["macd_hist"] = df["macd"] - df["macd_signal"]

    # Gaussian Filter: Gaussian weighted moving average
    weights = np.exp(
        -0.5 * ((np.arange(20) - 19) / 5) ** 2
    )
    weights = weights / weights.sum()

    df["gaussian"] = close.rolling(20).apply(
        lambda x: np.dot(x, weights),
        raw=True
    )

    # VWAP approximation over last 20 candles
    typical = (high + low + close) / 3
    df["vwap"] = (
        (typical * volume).rolling(20).sum()
        / volume.rolling(20).sum()
    )

    # Relative volume
    df["volume_avg"] = volume.rolling(20).mean()
    df["volume_ratio"] = volume / df["volume_avg"]

    # EMA trend
    df["ema20"] = close.ewm(span=20, adjust=False).mean()
    df["ema50"] = close.ewm(span=50, adjust=False).mean()

    return df


def timeframe_analysis(bar):
    df = add_indicators(get_candles(bar))
    last = df.iloc[-1]
    previous = df.iloc[-2]

    score = 0
    details = []

    # Gaussian trend
    gaussian_up = (
        last["close"] > last["gaussian"]
        and last["gaussian"] > previous["gaussian"]
    )
    gaussian_down = (
        last["close"] < last["gaussian"]
        and last["gaussian"] < previous["gaussian"]
    )

    if gaussian_up:
        score += 2
        details.append(("Gaussian", "صعودی", 1))
    elif gaussian_down:
        score -= 2
        details.append(("Gaussian", "نزولی", -1))
    else:
        details.append(("Gaussian", "خنثی", 0))

    # RSI
    if last["rsi"] > 55:
        score += 1
        details.append(("RSI", f"{last['rsi']:.1f}", 1))
    elif last["rsi"] < 45:
        score -= 1
        details.append(("RSI", f"{last['rsi']:.1f}", -1))
    else:
        details.append(("RSI", f"{last['rsi']:.1f}", 0))

    # MACD
    if last["macd_hist"] > 0:
        score += 1
        details.append(("MACD", "مثبت", 1))
    else:
        score -= 1
        details.append(("MACD", "منفی", -1))

    # VWAP
    if last["close"] > last["vwap"]:
        score += 1
        details.append(("VWAP", "بالای VWAP", 1))
    else:
        score -= 1
        details.append(("VWAP", "پایین VWAP", -1))

    # Volume confirmation
    vr = last["volume_ratio"]
    if pd.notna(vr) and vr >= 1.5:
        volume_state = "حجم بالا"
        volume_vote = 1 if last["close"] > previous["close"] else -1
        score += volume_vote
    else:
        volume_state = "حجم عادی"
        volume_vote = 0

    details.append(("Volume", volume_state, volume_vote))

    # Fibonacci levels based on recent 100 candles
    swing = df.tail(100)
    swing_high = float(swing["high"].max())
    swing_low = float(swing["low"].min())
    diff = swing_high - swing_low

    fib = {
        "0.382": swing_high - diff * 0.382,
        "0.500": swing_high - diff * 0.500,
        "0.618": swing_high - diff * 0.618,
        "0.786": swing_high - diff * 0.786,
    }

    return {
        "df": df,
        "score": score,
        "details": details,
        "price": float(last["close"]),
        "rsi": float(last["rsi"]),
        "volume_ratio": float(vr) if pd.notna(vr) else None,
        "gaussian": float(last["gaussian"]),
        "vwap": float(last["vwap"]),
        "macd_hist": float(last["macd_hist"]),
        "fib": fib,
        "high": swing_high,
        "low": swing_low,
        "candle_time": int(last["time"])
    }


@st.cache_data(ttl=15, show_spinner=False)
def get_derivatives():
    result = {"errors": []}

    try:
        data = okx_data(
            "/api/v5/public/funding-rate",
            {"instId": INST}
        )
        result["funding"] = float(data[0]["fundingRate"]) * 100
    except Exception as e:
        result["funding"] = None
        result["errors"].append("Funding: " + str(e))

    try:
        data = okx_data(
            "/api/v5/public/open-interest",
            {"instType": "SWAP", "instId": INST}
        )
        result["oi"] = float(data[0]["oi"])
        result["oi_coin"] = float(data[0].get("oiCcy", 0))
    except Exception as e:
        result["oi"] = None
        result["oi_coin"] = None
        result["errors"].append("Open Interest: " + str(e))

    try:
        data = okx_data(
            "/api/v5/market/ticker",
            {"instId": INST}
        )
        result["live_price"] = float(data[0]["last"])
    except Exception as e:
        result["live_price"] = None
        result["errors"].append("Ticker: " + str(e))

    return result


@st.cache_data(ttl=60, show_spinner=False)
def get_dominance():
    global_data = request_json(CG + "/global")
    global_cap = float(
        global_data["data"]["total_market_cap"]["usd"]
    )

    coins = request_json(
        CG + "/coins/markets",
        {
            "vs_currency": "usd",
            "ids": "bitcoin,tether",
            "price_change_percentage": "24h"
        }
    )

    caps = {coin["id"]: float(coin["market_cap"]) for coin in coins}

    return {
        "btc": caps["bitcoin"] / global_cap * 100,
        "usdt": caps["tether"] / global_cap * 100
    }


def dominance_history():
    now = time.time()

    try:
        data = get_dominance()

        if "dom_history" not in st.session_state:
            st.session_state.dom_history = []

        history = st.session_state.dom_history

        if not history or now - history[-1]["time"] >= 60:
            history.append({
                "time": now,
                "btc": data["btc"],
                "usdt": data["usdt"]
            })

        st.session_state.dom_history = [
            x for x in history if now - x["time"] <= 3600
        ]

        history = st.session_state.dom_history

        if len(history) >= 2 and now - history[0]["time"] >= 300:
            old = min(
                history,
                key=lambda x: abs((now - x["time"]) - 300)
            )
            data["btc_change"] = data["btc"] - old["btc"]
            data["usdt_change"] = data["usdt"] - old["usdt"]
            data["history_ready"] = True
        else:
            data["btc_change"] = None
            data["usdt_change"] = None
            data["history_ready"] = False

        return data, None

    except Exception as e:
        return None, str(e)


def direction_label(score):
    if score >= 4:
        return "لانگ قوی"
    if score >= 2:
        return "لانگ"
    if score <= -4:
        return "شورت قوی"
    if score <= -2:
        return "شورت"
    return "صبر"


st.title("₿ Crypto Signal Desk")
st.caption(
    "OKX Futures · تحلیل چندتایم‌فریمی · 5m / 15m / 1H"
)

with st.sidebar:
    st.header("تنظیمات")
    refresh = st.selectbox(
        "تازه‌سازی صفحه",
        ["۱۵ ثانیه", "۳۰ ثانیه", "۶۰ ثانیه"],
        index=0
    )

    st.caption(
        "کندل‌های بسته‌شده مبنای اندیکاتورها هستند؛ "
        "قیمت لحظه‌ای برای نمایش و بررسی موقعیت استفاده می‌شود."
    )

    st.divider()
    st.markdown("**یادداشت بنیادی**")
    macro = st.text_area(
        "اقتصاد کلان / ETF / اخبار",
        placeholder="یادداشت تحلیلی..."
    )

seconds = {
    "۱۵ ثانیه": 15,
    "۳۰ ثانیه": 30,
    "۶۰ ثانیه": 60
}[refresh]


@st.fragment(run_every=seconds)
def dashboard():

    with st.spinner("در حال تحلیل بازار..."):
        try:
            t5 = timeframe_analysis("5m")
            t15 = timeframe_analysis("15m")
            t60 = timeframe_analysis("1H")
            derivatives = get_derivatives()
        except Exception as e:
            st.error("خطا در دریافت اطلاعات OKX: " + str(e))
            return

        dominance, dom_error = dominance_history()

    # Weighted multi-timeframe score
    weighted = (
        t5["score"] * 0.25
        + t15["score"] * 0.35
        + t60["score"] * 0.40
    )

    # Dominance votes
    dom_score = 0
    dom_notes = []

    if dominance and dominance["history_ready"]:
        ud = dominance["usdt_change"]
        bd = dominance["btc_change"]

        # Rising USDT dominance can indicate risk-off conditions
        if ud > 0.03:
            dom_score -= 1
            dom_notes.append("USDT.D صعودی")
        elif ud < -0.03:
            dom_score += 1
            dom_notes.append("USDT.D نزولی")

        # BTC dominance rising can indicate BTC relative strength
        if bd > 0.03:
            dom_score += 1
            dom_notes.append("BTC.D صعودی")
        elif bd < -0.03:
            dom_score -= 1
            dom_notes.append("BTC.D نزولی")

    final_score = weighted + dom_score * 0.5

    signal = direction_label(final_score)

    # Higher timeframe agreement
    higher_agree = (
        (t15["score"] > 0 and t60["score"] > 0)
        or (t15["score"] < 0 and t60["score"] < 0)
    )

    if not higher_agree:
        signal = "صبر"
        st.warning(
            "تایم‌فریم ۱۵ دقیقه و ۱ ساعت هم‌جهت نیستند؛ "
            "سیگنال ورود تأیید نشده است."
        )

    live_price = derivatives.get("live_price") or t5["price"]

    a, b, c, d = st.columns(4)
    a.metric("BTC لحظه‌ای", f"${live_price:,.2f}")
    b.metric("سیگنال نهایی", signal)
    c.metric("امتیاز ترکیبی", f"{final_score:+.2f}")
    d.metric("تأیید تایم بالاتر", "بله" if higher_agree else "خیر")

    st.divider()
    st.subheader("تحلیل چندتایم‌فریمی")

    cols = st.columns(3)

    for col, name, item in [
        (cols[0], "۵ دقیقه | ورود", t5),
        (cols[1], "۱۵ دقیقه | تأیید", t15),
        (cols[2], "۱ ساعت | روند اصلی", t60)
    ]:
        with col:
            st.markdown(f"**{name}**")
            st.metric("امتیاز", f"{item['score']:+d}")
            st.metric("RSI", f"{item['rsi']:.1f}")
            st.metric("Gaussian", f"${item['gaussian']:,.2f}")
            st.metric("VWAP", f"${item['vwap']:,.2f}")

    st.divider()
    st.subheader("نمودار قیمت ۵ دقیقه‌ای")

    chart = t5["df"].tail(80).copy()
    chart.index = pd.to_datetime(
        chart["time"], unit="ms", utc=True
    )

    st.line_chart(
        chart[["close", "gaussian", "vwap"]],
        height=320
    )

    st.subheader("فیبوناچی ۵ دقیقه‌ای")

    fib_rows = [
        ["Swing High", t5["high"]],
        ["0.382", t5["fib"]["0.382"]],
        ["0.500", t5["fib"]["0.500"]],
        ["0.618", t5["fib"]["0.618"]],
        ["0.786", t5["fib"]["0.786"]],
        ["Swing Low", t5["low"]]
    ]

    st.dataframe(
        pd.DataFrame(fib_rows, columns=["سطح", "قیمت"]),
        use_container_width=True,
        hide_index=True
    )

    st.subheader("دامیننس بازار")

    if dominance:
        x, y = st.columns(2)
        x.metric("BTC.D", f"{dominance['btc']:.3f}%")
        y.metric("USDT.D", f"{dominance['usdt']:.3f}%")

        if dominance["history_ready"]:
            x, y = st.columns(2)
            x.metric(
                "تغییر BTC.D در حدود ۵ دقیقه",
                f"{dominance['btc_change']:+.4f}%"
            )
            y.metric(
                "تغییر USDT.D در حدود ۵ دقیقه",
                f"{dominance['usdt_change']:+.4f}%"
            )
        else:
            st.info(
                "برای محاسبه تغییر ۵ دقیقه‌ای دامیننس، "
                "حداقل ۵ دقیقه داده جمع‌آوری لازم است."
            )
    else:
        st.warning("داده دامیننس دریافت نشد: " + str(dom_error))

    st.subheader("Funding و Open Interest")

    x, y = st.columns(2)
    x.metric(
        "Funding",
        f"{derivatives['funding']:.5f}%"
        if derivatives.get("funding") is not None else "ناموجود"
    )
    y.metric(
        "Open Interest",
        f"{derivatives['oi']:,.2f} قرارداد"
        if derivatives.get("oi") is not None else "ناموجود"
    )

    st.subheader("جزئیات اندیکاتورها")

    details = []
    for tf_name, item in [
        ("۵ دقیقه", t5),
        ("۱۵ دقیقه", t15),
        ("۱ ساعت", t60)
    ]:
        for name, value, vote in item["details"]:
            details.append([tf_name, name, value, vote])

    st.dataframe(
        pd.DataFrame(
            details,
            columns=["تایم‌فریم", "اندیکاتور", "وضعیت", "رأی"]
        ),
        use_container_width=True,
        hide_index=True
    )

    st.subheader("یادداشت بنیادی")
    st.info(macro if macro.strip() else "یادداشتی وارد نشده است.")

    st.caption(
        "آخرین به‌روزرسانی: "
        + datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
    )

    st.warning(
        "محدودیت‌ها: دامیننس‌ها از داده ارزش بازار محاسبه می‌شوند "
        "و تاریخچه آن‌ها از زمان اجرای داشبورد جمع‌آوری می‌شود. "
        "این تاریخچه در حافظه نشست است و ممکن است با راه‌اندازی مجدد "
        "پاک شود. حجم، حجم قرارداد گزارش‌شده توسط OKX است؛ "
        "سیگنال حجم به‌تنهایی جهت خرید و فروش را اثبات نمی‌کند. "
        "این استراتژی هنوز بک‌تست نشده و هزینه معاملات و لغزش "
        "قیمت را لحاظ نمی‌کند."
    )


dashboard()
