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
