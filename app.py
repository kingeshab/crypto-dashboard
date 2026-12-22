import json
import requests
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(page_title="رصد بازار بیت‌کوین", layout="wide", initial_sidebar_state="expanded")
st.markdown("""<style>
html,body,[data-testid="stAppViewContainer"]{direction:rtl}
[data-testid="stMetric"]{background:#152033;border:1px solid #30425b;border-radius:16px;padding:16px}
[data-testid="stMetricValue"]{direction:ltr;text-align:right;color:#e8f2ff}
[data-testid="stMetricLabel"]{color:#a8bfdc}
.block-container{padding-top:2rem}
.hero{padding:22px;border-radius:20px;background:linear-gradient(115deg,#172b46,#101827);border:1px solid #30425b;margin-bottom:18px}
.hero h1{margin:0;color:#e6f2ff;font-size:2rem}
.hero p{color:#a8bfdc;margin-bottom:0}
</style>""",unsafe_allow_html=True)
st.markdown('<div class="hero"><h1>◈ مرکز رصد بازار بیت‌کوین</h1><p>بازار فیوچرز • تحلیل چند تایم‌فریمی • داده‌های کندل بسته‌شده</p></div>',unsafe_allow_html=True)
SYMBOL="BTC-USDT-SWAP"
BASE="https://www.okx.com"
def get(url,params=None):
    r=requests.get(url,params=params,timeout=12,headers={"User-Agent":"Mozilla/5.0"})
    r.raise_for_status()
    return r.json()
def okx(path,params=None):
    x=get(BASE+path,params)
    if x.get("code")!="0": raise ValueError(x.get("msg","خطای منبع"))
    return x["data"]
@st.cache_data(ttl=20,show_spinner=False)
def candles(tf):
    rows=okx("/api/v5/market/candles",{"instId":SYMBOL,"bar":tf,"limit":"150"})
    rows=[r[:6] for r in rows if len(r)>8 and r[8]=="1"]
    d=pd.DataFrame(rows,columns=["ts","open","high","low","close","volume"]).apply(pd.to_numeric)
    d=d.sort_values("ts").drop_duplicates("ts").reset_index(drop=True)
    if len(d)<55: raise ValueError("تعداد کندل کافی نیست")
    return d
@st.cache_data(ttl=20,show_spinner=False)
def ticker():
    return float(okx("/api/v5/market/ticker",{"instId":SYMBOL})[0]["last"])
@st.cache_data(ttl=60,show_spinner=False)
def funding():
    return float(okx("/api/v5/public/funding-rate",{"instId":SYMBOL})[0]["fundingRate"])*100
@st.cache_data(ttl=60,show_spinner=False)
def interest():
    return float(okx("/api/v5/public/open-interest",{"instType":"SWAP","instId":SYMBOL})[0]["oiUsd"])
@st.cache_data(ttl=300,show_spinner=False)
def dominance():
    g=get("https://api.coingecko.com/api/v3/global")["data"]["market_cap_percentage"]
    return float(g["btc"]),float(g["usdt"]) if "usdt" in g else None
@st.cache_data(ttl=300,show_spinner=False)
def dxy():
    x=get("https://query1.finance.yahoo.com/v8/finance/chart/DX-Y.NYB",{"range":"5d","interval":"15m"})["chart"]["result"][0]
    v=[a for a in x["indicators"]["quote"][0]["close"] if a is not None]
    return float(v[-1]),(v[-1]/v[-2]-1)*100
@st.cache_data(ttl=300,show_spinner=False)
def fear():
    return get("https://api.alternative.me/fng/",{"limit":1})["data"][0]
