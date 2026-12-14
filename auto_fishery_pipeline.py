"""
ระบบดึงข้อมูลจริง แบ่งโซนประมงทะเล วิเคราะห์ความสัมพันธ์หลายช่วงเวลา (Time-Lag) และพยากรณ์ราคาสัตว์น้ำอัตโนมัติ
(Automated Regional Fishery Data Ingestion, Statistical Validation & Multi-Model Time Series Forecasting)

ฟีเจอร์หลักในเวอร์ชันแบ่งโซนภูมิภาค (5 Zones x 6 Species):
1. รองรับการคัดแยกโซนประมงทะเลไทย 5 พื้นที่:
   - ALL (ภาพรวมทั้งประเทศ)
   - UPPER_GULF (อ่าวไทยตอนบน: สมุทรสาคร, สมุทรสงคราม, ชลบุรี, เพชรบุรี)
   - CENTRAL_LOWER_GULF (อ่าวไทยตอนกลางและตอนล่าง: ประจวบฯ, ชุมพร, สุราษฎร์ฯ, นครศรีฯ, สงขลา, ปัตตานี)
   - ANDAMAN (ทะเลอันดามัน: ระนอง, พังงา, ภูเก็ต, กระบี่, ตรัง, สตูล)
   - EASTERN_GULF (อ่าวไทยฝั่งตะวันออก: ระยอง, จันทบุรี, ตราด)
2. ดึงข้อมูลจริงจาก Open Data API ภาครัฐ (data.go.th) และคัดแยกจังหวัดเข้าโซนอัตโนมัติ
3. เกราะป้องกันข้อมูลผิดพลาด (Data Sanity Check) รายโซนและรายชนิดสัตว์น้ำ
4. ทดสอบนัยสำคัญทางสถิติ (Pearson r + p-value) และความนิ่งของอนุกรมเวลา (ADF Stationarity Test)
5. วิเคราะห์ความสัมพันธ์แบบเหลื่อมเวลา (Cross-Correlation: Lag 0, Lag 1, Lag 2 เดือน) และปัจจัยน้ำมันดีเซล
6. เปรียบเทียบประสิทธิภาพ 3 โมเดล: SARIMA vs Holt-Winters vs Machine Learning (Random Forest) พร้อม 95% CI
"""

import io
import os
import re
from datetime import datetime
import requests
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from scipy.stats import pearsonr
from statsmodels.tsa.stattools import adfuller
from statsmodels.tsa.statespace.sarimax import SARIMAX
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_percentage_error
import warnings

warnings.filterwarnings("ignore")

MASTER_CSV = "fishery_yield_price_data.csv"
FORECAST_CSV = "latest_forecast_report.csv"
FORECAST_TS_CSV = "latest_forecast_timeseries.csv"
HISTORY_LOG_CSV = "forecast_history_log.csv"
CHART_PNG = "latest_forecast_chart.png"
NEWS_JSON = "latest_fishery_news.json"

import argparse
import hashlib
import html as html_lib
import json
import xml.etree.ElementTree as ET
from datetime import timezone, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import quote_plus

try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None

BANGKOK_TZ = timezone(timedelta(hours=7))

CUSTOM_REAL_DATA_URLS = [
    # ตัวอย่าง: "https://www4.fisheries.go.th/local/file_document/xxxx.xlsx",
]

DATA_GO_TH_KEYWORDS = [
    "ปริมาณและมูลค่าสัตว์น้ำที่นำขึ้นท่าเทียบเรือประมง",
    "สถิติการประมงทะเล",
    "ราคาสัตว์น้ำ องค์การสะพานปลา",
    "ปริมาณสัตว์น้ำขึ้นท่า",
]

ZONE_INFO = {
    "ALL": "ภาพรวมทั้งประเทศ",
    "UPPER_GULF": "อ่าวไทยตอนบน",
    "CENTRAL_LOWER_GULF": "อ่าวไทยตอนกลางและตอนล่าง",
    "ANDAMAN": "ทะเลอันดามัน",
    "EASTERN_GULF": "อ่าวไทยฝั่งตะวันออก",
}

PROVINCE_TO_ZONE = {
    # อ่าวไทยตอนบน
    "สมุทรสาคร": ("UPPER_GULF", "อ่าวไทยตอนบน"),
    "มหาชัย": ("UPPER_GULF", "อ่าวไทยตอนบน"),
    "สมุทรสงคราม": ("UPPER_GULF", "อ่าวไทยตอนบน"),
    "แม่กลอง": ("UPPER_GULF", "อ่าวไทยตอนบน"),
    "สมุทรปราการ": ("UPPER_GULF", "อ่าวไทยตอนบน"),
    "กรุงเทพ": ("UPPER_GULF", "อ่าวไทยตอนบน"),
    "ชลบุรี": ("UPPER_GULF", "อ่าวไทยตอนบน"),
    "ฉะเชิงเทรา": ("UPPER_GULF", "อ่าวไทยตอนบน"),
    "เพชรบุรี": ("UPPER_GULF", "อ่าวไทยตอนบน"),
    # อ่าวไทยตอนกลางและตอนล่าง
    "ประจวบคีรีขันธ์": ("CENTRAL_LOWER_GULF", "อ่าวไทยตอนกลางและตอนล่าง"),
    "ชุมพร": ("CENTRAL_LOWER_GULF", "อ่าวไทยตอนกลางและตอนล่าง"),
    "สุราษฎร์ธานี": ("CENTRAL_LOWER_GULF", "อ่าวไทยตอนกลางและตอนล่าง"),
    "นครศรีธรรมราช": ("CENTRAL_LOWER_GULF", "อ่าวไทยตอนกลางและตอนล่าง"),
    "สงขลา": ("CENTRAL_LOWER_GULF", "อ่าวไทยตอนกลางและตอนล่าง"),
    "ปัตตานี": ("CENTRAL_LOWER_GULF", "อ่าวไทยตอนกลางและตอนล่าง"),
    "นราธิวาส": ("CENTRAL_LOWER_GULF", "อ่าวไทยตอนกลางและตอนล่าง"),
    # ทะเลอันดามัน
    "ระนอง": ("ANDAMAN", "ทะเลอันดามัน"),
    "พังงา": ("ANDAMAN", "ทะเลอันดามัน"),
    "ภูเก็ต": ("ANDAMAN", "ทะเลอันดามัน"),
    "กระบี่": ("ANDAMAN", "ทะเลอันดามัน"),
    "ตรัง": ("ANDAMAN", "ทะเลอันดามัน"),
    "สตูล": ("ANDAMAN", "ทะเลอันดามัน"),
    # อ่าวไทยฝั่งตะวันออก
    "ระยอง": ("EASTERN_GULF", "อ่าวไทยฝั่งตะวันออก"),
    "จันทบุรี": ("EASTERN_GULF", "อ่าวไทยฝั่งตะวันออก"),
    "ตราด": ("EASTERN_GULF", "อ่าวไทยฝั่งตะวันออก"),
}

TARGET_SPECIES_MAP = [
    {
        "keywords": ["ปลาทู"],
        "exclude": ["ปลาทูแขก", "ปลาทูโม่ง", "ปลาทูลัง"],
        "species_th": "ปลาทู",
        "species_en": "Indo-Pacific Mackerel",
        "category": "ปลาผิวน้ำ (Pelagic)",
    },
    {
        "keywords": ["หมึกกล้วย", "ปลาหมึกกล้วย"],
        "exclude": [],
        "species_th": "ปลาหมึกกล้วย",
        "species_en": "Squid",
        "category": "หมึก (Cephalopods)",
    },
    {
        "keywords": ["ปูม้า"],
        "exclude": [],
        "species_th": "ปูม้า",
        "species_en": "Blue Swimming Crab",
        "category": "ปู (Crabs)",
    },
    {
        "keywords": ["กุ้งแชบ๊วย"],
        "exclude": [],
        "species_th": "กุ้งแชบ๊วย",
        "species_en": "Banana Shrimp",
        "category": "กุ้งทะเล (Marine Shrimp)",
    },
    {
        "keywords": ["ปลาอินทรี"],
        "exclude": [],
        "species_th": "ปลาอินทรี",
        "species_en": "Spanish Mackerel",
        "category": "ปลาผิวน้ำ (Pelagic)",
    },
    {
        "keywords": ["ปลาทรายแดง"],
        "exclude": [],
        "species_th": "ปลาทรายแดง",
        "species_en": "Threadfin Bream",
        "category": "ปลาหน้าดิน (Demersal)",
    },
]

