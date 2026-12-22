import json
import math
import time
import html
import requests
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(page_title="BTC Futures Dashboard", layout="wide")
st.title("داشبورد پیش‌بینی BTC")
st.caption("داده OKX | کندل بسته‌شده | امتیاز ابتکاری، نه احتمال سود")
SYMBOL = "BTC-USDT-SWAP"
BASE = "https://www.okx.com"

def get(url, params=None):
    r = requests.get(url, params=params, timeout=15, headers={"User-Agent":"Mozilla/5.0"})
    r.raise_for_status()
    return r.json()

def okx(path, params=None):
    x = get(BASE + path, params)
    if x.get("code") != "0":
        raise ValueError(x.get("msg", "OKX error"))
    return x["data"]

@st.cache_data(ttl=20, show_spinner=False)
def candles(tf):
    rows = okx("/api/v5/market/candles", {"instId":SYMBOL,"bar":tf,"limit":"150"})
    rows = [r for r in rows if len(r)>8 and r[8]=="1"]
    df = pd.DataFrame([r[:6] for r in rows], columns=["ts","open","high","low","close","volume"])
    if df.empty:
        raise ValueError("No closed candles")
    df = df.apply(pd.to_numeric).sort_values("ts").drop_duplicates("ts").reset_index(drop=True)
    if len(df)<55:
        raise ValueError("Insufficient candles")
    return df

@st.cache_data(ttl=20, show_spinner=False)
def futures():
    t = okx("/api/v5/market/ticker", {"instId":SYMBOL})[0]
    f = okx("/api/v5/public/funding-rate", {"instId":SYMBOL})[0]
    o = okx("/api/v5/public/open-interest", {"instType":"SWAP","instId":SYMBOL})[0]
    return float(t["last"]), float(f["fundingRate"])*100, float(o["oiUsd"])

@st.cache_data(ttl=300, show_spinner=False)
def context():
    g = get("https://api.coingecko.com/api/v3/global")["data"]["market_cap_percentage"]
    return float(g["btc"]), float(g["usdt"]) if "usdt" in g else None

@st.cache_data(ttl=300, show_spinner=False)
def dxy():
    x = get("https://query1.finance.yahoo.com/v8/finance/chart/DX-Y.NYB", {"range":"5d","interval":"15m"})["chart"]["result"][0]
    closes = [v for v in x["indicators"]["quote"][0]["close"] if v is not None]
    if len(closes)<2:
        raise ValueError("DXY unavailable")
    return float(closes[-1]), (closes[-1]/closes[-2]-1)*100

@st.cache_data(ttl=300, show_spinner=False)
def fear():
    return get("https://api.alternative.me/fng/", {"limit":1})["data"][0]

def analyze(df):
    d = df.copy()
    c = d.close
    d["ema20"] = c.ewm(span=20,adjust=False).mean()
    d["ema50"] = c.ewm(span=50,adjust=False).mean()
    delta = c.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/14,adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/14,adjust=False).mean()
    d["rsi"] = 100-100/(1+gain/loss.replace(0,float("nan")))
    d["rsi"] = d.rsi.fillna(100).where(gain>0,50)
    tr = pd.concat([d.high-d.low,(d.high-c.shift()).abs(),(d.low-c.shift()).abs()],axis=1).max(axis=1)
    d["atr"] = tr.ewm(alpha=1/14,adjust=False).mean()
    macd = c.ewm(span=12,adjust=False).mean()-c.ewm(span=26,adjust=False).mean()
    hist = macd-macd.ewm(span=9,adjust=False).mean()
    a=d.iloc[-1]
    score = (2 if a.ema20>a.ema50 else -2 if a.ema20<a.ema50 else 0)
    score += (1 if a.close>a.ema20 else -1 if a.close<a.ema20 else 0)
    score += (1 if a.rsi>55 else -1 if a.rsi<45 else 0)
    score += (1 if hist.iloc[-1]>0 else -1 if hist.iloc[-1]<0 else 0)
    rv = float(a.volume/d.volume.iloc[-21:-1].mean()) if d.volume.iloc[-21:-1].mean()>0 else 0
    hi,lo = d.high.iloc[-21:-1].max(),d.low.iloc[-21:-1].min()
    breakout="داخل محدوده"
    if a.close>hi:
        breakout="شکست صعودی با حجم" if rv>=1.2 else "شکست صعودی کم‌حجم"
        score += 2 if rv>=1.2 else 0
    elif a.close<lo:
        breakout="شکست نزولی با حجم" if rv>=1.2 else "شکست نزولی کم‌حجم"
        score -= 2 if rv>=1.2 else 0
    elif a.high>hi or a.low<lo:
        breakout="بازگشت به محدوده؛ احتمال شکست کاذب"
    # Pivots require two completed bars on both sides.
    pivots_hi=[]; pivots_lo=[]
    for i in range(max(2,len(d)-40),len(d)-2):
        if d.high.iloc[i] == d.high.iloc[i-2:i+3].max():
            pivots_hi.append(i)
        if d.low.iloc[i] == d.low.iloc[i-2:i+3].min():
            pivots_lo.append(i)
    div="بدون واگرایی تأییدشده"
    if len(pivots_lo)>=2:
        i,j=pivots_lo[-2:]
        if d.low.iloc[j]<d.low.iloc[i] and d.rsi.iloc[j]>d.rsi.iloc[i]:
            div="واگرایی مثبت"; score+=1
    if len(pivots_hi)>=2:
        i,j=pivots_hi[-2:]
        if d.high.iloc[j]>d.high.iloc[i] and d.rsi.iloc[j]<d.rsi.iloc[i]:
            div="واگرایی منفی"; score-=1
    return d,dict(score=score,rsi=float(a.rsi),ema20=float(a.ema20),ema50=float(a.ema50),atr=float(a.atr),rv=rv,breakout=breakout,div=div)

