import streamlit as st
import streamlit.components.v1 as components
import requests
import pandas as pd
import numpy as np
import json
from datetime import datetime, timezone

st.set_page_config(
    page_title="BTC Futures Dashboard",
    page_icon="📊",
    layout="wide"
)

st.title("📊 BTC Futures Dashboard")
st.caption("OKX • Multi-Timeframe Analysis")

OKX = "https://www.okx.com"
INST = "BTC-USDT-SWAP"

def get_json(url, params=None):
    r = requests.get(
        url,
        params=params,
        timeout=15,
        headers={"User-Agent": "Mozilla/5.0"}
    )
    r.raise_for_status()
    return r.json()

def okx_data(path, params=None):
    result = get_json(OKX + path, params)
    if result.get("code") != "0":
        raise ValueError(result.get("msg", "OKX error"))
    return result["data"]

@st.cache_data(ttl=20)
def ticker():
    return okx_data(
        "/api/v5/market/ticker",
        {"instId": INST}
    )[0]

@st.cache_data(ttl=30)
def candles(tf):
    rows = okx_data(
        "/api/v5/market/candles",
        {"instId": INST, "bar": tf, "limit": "200"}
    )

    data = []

    for r in rows:
        if len(r) >= 9 and r[8] == "1":
            data.append({
                "time": int(r[0]) // 1000,
                "open": float(r[1]),
                "high": float(r[2]),
                "low": float(r[3]),
                "close": float(r[4]),
                "volume": float(r[5])
            })

    df = pd.DataFrame(data)

    if df.empty:
        raise ValueError("No candle data")

    return (
        df.sort_values("time")
        .drop_duplicates("time")
        .reset_index(drop=True)
    )

@st.cache_data(ttl=60)
def derivatives():
    result = {}

    try:
        f = okx_data(
            "/api/v5/public/funding-rate",
            {"instId": INST}
        )[0]

        result["funding"] = float(f["fundingRate"]) * 100
    except Exception:
        result["funding"] = None

    try:
        oi = okx_data(
            "/api/v5/public/open-interest",
            {"instType": "SWAP", "instId": INST}
        )[0]

        result["oi"] = float(oi["oiUsd"])
    except Exception:
        result["oi"] = None

    return result

@st.cache_data(ttl=300)
def dominance():
    result = get_json(
        "https://api.coingecko.com/api/v3/global"
    )["data"]

    p = result["market_cap_percentage"]

    return {
        "btc": p.get("btc"),
        "usdt": p.get("usdt")
    }

@st.cache_data(ttl=300)
def dxy():
    result = get_json(
        "https://query1.finance.yahoo.com/v8/finance/chart/DX-Y.NYB",
        {"range": "5d", "interval": "15m"}
    )

    closes = result["chart"]["result"][0][
        "indicators"
    ]["quote"][0]["close"]

    values = [
        float(x) for x in closes
        if x is not None and x > 0
    ]

    if not values:
        raise ValueError("DXY unavailable")

    return {
        "value": values[-1],
        "change": (
            (values[-1] / values[-5] - 1) * 100
            if len(values) >= 5 else 0
        )
    }

@st.cache_data(ttl=600)
def fear_greed():
    result = get_json(
        "https://api.alternative.me/fng/",
        {"limit": 1}
    )["data"][0]

    return int(result["value"]), result["value_classification"]


def rsi(series, period=14):
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.ewm(
        alpha=1/period, adjust=False
    ).mean()

    avg_loss = loss.ewm(
        alpha=1/period, adjust=False
    ).mean()

    rs = avg_gain / avg_loss.replace(0, np.nan)

    out = 100 - 100 / (1 + rs)

    return out.fillna(50)


def indicators(df):
    d = df.copy()

    d["ema20"] = d.close.ewm(
        span=20, adjust=False
    ).mean()

    d["ema50"] = d.close.ewm(
        span=50, adjust=False
    ).mean()

    d["rsi"] = rsi(d.close)

    macd = (
        d.close.ewm(span=12, adjust=False).mean()
        - d.close.ewm(span=26, adjust=False).mean()
    )

    d["macd_hist"] = (
        macd - macd.ewm(span=9, adjust=False).mean()
    )

    tr = pd.concat([
        d.high - d.low,
        (d.high - d.close.shift()).abs(),
        (d.low - d.close.shift()).abs()
    ], axis=1).max(axis=1)

    d["atr"] = tr.rolling(14).mean()

    d["rvol"] = (
        d.volume /
        d.volume.shift(1).rolling(20).mean()
    )

    return d