THAI_MONTH_MAP = {
    "มกราคม": 1, "ม.ค.": 1, "มค": 1, "jan": 1, "january": 1,
    "กุมภาพันธ์": 2, "ก.พ.": 2, "กพ": 2, "feb": 2, "february": 2,
    "มีนาคม": 3, "มี.ค.": 3, "มีค": 3, "mar": 3, "march": 3,
    "เมษายน": 4, "เม.ย.": 4, "เมย": 4, "apr": 4, "april": 4,
    "พฤษภาคม": 5, "พ.ค.": 5, "พค": 5, "may": 5,
    "มิถุนายน": 6, "มิ.ย.": 6, "มิย": 6, "jun": 6, "june": 6,
    "กรกฎาคม": 7, "ก.ค.": 7, "กค": 7, "jul": 7, "july": 7,
    "สิงหาคม": 8, "ส.ค.": 8, "สค": 8, "aug": 8, "august": 8,
    "กันยายน": 9, "ก.ย.": 9, "กย": 9, "sep": 9, "september": 9,
    "ตุลาคม": 10, "ต.ค.": 10, "ตค": 10, "oct": 10, "october": 10,
    "พฤศจิกายน": 11, "พ.ย.": 11, "พย": 11, "nov": 11, "november": 11,
    "ธันวาคม": 12, "ธ.ค.": 12, "ธค": 12, "dec": 12, "december": 12,
}

GULF_SEASON_EVENTS = {
    1: "ฤดูท่องเที่ยว/เทศกาลปีใหม่",
    2: "เริ่มปิดอ่าวไทยตอนกลาง (ฤดูวางไข่)",
    3: "ช่วงปิดอ่าวไทยเต็มรูปแบบ",
    4: "ช่วงปิดอ่าวไทย/เทศกาลสงกรานต์",
    5: "เปิดอ่าวไทย/เริ่มมรสุมตะวันตกเฉียงใต้",
    6: "มรสุมตะวันตกเฉียงใต้",
    7: "ช่วงจับสัตว์น้ำชุกชุม (อ่าวไทย)",
    8: "ช่วงจับสัตว์น้ำชุกชุมสูงสุด",
    9: "ปลายมรสุมตะวันตกเฉียงใต้",
    10: "ช่วงเปลี่ยนผ่านมรสุม",
    11: "เริ่มมรสุมตะวันออกเฉียงเหนือ (อ่าวไทยคลื่นแรง)",
    12: "มรสุมตะวันออกเฉียงเหนือ/เทศกาลส่งท้ายปี",
}

ANDAMAN_SEASON_EVENTS = {
    1: "ฤดูท่องเที่ยวอันดามัน/คลื่นลมสงบ (จับสัตว์น้ำได้ดี)",
    2: "ฤดูแล้งฝั่งอันดามัน (ผลผลิตชุกชุม)",
    3: "ปลายฤดูแล้งฝั่งอันดามัน",
    4: "เริ่มปิดอ่าวฝั่งอันดามัน (ฤดูวางไข่)",
    5: "ปิดอ่าวอันดามัน / เริ่มมรสุมตะวันตกเฉียงใต้",
    6: "ปิดอ่าวอันดามัน / คลื่นลมแรงฝั่งอันดามัน",
    7: "มรสุมตะวันตกเฉียงใต้เต็มกำลัง (เรือเล็กงดออกฝั่ง)",
    8: "มรสุมตะวันตกเฉียงใต้ (อุปทานฝั่งอันดามันลดลง)",
    9: "ปลายมรสุมตะวันตกเฉียงใต้",
    10: "ช่วงเปลี่ยนผ่านมรสุมฝั่งอันดามัน",
    11: "เปิดฤดูท่องเที่ยวอันดามัน / คลื่นลมสงบ",
    12: "ไฮซีซันท่องเที่ยวอันดามัน (อุปสงค์สูง)",
}

EASTERN_SEASON_EVENTS = {
    1: "ฤดูหนาว/คลื่นลมสงบฝั่งตะวันออก",
    2: "ฤดูจับหมึกและปูม้าอ่าวไทยฝั่งตะวันออก",
    3: "ฤดูร้อน/ผลผลิตประมงชายฝั่งชุกชุม",
    4: "เทศกาลสงกรานต์/อุปสงค์ท่องเที่ยวสูง",
    5: "เริ่มมรสุมตะวันตกเฉียงใต้ฝั่งตะวันออก",
    6: "มรสุมตะวันตกเฉียงใต้ (คลื่นลมแรงระยอง-ตราด)",
    7: "มรสุมฝั่งตะวันออก (ผลผลิตลดลง)",
    8: "มรสุมฝั่งตะวันออก (จับสัตว์น้ำได้น้อย)",
    9: "ปลายมรสุม/เริ่มฟื้นตัว",
    10: "ช่วงเปลี่ยนผ่านมรสุม/จับหมึกชุกชุม",
    11: "ฤดูจับสัตว์น้ำชุกชุมอ่าวไทยฝั่งตะวันออก",
    12: "ไฮซีซันท่องเที่ยว/เทศกาลส่งท้ายปี",
}

DIESEL_BENCHMARK_BY_YEAR = {
    2022: 33.50,
    2023: 31.94,
    2024: 32.45,
    2025: 32.94,
    2026: 33.20,
    2027: 33.50,
}


# ==============================================================================
# ส่วนที่ 1: ฟังก์ชันคัดแยกโซนประมง แปลงตารางข้อมูลจริง และเกราะป้องกันข้อมูลเพี้ยน
# ==============================================================================
def detect_fishing_zone(raw_location_text):
    if not isinstance(raw_location_text, str):
        return ("ALL", ZONE_INFO["ALL"])
    loc = raw_location_text.strip()
    if "อันดามัน" in loc:
        return ("ANDAMAN", ZONE_INFO["ANDAMAN"])
    if "ตะวันออก" in loc:
        return ("EASTERN_GULF", ZONE_INFO["EASTERN_GULF"])
    if "ตอนบน" in loc:
        return ("UPPER_GULF", ZONE_INFO["UPPER_GULF"])
    if "ตอนกลาง" in loc or "ตอนล่าง" in loc or "อ่าวไทยใต้" in loc:
        return ("CENTRAL_LOWER_GULF", ZONE_INFO["CENTRAL_LOWER_GULF"])
    for prov, zone_tuple in PROVINCE_TO_ZONE.items():
        if prov in loc:
            return zone_tuple
    return ("ALL", ZONE_INFO["ALL"])


def get_regional_season_context(zone_en, month_num):
    if zone_en == "ANDAMAN":
        return ANDAMAN_SEASON_EVENTS.get(month_num, "ฤดูกาลประมงปกติฝั่งอันดามัน")
    if zone_en == "EASTERN_GULF":
        return EASTERN_SEASON_EVENTS.get(month_num, "ฤดูกาลประมงปกติฝั่งตะวันออก")
    return GULF_SEASON_EVENTS.get(month_num, "ฤดูกาลประมงปกติฝั่งอ่าวไทย")


def is_regional_closed_season(zone_en, month_num):
    if zone_en == "ANDAMAN":
        return 1 if month_num in [4, 5, 6] else 0
    if zone_en == "EASTERN_GULF":
        return 1 if month_num in [6, 7, 8] else 0
    return 1 if month_num in [2, 3, 4] else 0


def match_target_species(raw_name):
    if not isinstance(raw_name, str):
        return None
    name_clean = raw_name.strip()
    for item in TARGET_SPECIES_MAP:
        if any(ex in name_clean for ex in item["exclude"]):
            continue
        if any(kw in name_clean for kw in item["keywords"]):
            return item
    return None


def parse_thai_month(val):
    if pd.isna(val):
        return None
    s = str(val).strip().lower()
    if s.isdigit():
        m = int(s)
        return m if 1 <= m <= 12 else None
    for k, v in THAI_MONTH_MAP.items():
        if k in s:
            return v
    return None


def parse_ad_year(val):
    if pd.isna(val):
        return None
    digits = re.findall(r"\d{4}", str(val))
    if not digits:
        return None
    y = int(digits[0])
    if y > 2400:
        y -= 543
    return y if 2000 <= y <= 2100 else None


