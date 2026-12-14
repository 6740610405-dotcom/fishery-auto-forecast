"""
ระบบดึงข้อมูลจริง วิเคราะห์ความสัมพันธ์หลายช่วงเวลา (Time-Lag) และพยากรณ์ราคาสัตว์น้ำเศรษฐกิจอัตโนมัติ
(Automated Real Fishery Data Ingestion, Cross-Correlation & Multi-Model Time Series Forecasting)

ฟีเจอร์หลักในเวอร์ชันอัปเกรด:
1. ดึงข้อมูลจริงจาก Open Data API ภาครัฐ (data.go.th) และลิงก์ไฟล์กรมประมงอัตโนมัติ
2. ผสานตัวแปรปัจจัยร่วมด้านต้นทุนประมง (ดัชนีราคาน้ำมันดีเซลรายเดือน) และบริบทฤดูกาล/ปิดอ่าว
3. วิเคราะห์ความสัมพันธ์แบบเหลื่อมเวลา (Cross-Correlation: Lag 0, Lag 1, Lag 2 เดือน)
4. เปรียบเทียบประสิทธิภาพ 3 โมเดล: SARIMA vs Holt-Winters vs Machine Learning (Random Forest)
5. คำนวณช่วงความเชื่อมั่น 95% (95% Confidence Interval) และสร้างคำแนะนำเชิงตัดสินใจอัตโนมัติ
"""

import io
import os
import re
import requests
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from statsmodels.tsa.statespace.sarimax import SARIMAX
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_squared_error, mean_absolute_percentage_error
import warnings

warnings.filterwarnings("ignore")

MASTER_CSV = "fishery_yield_price_data.csv"
FORECAST_CSV = "latest_forecast_report.csv"
FORECAST_TS_CSV = "latest_forecast_timeseries.csv"
CHART_PNG = "latest_forecast_chart.png"

# ==============================================================================
# ตั้งค่าลิงก์ข้อมูลจริงเพิ่มเติม (หากมีลิงก์ไฟล์ CSV/Excel ตรงจากเว็บกรมประมง สามารถนำมาวางเพิ่มได้)
# ==============================================================================
CUSTOM_REAL_DATA_URLS = [
    # ตัวอย่าง: "https://www4.fisheries.go.th/local/file_document/xxxx.xlsx",
]

DATA_GO_TH_KEYWORDS = [
    "ปริมาณและมูลค่าสัตว์น้ำที่นำขึ้นท่าเทียบเรือประมง",
    "สถิติการประมงทะเล",
    "ราคาสัตว์น้ำ องค์การสะพานปลา",
    "ปริมาณสัตว์น้ำขึ้นท่า",
]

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

SEASON_EVENTS = {
    1: "ฤดูท่องเที่ยว/เทศกาลปีใหม่",
    2: "เริ่มปิดอ่าวไทยตอนกลาง (ฤดูวางไข่)",
    3: "ช่วงปิดอ่าวไทยเต็มรูปแบบ",
    4: "ช่วงปิดอ่าวไทย/เทศกาลสงกรานต์",
    5: "เปิดอ่าวไทย/เริ่มมรสุมตะวันตกเฉียงใต้",
    6: "มรสุมตะวันตกเฉียงใต้ (ฝั่งอันดามันคลื่นแรง)",
    7: "ช่วงจับสัตว์น้ำชุกชุม (อ่าวไทย)",
    8: "ช่วงจับสัตว์น้ำชุกชุมสูงสุด",
    9: "ปลายมรสุมตะวันตกเฉียงใต้",
    10: "ช่วงเปลี่ยนผ่านมรสุม",
    11: "เริ่มมรสุมตะวันออกเฉียงเหนือ (อ่าวไทยคลื่นแรง)",
    12: "มรสุมตะวันออกเฉียงเหนือ/เทศกาลส่งท้ายปี",
}