def divergence(d):
    highs = []
    lows = []

    for i in range(2, len(d) - 2):
        h = d.high.iloc[i]
        l = d.low.iloc[i]

        if h == d.high.iloc[i-2:i+3].max():
            highs.append(i)

        if l == d.low.iloc[i-2:i+3].min():
            lows.append(i)

    bull = False
    bear = False

    if len(lows) >= 2:
        a, b = lows[-2:]
        bull = (
            d.low.iloc[b] < d.low.iloc[a]
            and d.rsi.iloc[b] > d.rsi.iloc[a]
        )

    if len(highs) >= 2:
        a, b = highs[-2:]
        bear = (
            d.high.iloc[b] > d.high.iloc[a]
            and d.rsi.iloc[b] < d.rsi.iloc[a]
        )

    return bull, bear


def analyze(df):
    d = indicators(df)

    if len(d) < 55:
        raise ValueError("Insufficient candles")

    x = d.iloc[-1]
    score = 0

    if x.ema20 > x.ema50:
        score += 2
    else:
        score -= 2

    if x.close > x.ema20:
        score += 1
    else:
        score -= 1

    if x.macd_hist > 0:
        score += 1
    else:
        score -= 1

    if x.rsi > 55:
        score += 1
    elif x.rsi < 45:
        score -= 1

    bull, bear = divergence(d)

    if bull:
        score += 1

    if bear:
        score -= 1

    prev = d.iloc[-21:-1]
    resistance = float(prev.high.max())
    support = float(prev.low.min())

    breakout = "داخل محدوده"

    if x.close > resistance:
        if x.rvol >= 1.5:
            breakout = "شکست صعودی با حجم"
            score += 2
        else:
            breakout = "شکست صعودی کم‌حجم"

    elif x.close < support:
        if x.rvol >= 1.5:
            breakout = "شکست نزولی با حجم"
            score -= 2
        else:
            breakout = "شکست نزولی کم‌حجم"

    elif x.high > resistance and x.close < resistance:
        breakout = "شکست ناموفق صعودی"
        score -= 1

    elif x.low < support and x.close > support:
        breakout = "شکست ناموفق نزولی"
        score += 1

    return {
        "df": d,
        "score": score,
        "rsi": float(x.rsi),
        "atr": float(x.atr),
        "rvol": float(x.rvol),
        "ema20": float(x.ema20),
        "ema50": float(x.ema50),
        "bull": bull,
        "bear": bear,
        "breakout": breakout,
        "support": support,
        "resistance": resistance
    }