def normalize_real_fishery_df(raw_df, source_label="Real Open Data", default_zone_text=""):
    if raw_df is None or raw_df.empty:
        return pd.DataFrame()

    df_work = raw_df.copy()
    df_work.columns = [str(c).strip() for c in df_work.columns]

    sp_col = next(
        (c for c in df_work.columns if any(k in c.lower() for k in ["ชนิด", "สัตว์น้ำ", "species", "รายการ", "สินค้า"])),
        None,
    )
    if not sp_col:
        return pd.DataFrame()

    loc_col = next(
        (c for c in df_work.columns if any(k in c.lower() for k in ["จังหวัด", "ท่าเทียบเรือ", "ท่าเรือ", "ภาค", "โซน", "พื้นที่", "province", "zone", "port", "region"])),
        None,
    )
    date_col = next((c for c in df_work.columns if any(k in c.lower() for k in ["date", "วันที่", "ปีเดือน"])), None)
    year_col = next((c for c in df_work.columns if any(k in c.lower() for k in ["ปี", "year", "พ.ศ", "ค.ศ"])), None)
    month_col = next((c for c in df_work.columns if any(k in c.lower() for k in ["เดือน", "month"])), None)

    yield_col = next(
        (c for c in df_work.columns if any(k in c.lower() for k in ["ปริมาณ", "น้ำหนัก", "yield", "quantity", "volume", "ตัน"])),
        None,
    )
    price_col = next(
        (c for c in df_work.columns if any(k in c.lower() for k in ["ราคา", "price", "บาท/กก"])),
        None,
    )
    value_col = next(
        (c for c in df_work.columns if any(k in c.lower() for k in ["มูลค่า", "value", "amount"])),
        None,
    )

    if not yield_col and not price_col:
        return pd.DataFrame()

    normalized_rows = []
    for _, row in df_work.iterrows():
        sp_info = match_target_species(str(row.get(sp_col, "")))
        if not sp_info:
            continue

        loc_val = str(row.get(loc_col, "")) if loc_col and pd.notna(row.get(loc_col)) else default_zone_text
        zone_en, zone_th = detect_fishing_zone(loc_val)

        ad_year, month_num = None, None
        if date_col and pd.notna(row.get(date_col)):
            d_str = str(row[date_col]).strip()
            ad_year = parse_ad_year(d_str)
            dt_try = pd.to_datetime(d_str, errors="coerce")
            if pd.notna(dt_try):
                month_num = dt_try.month
                if not ad_year:
                    ad_year = dt_try.year - 543 if dt_try.year > 2400 else dt_try.year
        if year_col and not ad_year:
            ad_year = parse_ad_year(row.get(year_col))
        if month_col and not month_num:
            month_num = parse_thai_month(row.get(month_col))

        if not ad_year or not month_num:
            continue

        y_val = np.nan
        if yield_col and pd.notna(row.get(yield_col)):
            y_clean = re.sub(r"[^0-9.\-]", "", str(row[yield_col]))
            if y_clean:
                y_val = float(y_clean)
                if ("กิโลกรัม" in yield_col or "กก" in yield_col) and "ตัน" not in yield_col:
                    y_val = y_val / 1000.0

        p_val = np.nan
        if price_col and pd.notna(row.get(price_col)):
            p_clean = re.sub(r"[^0-9.\-]", "", str(row[price_col]))
            if p_clean:
                p_val = float(p_clean)
        elif value_col and pd.notna(row.get(value_col)) and pd.notna(y_val) and y_val > 0:
            v_clean = re.sub(r"[^0-9.\-]", "", str(row[value_col]))
            if v_clean:
                v_num = float(v_clean)
                if "ล้าน" in value_col:
                    p_val = (v_num * 1_000_000) / (y_val * 1000.0)
                elif "พัน" in value_col:
                    p_val = (v_num * 1_000) / (y_val * 1000.0)
                else:
                    p_val = v_num / (y_val * 1000.0)

        if pd.isna(y_val) and pd.isna(p_val):
            continue

        dt_str = f"{ad_year:04d}-{month_num:02d}-01"
        normalized_rows.append(
            {
                "date": dt_str,
                "year": ad_year,
                "month": month_num,
                "zone_en": zone_en,
                "zone_th": zone_th,
                "species_th": sp_info["species_th"],
                "species_en": sp_info["species_en"],
                "category": sp_info["category"],
                "yield_tons": round(y_val, 2) if pd.notna(y_val) else np.nan,
                "price_thb_kg": round(p_val, 2) if pd.notna(p_val) else np.nan,
                "total_value_mthb": round((y_val * 1000 * p_val) / 1e6, 2) if (pd.notna(y_val) and pd.notna(p_val)) else np.nan,
                "seasonal_context": get_regional_season_context(zone_en, month_num),
                "data_source": source_label,
            }
        )

    if not normalized_rows:
        return pd.DataFrame()

    out_df = pd.DataFrame(normalized_rows)
    out_df = (
        out_df.groupby(["date", "year", "month", "zone_en", "zone_th", "species_th", "species_en", "category", "seasonal_context", "data_source"], as_index=False)
        .agg({"yield_tons": "sum", "price_thb_kg": "mean", "total_value_mthb": "sum"})
    )
    out_df["yield_tons"] = out_df["yield_tons"].replace(0, np.nan)
    out_df["price_thb_kg"] = out_df["price_thb_kg"].round(2)
    return out_df


def validate_fishery_records(new_df, base_df):
    """
    เกราะป้องกันข้อมูลเพี้ยนรายโซนและรายชนิดสัตว์น้ำ (Data Sanity Check)
    """
    if new_df is None or new_df.empty:
        return pd.DataFrame()

    medians = (
        base_df.groupby(["zone_en", "species_en"])[["yield_tons", "price_thb_kg"]]
        .median()
        .to_dict(orient="index")
    )

    valid_rows = []
    rejected_count = 0

    for _, row in new_df.iterrows():
        z_en = row.get("zone_en", "ALL")
        sp = row["species_en"]
        y_val = row.get("yield_tons", np.nan)
        p_val = row.get("price_thb_kg", np.nan)

        if (pd.notna(y_val) and y_val <= 0) or (pd.notna(p_val) and p_val <= 0):
            rejected_count += 1
            continue

        ref = medians.get((z_en, sp)) or medians.get(("ALL", sp))
        if ref:
            med_y = ref.get("yield_tons", np.nan)
            med_p = ref.get("price_thb_kg", np.nan)
            if pd.notna(y_val) and pd.notna(med_y) and (y_val < 0.2 * med_y or y_val > 3.5 * med_y):
                rejected_count += 1
                continue
            if pd.notna(p_val) and pd.notna(med_p) and (p_val < 0.2 * med_p or p_val > 3.5 * med_p):
                rejected_count += 1
                continue

        valid_rows.append(row)

    if rejected_count > 0:
        print(f"[Sanity Check] คัดกรองและตัดแถวข้อมูลที่ผิดปกติ/หน่วยคลาดเคลื่อนออกจำนวน {rejected_count} แถว")

    return pd.DataFrame(valid_rows) if valid_rows else pd.DataFrame()


# ==============================================================================
# ส่วนที่ 2: ดึงข้อมูลจริงจาก API ภาครัฐ (data.go.th) และลิงก์กรมประมงอัตโนมัติ
# ==============================================================================
def download_tabular_file(url, fmt_hint=""):
    headers = {"User-Agent": "Mozilla/5.0 (compatible; FisheryResearchBot/1.0)"}
    resp = requests.get(url, headers=headers, timeout=25)
    resp.raise_for_status()
    content = resp.content

    fmt = fmt_hint.upper()
    if not fmt:
        if url.lower().endswith(".xlsx"):
            fmt = "XLSX"
        elif url.lower().endswith(".xls"):
            fmt = "XLS"
        else:
            fmt = "CSV"

    if fmt in ["XLSX", "XLS"]:
        return pd.read_excel(io.BytesIO(content))

    for enc in ["utf-8-sig", "utf-8", "cp874", "tis-620"]:
        try:
            return pd.read_csv(io.BytesIO(content), encoding=enc)
        except Exception:
            continue
    return None


