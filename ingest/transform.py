"""Transform: raw (JSON/XML bất biến) -> staging (Parquet đã làm sạch).
Dựng lại bảng từ toàn bộ raw nên chạy lại bao nhiêu lần cũng cho cùng kết quả."""
import io
import json
import os
import re
import traceback
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import boto3
import pandas as pd

s3 = boto3.client("s3")
ACCOUNT = boto3.client("sts").get_caller_identity()["Account"]
RAW = os.environ.get("BRONZE_BUCKET", f"vnmarket-bronze-{ACCOUNT}")
STG = os.environ.get("SILVER_BUCKET", f"vnmarket-silver-{ACCOUNT}")
VN_TZ = "Asia/Ho_Chi_Minh"
KEY_RE = re.compile(r"dt=(\d{4}-\d{2}-\d{2})/(\d{6})\.")


def list_keys(prefix):
    pages = s3.get_paginator("list_objects_v2").paginate(Bucket=RAW, Prefix=prefix)
    return [o["Key"] for p in pages for o in p.get("Contents", [])]


def read_raw(key):
    return s3.get_object(Bucket=RAW, Key=key)["Body"].read()


def ingested_at(key):
    d, t = KEY_RE.search(key).groups()
    return datetime.strptime(d + t, "%Y-%m-%d%H%M%S").replace(tzinfo=timezone.utc)


def to_num(s):
    if s is None:
        return None
    try:
        return float(str(s).replace(",", "").strip())
    except ValueError:
        return None


def dedupe(df, subset):
    """Cùng một khóa nghiệp vụ thì giữ bản được ingest muộn nhất."""
    return (df.sort_values("ingested_at")
              .drop_duplicates(subset=subset, keep="last")
              .reset_index(drop=True))


def build_fx():
    rows = []
    for key in list_keys("fx/"):
        root = ET.fromstring(read_raw(key).decode("utf-8-sig").strip())
        ts = pd.to_datetime(root.findtext("DateTime"), format="%m/%d/%Y %I:%M:%S %p")
        ts_utc = ts.tz_localize(VN_TZ).tz_convert("UTC")
        for e in root.iter("Exrate"):
            rows.append({
                "snapshot_ts": ts_utc,
                "snapshot_date_vn": ts.date(),
                "currency_code": e.get("CurrencyCode"),
                "currency_name": (e.get("CurrencyName") or "").strip(),
                "buy_cash": to_num(e.get("Buy")),
                "buy_transfer": to_num(e.get("Transfer")),
                "sell": to_num(e.get("Sell")),
                "ingested_at": ingested_at(key),
                "source_file": key,
            })
    return dedupe(pd.DataFrame(rows), ["snapshot_ts", "currency_code"])


def build_gold_pnj():
    rows = []
    for key in list_keys("gold/source=pnj/"):
        payload = json.loads(read_raw(key))
        for item in payload.get("data", []):
            rows.append({
                "product_code": item.get("masp"),
                "product_name": item.get("tensp"),
                "sell_price": to_num(item.get("giaban")),
                "buy_price": to_num(item.get("giamua")),
                "source_updated_at": payload.get("updateDate"),
                "ingested_at": ingested_at(key),
                "source_file": key,
            })
    return dedupe(pd.DataFrame(rows), ["ingested_at", "product_code"])


def parse_yahoo(key, symbol):
    res = json.loads(read_raw(key))["chart"]["result"][0]
    ts = res.get("timestamp") or []
    q = res["indicators"]["quote"][0]
    adj = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose")
    df = pd.DataFrame({
        "trade_date": pd.to_datetime(ts, unit="s", utc=True).tz_convert(VN_TZ).date,
        "open": q.get("open"),
        "high": q.get("high"),
        "low": q.get("low"),
        "close": q.get("close"),
        "volume": q.get("volume"),
    })
    df["adj_close"] = adj
    df["symbol"] = symbol
    df["currency"] = res["meta"].get("currency")
    df["ingested_at"] = ingested_at(key)
    df["source_file"] = key
    df = df.dropna(subset=["close"])
    df["volume"] = pd.to_numeric(df["volume"]).astype("Int64")
    return df


def build_yahoo_table(prefix, symbol_from_key=True, fixed_symbol=None):
    frames = []
    for key in list_keys(prefix):
        sym = re.search(r"symbol=([^/]+)/", key).group(1) if symbol_from_key else fixed_symbol
        frames.append(parse_yahoo(key, sym))
    return dedupe(pd.concat(frames, ignore_index=True), ["symbol", "trade_date"])


def build_stocks():
    return build_yahoo_table("stocks/")


def build_gold_world():
    return build_yahoo_table("gold_world/", symbol_from_key=False, fixed_symbol="GC=F")


def write_table(name, df):
    buf = io.BytesIO()
    df.to_parquet(buf, index=False, engine="pyarrow",
                  coerce_timestamps="ms", allow_truncated_timestamps=True)
    key = f"{name}/data.parquet"
    s3.put_object(Bucket=STG, Key=key, Body=buf.getvalue())
    print(f"  {len(df):,} dòng -> s3://{STG}/{key}")
    print(df.head(3).to_string(index=False))


if __name__ == "__main__":
    tables = {
        "stg_fx_rates": build_fx,
        "stg_gold_pnj": build_gold_pnj,
        "stg_gold_world_daily": build_gold_world,
        "stg_stock_daily": build_stocks,
    }
    for name, fn in tables.items():
        print(f"\n== {name} ==")
        try:
            df = fn()
            write_table(name, df)
            if name == "stg_stock_daily":
                print(df.groupby("symbol").agg(
                    so_dong=("close", "size"),
                    tu_ngay=("trade_date", "min"),
                    den_ngay=("trade_date", "max")))
        except Exception:
            traceback.print_exc()