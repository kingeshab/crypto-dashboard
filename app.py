
import time
from datetime import datetime, timezone
import requests
import pandas as pd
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
HEADERS = {"User-Agent": "CryptoSignalDesk/2.0"}
INST = "BTC-USDT-SWAP"


def get_json(path, params=None):
    url = OKX + path
    response = requests.get(
        url,
        params=params,
        headers=HEADERS,
        timeout=15
    )
    response.raise_for_status()
    data = response.json()

    if data.get("code") != "0":
        raise ValueError(data.get("msg", "OKX API error"))

    return data.get("data", [])


@st.cache_data(ttl=15, show_spinner=False)
def market_snapshot():
    result = {"errors": []}

    # Live ticker
    try:
        ticker = get_json(
            "/api/v5/market/ticker",
            {"instId": INST}
        )
        result["live_price"] = float(ticker[0]["last"])
    except Exception as e:
        result["errors"].append("قیمت لحظه‌ای: " + str(e))

    # 5-minute candles
    try:
        raw = get_json(
            "/api/v5/market/candles",
            {
                "instId": INST,
                "bar": "5m",
                "limit": "220"
            }
        )

        # OKX returns newest candles first.
        # Keep only confirmed/closed candles.
        closed = [x for x in raw if x[8] == "1"]
        closed.reverse()

        if len(closed) < 200:
            raise ValueError("تعداد کندل‌های بسته‌شده کافی نیست")

        df = pd.DataFrame(
            closed,
            columns=[
                "open_time", "open", "high", "low",
                "close", "volume", "volume_coin",
                "volume_usdt", "confirm"
            ]
        )

        for col in ["open", "high", "low", "close", "volume_coin"]:
            df[col] = pd.to_numeric(df[col], errors="coerce")

        df["open_time"] = pd.to_numeric(df["open_time"])
        df = df.dropna().reset_index(drop=True)

        last = df.iloc[-1]
        price = result.get("live_price", float(last["close"]))

        ma20 = float(df["close"].tail(20).mean())
        mom = float(
            (float(df["close"].iloc[-1]) /
             float(df["close"].iloc[-4]) - 1) * 100
        )

        support = float(df["low"].tail(20).min())
        resistance = float(df["high"].tail(20).max())

        result.update(
            ok=True,
            df=df,
            price=price,
            ma20=ma20,
            mom=mom,
            volume=float(last["volume_coin"]),
            support=support,
            resistance=resistance,
            candle=datetime.fromtimestamp(
                int(last["open_time"]) / 1000 + 300,
                timezone.utc
            )
        )

    except Exception as e:
        result["ok"] = False
        result["errors"].append("کندل و تحلیل تکنیکال: " + str(e))

    # Daily MA200
    try:
        daily = get_json(
            "/api/v5/market/history-candles",
            {
                "instId": INST,
                "bar": "1D",
                "limit": "205"
            }
        )

        daily_closed = [x for x in daily if x[8] == "1"]
        daily_closed.reverse()

        if len(daily_closed) >= 200:
            closes = [float(x[4]) for x in daily_closed[-200:]]
            result["ma200"] = sum(closes) / 200
        else:
            result["ma200"] = None

    except Exception as e:
        result["ma200"] = None
        result["errors"].append("MA200 روزانه: " + str(e))

    # Funding rate
    try:
        funding = get_json(
            "/api/v5/public/funding-rate",
            {"instId": INST}
        )
        result["funding"] = float(
            funding[0]["fundingRate"]
        ) * 100
    except Exception as e:
        result["funding"] = None
        result["errors"].append("Funding: " + str(e))

    # Open Interest
    try:
        oi = get_json(
            "/api/v5/public/open-interest",
            {
                "instType": "SWAP",
                "instId": INST
            }
        )

        result["oi"] = float(oi[0]["oi"])
        result["oi_coin"] = float(oi[0].get("oiCcy", 0))

    except Exception as e:
        result["oi"] = None
        result["oi_coin"] = None
        result["errors"].append("Open Interest: " + str(e))

    # Fear and Greed
    try:
        response = requests.get(
            "https://api.alternative.me/fng/",
            params={"limit": 1},
            timeout=12
        )
        response.raise_for_status()
        fear = response.json()["data"][0]

        result["fear"] = int(fear["value"])
        result["fear_label"] = fear["value_classification"]

    except Exception as e:
        result["fear"] = None
        result["fear_label"] = "ناموجود"
        result["errors"].append("ترس و طمع: " + str(e))

    return result


st.title("₿ داشبورد تحلیل بیت‌کوین | فیوچرز ۵ دقیقه")
st.caption("منبع بازار: OKX BTC-USDT-SWAP · بدون ثبت سفارش")

with st.sidebar:
    st.header("تنظیمات")

    refresh = st.selectbox(
        "تازه‌سازی صفحه",
        ["۱۵ ثانیه", "۳۰ ثانیه", "۶۰ ثانیه"],
        index=0
    )

    st.caption(
        "اطلاعات بازار هر ۱۵ ثانیه دوباره دریافت می‌شود. "
        "سیگنال بر اساس آخرین کندل بسته‌شده و قیمت لحظه‌ای محاسبه می‌شود."
    )

    st.divider()

    st.markdown("**ورودی‌های بنیادی دستی**")
    macro = st.text_area(
        "یادداشت اقتصاد کلان / ETF / آن‌چین / مقررات / USD.D",
        placeholder="مثلاً: جریان ETF مثبت، DXY صعودی ..."
    )

    st.markdown("**یادآوری:** این ابزار توصیه مالی نیست.")