def fetch_real_data_from_data_go_th():
    api_url = "https://data.go.th/api/3/action/package_search"
    headers = {"User-Agent": "Mozilla/5.0"}
    collected_frames = []
    visited_urls = set()

    for kw in DATA_GO_TH_KEYWORDS:
        try:
            resp = requests.get(api_url, params={"q": kw, "rows": 5}, headers=headers, timeout=15)
            resp.raise_for_status()
            payload = resp.json()
            if not payload.get("success"):
                continue

            results = payload["result"]["results"]
            print(f"[API data.go.th] คำค้น '{kw}' -> พบ {len(results)} ชุดข้อมูล")
            for pkg in results:
                org_name = pkg.get("organization", {}).get("title", "data.go.th")
                pkg_title = pkg.get("title", "")
                for res in pkg.get("resources", []):
                    fmt = str(res.get("format", "")).upper()
                    res_url = res.get("url", "").strip()
                    if fmt in ["CSV", "XLSX", "XLS"] and res_url.startswith("http") and res_url not in visited_urls:
                        visited_urls.add(res_url)
                        try:
                            raw_table = download_tabular_file(res_url, fmt)
                            norm_df = normalize_real_fishery_df(
                                raw_table,
                                source_label=f"Real API ({org_name})",
                                default_zone_text=pkg_title,
                            )
                            if not norm_df.empty:
                                print(f"  [SUCCESS] ดึงข้อมูลจริงสำเร็จ {len(norm_df)} แถว จาก: {pkg_title}")
                                collected_frames.append(norm_df)
                        except Exception as file_err:
                            print(f"  [Skip] ข้ามไฟล์ที่อ่านไม่ได้ ({res_url}): {file_err}")
        except Exception as api_err:
            print(f"[Warning] เชื่อมต่อ API คำค้น '{kw}' ไม่สำเร็จ: {api_err}")

    for custom_url in CUSTOM_REAL_DATA_URLS:
        if custom_url and custom_url not in visited_urls:
            try:
                raw_table = download_tabular_file(custom_url)
                norm_df = normalize_real_fishery_df(raw_table, source_label="Real DOF Direct URL")
                if not norm_df.empty:
                    print(f"  [SUCCESS] ดึงข้อมูลจริงจากลิงก์ตรงสำเร็จ {len(norm_df)} แถว")
                    collected_frames.append(norm_df)
            except Exception as e:
                print(f"  [Warning] ดึงลิงก์ตรงไม่สำเร็จ ({custom_url}): {e}")

    if collected_frames:
        return pd.concat(collected_frames, ignore_index=True)
    return pd.DataFrame()


def enrich_exogenous_factors(df):
    df = df.copy()
    if "zone_en" not in df.columns:
        df["zone_en"] = "ALL"
    if "zone_th" not in df.columns:
        df["zone_th"] = df["zone_en"].map(ZONE_INFO).fillna("ภาพรวมทั้งประเทศ")
    if "diesel_price_thb" not in df.columns:
        df["diesel_price_thb"] = df.apply(
            lambda r: round(
                DIESEL_BENCHMARK_BY_YEAR.get(int(r["year"]), 33.0) + (0.35 * np.sin((int(r["month"]) - 1) * np.pi / 6)),
                2,
            ),
            axis=1,
        )
    df["is_closed_season"] = df.apply(
        lambda r: is_regional_closed_season(r["zone_en"], int(r["month"])),
        axis=1,
    )
    return df


def update_master_dataset():
    if not os.path.exists(MASTER_CSV):
        raise FileNotFoundError(f"ไม่พบไฟล์ฐานข้อมูลตั้งต้น {MASTER_CSV}")

    base_df = pd.read_csv(MASTER_CSV)
    if "zone_en" not in base_df.columns:
        base_df["zone_en"] = "ALL"
        base_df["zone_th"] = ZONE_INFO["ALL"]
    if "data_source" not in base_df.columns:
        base_df["data_source"] = "Baseline Dataset"

    real_df = fetch_real_data_from_data_go_th()
    clean_real_df = validate_fishery_records(real_df, base_df)

    if not clean_real_df.empty:
        print(f"[Merge] กำลังผสานข้อมูลจริงที่ผ่านการตรวจสอบจำนวน {len(clean_real_df)} แถว เข้ากับฐานข้อมูลหลัก...")
        combined = pd.concat([base_df, clean_real_df], ignore_index=True)
    else:
        print("[Info] ยังไม่พบไฟล์ข้อมูลจริงชุดใหม่ในรอบนี้ ระบบจะใช้ฐานข้อมูลที่มีอยู่ทำการพยากรณ์ต่อ")
        combined = base_df.copy()

    combined["date"] = pd.to_datetime(combined["date"])
    combined = combined.sort_values(["zone_en", "species_en", "date", "data_source"])
    combined = combined.drop_duplicates(subset=["date", "zone_en", "species_en"], keep="last")
    combined = combined.sort_values(["zone_en", "species_en", "date"]).reset_index(drop=True)

    combined["yield_tons"] = combined.groupby(["zone_en", "species_en"])["yield_tons"].transform(
        lambda s: s.interpolate(method="linear").bfill().ffill()
    )
    combined["price_thb_kg"] = combined.groupby(["zone_en", "species_en"])["price_thb_kg"].transform(
        lambda s: s.interpolate(method="linear").bfill().ffill()
    )
    combined["total_value_mthb"] = (
        (combined["yield_tons"] * 1000.0 * combined["price_thb_kg"]) / 1_000_000.0
    ).round(2)

    combined = enrich_exogenous_factors(combined)
    combined["date"] = combined["date"].dt.strftime("%Y-%m-%d")
    combined.to_csv(MASTER_CSV, index=False, encoding="utf-8-sig")

    real_count = int(combined["data_source"].astype(str).str.contains("Real").sum())
    print(f"[Summary] บันทึก {MASTER_CSV} สำเร็จ (รวม {len(combined)} แถว | 5 โซน × 6 ชนิด | ข้อมูลจริง {real_count} แถว)")
    return combined


# ==============================================================================
# ส่วนที่ 3: โมเดล Machine Learning (Random Forest) สำหรับพยากรณ์อนุกรมเวลา
# ==============================================================================
def build_ml_features(series_df, zone_en="ALL"):
    feat = pd.DataFrame(index=series_df.index)
    feat["t"] = np.arange(len(series_df))
    feat["month_sin"] = np.sin(2 * np.pi * series_df.index.month / 12.0)
    feat["month_cos"] = np.cos(2 * np.pi * series_df.index.month / 12.0)
    feat["is_closed_season"] = [is_regional_closed_season(zone_en, m) for m in series_df.index.month]
    feat["lag_1"] = series_df["price_thb_kg"].shift(1)
    feat["lag_2"] = series_df["price_thb_kg"].shift(2)
    feat["lag_12"] = series_df["price_thb_kg"].shift(12)
    feat["target"] = series_df["price_thb_kg"]
    return feat


def forecast_random_forest_recursive(series_df, steps=12, zone_en="ALL"):
    feat_df = build_ml_features(series_df, zone_en=zone_en).dropna()
    feature_cols = ["t", "month_sin", "month_cos", "is_closed_season", "lag_1", "lag_2", "lag_12"]
    X_train = feat_df[feature_cols]
    y_train = feat_df["target"]

    rf = RandomForestRegressor(n_estimators=200, max_depth=6, random_state=42)
    rf.fit(X_train, y_train)

    train_preds = rf.predict(X_train)
    resid_std = float(np.std(y_train - train_preds))

    history_prices = list(series_df["price_thb_kg"].values)
    last_date = series_df.index[-1]
    future_dates = pd.date_range(start=last_date + pd.DateOffset(months=1), periods=steps, freq="MS")

    preds, lowers, uppers = [], [], []
    base_t = len(series_df)

    for step_i, f_date in enumerate(future_dates):
        m = f_date.month
        row_x = pd.DataFrame(
            [
                {
                    "t": base_t + step_i,
                    "month_sin": np.sin(2 * np.pi * m / 12.0),
                    "month_cos": np.cos(2 * np.pi * m / 12.0),
                    "is_closed_season": is_regional_closed_season(zone_en, m),
                    "lag_1": history_prices[-1],
                    "lag_2": history_prices[-2],
                    "lag_12": history_prices[-12],
                }
            ]
        )
        p_hat = float(rf.predict(row_x)[0])
        margin = 1.96 * resid_std * np.sqrt(1 + 0.08 * step_i)
        preds.append(p_hat)
        lowers.append(max(p_hat - margin, 10.0))
        uppers.append(p_hat + margin)
        history_prices.append(p_hat)

    return (
        pd.Series(preds, index=future_dates),
        pd.Series(lowers, index=future_dates),
        pd.Series(uppers, index=future_dates),
    )


