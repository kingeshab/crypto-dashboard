import time
from datetime import datetime, timezone
import requests
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Crypto Signal Desk", page_icon="₿", layout="wide")
st.markdown("""
<style>
.stApp {background:#0b1220;color:#e8eef8}
[data-testid="stMetric"] {background:#172338;padding:14px;border-radius:12px}
.block-container {padding-top:1.2rem}
</style>
""", unsafe_allow_html=True)

BINANCE = "https://fapi.binance.com"
HEADERS = {"User-Agent": "CryptoSignalDesk/1.0"}

@st.cache_data(ttl=60, show_spinner=False)
def get_json(url, params=None):
    r=requests.get(url, params=params, headers=HEADERS, timeout=12)
    r.raise_for_status()
    return r.json()

@st.cache_data(ttl=300, show_spinner=False)
def market_snapshot():
    result={"errors":[]}
    try:
        raw=get_json(BINANCE+"/fapi/v1/klines", {"symbol":"BTCUSDT","interval":"5m","limit":220})
        now_ms=int(time.time()*1000)
        closed=[x for x in raw if int(x[6]) < now_ms]
        if len(closed)<200: raise ValueError("کندل کافی نیست")
        df=pd.DataFrame(closed,columns=["open_time","open","high","low","close","volume","close_time","qav","trades","taker_base","taker_quote","ignore"])
        for c in ["open","high","low","close","volume"]: df[c]=df[c].astype(float)
        # 200-day average is fetched separately; 5m candles cannot calculate it.
        daily=get_json(BINANCE+"/fapi/v1/klines", {"symbol":"BTCUSDT","interval":"1d","limit":205})
        daily=[x for x in daily if int(x[6])<now_ms]
        if len(daily)>=200:
            ma200=sum(float(x[4]) for x in daily[-200:])/200
        else: ma200=None
        last=df.iloc[-1]; price=float(last.close)
        ma20=float(df.close.tail(20).mean())
        mom=float((price/float(df.close.iloc[-4])-1)*100)
        support=float(df.low.tail(20).min()); resistance=float(df.high.tail(20).max())
        result.update(ok=True,df=df,price=price,ma20=ma20,mom=mom,volume=float(last.volume),
                      support=support,resistance=resistance,ma200=ma200,
                      candle=datetime.fromtimestamp(int(last.close_time)/1000,timezone.utc))
    except Exception as e:
        result.update(ok=False); result["errors"].append("بازار/تکنیکال: "+str(e))
    try:
        p=get_json(BINANCE+"/fapi/v1/premiumIndex",{"symbol":"BTCUSDT"})
        result["funding"]=float(p["lastFundingRate"])*100
    except Exception as e: result["errors"].append("Funding: "+str(e))
    try:
        oi=get_json(BINANCE+"/fapi/v1/openInterest",{"symbol":"BTCUSDT"})
        result["oi"]=float(oi["openInterest"])
    except Exception as e: result["errors"].append("Open Interest: "+str(e))
    try:
        f=get_json("https://api.alternative.me/fng/",{"limit":1})
        result["fear"]=int(f["data"][0]["value"])
        result["fear_label"]=f["data"][0]["value_classification"]
    except Exception as e: result["errors"].append("ترس و طمع: "+str(e))
    return result

st.title("₿ داشبورد تحلیل بیت‌کوین | فیوچرز ۵ دقیقه")
st.caption("نسخه آنلاین آزمایشی · داده عمومی Binance Futures · بدون ثبت سفارش")
with st.sidebar:
    st.header("تنظیمات")
    refresh=st.selectbox("تازه‌سازی صفحه",["۱۵ ثانیه","۳۰ ثانیه","۶۰ ثانیه"],index=0)
    st.caption("محاسبه داده‌های بازار حداکثر هر ۵ دقیقه از کش تازه می‌شود.")
    st.divider()
    st.markdown("**ورودی‌های بنیادی دستی**")
    st.caption("این موارد خودکار نیستند و در امتیاز سیگنال لحاظ نمی‌شوند؛ فقط برای یادداشت تحلیلی‌اند.")
    macro=st.text_area("یادداشت اقتصاد کلان / ETF / آن‌چین / مقررات / USD.D",placeholder="مثلاً: جریان ETF مثبت، DXY صعودی ...")
    st.markdown("**یادآوری:** این ابزار توصیه مالی نیست.")