def analyze(df):
    d=df.copy(); c=d.close
    d["ema20"]=c.ewm(span=20,adjust=False).mean()
    d["ema50"]=c.ewm(span=50,adjust=False).mean()
    delta=c.diff()
    gain=delta.clip(lower=0).ewm(alpha=1/14,adjust=False).mean()
    loss=(-delta.clip(upper=0)).ewm(alpha=1/14,adjust=False).mean()
    d["rsi"]=100-100/(1+gain/loss.replace(0,float("nan")))
    d["rsi"]=d.rsi.fillna(100).where(gain>0,50)
    tr=pd.concat([d.high-d.low,(d.high-c.shift()).abs(),(d.low-c.shift()).abs()],axis=1).max(axis=1)
    d["atr"]=tr.ewm(alpha=1/14,adjust=False).mean()
    macd=c.ewm(span=12,adjust=False).mean()-c.ewm(span=26,adjust=False).mean()
    hist=macd-macd.ewm(span=9,adjust=False).mean()
    a=d.iloc[-1]
    # امتیازهای مستقل اندیکاتورها؛ RSI و EMA20 جداگانه وارد امتیاز نهایی می‌شوند.
    rsi_score = 1 if a.rsi >= 55 else -1 if a.rsi <= 45 else 0
    ema20_score = 1 if a.close > a.ema20 else -1 if a.close < a.ema20 else 0
    ema_trend_score = 2 if a.ema20 > a.ema50 else -2 if a.ema20 < a.ema50 else 0
    macd_score = 1 if hist.iloc[-1] > 0 else -1 if hist.iloc[-1] < 0 else 0
    score = rsi_score + ema20_score + ema_trend_score + macd_score
    avg=d.volume.iloc[-21:-1].mean()
    rv=float(a.volume/avg) if avg>0 else 0
    hi,lo=d.high.iloc[-21:-1].max(),d.low.iloc[-21:-1].min()
    br="داخل محدوده"
    if a.close>hi:
        br="شکست صعودی با حجم" if rv>=1.2 else "شکست صعودی کم‌حجم"
        score+=2 if rv>=1.2 else 0
    elif a.close<lo:
        br="شکست نزولی با حجم" if rv>=1.2 else "شکست نزولی کم‌حجم"
        score-=2 if rv>=1.2 else 0
    elif a.high>hi or a.low<lo: br="بازگشت به محدوده؛ احتمال شکست کاذب"
    ph=[]; pl=[]
    for i in range(max(2,len(d)-40),len(d)-2):
        if d.high.iloc[i]==d.high.iloc[i-2:i+3].max(): ph.append(i)
        if d.low.iloc[i]==d.low.iloc[i-2:i+3].min(): pl.append(i)
    div="بدون واگرایی تأییدشده"
    if len(pl)>=2:
        i,j=pl[-2:]
        if d.low.iloc[j]<d.low.iloc[i] and d.rsi.iloc[j]>d.rsi.iloc[i]: div="واگرایی مثبت"; score+=1
    if len(ph)>=2:
        i,j=ph[-2:]
        if d.high.iloc[j]>d.high.iloc[i] and d.rsi.iloc[j]<d.rsi.iloc[i]: div="واگرایی منفی"; score-=1
    return d,dict(score=score,rsi=a.rsi,ema20=a.ema20,ema50=a.ema50,
                  rsi_score=rsi_score,ema20_score=ema20_score,
                  ema_trend_score=ema_trend_score,macd_score=macd_score,
                  atr=a.atr,rv=rv,br=br,div=div)