def chart(d):
    candles_data = []
    volume_data = []
    ema20_data = []
    ema50_data = []

    for _, x in d.iterrows():
        t = int(x.time)

        candles_data.append({
            "time": t,
            "open": float(x.open),
            "high": float(x.high),
            "low": float(x.low),
            "close": float(x.close)
        })

        volume_data.append({
            "time": t,
            "value": float(x.volume),
            "color": (
                "#26a69a" if x.close >= x.open
                else "#ef5350"
            )
        })

        ema20_data.append({
            "time": t,
            "value": float(x.ema20)
        })

        ema50_data.append({
            "time": t,
            "value": float(x.ema50)
        })

    payload = json.dumps({
        "candles": candles_data,
        "volume": volume_data,
        "ema20": ema20_data,
        "ema50": ema50_data
    }, allow_nan=False)

    html = """
    <!DOCTYPE html>
    <html>
    <head>
    <script src="https://unpkg.com/lightweight-charts@4.2.3/dist/lightweight-charts.standalone.production.js"></script>
    <style>
    body {
        margin:0;
        background:#0e1117;
        color:white;
        font-family:Arial;
    }
    #chart { width:100%; height:490px; }
    </style>
    </head>
    <body>
    <div id="chart"></div>
    <script>
    const data = PAYLOAD;

    if (typeof LightweightCharts === "undefined") {
        document.getElementById("chart").innerText =
            "Chart library unavailable. Check connection.";
    } else {
        const el = document.getElementById("chart");

        const chart = LightweightCharts.createChart(el, {
            width: el.clientWidth,
            height: 490,
            layout: {
                background: {color:"#0e1117"},
                textColor:"#d1d4dc"
            },
            grid: {
                vertLines:{color:"#202630"},
                horzLines:{color:"#202630"}
            },
            timeScale:{
                timeVisible:true,
                secondsVisible:false
            },
            crosshair:{
                mode:LightweightCharts.CrosshairMode.Normal
            }
        });

        const candles = chart.addCandlestickSeries({
            upColor:"#26a69a",
            downColor:"#ef5350",
            borderVisible:false,
            wickUpColor:"#26a69a",
            wickDownColor:"#ef5350"
        });

        candles.setData(data.candles);

        const e20 = chart.addLineSeries({
            color:"#ffb74d",
            lineWidth:2,
            priceLineVisible:false
        });

        const e50 = chart.addLineSeries({
            color:"#42a5f5",
            lineWidth:2,
            priceLineVisible:false
        });

        e20.setData(data.ema20);
        e50.setData(data.ema50);

        const volume = chart.addHistogramSeries({
            priceFormat:{type:"volume"},
            priceScaleId:"volume"
        });

        volume.priceScale().applyOptions({
            scaleMargins:{top:0.82,bottom:0}
        });

        volume.setData(data.volume);

        chart.timeScale().fitContent();

        new ResizeObserver(() => {
            chart.applyOptions({width:el.clientWidth});
        }).observe(el);
    }
    </script>
    </body>
    </html>
    """

    components.html(
        html.replace("PAYLOAD", payload),
        height=505
    )


st.sidebar.header("تنظیمات")

tf = st.sidebar.selectbox(
    "تایم‌فریم نمودار",
    ["5m", "15m", "1H"]
)

auto = st.sidebar.checkbox(
    "به‌روزرسانی خودکار هر ۳۰ ثانیه",
    value=True
)

if st.sidebar.button("🔄 دریافت مجدد اطلاعات"):
    st.cache_data.clear()
    st.rerun()