# อ้างอิงราคาเฉลี่ยน้ำมันดีเซลในประเทศ (บาท/ลิตร) เป็นปัจจัยต้นทุนเดินเรือประมง (Exogenous Factor)
DIESEL_BENCHMARK_BY_YEAR = {
    2022: 33.50,
    2023: 31.94,
    2024: 32.45,
    2025: 32.94,
    2026: 33.20,
}


# ==============================================================================
# ส่วนที่ 1: ฟังก์ชันแปลงตารางข้อมูลจริงจากหน่วยงานรัฐให้เป็นมาตรฐานเดียวกัน
# ==============================================================================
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


def normalize_real_fishery_df(raw_df, source_label="Real Open Data"):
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
                "species_th": sp_info["species_th"],
                "species_en": sp_info["species_en"],
                "category": sp_info["category"],
                "yield_tons": round(y_val, 2) if pd.notna(y_val) else np.nan,
                "price_thb_kg": round(p_val, 2) if pd.notna(p_val) else np.nan,
                "total_value_mthb": round((y_val * 1000 * p_val) / 1e6, 2) if (pd.notna(y_val) and pd.notna(p_val)) else np.nan,
                "seasonal_context": SEASON_EVENTS.get(month_num, "ปกติ"),
                "data_source": source_label,
            }
        )

    if not normalized_rows:
        return pd.DataFrame()

    out_df = pd.DataFrame(normalized_rows)
    out_df = (
        out_df.groupby(["date", "year", "month", "species_th", "species_en", "category", "seasonal_context", "data_source"], as_index=False)
        .agg({"yield_tons": "sum", "price_thb_kg": "mean", "total_value_mthb": "sum"})
    )
    out_df["yield_tons"] = out_df["yield_tons"].replace(0, np.nan)
    out_df["price_thb_kg"] = out_df["price_thb_kg"].round(2)
    return out_df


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
                for res in pkg.get("resources", []):
                    fmt = str(res.get("format", "")).upper()
                    res_url = res.get("url", "").strip()
                    if fmt in ["CSV", "XLSX", "XLS"] and res_url.startswith("http") and res_url not in visited_urls:
                        visited_urls.add(res_url)
                        try:
                            raw_table = download_tabular_file(res_url, fmt)
                            norm_df = normalize_real_fishery_df(raw_table, source_label=f"Real API ({org_name})")
                            if not norm_df.empty:
                                print(f"  [SUCCESS] ดึงข้อมูลจริงสำเร็จ {len(norm_df)} แถว จาก: {pkg.get('title')}")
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
    """
    เพิ่มคอลัมน์ปัจจัยร่วมด้านต้นทุนประมง (ราคาน้ำมันดีเซล) และตัวแปรบ่งชี้ช่วงปิดอ่าวไทย
    """
    df = df.copy()
    # คำนวณราคาน้ำมันดีเซลอ้างอิงตามปีและฤดูกาล (หากยังไม่มีคอลัมน์นี้)
    if "diesel_price_thb" not in df.columns:
        df["diesel_price_thb"] = df.apply(
            lambda r: round(
                DIESEL_BENCHMARK_BY_YEAR.get(int(r["year"]), 33.0) + (0.35 * np.sin((int(r["month"]) - 1) * np.pi / 6)),
                2,
            ),
            axis=1,
        )
    df["is_closed_season"] = df["month"].isin([2, 3, 4]).astype(int)
    return df


