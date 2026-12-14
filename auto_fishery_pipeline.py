"""
ระบบดึงข้อมูลจริงจาก API ภาครัฐและเว็บไซต์ประมง วิเคราะห์อนุกรมเวลา และพยากรณ์ราคาอัตโนมัติ
(Automated Real Fishery Data Ingestion, Correlation & Time Series Forecasting Pipeline)

แหล่งข้อมูลที่รองรับอัตโนมัติ:
1. ศูนย์กลางข้อมูลเปิดภาครัฐ (data.go.th CKAN Open Data API) - ชุดข้อมูลกรมประมง / องค์การสะพานปลา
2. ลิงก์ไฟล์สถิติโดยตรง (Direct CSV/Excel URL) จากเว็บไซต์กรมประมง (fisheries.go.th) หรือ สศก. (oae.go.th)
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
from sklearn.metrics import mean_squared_error, mean_absolute_percentage_error
import warnings

warnings.filterwarnings("ignore")

MASTER_CSV = "fishery_yield_price_data.csv"
FORECAST_CSV = "latest_forecast_report.csv"
CHART_PNG = "latest_forecast_chart.png"

# ==============================================================================
# ตั้งค่าลิงก์ข้อมูลจริงเพิ่มเติม (หากมีลิงก์ไฟล์ CSV/Excel ตรงจากเว็บกรมประมง สามารถนำมาวางเพิ่มได้)
# ==============================================================================
CUSTOM_REAL_DATA_URLS = [
    # ตัวอย่าง: "https://www4.fisheries.go.th/local/file_document/xxxx.xlsx",
]

# คำค้นหาสำหรับยิง API ดึงชุดข้อมูลจริงจาก data.go.th อัตโนมัติ
DATA_GO_TH_KEYWORDS = [
    "ปริมาณและมูลค่าสัตว์น้ำที่นำขึ้นท่าเทียบเรือประมง",
    "สถิติการประมงทะเล",
    "ราคาสัตว์น้ำ องค์การสะพานปลา",
    "ปริมาณสัตว์น้ำขึ้นท่า",
]

# มาตรฐานชนิดสัตว์น้ำเป้าหมาย 6 ชนิด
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
    if y > 2400:  # แปลง พ.ศ. เป็น ค.ศ. อัตโนมัติ
        y -= 543
    return y if 2000 <= y <= 2100 else None


def normalize_real_fishery_df(raw_df, source_label="Real Open Data"):
    """
    ตรวจจับคอลัมน์ภาษาไทย/อังกฤษจากไฟล์กรมประมงหรือองค์การสะพานปลาอัตโนมัติ
    และแปลงให้ตรงกับโครงสร้างตารางหลักของระบบ
    """
    if raw_df is None or raw_df.empty:
        return pd.DataFrame()

    df_work = raw_df.copy()
    df_work.columns = [str(c).strip() for c in df_work.columns]

    # 1. ค้นหาคอลัมน์ชนิดสัตว์น้ำ
    sp_col = next(
        (c for c in df_work.columns if any(k in c.lower() for k in ["ชนิด", "สัตว์น้ำ", "species", "รายการ", "สินค้า"])),
        None,
    )
    if not sp_col:
        return pd.DataFrame()

    # 2. ค้นหาคอลัมน์วันที่ / ปี / เดือน
    date_col = next((c for c in df_work.columns if any(k in c.lower() for k in ["date", "วันที่", "ปีเดือน"])), None)
    year_col = next((c for c in df_work.columns if any(k in c.lower() for k in ["ปี", "year", "พ.ศ", "ค.ศ"])), None)
    month_col = next((c for c in df_work.columns if any(k in c.lower() for k in ["เดือน", "month"])), None)

    # 3. ค้นหาคอลัมน์ปริมาณผลผลิต (Yield) ราคา (Price) และมูลค่า (Value)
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

        # แปลงปีและเดือนให้เป็นมาตรฐาน YYYY-MM-01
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

        # แปลงตัวเลขปริมาณ (ตัน)
        y_val = np.nan
        if yield_col and pd.notna(row.get(yield_col)):
            y_clean = re.sub(r"[^0-9.\-]", "", str(row[yield_col]))
            if y_clean:
                y_val = float(y_clean)
                if ("กิโลกรัม" in yield_col or "กก" in yield_col) and "ตัน" not in yield_col:
                    y_val = y_val / 1000.0

        # แปลงตัวเลขราคา (บาท/กก.) หรือคำนวณจาก มูลค่า / ปริมาณ
        p_val = np.nan
        if price_col and pd.notna(row.get(price_col)):
            p_clean = re.sub(r"[^0-9.\-]", "", str(row[price_col]))
            if p_clean:
                p_val = float(p_clean)
        elif value_col and pd.notna(row.get(value_col)) and pd.notna(y_val) and y_val > 0:
            v_clean = re.sub(r"[^0-9.\-]", "", str(row[value_col]))
            if v_clean:
                v_num = float(v_clean)
                # กรมประมงมักรายงานมูลค่าเป็น "พันบาท" หรือ "ล้านบาท"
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
    """
    ดาวน์โหลดไฟล์ CSV หรือ Excel จาก URL จริง พร้อมรองรับรหัสภาษาไทย (UTF-8 / TIS-620 / CP874)
    """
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
    """
    ค้นหาและดาวน์โหลดชุดข้อมูลสถิติประมงจริงจาก data.go.th CKAN API
    """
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


def update_master_dataset():
    """
    ผสานข้อมูลจริงที่ดึงได้เข้ากับฐานข้อมูลหลัก จัดการค่าว่าง และบันทึกอัตโนมัติ
    """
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

    combined["date"] = combined["date"].dt.strftime("%Y-%m-%d")
    combined.to_csv(MASTER_CSV, index=False, encoding="utf-8-sig")

    real_count = int(combined["data_source"].astype(str).str.contains("Real").sum())
    print(f"[Summary] บันทึก {MASTER_CSV} สำเร็จ (รวม {len(combined)} แถว | ข้อมูลจริง {real_count} แถว)")
    return combined


# ==============================================================================
# ส่วนที่ 3: วิเคราะห์ความสัมพันธ์และพยากรณ์แนวโน้มอนุกรมเวลาอัตโนมัติ
# ==============================================================================
def run_automated_analysis(df, forecast_horizon=6):
    df_calc = df.copy()
    df_calc["date"] = pd.to_datetime(df_calc["date"])

    report_rows = []
    plot_data = {}

    for sp_en, group in df_calc.groupby("species_en", sort=False):
        sub = group.set_index("date").sort_index()
        sp_th = sub["species_th"].iloc[0]

        corr_lag0 = sub["yield_tons"].corr(sub["price_thb_kg"])

        train = sub.iloc[:-12]
        test = sub.iloc[-12:]

        # โมเดลที่ 1: SARIMA
        sarima_test = SARIMAX(
            train["price_thb_kg"], order=(1, 1, 1), seasonal_order=(1, 1, 0, 12)
        ).fit(disp=False)
        pred_s = sarima_test.forecast(steps=12)
        mape_s = mean_absolute_percentage_error(test["price_thb_kg"], pred_s) * 100

        # โมเดลที่ 2: Holt-Winters
        hw_test = ExponentialSmoothing(
            train["price_thb_kg"], trend="add", seasonal="add", seasonal_periods=12
        ).fit()
        pred_hw = hw_test.forecast(steps=12)
        mape_hw = mean_absolute_percentage_error(test["price_thb_kg"], pred_hw) * 100

        if mape_s <= mape_hw:
            best_model_name = "SARIMA"
            best_mape = mape_s
            full_model = SARIMAX(
                sub["price_thb_kg"], order=(1, 1, 1), seasonal_order=(1, 1, 0, 12)
            ).fit(disp=False)
            future_forecast = full_model.forecast(steps=forecast_horizon)
        else:
            best_model_name = "Holt-Winters"
            best_mape = mape_hw
            full_model = ExponentialSmoothing(
                sub["price_thb_kg"], trend="add", seasonal="add", seasonal_periods=12
            ).fit()
            future_forecast = full_model.forecast(steps=forecast_horizon)

        next_month_price = float(future_forecast.iloc[0])
        current_price = float(sub["price_thb_kg"].iloc[-1])
        pct_change = ((next_month_price - current_price) / current_price) * 100

        report_rows.append(
            {
                "species_th": sp_th,
                "species_en": sp_en,
                "latest_date": sub.index[-1].strftime("%Y-%m-%d"),
                "latest_price_thb": round(current_price, 2),
                "next_month_forecast_thb": round(next_month_price, 2),
                "expected_change_pct": round(pct_change, 2),
                "yield_price_corr": round(corr_lag0, 4),
                "best_model": best_model_name,
                "model_mape_pct": round(best_mape, 2),
                "data_source": sub["data_source"].iloc[-1],
            }
        )
        plot_data[sp_en] = (sub, future_forecast, best_model_name, best_mape)

    report_df = pd.DataFrame(report_rows)
    report_df.to_csv(FORECAST_CSV, index=False, encoding="utf-8-sig")
    print(f"[Forecast] บันทึกรายงานพยากรณ์ล่วงหน้า {forecast_horizon} เดือน ลงไฟล์ {FORECAST_CSV}")
    return report_df, plot_data


# ==============================================================================
# ส่วนที่ 4: สร้างกราฟอัปเดตล่าสุดอัตโนมัติ
# ==============================================================================
def generate_dashboard_chart(plot_data):
    n_species = len(plot_data)
    cols = 2
    rows = (n_species + 1) // 2
    fig, axes = plt.subplots(rows, cols, figsize=(15, 4.2 * rows))
    axes = axes.flatten()

    for idx, (sp_en, (sub, future_fc, model_name, mape_val)) in enumerate(plot_data.items()):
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
        ax.set_title(
            f"{sp_en} | Model: {model_name} (MAPE: {mape_val:.2f}%)",
            fontsize=11,
            fontweight="bold",
        )
        ax.set_ylabel("Price (THB/kg)")
        ax.grid(True, linestyle="--", alpha=0.4)
        ax.legend(loc="best", fontsize=9)

    for j in range(idx + 1, len(axes)):
        fig.delaxes(axes[j])

    plt.suptitle(
        "Automated Capture Fishery Price Forecast (Next 6 Months)",
        fontsize=14,
        fontweight="bold",
        y=1.01,
    )
    plt.tight_layout()
    plt.savefig(CHART_PNG, dpi=300, bbox_inches="tight")
    plt.close()
    print(f"[Chart] บันทึกกราฟสรุปผลล่าสุดลงไฟล์ {CHART_PNG}")


# ==============================================================================
# ส่วนที่ 5: ส่งแจ้งเตือนเข้ามือถือผ่าน Webhook
# ==============================================================================
def send_notification(report_df):
    webhook_url = os.getenv("NOTIFY_WEBHOOK_URL", "")
    if not webhook_url:
        print("[Notify] ไม่ได้ตั้งค่า NOTIFY_WEBHOOK_URL (ข้ามการส่งแจ้งเตือน)")
        return

    lines = ["📊 **สรุปผลพยากรณ์ราคาสัตว์น้ำประมงประจำเดือน**"]
    for _, r in report_df.iterrows():
        arrow = "📈" if r["expected_change_pct"] >= 0 else "📉"
        lines.append(
            f"- {r['species_th']}: ปัจจุบัน {r['latest_price_thb']} บ. -> เดือนหน้า {r['next_month_forecast_thb']} บ. ({arrow} {r['expected_change_pct']}%)"
        )
    msg = "\n".join(lines)
    try:
        requests.post(webhook_url, json={"content": msg}, timeout=10)
        print("[Notify] ส่งแจ้งเตือนเข้ามือถือเรียบร้อยแล้ว")
    except Exception as e:
        print(f"[Warning] ส่งแจ้งเตือนไม่สำเร็จ: {e}")


if __name__ == "__main__":
    print("=== เริ่มต้นระบบดึงข้อมูลจริงและวิเคราะห์อนุกรมเวลาอัตโนมัติ ===")
    dataset = update_master_dataset()
    summary_report, charts_info = run_automated_analysis(dataset, forecast_horizon=6)
    generate_dashboard_chart(charts_info)
    send_notification(summary_report)
    print("=== เสร็จสิ้นกระบวนการทั้งหมดอัตโนมัติ ===")