def chart(d):
    bars=[]; e20=[]; e50=[]; vol=[]
    for r in d.itertuples():
        t=int(r.ts//1000)
        bars.append(dict(time=t,open=r.open,high=r.high,low=r.low,close=r.close))
        e20.append(dict(time=t,value=r.ema20))
        e50.append(dict(time=t,value=r.ema50))
        vol.append(dict(time=t,value=r.volume,color="#26a69a80" if r.close>=r.open else "#ef535080"))
    payload=json.dumps(dict(bars=bars,e20=e20,e50=e50,vol=vol),allow_nan=False)
    template = """<!DOCTYPE html><html><head><meta charset="utf-8">
<script src="https://unpkg.com/lightweight-charts@4.2.3/dist/lightweight-charts.standalone.production.js"></script>
</head><body style="margin:0;background:#131722;color:#ddd;font:14px Arial">
<div id="chart" style="height:440px"></div><div id="err"></div>
<script>
const data=PAYLOAD;
try {
const el=document.getElementById('chart');
const chart=LightweightCharts.createChart(el,{width:el.clientWidth,height:440,
layout:{background:{type:'solid',color:'#131722'},textColor:'#d1d4dc'},
grid:{vertLines:{color:'#222633'},horzLines:{color:'#222633'}},
timeScale:{timeVisible:true,secondsVisible:false},rightPriceScale:{borderColor:'#444'}});
const candles=chart.addCandlestickSeries({upColor:'#26a69a',downColor:'#ef5350',borderVisible:false,wickUpColor:'#26a69a',wickDownColor:'#ef5350'});
candles.setData(data.bars);
const a=chart.addLineSeries({color:'#ff9800',lineWidth:2,priceLineVisible:false,lastValueVisible:false}); a.setData(data.e20);
const b=chart.addLineSeries({color:'#42a5f5',lineWidth:2,priceLineVisible:false,lastValueVisible:false}); b.setData(data.e50);
const v=chart.addHistogramSeries({priceFormat:{type:'volume'},priceScaleId:'volume'});v.setData(data.vol);
chart.priceScale('volume').applyOptions({scaleMargins:{top:0.8,bottom:0}});
chart.timeScale().fitContent();
new ResizeObserver(()=>chart.applyOptions({width:el.clientWidth})).observe(el);
} catch(e) {document.getElementById('err').textContent='Chart library unavailable. Check browser connection.';}
</script></body></html>"""
    components.html(template.replace("PAYLOAD",payload),height=455)

st.sidebar.header("تنظیمات")
tf=st.sidebar.selectbox("تایم‌فریم نمودار",["5m","15m","1H"])
if st.sidebar.button("به‌روزرسانی دستی"):
    st.cache_data.clear()
    st.rerun()
st.sidebar.caption("برای دریافت داده جدید صفحه را تازه کنید؛ داده‌ها کش کوتاه دارند.")
try:
    frames={}; stats={}
    for t in ["5m","15m","1H"]:
        frames[t],stats[t]=analyze(candles(t))
    price,funding,oi=futures()
except Exception as e:
    st.error("دریافت داده OKX ناموفق بود: "+str(e))
    st.stop()
score=sum(stats[t]["score"]*w for t,w in [("5m",.25),("15m",.35),("1H",.40)])
vals=[stats[t]["score"] for t in ["5m","15m","1H"]]
signal="🟡 صبر"
if all(v>=2 for v in vals) and score>=2:
    signal="🟢 لانگ تأیید تکنیکال"
elif all(v<=-2 for v in vals) and score<=-2:
    signal="🔴 شورت تأیید تکنیکال"
long_strength=round(max(0,min(100,50+score*5)))
st.subheader("نمای کلی بازار")
a,b,c=st.columns(3)
a.metric("BTC LIVE PRICE",f"${price:,.2f}")
b.metric("MAIN SIGNAL",signal)
c.metric("COMBINED SCORE",f"{score:+.2f}")
a,b=st.columns(2)
a.metric("LONG STRENGTH",f"{long_strength}/100")
b.metric("SHORT STRENGTH",f"{100-long_strength}/100")
st.caption("امتیاز ابتکاری؛ نه احتمال موفقیت معامله. مدل بک‌تست نشده است.")
st.subheader("نمودار کندلی BTC")
st.caption("EMA20 نارنجی | EMA50 آبی | کندل بسته‌شده | حجم پایین نمودار")
chart(frames[tf])
st.subheader("تحلیل تایم‌فریم‌ها")
for col,t in zip(st.columns(3),["5m","15m","1H"]):
    s=stats[t]
    with col:
        st.markdown("**"+t+"**")
        st.metric("Score",f'{s["score"]:+d}')
        st.write(f'RSI: {s["rsi"]:.2f}')
        st.write(f'EMA20: {s["ema20"]:.2f}')
        st.write(f'EMA50: {s["ema50"]:.2f}')
        st.write(f'Relative Volume: {s["rv"]:.2f}')
        st.write(f'ATR: {s["atr"]:.2f}')
        st.write(s["breakout"])
        st.write(s["div"])
st.subheader("سناریوی بازار")
if signal.startswith("🟢"):
    st.write("هم‌جهتی صعودی سه تایم‌فریم؛ تأیید مستقل لازم است.")
elif signal.startswith("🔴"):
    st.write("هم‌جهتی نزولی سه تایم‌فریم؛ تأیید مستقل لازم است.")
else:
    st.write("تأیید هم‌زمان کافی نیست؛ صبر.")
if signal!="🟡 صبر":
    atr=stats["15m"]["atr"]
    if atr>0:
        direction=1 if signal.startswith("🟢") else -1
        entry=price
        st.write(f"سطح مرجع ورود: ${entry:,.2f}")
        st.write(f"SL: ${entry-direction*atr:,.2f}")
        st.write(f"TP1: ${entry+direction*1.5*atr:,.2f}")
        st.write(f"TP2: ${entry+direction*2.5*atr:,.2f}")
        st.caption("سطوح صرفاً برآورد بر اساس ATR؛ هزینه و لغزش لحاظ نشده.")
st.subheader("Market Context")
try:
    btc,usdt=context()
    a,b=st.columns(2)
    a.metric("BTC.D",f"{btc:.2f}%")
    b.metric("USDT.D",f"{usdt:.2f}%" if usdt is not None else "N/A")
except Exception:
    st.warning("Dominance: منبع فعلاً در دسترس نیست.")
try:
    v,change=dxy()
    st.metric("DXY",f"{v:.2f}",f"{change:+.2f}%")
except Exception:
    st.warning("DXY: داده در دسترس نیست.")
st.caption("Dominance: CoinGecko | DXY: Yahoo Finance، ممکن است با تأخیر باشد. USD.D مستقل اضافه نشده است.")
st.subheader("Futures Data")
a,b=st.columns(2)
a.metric("Funding Rate",f"{funding:.5f}%")
b.metric("Open Interest USD",f"${oi:,.0f}")
try:
    f=fear()
    st.metric("Fear & Greed",f'{f["value"]}/100',f["value_classification"])
except Exception:
    st.warning("Fear & Greed در دسترس نیست.")
st.subheader("Support / Resistance")
d=frames["15m"]
a,b=st.columns(2)
a.metric("Support (20 bars)",f"${d.low.iloc[-20:].min():,.2f}")
b.metric("Resistance (20 bars)",f"${d.high.iloc[-20:].max():,.2f}")
st.caption("حمایت و مقاومت: کمینه و بیشینه ۲۰ کندل بسته ۱۵ دقیقه. ETF، اخبار، داده نهنگ‌ها و اقتصاد کلان در این نسخه متصل نیستند.")
