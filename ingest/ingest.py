"""Ingest: lấy dữ liệu thô từ nguồn công khai, lưu NGUYÊN BẢN vào S3 (tầng raw)."""
import argparse
import json
import os
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import boto3
import requests

UA = {"User-Agent": "Mozilla/5.0 (vn-market-lakehouse learning project)"}
TIMEOUT = 20

VCB_URL = "https://portal.vietcombank.com.vn/Usercontrols/TVPortal.TyGia/pXML.aspx"
PNJ_URL = "https://edge-api.pnj.io/ecom-frontend/v1/get-gold-price"
YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"

# Cổ phiếu lớn trên HOSE + ETF bám VN30 (đại diện thị trường chung)
SYMBOLS = ["VNM", "VCB", "FPT", "HPG", "MWG", "TCB", "ACB", "MBB", "E1VFVN30"]


def http_get(url, **kwargs):
    """GET có thử lại 3 lần, tăng dần thời gian chờ."""
    last_error = None
    for attempt in range(3):
        try:
            resp = requests.get(url, headers=UA, timeout=TIMEOUT, **kwargs)
            resp.raise_for_status()
            return resp
        except requests.RequestException as e:
            last_error = e
            time.sleep(2 ** attempt)
    raise last_error


def raw_bucket():
    name = os.environ.get("BRONZE_BUCKET")
    if name:
        return name
    account = boto3.client("sts").get_caller_identity()["Account"]
    return f"vnmarket-bronze-{account}"


def put_raw(dataset, source, body, ext, extra=""):
    """Ghi bản gốc vào S3, phân vùng kiểu Hive: dataset/source=.../dt=.../giờ.ext (UTC)."""
    now = datetime.now(timezone.utc)
    key = f"{dataset}/source={source}/{extra}dt={now:%Y-%m-%d}/{now:%H%M%S}.{ext}"
    boto3.client("s3").put_object(Bucket=raw_bucket(), Key=key, Body=body)
    return key


def ingest_fx():
    body = http_get(VCB_URL).content
    root = ET.fromstring(body.decode("utf-8-sig").strip())  # kiểm tra hợp lệ trước khi lưu
    if root.tag != "ExrateList":
        raise ValueError(f"XML bất thường, thẻ gốc: {root.tag}")
    return [put_raw("fx", "vietcombank", body, "xml")], []


def ingest_gold():
    body = http_get(PNJ_URL, params={"zone": "00"}).content
    if not json.loads(body).get("data"):
        raise ValueError("PNJ trả về dữ liệu rỗng")
    return [put_raw("gold", "pnj", body, "json")], []


def _yahoo(symbol, range_):
    resp = http_get(YAHOO_URL.format(symbol=symbol),
                    params={"range": range_, "interval": "1d"})
    if not resp.json()["chart"]["result"]:
        raise ValueError("không có dữ liệu")
    return resp.content


def ingest_gold_world(range_):
    """Giá vàng thế giới (USD/ounce) để tính chênh lệch với giá trong nước."""
    return [put_raw("gold_world", "yahoo", _yahoo("GC=F", range_), "json")], []


def ingest_stocks(range_):
    keys, failed = [], []
    for sym in SYMBOLS:
        try:
            body = _yahoo(f"{sym}.VN", range_)
            keys.append(put_raw("stocks", "yahoo", body, "json", extra=f"symbol={sym}/"))
        except Exception as e:  # một mã lỗi không làm hỏng cả lượt chạy
            failed.append(f"{sym}: {e}")
        time.sleep(1)  # tránh gọi dồn dập
    return keys, failed


def run(datasets, range_="5d"):
    jobs = {
        "fx": ingest_fx,
        "gold": ingest_gold,
        "gold_world": lambda: ingest_gold_world(range_),
        "stocks": lambda: ingest_stocks(range_),
    }
    names = list(jobs) if "all" in datasets else datasets
    summary = {}
    for name in names:
        print(f"\n== {name} ==")
        try:
            keys, failed = jobs[name]()
            for k in keys:
                print(f"  đã ghi: {k}")
            for f in failed:
                print(f"  LỖI:   {f}")
            summary[name] = {"written": len(keys), "failed": failed}
        except Exception as e:
            print(f"  LỖI: {e}")
            summary[name] = {"written": 0, "failed": [str(e)]}
    return summary


def handler(event, context):
    """Điểm vào của AWS Lambda. Ví dụ event: {"datasets": ["fx", "gold"], "range": "5d"}"""
    event = event or {}
    summary = run(event.get("datasets", ["fx", "gold"]), event.get("range", "5d"))
    if all(v["written"] == 0 for v in summary.values()):
        raise RuntimeError(f"Không ghi được dữ liệu nào: {summary}")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("dataset", choices=["fx", "gold", "gold_world", "stocks", "all"])
    parser.add_argument("--range", default="5d", dest="range_",
                        help="khoảng thời gian của Yahoo: 5d, 1mo, 1y, 5y...")
    args = parser.parse_args()
    run([args.dataset], args.range_)