seconds = {
    "۱۵ ثانیه": 15,
    "۳۰ ثانیه": 30,
    "۶۰ ثانیه": 60
}[refresh]


@st.fragment(run_every=seconds)
def dashboard():

    d = market_snapshot()

    if not d.get("ok"):
        st.error("دریافت کندل‌های بازار ناموفق بود؛ سیگنالی صادر نمی‌شود.")
        for error in d.get("errors", []):
            st.caption(error)
        st.info(
            "ممکن است سرور Streamlit به API صرافی دسترسی نداشته باشد."
        )
        return

    price = d["price"]

    # Signal calculation
    votes = []

    votes.append(1 if price > d["ma20"] else -1)
    votes.append(1 if d["mom"] > 0 else -1)

    if d.get("ma200") is not None:
        votes.append(1 if price > d["ma200"] else -1)

    score = sum(votes)

    if score >= 2:
        signal = "لانگ"
    elif score <= -2:
        signal = "شورت"
    else:
        signal = "صبر"

    emoji = {
        "لانگ": "🟢",
        "شورت": "🔴",
        "صبر": "🟡"
    }[signal]

    a, b, c, e = st.columns(4)

    a.metric(
        "BTC قیمت لحظه‌ای",
        f"${price:,.2f}"
    )

    b.metric(
        "جهت آزمایشی",
        f"{emoji} {signal}"
    )

    c.metric(
        "امتیاز تکنیکال",
        f"{score:+d}"
    )

    e.metric(
        "ترس و طمع",
        f"{d['fear']} / 100" if d.get("fear") is not None else "ناموجود",
        d.get("fear_label", "")
    )

    st.caption(
        f"آخرین کندل بسته‌شده: "
        f"{d['candle'].strftime('%Y-%m-%d %H:%M UTC')} "
        f"· آخرین به‌روزرسانی: "
        f"{datetime.now(timezone.utc).strftime('%H:%M:%S UTC')}"
    )

    left, right = st.columns([1.5, 1])

    with left:
        st.subheader("نمودار کندل‌های ۵ دقیقه‌ای")

        chart_df = d["df"].tail(80).copy()
        chart_df.index = pd.to_datetime(
            chart_df["open_time"],
            unit="ms",
            utc=True
        )

        st.line_chart(
            chart_df["close"],
            height=280
        )

    with right:
        st.subheader("سطوح و مشتقات")

        st.metric("میانگین ۲۰ کندل", f"${d['ma20']:,.2f}")
        st.metric("حمایت تقریبی", f"${d['support']:,.2f}")
        st.metric("مقاومت تقریبی", f"${d['resistance']:,.2f}")

        st.metric(
            "میانگین ۲۰۰ روزه",
            f"${d['ma200']:,.2f}" if d.get("ma200") else "ناموجود"
        )

        st.metric(
            "Funding",
            f"{d['funding']:.5f}%" if d.get("funding") is not None else "ناموجود"
        )

        st.metric(
            "Open Interest",
            f"{d['oi_coin']:,.3f} BTC"
            if d.get("oi_coin") is not None and d["oi_coin"] > 0
            else f"{d['oi']:,.2f} قرارداد"
            if d.get("oi") is not None
            else "ناموجود"
        )

    st.subheader("اجزای امتیاز")

    rows = [
        [
            "روند کوتاه‌مدت",
            "قیمت بالاتر از MA20" if price > d["ma20"] else "قیمت پایین‌تر از MA20",
            1 if price > d["ma20"] else -1
        ],
        [
            "مومنتوم ۱۵ دقیقه",
            f"{d['mom']:+.3f}%",
            1 if d["mom"] > 0 else -1
        ],
        [
            "روند بلندمدت",
            "بالاتر از MA200" if d.get("ma200") and price > d["ma200"]
            else "پایین‌تر از MA200" if d.get("ma200")
            else "ناموجود",
            (1 if price > d["ma200"] else -1)
            if d.get("ma200") else 0
        ],
        [
            "Funding",
            f"{d.get('funding', '—')}% · نمایشی",
            0
        ],
        [
            "Open Interest",
            f"{d.get('oi', '—')} قرارداد",
            0
        ],
        [
            "حجم آخرین کندل",
            f"{d['volume']:,.3f} BTC",
            0
        ]
    ]

    st.dataframe(
        pd.DataFrame(
            rows,
            columns=["شاخص", "وضعیت", "رأی"]
        ),
        use_container_width=True,
        hide_index=True
    )

    st.subheader("یادداشت بنیادی")

    st.info(
        macro.strip()
        if macro.strip()
        else "هنوز یادداشتی وارد نشده است."
    )

    if d.get("errors"):
        with st.expander("منابعی که در دسترس نبودند"):
            for error in d["errors"]:
                st.write("• " + error)

    st.warning(
        "محدودیت مهم: اقتصاد کلان، DXY و USD.D، "
        "جریان ETF، خرید شرکت‌ها، جریان صرافی، نهنگ‌ها، "
        "MVRV، مقررات و اخبار هنوز خودکار نیستند. "
        "Funding و Open Interest فعلاً مقدار لحظه‌ای‌اند "
        "و تغییرات تاریخی آن‌ها محاسبه نمی‌شود. "
        "این سیگنال بک‌تست نشده و احتمال موفقیت را نشان نمی‌دهد."
    )


dashboard()

st.caption(
    "داده‌ها از API عمومی OKX دریافت می‌شوند. "
    "این برنامه هیچ سفارش معاملاتی ثبت نمی‌کند."
)