# ==============================================================================
# ส่วนที่ 4: ทดสอบสถิติ (ADF Test + p-value), Cross-Correlation และเปรียบเทียบ 3 โมเดล
# ==============================================================================
def run_statistical_diagnostics(sub_df):
    valid_pair = sub_df[["yield_tons", "price_thb_kg"]].dropna()
    r_val, p_val = pearsonr(valid_pair["yield_tons"], valid_pair["price_thb_kg"])
    sig_label = "Significant (p < 0.05)" if p_val < 0.05 else "Not Significant"

    price_series = sub_df["price_thb_kg"].dropna()
    adf_level = adfuller(price_series, autolag="AIC")
    adf_stat_lvl = float(adf_level[0])
    adf_pval_lvl = float(adf_level[1])

    if adf_pval_lvl < 0.05:
        stationarity_status = "Stationary at Level I(0)"
        adf_diff_pval = adf_pval_lvl
    else:
        adf_diff = adfuller(price_series.diff().dropna(), autolag="AIC")
        adf_diff_pval = float(adf_diff[1])
        stationarity_status = (
            "Stationary at 1st Diff I(1)" if adf_diff_pval < 0.05 else "Seasonal Diff Needed"
        )

    return {
        "r": float(r_val),
        "r_pvalue": float(p_val),
        "r_significance": sig_label,
        "adf_stat": round(adf_stat_lvl, 4),
        "adf_pvalue": round(adf_pval_lvl, 4),
        "adf_diff_pvalue": round(adf_diff_pval, 4),
        "stationarity_status": stationarity_status,
    }


def generate_thai_advisory(zone_th, zone_en, sp_th, pct_change, best_lag, next_month_num):
    if pct_change >= 3.5:
        if zone_en == "ANDAMAN" and next_month_num in [4, 5, 6, 7, 8]:
            reason = "ผลกระทบช่วงปิดอ่าวฝั่งอันดามันและมรสุมตะวันตกเฉียงใต้"
        elif zone_en != "ANDAMAN" and next_month_num in [2, 3, 4, 11, 12]:
            reason = "ผลกระทบช่วงปิดอ่าวไทยหรือมรสุมตะวันออกเฉียงเหนือ"
        else:
            reason = "อุปทานในพื้นที่เริ่มตึงตัว"
        return f"⚠️ [{zone_th}] ราคาคาดว่าจะพุ่งขึ้น +{pct_change:.1f}% ({reason}) แนะนำสำรองสต็อกล่วงหน้า"
    elif pct_change <= -3.5:
        return f"✅ [{zone_th}] ผลผลิตออกสู่ตลาดมากขึ้น ราคาคาดว่าจะลดลง {pct_change:.1f}% เหมาะแก่การจัดซื้อ"
    else:
        lag_txt = "เดือนเดียวกันทันที" if best_lag == "Lag 0" else f"เหลื่อมเวลา {best_lag}"
        return f"ℹ️ [{zone_th}] ราคาทรงตัว ({pct_change:+.1f}%) โดยราคาตอบสนองต่อปริมาณจับแบบ{lag_txt}"


def update_forecast_history_log(master_df, report_df):
    run_ts = datetime.now().strftime("%Y-%m-%d")
    actual_lookup = {
        (str(r["date"])[:10], r["zone_en"], r["species_en"]): float(r["price_thb_kg"])
        for _, r in master_df.iterrows()
    }

    if os.path.exists(HISTORY_LOG_CSV):
        hist_df = pd.read_csv(HISTORY_LOG_CSV)
        if "zone_en" not in hist_df.columns:
            hist_df["zone_en"] = "ALL"
            hist_df["zone_th"] = ZONE_INFO["ALL"]
    else:
        hist_df = pd.DataFrame(
            columns=[
                "run_date",
                "target_date",
                "zone_en",
                "zone_th",
                "species_th",
                "species_en",
                "best_model",
                "forecast_price_thb",
                "lower_95_thb",
                "upper_95_thb",
                "actual_price_thb",
                "abs_error_thb",
                "ape_pct",
            ]
        )

    for idx, row in hist_df.iterrows():
        key = (str(row["target_date"])[:10], row["zone_en"], row["species_en"])
        if key in actual_lookup:
            act_p = actual_lookup[key]
            fc_p = float(row["forecast_price_thb"])
            err_thb = abs(act_p - fc_p)
            ape = (err_thb / act_p) * 100.0 if act_p > 0 else np.nan
            hist_df.at[idx, "actual_price_thb"] = round(act_p, 2)
            hist_df.at[idx, "abs_error_thb"] = round(err_thb, 2)
            hist_df.at[idx, "ape_pct"] = round(ape, 2)

    new_entries = []
    for _, r in report_df.iterrows():
        next_dt = (pd.to_datetime(r["latest_date"]) + pd.DateOffset(months=1)).strftime("%Y-%m-%d")
        act_p = actual_lookup.get((next_dt, r["zone_en"], r["species_en"]), np.nan)
        fc_p = float(r["next_month_forecast_thb"])
        err_thb = round(abs(act_p - fc_p), 2) if pd.notna(act_p) else np.nan
        ape = round((abs(act_p - fc_p) / act_p) * 100.0, 2) if pd.notna(act_p) and act_p > 0 else np.nan

        new_entries.append(
            {
                "run_date": run_ts,
                "target_date": next_dt,
                "zone_en": r["zone_en"],
                "zone_th": r["zone_th"],
                "species_th": r["species_th"],
                "species_en": r["species_en"],
                "best_model": r["best_model"],
                "forecast_price_thb": fc_p,
                "lower_95_thb": float(r["lower_95_thb"]),
                "upper_95_thb": float(r["upper_95_thb"]),
                "actual_price_thb": round(act_p, 2) if pd.notna(act_p) else np.nan,
                "abs_error_thb": err_thb,
                "ape_pct": ape,
            }
        )

    combined_log = pd.concat([hist_df, pd.DataFrame(new_entries)], ignore_index=True)
    combined_log = combined_log.drop_duplicates(subset=["target_date", "zone_en", "species_en"], keep="last")
    combined_log = combined_log.sort_values(["target_date", "zone_en", "species_en"]).reset_index(drop=True)
    combined_log.to_csv(HISTORY_LOG_CSV, index=False, encoding="utf-8-sig")
    print(f"[History Log] อัปเดตบันทึกประวัติความแม่นยำย้อนหลัง ({HISTORY_LOG_CSV}) เรียบร้อย ({len(combined_log)} รายการ)")
    return combined_log