seconds={"۱۵ ثانیه":15,"۳۰ ثانیه":30,"۶۰ ثانیه":60}[refresh]
# lightweight page refresh using Streamlit's supported fragment scheduler
@st.fragment(run_every=seconds)
def dashboard():
    d=market_snapshot()
    if not d.get("ok"):
        st.error("داده قیمت دریافت نشد؛ در این وضعیت سیگنال صادر نمی‌شود.")
        for e in d.get("errors",[]): st.caption(e)
        st.info("ممکن است دسترسی منطقه‌ای یا محدودیت شبکه به API صرافی مانع دریافت داده باشد.")
        return
    price=d["price"]
    votes=[]
    votes.append(1 if price>d["ma20"] else -1)
    votes.append(1 if d["mom"]>0 else -1)
    if d.get("ma200") is not None: votes.append(1 if price>d["ma200"] else -1)
    score=sum(votes)
    signal="لانگ" if score>=2 else "شورت" if score<=-2 else "صبر"
    color={"لانگ":"🟢","شورت":"🔴","صبر":"🟡"}[signal]
    a,b,c,dcol=st.columns(4)
    a.metric("BTCUSDT",f"${price:,.2f}")
    b.metric("جهت آزمایشی",f"{color} {signal}")
    c.metric("امتیاز تکنیکال",f"{score:+d}")
    dcol.metric("ترس و طمع",f"{d.get('fear','—')} / 100",d.get("fear_label",""))
    st.caption(f"آخرین کندل بسته‌شده: {d['candle'].strftime('%Y-%m-%d %H:%M:%S UTC')} · صفحه به‌روزرسانی خودکار است؛ محاسبه بازار حداکثر هر ۵ دقیقه.")
    left,right=st.columns([1.5,1])
    with left:
        st.subheader("حرکت قیمت – کندل‌های ۵ دقیقه‌ای")
        chart=d["df"].tail(80).set_index(pd.to_datetime(d["df"].tail(80)["open_time"],unit="ms"))["close"]
        st.line_chart(chart, height=280)
    with right:
        st.subheader("سطوح و مشتقات")
        st.metric("میانگین ۲۰ کندل",f"${d['ma20']:,.2f}")
        st.metric("حمایت تقریبی ۲۰ کندل",f"${d['support']:,.2f}")
        st.metric("مقاومت تقریبی ۲۰ کندل",f"${d['resistance']:,.2f}")
        st.metric("میانگین ۲۰۰ روزه",f"${d['ma200']:,.2f}" if d.get("ma200") else "ناموجود")
        st.metric("Funding",f"{d.get('funding','—'):.4f}%" if d.get("funding") is not None else "ناموجود")
        st.metric("Open Interest",f"{d.get('oi',0):,.2f} BTC" if d.get("oi") is not None else "ناموجود")
    st.subheader("اجزای امتیاز")
    rows=[
        ["روند کوتاه‌مدت","قیمت بالاتر/پایین‌تر از میانگین ۲۰",1 if price>d["ma20"] else -1],
        ["مومنتوم ۱۵ دقیقه",f"{d['mom']:+.3f}%",1 if d["mom"]>0 else -1],
        ["روند بلندمدت","قیمت بالاتر/پایین‌تر از MA200 روزه", (1 if price>d["ma200"] else -1) if d.get("ma200") else 0],
        ["Funding",f"{d.get('funding','—')}% · نمایشی؛ به‌تنهایی جهت‌دهنده نیست",0],
        ["Open Interest",f"{d.get('oi','—')} BTC · مقدار خام، بدون تغییرات تاریخی",0],
        ["حجم آخرین کندل",f"{d['volume']:,.3f} BTC",0],
    ]
    st.dataframe(pd.DataFrame(rows,columns=["شاخص","وضعیت","رأی"]),use_container_width=True,hide_index=True)
    st.subheader("یادداشت بنیادی")
    st.info(macro.strip() if macro.strip() else "هنوز یادداشتی وارد نشده است.")
    if d.get("errors"):
        with st.expander("منابعی که در دسترس نبودند"):
            for e in d["errors"]: st.write("• "+e)
    st.warning("محدودیت مهم: اقتصاد کلان، DXY و USD.D، ETF، خرید شرکت‌ها، جریان صرافی، نهنگ‌ها، MVRV، مقررات و اخبار هنوز فید خودکار ندارند. Funding و Open Interest فعلاً فقط مقدار لحظه‌ای‌اند و تغییرات تاریخی/نسبت لانگ‌به‌شورت تحلیل نمی‌شوند. این امتیاز احتمال موفقیت نیست، بک‌تست نشده و کارمزد/لغزش را لحاظ نمی‌کند.")
dashboard()
st.caption("برای داده زنده باید این برنامه روی سرویس میزبانی آنلاین اجرا شود. هیچ کلید API خصوصی یا دسترسی معاملاتی لازم نیست.")
