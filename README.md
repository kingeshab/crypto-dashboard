# داشبورد آنلاین کریپتو

## استقرار رایگان با Streamlit Community Cloud
1. فایل‌های این پوشه (`app.py` و `requirements.txt`) را در یک مخزن GitHub جدید آپلود کنید.
2. وارد https://share.streamlit.io شوید و با GitHub وارد شوید.
3. گزینه **Create app** را بزنید، مخزن را انتخاب کنید و مسیر اصلی را `app.py` قرار دهید.
4. Deploy را بزنید. پس از ساخت، یک لینک عمومی HTTPS دریافت می‌کنید.

## اجرا روی کامپیوتر
```bash
pip install -r requirements.txt
streamlit run app.py
```

## منابع و محدودیت‌ها
- Binance USD-M Futures public API: قیمت، کندل ۵ دقیقه‌ای، Funding، Open Interest و کندل روزانه برای MA200.
- Alternative.me Fear & Greed.
- داده‌های ETF، اقتصاد کلان، DXY/USD.D، آن‌چین، مقررات و خبر هنوز خودکار نیستند.
- فقط ابزار تحلیلی آزمایشی است؛ سفارش ثبت نمی‌کند و سیگنال تضمین‌شده یا بک‌تست‌شده نیست.