def run_automated_analysis(df, forecast_horizon=6):
    df_calc = df.copy()
    df_calc["date"] = pd.to_datetime(df_calc["date"])
    if "zone_en" not in df_calc.columns:
        df_calc["zone_en"] = "ALL"
        df_calc["zone_th"] = ZONE_INFO["ALL"]

    report_rows = []
    ts_forecast_rows = []
    national_plot_data = {}

    for (zone_en, sp_en), group in df_calc.groupby(["zone_en", "species_en"], sort=False):
        sub = group.set_index("date").sort_index()
        sp_th = sub["species_th"].iloc[0]
        zone_th = sub["zone_th"].iloc[0] if "zone_th" in sub.columns else ZONE_INFO.get(zone_en, zone_en)

        stat_diag = run_statistical_diagnostics(sub)

        corr_lag0 = stat_diag["r"]
        corr_lag1 = float(sub["yield_tons"].shift(1).corr(sub["price_thb_kg"]))
        corr_lag2 = float(sub["yield_tons"].shift(2).corr(sub["price_thb_kg"]))
        diesel_corr = float(sub["diesel_price_thb"].corr(sub["price_thb_kg"])) if "diesel_price_thb" in sub.columns else 0.0

        lags_dict = {"Lag 0": abs(corr_lag0), "Lag 1": abs(corr_lag1), "Lag 2": abs(corr_lag2)}
        best_lag = max(lags_dict, key=lags_dict.get)

        train = sub.iloc[:-12]
        test = sub.iloc[-12:]

        # Model 1: SARIMA
        sarima_test = SARIMAX(train["price_thb_kg"], order=(1, 1, 1), seasonal_order=(1, 1, 0, 12)).fit(disp=False)
        pred_s = sarima_test.forecast(steps=12)
        mape_s = mean_absolute_percentage_error(test["price_thb_kg"], pred_s) * 100

        # Model 2: Holt-Winters
        hw_test = ExponentialSmoothing(train["price_thb_kg"], trend="add", seasonal="add", seasonal_periods=12).fit()
        pred_hw = hw_test.forecast(steps=12)
        mape_hw = mean_absolute_percentage_error(test["price_thb_kg"], pred_hw) * 100

        # Model 3: Random Forest (Machine Learning)
        pred_rf, _, _ = forecast_random_forest_recursive(train, steps=12, zone_en=zone_en)
        mape_rf = mean_absolute_percentage_error(test["price_thb_kg"], pred_rf) * 100

        model_scores = {"SARIMA": mape_s, "Holt-Winters": mape_hw, "Random Forest (ML)": mape_rf}
        best_model_name = min(model_scores, key=model_scores.get)
        best_mape = model_scores[best_model_name]

        if best_model_name == "SARIMA":
            full_s = SARIMAX(sub["price_thb_kg"], order=(1, 1, 1), seasonal_order=(1, 1, 0, 12)).fit(disp=False)
            fc_res = full_s.get_forecast(steps=forecast_horizon)
            future_forecast = fc_res.predicted_mean
            ci_df = fc_res.conf_int(alpha=0.05)
            lower_95 = ci_df.iloc[:, 0]
            upper_95 = ci_df.iloc[:, 1]
        elif best_model_name == "Holt-Winters":
            full_hw = ExponentialSmoothing(sub["price_thb_kg"], trend="add", seasonal="add", seasonal_periods=12).fit()
            future_forecast = full_hw.forecast(steps=forecast_horizon)
            resid_std = float(np.std(sub["price_thb_kg"] - full_hw.fittedvalues))
            steps_arr = np.arange(1, forecast_horizon + 1)
            margin = 1.96 * resid_std * np.sqrt(1 + 0.1 * steps_arr)
            lower_95 = pd.Series(future_forecast.values - margin, index=future_forecast.index)
            upper_95 = pd.Series(future_forecast.values + margin, index=future_forecast.index)
        else:
            future_forecast, lower_95, upper_95 = forecast_random_forest_recursive(sub, steps=forecast_horizon, zone_en=zone_en)

        next_month_price = float(future_forecast.iloc[0])
        next_lower = float(lower_95.iloc[0])
        next_upper = float(upper_95.iloc[0])
        current_price = float(sub["price_thb_kg"].iloc[-1])
        pct_change = ((next_month_price - current_price) / current_price) * 100
        next_month_num = int(future_forecast.index[0].month)

        advisory_text = generate_thai_advisory(zone_th, zone_en, sp_th, pct_change, best_lag, next_month_num)

        report_rows.append(
            {
                "zone_en": zone_en,
                "zone_th": zone_th,
                "species_th": sp_th,
                "species_en": sp_en,
                "latest_date": sub.index[-1].strftime("%Y-%m-%d"),
                "latest_price_thb": round(current_price, 2),
                "next_month_forecast_thb": round(next_month_price, 2),
                "lower_95_thb": round(next_lower, 2),
                "upper_95_thb": round(next_upper, 2),
                "expected_change_pct": round(pct_change, 2),
                "yield_price_corr": round(corr_lag0, 4),
                "corr_pvalue": round(stat_diag["r_pvalue"], 6),
                "corr_significance": stat_diag["r_significance"],
                "adf_stat": stat_diag["adf_stat"],
                "adf_pvalue": stat_diag["adf_pvalue"],
                "stationarity_status": stat_diag["stationarity_status"],
                "corr_lag1": round(corr_lag1, 4),
                "corr_lag2": round(corr_lag2, 4),
                "best_lag": best_lag,
                "diesel_price_corr": round(diesel_corr, 4),
                "sarima_mape_pct": round(mape_s, 2),
                "hw_mape_pct": round(mape_hw, 2),
                "rf_mape_pct": round(mape_rf, 2),
                "best_model": best_model_name,
                "model_mape_pct": round(best_mape, 2),
                "advisory_insight": advisory_text,
                "data_source": sub["data_source"].iloc[-1],
            }
        )

        for dt_f, p_f, l_f, u_f in zip(future_forecast.index, future_forecast.values, lower_95.values, upper_95.values):
            ts_forecast_rows.append(
                {
                    "date": dt_f.strftime("%Y-%m-%d"),
                    "zone_en": zone_en,
                    "zone_th": zone_th,
                    "species_th": sp_th,
                    "species_en": sp_en,
                    "forecast_price_thb": round(float(p_f), 2),
                    "lower_95_thb": round(float(l_f), 2),
                    "upper_95_thb": round(float(u_f), 2),
                    "best_model": best_model_name,
                }
            )

        if zone_en == "ALL":
            national_plot_data[sp_en] = (sub, future_forecast, lower_95, upper_95, best_model_name, best_mape)

    report_df = pd.DataFrame(report_rows)
    report_df.to_csv(FORECAST_CSV, index=False, encoding="utf-8-sig")

    ts_df = pd.DataFrame(ts_forecast_rows)
    ts_df.to_csv(FORECAST_TS_CSV, index=False, encoding="utf-8-sig")

    update_forecast_history_log(df, report_df)

    print(f"[Forecast] บันทึกรายงานสรุป ({FORECAST_CSV}: {len(report_df)} แถว) และอนุกรมเวลาพยากรณ์ ({FORECAST_TS_CSV}: {len(ts_df)} แถว) เรียบร้อย")
    return report_df, ts_df, national_plot_data


# ==============================================================================
# ส่วนที่ 5: สร้างกราฟพยากรณ์พร้อมแถบช่วงความเชื่อมั่น 95% อัตโนมัติ
# ==============================================================================
def generate_dashboard_chart(plot_data):
    n_species = len(plot_data)
    cols = 2
    rows = (n_species + 1) // 2
    fig, axes = plt.subplots(rows, cols, figsize=(15.5, 4.6 * rows))
    axes = axes.flatten()

    for idx, (sp_en, (sub, future_fc, lower_95, upper_95, model_name, mape_val)) in enumerate(plot_data.items()):
        ax = axes[idx]
        recent = sub.iloc[-18:]

        # 1. เส้นราคาจริงย้อนหลัง (Historical Price)
        ax.plot(
            recent.index,
            recent["price_thb_kg"],
            label="Historical Price (THB/kg)",
            color="#1B365D",
            marker="o",
            markersize=4.5,
            linewidth=2.1,
            zorder=3,
        )

        # เชื่อมจุดสุดท้ายของราคาจริงเข้ากับช่วงพยากรณ์เพื่อให้เส้นและแถบ 95% CI ต่อเนื่องไร้รอยต่อ
        last_dt = recent.index[-1]
        last_price = float(recent["price_thb_kg"].iloc[-1])
        bridge_dates = pd.DatetimeIndex([last_dt]).append(future_fc.index)
        bridge_fc = np.concatenate([[last_price], future_fc.values])
        bridge_low = np.concatenate([[last_price], lower_95.values])
        bridge_high = np.concatenate([[last_price], upper_95.values])

        # 2. เส้นพยากรณ์ล่วงหน้า 6 เดือน (Forecast Line)
        ax.plot(
            bridge_dates,
            bridge_fc,
            label=f"Forecast ({model_name})",
            color="#D97706",
            linestyle="--",
            marker="s",
            markersize=5,
            linewidth=2.3,
            zorder=4,
        )

        # 3. แถบแรเงาช่วงความเชื่อมั่น 95% (95% Confidence Interval Shaded Band)
        ax.fill_between(
            bridge_dates,
            bridge_low,
            bridge_high,
            color="#F59E0B",
            alpha=0.28,
            edgecolor="#D97706",
            linewidth=0.8,
            label="95% Confidence Interval",
            zorder=2,
        )
        ax.plot(bridge_dates, bridge_high, color="#D97706", linestyle=":", linewidth=1.0, alpha=0.65, zorder=2)
        ax.plot(bridge_dates, bridge_low, color="#D97706", linestyle=":", linewidth=1.0, alpha=0.65, zorder=2)

        # เส้นแบ่งจุดเริ่มต้นการพยากรณ์และป้ายกำกับราคาเดือนถัดไป
        ax.axvline(last_dt, color="#64748B", linestyle=":", linewidth=1.1, alpha=0.7)
        next_val = float(future_fc.values[0])
        ax.annotate(
            f"Next: {next_val:.1f}",
            xy=(future_fc.index[0], next_val),
            xytext=(8, 10),
            textcoords="offset points",
            fontsize=8,
            fontweight="bold",
            color="#92400E",
            bbox=dict(boxstyle="round,pad=0.22", facecolor="#FEF3C7", edgecolor="#F59E0B", alpha=0.92),
        )

        ax.set_title(
            f"{sp_en} (National) | Best: {model_name} (MAPE: {mape_val:.2f}%)",
            fontsize=11,
            fontweight="bold",
            color="#0F172A",
        )
        ax.set_ylabel("Price (THB/kg)", fontsize=9.5)
        ax.grid(True, linestyle="--", alpha=0.35)
        ax.legend(loc="best", fontsize=8.5, framealpha=0.9)

    for j in range(idx + 1, len(axes)):
        fig.delaxes(axes[j])

    plt.suptitle(
        "Automated Capture Fishery Price Forecast with 95% Confidence Interval (Next 6 Months)",
        fontsize=13.5,
        fontweight="bold",
        y=1.01,
    )
    plt.tight_layout()
    plt.savefig(CHART_PNG, dpi=300, bbox_inches="tight")
    plt.close()
    print(f"[Chart] บันทึกกราฟสรุปผลล่าสุดพร้อมแถบ 95% CI ลงไฟล์ {CHART_PNG}")


