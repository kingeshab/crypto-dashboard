# Improved Multi-Timeframe Confirmation

s5 = t5["score"]
s15 = t15["score"]
s60 = t60["score"]

def direction(score):
    if score > 0:
        return "long"
    elif score < 0:
        return "short"
    return "neutral"


d5 = direction(s5)
d15 = direction(s15)
d60 = direction(s60)

# Timeframe alignment
entry_aligned = (
    d5 == d15 and d5 != "neutral"
)

all_aligned = (
    entry_aligned and d15 == d60
)

higher_agree = (
    d15 == d60 and d15 != "neutral"
)

# Default signal
signal = "صبر"
signal_status = "تأیید نشده"

# Long conditions
if entry_aligned and d5 == "long" and final_score >= 1.5:

    signal = "لانگ ضعیف"
    signal_status = "۵ و ۱۵ دقیقه صعودی"

    if all_aligned and final_score >= 2.5:
        signal = "لانگ قوی"
        signal_status = "هر سه تایم‌فریم صعودی"

    elif d60 == "short":
        st.warning("هشدار: روند ۱ ساعته مخالف لانگ است.")

    elif d60 == "neutral":
        st.warning("هشدار: روند ۱ ساعته خنثی است.")


# Short conditions
elif entry_aligned and d5 == "short" and final_score <= -1.5:

    signal = "شورت ضعیف"
    signal_status = "۵ و ۱۵ دقیقه نزولی"

    if all_aligned and final_score <= -2.5:
        signal = "شورت قوی"
        signal_status = "هر سه تایم‌فریم نزولی"

    elif d60 == "long":
        st.warning("هشدار: روند ۱ ساعته مخالف شورت است.")

    elif d60 == "neutral":
        st.warning("هشدار: روند ۱ ساعته خنثی است.")


# Not enough score
elif entry_aligned:
    st.warning("جهت ۵ و ۱۵ دقیقه هماهنگ است، اما امتیاز ورود کافی نیست.")

# Timeframes disagree
else:
    st.warning("۵ و ۱۵ دقیقه هم‌جهت نیستند؛ فعلاً صبر کن.")


# Display dashboard
a, b, c, d = st.columns(4)

a.metric("BTC لحظه‌ای", f"${live_price:,.2f}")
b.metric("سیگنال نهایی", signal)
c.metric("امتیاز ترکیبی", f"{final_score:+.2f}")
d.metric("وضعیت تایم‌فریم‌ها", signal_status)