def update_master_dataset():
    if not os.path.exists(MASTER_CSV):
        raise FileNotFoundError(f"ไม่พบไฟล์ฐานข้อมูลตั้งต้น {MASTER_CSV}")

    base_df = pd.read_csv(MASTER_CSV)
    if "data_source" not in base_df.columns:
        base_df["data_source"] = "Baseline Dataset"

    real_df = fetch_real_data_from_data_go_th()
    if not real_df.empty:
        print(f"[Merge] กำลังผสานข้อมูลจริงจำนวน {len(real_df)} แถว เข้ากับฐานข้อมูลหลัก...")
        combined = pd.concat([base_df, real_df], ignore_index=True)
    else:
        print("[Info] ยังไม่พบไฟล์ข้อมูลจริงชุดใหม่ในรอบนี้ ระบบจะใช้ฐานข้อมูลที่มีอยู่ทำการพยากรณ์ต่อ")
        combined = base_df.copy()

    combined["date"] = pd.to_datetime(combined["date"])
    combined = combined.sort_values(["species_en", "date", "data_source"])
    combined = combined.drop_duplicates(subset=["date", "species_en"], keep="last")
    combined = combined.sort_values(["species_en", "date"]).reset_index(drop=True)

    combined["yield_tons"] = combined.groupby("species_en")["yield_tons"].transform(
        lambda s: s.interpolate(method="linear").bfill().ffill()
    )
    combined["price_thb_kg"] = combined.groupby("species_en")["price_thb_kg"].transform(
        lambda s: s.interpolate(method="linear").bfill().ffill()
    )
    combined["total_value_mthb"] = (
        (combined["yield_tons"] * 1000.0 * combined["price_thb_kg"]) / 1_000_000.0
    ).round(2)

    combined = enrich_exogenous_factors(combined)
    combined["date"] = combined["date"].dt.strftime("%Y-%m-%d")
    combined.to_csv(MASTER_CSV, index=False, encoding="utf-8-sig")

    real_count = int(combined["data_source"].astype(str).str.contains("Real").sum())
    print(f"[Summary] บันทึก {MASTER_CSV} สำเร็จ (รวม {len(combined)} แถว | ข้อมูลจริง {real_count} แถว)")
    return combined


# ==============================================================================
# ส่วนที่ 3: โมเดล Machine Learning (Random Forest) สำหรับพยากรณ์อนุกรมเวลา
# ==============================================================================
def build_ml_features(series_df):
    """
    สร้างคุณลักษณะเชิงเวลาและฤดูกาล (Feature Engineering) สำหรับ Machine Learning
    """
    feat = pd.DataFrame(index=series_df.index)
    feat["t"] = np.arange(len(series_df))
    feat["month_sin"] = np.sin(2 * np.pi * series_df.index.month / 12.0)
    feat["month_cos"] = np.cos(2 * np.pi * series_df.index.month / 12.0)
    feat["is_closed_season"] = series_df.index.month.isin([2, 3, 4]).astype(int)
    feat["lag_1"] = series_df["price_thb_kg"].shift(1)
    feat["lag_2"] = series_df["price_thb_kg"].shift(2)
    feat["lag_12"] = series_df["price_thb_kg"].shift(12)
    feat["target"] = series_df["price_thb_kg"]
    return feat


def forecast_random_forest_recursive(series_df, steps=12):
    """
    ฝึกสอนโมเดล Random Forest และพยากรณ์แบบ Recursive ล่วงหน้าทีละเดือน พร้อมช่วงความเชื่อมั่น 95%
    """
    feat_df = build_ml_features(series_df).dropna()
    feature_cols = ["t", "month_sin", "month_cos", "is_closed_season", "lag_1", "lag_2", "lag_12"]
    X_train = feat_df[feature_cols]
    y_train = feat_df["target"]

    rf = RandomForestRegressor(n_estimators=200, max_depth=6, random_state=42)
    rf.fit(X_train, y_train)

    # คำนวณส่วนเบี่ยงเบนมาตรฐานของความคลาดเคลื่อน (Residual Std) สำหรับสร้าง 95% CI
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
                    "is_closed_season": 1 if m in [2, 3, 4] else 0,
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
# ส่วนที่ 4: วิเคราะห์ Cross-Correlation และเปรียบเทียบ 3 โมเดลอัตโนมัติ
# ==============================================================================
def generate_thai_advisory(sp_th, pct_change, best_lag, next_month_num):
    if pct_change >= 4.0:
        reason = "ผลกระทบช่วงปิดอ่าวไทย/มรสุมทำให้ผลผลิตลดลง" if next_month_num in [2, 3, 4, 11, 12] else "อุปทานสัตว์น้ำมีแนวโน้มตึงตัว"
        return f"⚠️ ราคาคาดว่าจะพุ่งขึ้น +{pct_change:.1f}% ({reason}) แนะนำวางแผนสำรองสต็อกล่วงหน้า"
    elif pct_change <= -4.0:
        return f"✅ ผลผลิตมีแนวโน้มออกสู่ตลาดมากขึ้น ราคาคาดว่าจะปรับลดลง {pct_change:.1f}% เหมาะแก่การจัดซื้อ"
    else:
        lag_txt = "เดือนเดียวกันทันที" if best_lag == "Lag 0" else f"เหลื่อมเวลา {best_lag}"
        return f"ℹ️ ราคาเคลื่อนไหวทรงตัว ({pct_change:+.1f}%) โดยราคาตอบสนองต่อปริมาณจับแบบ{lag_txt}"