@st.fragment(run_every=30 if auto else None)
def dashboard():
    try:
        tick = ticker()
        price = float(tick["last"])

        frames = {
            t: analyze(candles(t))
            for t in ["5m", "15m", "1H"]
        }

    except Exception as e:
        st.error("خطا در دریافت داده OKX: " + str(e))
        st.info("اتصال به منبع داده را بررسی کن.")
        return

    st.caption(
        "Last update: " +
        datetime.now(timezone.utc).strftime(
            "%Y-%m-%d %H:%M:%S UTC"
        )
    )

    s5 = frames["5m"]["score"]
    s15 = frames["15m"]["score"]
    s1 = frames["1H"]["score"]

    combined = (
        s5 * 0.25 +
        s15 * 0.35 +
        s1 * 0.40
    )

    long_strength = int(np.clip(
        50 + combined * 5, 0, 100
    ))

    short_strength = 100 - long_strength

    long_ok = (
        s5 >= 2 and
        s15 >= 2 and
        s1 >= 2
    )

    short_ok = (
        s5 <= -2 and
        s15 <= -2 and
        s1 <= -2
    )

    if long_ok:
        signal = "🟢 LONG"
    elif short_ok:
        signal = "🔴 SHORT"
    else:
        signal = "🟡 صبر"

    st.subheader("نمای کلی بازار")

    a, b, c = st.columns(3)

    a.metric("BTC LIVE PRICE", f"${price:,.2f}")
    b.metric("MAIN SIGNAL", signal)
    c.metric("COMBINED SCORE", f"{combined:+.2f}")

    a, b = st.columns(2)

    a.metric("LONG STRENGTH", f"{long_strength}/100")
    b.metric("SHORT STRENGTH", f"{short_strength}/100")

    st.caption("امتیاز تکنیکال؛ نه احتمال موفقیت معامله.")

    st.subheader("نمودار کندلی BTC")

    st.caption(
        "EMA20: نارنجی | EMA50: آبی | داده کندل‌های بسته‌شده"
    )

    chart(frames[tf]["df"])

    st.subheader("تحلیل تایم‌فریم‌ها")

    cols = st.columns(3)

    for col, t in zip(cols, ["5m", "15m", "1H"]):
        f = frames[t]

        with col:
            st.markdown("### " + t)

            st.metric("Score", f'{f["score"]:+d}')

            st.write("RSI:", round(f["rsi"], 2))
            st.write("EMA20:", round(f["ema20"], 2))
            st.write("EMA50:", round(f["ema50"], 2))
            st.write("Relative Volume:", round(f["rvol"], 2))
            st.write("ATR:", round(f["atr"], 2))
            st.write("Breakout:", f["breakout"])

            if f["bull"]:
                st.success("واگرایی مثبت RSI")

            if f["bear"]:
                st.warning("واگرایی منفی RSI")

            if not f["bull"] and not f["bear"]:
                st.caption("بدون واگرایی تأییدشده")

    st.subheader("سناریوی بازار")

    if long_ok:
        st.success("هم‌جهتی صعودی هر سه تایم‌فریم")
    elif short_ok:
        st.error("هم‌جهتی نزولی هر سه تایم‌فریم")
    elif s5 > 0 and s1 < 0:
        st.warning("احتمال حرکت صعودی کوتاه‌مدت خلاف روند ۱ ساعته")
    elif s5 < 0 and s1 > 0:
        st.warning("احتمال حرکت نزولی کوتاه‌مدت خلاف روند ۱ ساعته")
    else:
        st.info("هنوز تأیید کافی برای هم‌جهتی وجود ندارد.")

    st.subheader("Market Context")

    a, b, c = st.columns(3)

    try:
        dom = dominance()

        a.metric(
            "BTC.D",
            f'{dom["btc"]:.2f}%'
            if dom["btc"] is not None else "N/A"
        )

        b.metric(
            "USDT.D",
            f'{dom["usdt"]:.2f}%'
            if dom["usdt"] is not None else "N/A"
        )

    except Exception:
        a.metric("BTC.D", "N/A")
        b.metric("USDT.D", "N/A")

    try:
        dollar = dxy()
        c.metric(
            "DXY",
            f'{dollar["value"]:.2f}',
            f'{dollar["change"]:+.2f}%'
        )
    except Exception:
        c.metric("DXY", "N/A")

    st.caption(
        "Dominance: CoinGecko | DXY: Yahoo Finance؛ "
        "ممکن است با TradingView متفاوت یا دارای تأخیر باشد."
    )

    st.subheader("Futures Data")

    der = derivatives()

    a, b, c = st.columns(3)

    a.metric(
        "Funding Rate",
        f'{der["funding"]:.5f}%'
        if der["funding"] is not None else "N/A"
    )

    b.metric(
        "Open Interest USD",
        f'${der["oi"]:,.0f}'
        if der["oi"] is not None else "N/A"
    )

    try:
        fg, label = fear_greed()
        c.metric("Fear & Greed", f"{fg}/100")
        st.caption(label)
    except Exception:
        c.metric("Fear & Greed", "N/A")

    st.subheader("Support / Resistance")

    f = frames[tf]

    a, b = st.columns(2)
    a.metric("Support", f'${f["support"]:,.2f}')
    b.metric("Resistance", f'${f["resistance"]:,.2f}')

    st.subheader("Trade Setup")

    atr = f["atr"]

    if not long_ok and not short_ok:
        st.info("صبر؛ فعلاً ورود تأیید نشده است.")

    elif not np.isfinite(atr) or atr <= 0:
        st.warning("ATR معتبر نیست.")

    else:
        direction = 1 if long_ok else -1

        entry = price
        risk = atr * 1.5

        sl = entry - direction * risk
        tp1 = entry + direction * risk * 1.5
        tp2 = entry + direction * risk * 2.5

        a, b = st.columns(2)
        a.metric("Entry Reference", f"${entry:,.2f}")
        b.metric("Stop Loss", f"${sl:,.2f}")

        a, b = st.columns(2)
        a.metric("TP1", f"${tp1:,.2f}")
        b.metric("TP2", f"${tp2:,.2f}")

        st.caption(
            "سطوح تخمینی بر اساس ATR هستند؛ "
            "کارمزد، لغزش قیمت و لیکوییدیشن لحاظ نشده‌اند."
        )

    st.caption(
        "این مدل امتیازدهی بک‌تست نشده است. "
        "DXY و Dominance فعلاً برای نمایش زمینه بازار هستند "
        "و در امتیاز تکنیکال دخالت ندارند."
    )


dashboard()