# ==============================================================================
# ส่วนที่ 6: ส่งแจ้งเตือนสรุปผลและคำแนะนำเข้ามือถือผ่าน Webhook
# ==============================================================================
def send_notification(report_df):
    webhook_url = os.getenv("NOTIFY_WEBHOOK_URL", "")
    if not webhook_url:
        print("[Notify] ไม่ได้ตั้งค่า NOTIFY_WEBHOOK_URL (ข้ามการส่งแจ้งเตือน)")
        return

    nat_df = report_df[report_df["zone_en"] == "ALL"]
    lines = ["📊 **สรุปผลพยากรณ์ราคาสัตว์น้ำประมงประจำเดือน (ภาพรวมประเทศ + แบ่ง 5 โซน)**"]
    for _, r in nat_df.iterrows():
        arrow = "📈" if r["expected_change_pct"] >= 0 else "📉"
        lines.append(
            f"- {r['species_th']}: ปัจจุบัน {r['latest_price_thb']} บ. -> เดือนหน้า {r['next_month_forecast_thb']} บ. "
            f"(ช่วง {r['lower_95_thb']}–{r['upper_95_thb']} บ. | {arrow} {r['expected_change_pct']}%)"
        )
    msg = "\n".join(lines)
    try:
        requests.post(webhook_url, json={"content": msg}, timeout=10)
        print("[Notify] ส่งแจ้งเตือนเข้ามือถือเรียบร้อยแล้ว")
    except Exception as e:
        print(f"[Warning] ส่งแจ้งเตือนไม่สำเร็จ: {e}")


# ==============================================================================
# ส่วนที่ 7: ดึงข่าวประมงไทยอัตโนมัติ (Google News RSS -> latest_fishery_news.json)
# ==============================================================================
NEWS_ZONE_KEYWORDS = {
    "UPPER_GULF": [
        "อ่าวไทยตอนบน", "รูปตัว ก", "สมุทรสาคร", "แม่กลอง", "สมุทรสงคราม",
        "สมุทรปราการ", "เพชรบุรี", "ชลบุรี", "บางปะกง", "ตลาดทะเลไทย"
    ],
    "CENTRAL_LOWER_GULF": [
        "อ่าวไทยตอนกลาง", "อ่าวไทยตอนล่าง", "ประจวบคีรีขันธ์", "ชุมพร",
        "สุราษฎร์ธานี", "นครศรีธรรมราช", "สงขลา", "ปัตตานี", "นราธิวาส", "ปากพนัง"
    ],
    "EASTERN_GULF": [
        "อ่าวไทยฝั่งตะวันออก", "อ่าวไทยตะวันออก", "ระยอง", "จันทบุรี", "ตราด", "สัตหีบ"
    ],
    "ANDAMAN": [
        "อันดามัน", "ระนอง", "พังงา", "ภูเก็ต", "กระบี่", "ตรัง", "สตูล"
    ],
}

NEWS_SPECIES_KEYWORDS = {
    "ปลาทู": ["ปลาทู", "ทูแม่กลอง", "ปลาทูสด"],
    "ปลาหมึกกล้วย": ["หมึกกล้วย", "ปลาหมึก", "หมึกหอม", "หมึกสาย", "อวนครอบหมึก"],
    "ปูม้า": ["ปูม้า", "ธนาคารปูม้า", "เนื้อปูม้า"],
    "กุ้งแชบ๊วย": ["กุ้งแชบ๊วย", "กุ้งทะเล", "กุ้งขาวทะเล"],
    "ปลาอินทรี": ["ปลาอินทรี", "อินทรีเค็ม"],
    "ปลาทรายแดง": ["ปลาทรายแดง", "ซูริมิ", "ปลาหน้าดิน"],
}

NEWS_CATEGORY_RULES = [
    (
        "closure_law",
        "ประกาศปิดอ่าวและกฎหมายประมง",
        [
            "ปิดอ่าว", "เปิดอ่าว", "กฎหมายประมง", "กรมประมง", "พรก.ประมง",
            "วางไข่", "เลี้ยงตัวอ่อน", "เครื่องมือประมง", "PIPO", "VMS", "IUU", "ใบอนุญาตประมง"
        ],
    ),
    (
        "weather_monsoon",
        "พยากรณ์อากาศและคลื่นลมมรสุม",
        [
            "มรสุม", "คลื่นลมแรง", "พายุ", "อุตุนิยมวิทยา", "เรือเล็กควรงดออกจากฝั่ง",
            "ฝนตกหนัก", "ลมกระโชก", "คลื่นสูง", "คลื่นสงบ", "หย่อมความกดอากาศต่ำ"
        ],
    ),
    (
        "market_export",
        "ตลาดและการส่งออก",
        [
            "ส่งออก", "นำเข้า", "ห้องเย็น", "แปรรูป", "ตลาดต่างประเทศ",
            "ญี่ปุ่น", "ยุโรป", "จีน", "สหรัฐ", "ซูริมิ", "อาหารทะเลแช่แข็ง", "คำสั่งซื้อ"
        ],
    ),
    (
        "price_cost",
        "สถานการณ์ราคาและต้นทุนประมง",
        [
            "ราคา", "น้ำมันดีเซล", "น้ำมันเขียว", "ต้นทุน", "สะพานปลา", "หน้าท่า",
            "ขาดตลาด", "แพง", "ถูกลง", "ผลผลิต", "ประมงพื้นบ้าน", "เรือประมง"
        ],
    ),
]

NEWS_PRICE_UP_KW = [
    "ปิดอ่าว", "คลื่นลมแรง", "งดออกจากฝั่ง", "มรสุม", "พายุ", "น้ำมันแพง",
    "น้ำมันดีเซล", "น้ำมันเขียว", "ปรับขึ้น", "ต้นทุนเพิ่ม", "ขาดตลาด",
    "ราคาพุ่ง", "ขยับขึ้น", "ความต้องการสูง", "ส่งออกโต", "เร่งรับซื้อ"
]

NEWS_PRICE_DOWN_KW = [
    "เปิดอ่าว", "คลื่นสงบ", "ผลผลิตเพิ่ม", "จับได้มาก", "ล้นตลาด",
    "ราคาลดลง", "ราคาถูกลง", "ฟื้นตัว", "ออกจับปลาได้เต็มกำลัง", "ชะลอตัว"
]

NEWS_ALERT_KW = [
    "เตือน", "ปิดอ่าว", "คลื่นลมแรง", "งดออกจากฝั่ง", "พายุ", "น้ำมันเขียว", "ประกาศ"
]