def chart(d):
    bars=[]; e20=[]; e50=[]; vol=[]
    for r in d.itertuples():
        t=int(r.ts//1000)
        bars.append(dict(time=t,open=r.open,high=r.high,low=r.low,close=r.close))
        e20.append(dict(time=t,value=r.ema20)); e50.append(dict(time=t,value=r.ema50))
        vol.append(dict(time=t,value=r.volume,color="#26a69a80" if r.close>=r.open else "#ef535080"))
    payload=json.dumps(dict(bars=bars,e20=e20,e50=e50,vol=vol),allow_nan=False)
    tpl="""<!DOCTYPE html><html><head><meta charset="utf-8">
<script src="https://unpkg.com/lightweight-charts@4.2.3/dist/lightweight-charts.standalone.production.js"></script></head>
<body style="margin:0;padding:0;background:#131722;color:#ddd;font:14px Arial;overflow:hidden"><div id="chart" style="height:440px;width:100%;overflow:hidden"></div><div id="err"></div><script>
const data=PAYLOAD;
try{
const el=document.getElementById('chart');
const chart=LightweightCharts.createChart(el,{width:el.clientWidth,height:440,layout:{background:{type:'solid',color:'#131722'},textColor:'#d1d4dc'},grid:{vertLines:{color:'#222633'},horzLines:{color:'#222633'}},timeScale:{timeVisible:true,secondsVisible:false}});
const c=chart.addCandlestickSeries({upColor:'#26a69a',downColor:'#ef5350',borderVisible:false,wickUpColor:'#26a69a',wickDownColor:'#ef5350'});c.setData(data.bars);
const a=chart.addLineSeries({color:'#ff9800',lineWidth:2,priceLineVisible:false,lastValueVisible:false});a.setData(data.e20);
const b=chart.addLineSeries({color:'#42a5f5',lineWidth:2,priceLineVisible:false,lastValueVisible:false});b.setData(data.e50);
const v=chart.addHistogramSeries({priceFormat:{type:'volume'},priceScaleId:'volume'});v.setData(data.vol);chart.priceScale('volume').applyOptions({scaleMargins:{top:0.8,bottom:0}});
chart.timeScale().fitContent();new ResizeObserver(()=>chart.applyOptions({width:el.clientWidth})).observe(el);
}catch(e){document.getElementById('err').textContent='نمودار بارگذاری نشد؛ اتصال مرورگر به منبع نمودار را بررسی کنید.';}
</script></body></html>"""
    components.html(tpl.replace("PAYLOAD",payload),height=455)
st.sidebar.header("تنظیمات داشبورد")
tf=st.sidebar.selectbox("تایم‌فریم نمودار",["5m","15m","1H"])
if st.sidebar.button("به‌روزرسانی داده‌ها",use_container_width=True):
    st.cache_data.clear(); st.rerun()
st.sidebar.caption("برای دریافت داده جدید دکمه به‌روزرسانی را بزنید.")
frames={}; stats={}
try:
    for t in ["5m","15m","1H"]:
        frames[t],stats[t]=analyze(candles(t))
    price=ticker()
except Exception as e:
    st.error("دریافت داده OKX ناموفق بود: "+str(e)); st.stop()
score=sum(stats[t]["score"]*w for t,w in [("5m",.25),("15m",.35),("1H",.40)])
vals=[stats[t]["score"] for t in ["5m","15m","1H"]]
signal="🟡 صبر"
if all(v>=2 for v in vals) and score>=2: signal="🟢 لانگ"
elif all(v<=-2 for v in vals) and score<=-2: signal="🔴 شورت"
strength=round(max(0,min(100,50+score*5)))
st.subheader("نمای کلی بازار")
a,b,c=st.columns(3)
a.metric("قیمت BTC",f"${price:,.2f}")
b.metric("سیگنال اصلی",signal)
c.metric("امتیاز ترکیبی",f"{score:+.2f}")
a,b=st.columns(2)
a.metric("قدرت لانگ",f"{strength}/100")
b.metric("قدرت شورت",f"{100-strength}/100")
st.progress(strength/100,text="توازن امتیاز جهت‌دار")
st.caption("امتیاز ابتکاری است، نه احتمال موفقیت؛ مدل بک‌تست نشده است.")
st.subheader("نمودار کندلی بیت‌کوین")
st.caption("EMA20 نارنجی | EMA50 آبی | حجم پایین نمودار | RSI(14) در کارت‌های هر تایم‌فریم | کندل‌های بسته‌شده")
chart(frames[tf])
st.subheader("تحلیل تایم‌فریم‌ها")
for col,t in zip(st.columns(3),["5m","15m","1H"]):
    s=stats[t]
    with col:
        st.markdown("### "+t)
        st.metric("امتیاز کل تایم‌فریم",f'{s["score"]:+d}')
        st.metric("RSI (14)",f'{s["rsi"]:.2f}',f'امتیاز مستقل: {s["rsi_score"]:+d}')
        st.metric("EMA20",f'{s["ema20"]:,.2f}',f'امتیاز مستقل: {s["ema20_score"]:+d}')
        st.write(f'قیمت نسبت به EMA20: {"بالای EMA20 🟢" if s["ema20_score"]>0 else "پایین EMA20 🔴" if s["ema20_score"]<0 else "روی EMA20 🟡"}')
        st.write(f'روند EMA20/EMA50: {s["ema_trend_score"]:+d}')
        st.write(f'EMA50: {s["ema50"]:,.2f}')
        st.write(f'حجم نسبی: {s["rv"]:.2f}')
        st.write(f'ATR: {s["atr"]:.2f}')
        st.write(s["br"]); st.write(s["div"])
st.caption("امتیاز RSI(14): بالای 55 = +1، زیر 45 = -1؛ بین این دو خنثی. امتیاز EMA20: بسته‌شدن قیمت بالای آن = +1 و پایین آن = -1. این دو امتیاز مستقل‌اند و در امتیاز هر تایم‌فریم محاسبه می‌شوند.")
st.subheader("سناریوی بازار")
if signal=="🟢 لانگ": st.success("هم‌جهتی صعودی سه تایم‌فریم")
elif signal=="🔴 شورت": st.error("هم‌جهتی نزولی سه تایم‌فریم")
else: st.warning("تأیید هم‌زمان کافی نیست؛ صبر.")
if signal!="🟡 صبر":
    atr=stats["15m"]["atr"]; direction=1 if signal=="🟢 لانگ" else -1
    if atr>0:
        a,b,c=st.columns(3)
        a.metric("حد ضرر",f"${price-direction*atr:,.2f}")
        b.metric("هدف اول",f"${price+direction*1.5*atr:,.2f}")
        c.metric("هدف دوم",f"${price+direction*2.5*atr:,.2f}")
        st.caption("مرجع ورود قیمت فعلی؛ سطوح تخمینی ATR، بدون هزینه و لغزش.")
st.subheader("دامیننس بازار")
try:
    btc,usdt=dominance()
    a,b=st.columns(2)
    a.metric("BTC.D",f"{btc:.2f}%")
    b.metric("USDT.D",f"{usdt:.2f}%" if usdt is not None else "ناموجود")
except Exception:
    st.warning("داده دامیننس فعلاً از CoinGecko دریافت نشد.")

st.markdown("#### نمودار دامیننس تتر — USDT.D")
st.caption("نمودار زنده از TradingView؛ افزایش USDT.D معمولاً نشانه افزایش سهم سرمایه در تتر و فشار نسبی بر دارایی‌های پرریسک است.")
tradingview_usdt = """<!DOCTYPE html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'></head>
<body style='margin:0;background:#131722;overflow:hidden'>
<div class='tradingview-widget-container' style='height:430px;width:100%'>
<div id='tv_usdt_d' style='height:400px;width:100%'></div>
<script type='text/javascript' src='https://s3.tradingview.com/tv.js'></script>
<script type='text/javascript'>
new TradingView.widget({"autosize":true,"symbol":"CRYPTOCAP:USDT.D","interval":"15","timezone":"Etc/UTC","theme":"dark","style":"1","locale":"en","enable_publishing":false,"hide_top_toolbar":false,"hide_legend":false,"save_image":false,"container_id":"tv_usdt_d","allow_symbol_change":false,"withdateranges":true,"details":false,"hotlist":false,"calendar":false});
</script></div></body></html>"""
components.html(tradingview_usdt, height=435, scrolling=False)
st.caption("جهت اثر معمول: رشد USDT.D = احتیاط بیشتر برای لانگ؛ افت USDT.D = حمایت نسبی از بازار کریپتو. این شاخص به‌تنهایی سیگنال ورود نیست و فعلاً در امتیاز عددی لانگ/شورت دخالت داده نشده؛ چون داده تاریخی کندلی آن از منبع مستقل داشبورد دریافت نمی‌شود.")
try:
    v,ch=dxy(); st.metric("DXY",f"{v:.2f}",f"{ch:+.2f}%")
except Exception: st.warning("DXY در دسترس نیست.")
st.caption("دامیننس: CoinGecko؛ DXY: Yahoo Finance. ممکن است با TradingView متفاوت یا دارای تأخیر باشد. منبع مستقیم TradingView متصل نیست.")
st.subheader("داده‌های فیوچرز")
try: st.metric("Funding Rate",f"{funding():.5f}%")
except Exception: st.warning("نرخ تأمین مالی در دسترس نیست.")
try: st.metric("Open Interest USD",f"${interest():,.0f}")
except Exception: st.warning("بهره باز در دسترس نیست.")
try:
    f=fear(); st.metric("ترس و طمع",f'{f["value"]}/100')
except Exception: st.warning("شاخص ترس و طمع در دسترس نیست.")
st.subheader("حمایت و مقاومت")
d=frames["15m"]; a,b=st.columns(2)
a.metric("حمایت",f"${d.low.iloc[-20:].min():,.2f}")
b.metric("مقاومت",f"${d.high.iloc[-20:].max():,.2f}")
st.caption("کمینه و بیشینه ۲۰ کندل بسته ۱۵ دقیقه. اخبار، ETF و داده نهنگ‌ها متصل نیستند.")