def run_automated_analysis(df, forecast_horizon=6):
    df_calc = df.copy()
    df_calc["date"] = pd.to_datetime(df_calc["date"])

    report_rows = []
    ts_forecast_rows = []
    plot_data = {}

    for sp_en, group in df_calc.groupby("species_en", sort=False):
        sub = group.set_index("date").sort_index()
        sp_th = sub["species_th"].iloc[0]

        # 1. วิเคราะห์ความสัมพันธ์หลายช่วงเวลา (Cross-Correlation: Lag 0, Lag 1, Lag 2)
        corr_lag0 = float(sub["yield_tons"].corr(sub["price_thb_kg"]))
        corr_lag1 = float(sub["yield_tons"].shift(1).corr(sub["price_thb_kg"]))
        corr_lag2 = float(sub["yield_tons"].shift(2).corr(sub["price_thb_kg"]))
        diesel_corr = float(sub["diesel_price_thb"].corr(sub["price_thb_kg"])) if "diesel_price_thb" in sub.columns else 0.0

        lags_dict = {"Lag 0": abs(corr_lag0), "Lag 1": abs(corr_lag1), "Lag 2": abs(corr_lag2)}
        best_lag = max(lags_dict, key=lags_dict.get)

        # 2. แบ่งชุดฝึกสอน (Train) และชุดทดสอบ 12 เดือนสุดท้าย (Test)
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
        pred_rf, _, _ = forecast_random_forest_recursive(train, steps=12)
        mape_rf = mean_absolute_percentage_error(test["price_thb_kg"], pred_rf) * 100

        # เลือกโมเดลที่แม่นยำที่สุด (MAPE ต่ำสุด) เพื่อพยากรณ์อนาคตพร้อมช่วงความเชื่อมั่น 95%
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
            future_forecast, lower_95, upper_95 = forecast_random_forest_recursive(sub, steps=forecast_horizon)

        next_month_price = float(future_forecast.iloc[0])
        next_lower = float(lower_95.iloc[0])
        next_upper = float(upper_95.iloc[0])
        current_price = float(sub["price_thb_kg"].iloc[-1])
        pct_change = ((next_month_price - current_price) / current_price) * 100
        next_month_num = int(future_forecast.index[0].month)

        advisory_text = generate_thai_advisory(sp_th, pct_change, best_lag, next_month_num)

        report_rows.append(
            {
                "species_th": sp_th,
                "species_en": sp_en,
                "latest_date": sub.index[-1].strftime("%Y-%m-%d"),
                "latest_price_thb": round(current_price, 2),
                "next_month_forecast_thb": round(next_month_price, 2),
                "lower_95_thb": round(next_lower, 2),
                "upper_95_thb": round(next_upper, 2),
                "expected_change_pct": round(pct_change, 2),
                "yield_price_corr": round(corr_lag0, 4),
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

        # บันทึกรายละเอียดพยากรณ์ล่วงหน้าทีละเดือน (6 เดือน) สำหรับให้หน้าเว็บนำไปวาดกราฟ
        for dt_f, p_f, l_f, u_f in zip(future_forecast.index, future_forecast.values, lower_95.values, upper_95.values):
            ts_forecast_rows.append(
                {
                    "date": dt_f.strftime("%Y-%m-%d"),
                    "species_th": sp_th,
                    "species_en": sp_en,
                    "forecast_price_thb": round(float(p_f), 2),
                    "lower_95_thb": round(float(l_f), 2),
                    "upper_95_thb": round(float(u_f), 2),
                    "best_model": best_model_name,
                }
            )

        plot_data[sp_en] = (sub, future_forecast, lower_95, upper_95, best_model_name, best_mape)

    report_df = pd.DataFrame(report_rows)
    report_df.to_csv(FORECAST_CSV, index=False, encoding="utf-8-sig")

    ts_df = pd.DataFrame(ts_forecast_rows)
    ts_df.to_csv(FORECAST_TS_CSV, index=False, encoding="utf-8-sig")

    print(f"[Forecast] บันทึกรายงานสรุป ({FORECAST_CSV}) และอนุกรมเวลาพยากรณ์ 6 เดือน ({FORECAST_TS_CSV}) เรียบร้อย")
    return report_df, ts_df, plot_data


# ==============================================================================
# ส่วนที่ 5: สร้างกราฟพยากรณ์พร้อมแถบช่วงความเชื่อมั่น 95% อัตโนมัติ
# ==============================================================================
def generate_dashboard_chart(plot_data):
    n_species = len(plot_data)
    cols = 2
    rows = (n_species + 1) // 2
    fig, axes = plt.subplots(rows, cols, figsize=(15, 4.4 * rows))
    axes = axes.flatten()

    for idx, (sp_en, (sub, future_fc, lower_95, upper_95, model_name, mape_val)) in enumerate(plot_data.items()):
        ax = axes[idx]
        recent = sub.iloc[-18:]
        ax.plot(
            recent.index,
            recent["price_thb_kg"],
            label="Historical Price (THB/kg)",
            color="#1B365D",
            marker="o",
            linewidth=2,
        )
        ax.plot(
            future_fc.index,
            future_fc.values,
            label=f"Forecast ({model_name})",
            color="#D97706",
            linestyle="--",
            marker="s",
            linewidth=2.2,
        )
        ax.fill_between(
            future_fc.index,
            lower_95.values,
            upper_95.values,
            color="#F59E0B",
            alpha=0.20,
            label="95% Confidence Interval",
        )
        ax.set_title(
            f"{sp_en} | Best: {model_name} (MAPE: {mape_val:.2f}%)",
            fontsize=11,
            fontweight="bold",
        )
        ax.set_ylabel("Price (THB/kg)")
        ax.grid(True, linestyle="--", alpha=0.4)
        ax.legend(loc="best", fontsize=8.5)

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
    print(f"[Chart] บันทึกกราฟสรุปผลล่าสุดลงไฟล์ {CHART_PNG}")


# ==============================================================================
# ส่วนที่ 6: ส่งแจ้งเตือนสรุปผลและคำแนะนำเข้ามือถือผ่าน Webhook
# ==============================================================================
def send_notification(report_df):
    webhook_url = os.getenv("NOTIFY_WEBHOOK_URL", "")
    if not webhook_url:
        print("[Notify] ไม่ได้ตั้งค่า NOTIFY_WEBHOOK_URL (ข้ามการส่งแจ้งเตือน)")
        return

    lines = ["📊 **สรุปผลพยากรณ์ราคาสัตว์น้ำประมงประจำเดือน (พร้อมช่วง 95% CI)**"]
    for _, r in report_df.iterrows():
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


if __name__ == "__main__":
    print("=== เริ่มต้นระบบวิเคราะห์ความสัมพันธ์และพยากรณ์ราคาสัตว์น้ำอัตโนมัติ (เวอร์ชันอัปเกรด) ===")
    dataset = update_master_dataset()
    summary_report, ts_forecast_df, charts_info = run_automated_analysis(dataset, forecast_horizon=6)
    generate_dashboard_chart(charts_info)
    send_notification(summary_report)
    print("=== เสร็จสิ้นกระบวนการทั้งหมดอัตโนมัติ ===")