GOOGLE_NEWS_QUERIES = [
    ("closure_law", "กรมประมง ปิดอ่าว OR กฎหมายประมง"),
    ("weather_monsoon", "คลื่นลมแรง อ่าวไทย OR อันดามัน เรือประมง"),
    ("price_cost", "ราคา ปลาทู OR ปูม้า OR ปลาหมึก OR กุ้งแชบ๊วย OR น้ำมันเขียวประมง"),
    ("market_export", "ส่งออก อาหารทะเลไทย OR ห้องเย็น ประมง"),
]

THAI_SHORT_MONTHS = [
    "", "ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.",
    "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."
]


def _format_thai_news_date(dt):
    local_dt = dt.astimezone(BANGKOK_TZ)
    be_year = (local_dt.year + 543) % 100
    return f"{local_dt.day} {THAI_SHORT_MONTHS[local_dt.month]} {be_year:02d}"


def _clean_news_html(raw_text):
    if not raw_text:
        return ""
    if BeautifulSoup is not None:
        text = BeautifulSoup(raw_text, "html.parser").get_text(" ", strip=True)
    else:
        text = re.sub(r"<[^>]+>", " ", html_lib.unescape(raw_text))
    return re.sub(r"\s+", " ", text).strip()


def _detect_news_zones(text):
    matched = [z for z, kws in NEWS_ZONE_KEYWORDS.items() if any(kw in text for kw in kws)]
    return matched if matched else ["ALL"]


def _detect_news_species(text):
    return [sp for sp, kws in NEWS_SPECIES_KEYWORDS.items() if any(kw in text for kw in kws)]


def _classify_news_category(text, default_cat="price_cost"):
    best_cat, best_label, best_score = default_cat, "สถานการณ์ราคาและต้นทุนประมง", 0
    for cat_id, cat_label, keywords in NEWS_CATEGORY_RULES:
        score = sum(1 for kw in keywords if kw in text)
        if score > best_score:
            best_cat, best_label, best_score = cat_id, cat_label, score
        elif cat_id == default_cat and best_score == 0:
            best_label = cat_label
    return best_cat, best_label


def _detect_news_price_signal(text):
    up_s = sum(1 for kw in NEWS_PRICE_UP_KW if kw in text)
    dn_s = sum(1 for kw in NEWS_PRICE_DOWN_KW if kw in text)
    if up_s > dn_s and up_s > 0:
        return "UP", "แนวโน้มดันราคาขึ้น"
    if dn_s > up_s and dn_s > 0:
        return "DOWN", "ผลผลิตเพิ่ม / กดราคาชะลอ"
    return "NEUTRAL", "ติดตามสถานการณ์"


def _parse_google_rss(xml_bytes, max_items=8):
    raw_items = []
    if BeautifulSoup is not None:
        soup = BeautifulSoup(xml_bytes, "xml")
        for node in soup.find_all("item")[:max_items]:
            src_tag = node.find("source")
            raw_items.append((
                node.title.get_text(strip=True) if node.title else "",
                node.link.get_text(strip=True) if node.link else "",
                node.pubDate.get_text(strip=True) if node.pubDate else "",
                node.description.get_text(strip=True) if node.description else "",
                src_tag.get_text(strip=True) if src_tag else "ข่าวประมงไทย",
            ))
    else:
        root = ET.fromstring(xml_bytes)
        for node in root.findall(".//item")[:max_items]:
            raw_items.append((
                (node.findtext("title") or "").strip(),
                (node.findtext("link") or "").strip(),
                (node.findtext("pubDate") or "").strip(),
                (node.findtext("description") or "").strip(),
                (node.findtext("source") or "ข่าวประมงไทย").strip(),
            ))

    parsed = []
    for title_raw, link, pub_raw, desc_raw, source in raw_items:
        title = re.sub(r"\s+-\s+[^-]+$", "", title_raw).strip() if " - " in title_raw else title_raw
        summary = _clean_news_html(desc_raw)
        if not summary or summary == title_raw:
            summary = f"อัปเดตข่าวสารด้านการประมงจาก {source} ติดตามรายละเอียดฉบับเต็มได้ที่ลิงก์ต้นทาง"
        elif len(summary) > 220:
            summary = summary[:217].rstrip() + "..."
        try:
            dt = parsedate_to_datetime(pub_raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except Exception:
            dt = datetime.now(BANGKOK_TZ)
        parsed.append({"title": title, "summary": summary, "source": source, "url": link, "dt": dt})
    return parsed


def fetch_fishery_news(output_path=NEWS_JSON, max_total=24):
    """ดึงข่าวประมงไทยจาก Google News RSS (ฟรี ไม่ใช้ API Key) และบันทึกเป็น JSON"""
    seen_hashes, collected = set(), []
    headers = {"User-Agent": "Mozilla/5.0 (compatible; FisheryForecastBot/1.0)"}

    for default_cat, query in GOOGLE_NEWS_QUERIES:
        url = f"https://news.google.com/rss/search?q={quote_plus(query)}&hl=th&gl=TH&ceid=TH:th"
        try:
            resp = requests.get(url, headers=headers, timeout=15)
            resp.raise_for_status()
            entries = _parse_google_rss(resp.content, max_items=8)
        except Exception as exc:
            print(f"[News Warning] ดึงข่าวไม่สำเร็จ ({query}): {exc}")
            continue

        for entry in entries:
            norm_title = re.sub(r"\W+", "", entry["title"].lower())
            uid = hashlib.md5(norm_title.encode("utf-8")).hexdigest()[:10]
            if uid in seen_hashes:
                continue
            seen_hashes.add(uid)

            full_text = f"{entry['title']} {entry['summary']}"
            cat_id, cat_label = _classify_news_category(full_text, default_cat=default_cat)
            sig_code, sig_label = _detect_news_price_signal(full_text)

            collected.append({
                "id": f"gn-{uid}",
                "title": entry["title"],
                "summary": entry["summary"],
                "source": entry["source"],
                "published_at": entry["dt"].astimezone(BANGKOK_TZ).isoformat(),
                "published_display": _format_thai_news_date(entry["dt"]),
                "url": entry["url"],
                "category": cat_id,
                "category_label": cat_label,
                "zones": _detect_news_zones(full_text),
                "species": _detect_news_species(full_text),
                "price_signal": sig_code,
                "price_signal_label": sig_label,
                "is_alert": any(kw in entry["title"] for kw in NEWS_ALERT_KW),
            })

    collected.sort(key=lambda x: x["published_at"], reverse=True)
    collected = collected[:max_total]

    if not collected and os.path.exists(output_path):
        print("[News Warning] ไม่พบข่าวใหม่ จึงคงไฟล์ latest_fishery_news.json เดิมไว้")
        with open(output_path, "r", encoding="utf-8") as f:
            return json.load(f)

    now_bkk = datetime.now(BANGKOK_TZ)
    payload = {
        "updated_at": now_bkk.isoformat(),
        "updated_display": f"{_format_thai_news_date(now_bkk)} เวลา {now_bkk.strftime('%H:%M')} น.",
        "source_mode": "Google News RSS (Thai)",
        "total_items": len(collected),
        "items": collected,
    }
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"[News] บันทึกข่าวประมงล่าสุดจำนวน {len(collected)} รายการลงไฟล์ {output_path}")
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Auto Fishery Forecast & News Pipeline")
    parser.add_argument(
        "--mode",
        choices=["full", "news"],
        default="full",
        help="full = รันพยากรณ์เต็มรูปแบบ + ดึงข่าว | news = ดึงข่าวประมงประจำวันอย่างเดียว",
    )
    args = parser.parse_args()

    if args.mode == "news":
        print("=== เริ่มต้นอัปเดตข่าวประมงและประกาศเตือนภัยประจำวัน ===")
        fetch_fishery_news(NEWS_JSON)
        print("=== อัปเดตข่าวประมงเสร็จสิ้น ===")
    else:
        print("=== เริ่มต้นระบบวิเคราะห์ความสัมพันธ์และพยากรณ์ราคาสัตว์น้ำอัตโนมัติ (เวอร์ชันแบ่ง 5 โซนภูมิภาค) ===")
        dataset = update_master_dataset()
        summary_report, ts_forecast_df, charts_info = run_automated_analysis(dataset, forecast_horizon=6)
        generate_dashboard_chart(charts_info)
        send_notification(summary_report)
        fetch_fishery_news(NEWS_JSON)
        print("=== เสร็จสิ้นกระบวนการทั้งหมดอัตโนมัติ ===")
