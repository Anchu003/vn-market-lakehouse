"""Probe v2: kiểm tra các nguồn dữ liệu bằng requests (không dùng vnstock)."""
import time
import traceback
from datetime import date

import requests

UA = {"User-Agent": "Mozilla/5.0"}
TIMEOUT = 20


def show(resp, n=400):
    print(f"  HTTP {resp.status_code}, {len(resp.content)} bytes")
    print(f"  mẫu: {resp.text[:n]!r}")


def probe_fx_vcb():
    url = "https://portal.vietcombank.com.vn/Usercontrols/TVPortal.TyGia/pXML.aspx"
    show(requests.get(url, headers=UA, timeout=TIMEOUT))


def probe_gold_sjc():
    url = "https://sjc.com.vn/GoldPrice/Services/PriceService.ashx"
    headers = {
        **UA,
        "Content-Type": "application/x-www-form-urlencoded",
        "Referer": "https://sjc.com.vn/bieu-do-gia-vang",
        "Origin": "https://sjc.com.vn",
    }
    body = {
        "method": "GetSJCGoldPriceByDate",
        "toDate": date.today().strftime("%d/%m/%Y"),
    }
    show(requests.post(url, headers=headers, data=body, timeout=TIMEOUT))


def probe_gold_pnj():
    url = "https://edge-api.pnj.io/ecom-frontend/v1/get-gold-price"
    show(requests.get(url, params={"zone": "00"}, headers=UA, timeout=TIMEOUT))


def probe_stock_yahoo():
    for sym in ["VNM.VN", "^VNINDEX"]:
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
        print(f"  [{sym}]")
        show(requests.get(url, params={"range": "1mo", "interval": "1d"},
                          headers=UA, timeout=TIMEOUT), n=250)


def probe_stock_tcbs():
    url = "https://apipubaws.tcbs.com.vn/stock-insight/v1/stock/bars-long-term"
    params = {"ticker": "VNM", "type": "stock", "resolution": "D",
              "to": int(time.time()), "countBack": 10}
    show(requests.get(url, params=params, headers=UA, timeout=TIMEOUT))


if __name__ == "__main__":
    probes = [
        ("Tỷ giá Vietcombank (XML)", probe_fx_vcb),
        ("Vàng SJC", probe_gold_sjc),
        ("Vàng PNJ", probe_gold_pnj),
        ("Chứng khoán - Yahoo Finance", probe_stock_yahoo),
        ("Chứng khoán - TCBS (không chính thức)", probe_stock_tcbs),
    ]
    for name, fn in probes:
        print(f"\n=== {name} ===")
        try:
            fn()
        except Exception:
            print("  -> LỖI")
            traceback.print_exc()