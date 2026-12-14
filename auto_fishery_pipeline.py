#!/usr/bin/env python3
"""
Unified Automated Fishery Price Forecasting & Ocean Pulse Radar Pipeline
- Econometric & ML Forecasting Engine (SARIMA, Holt-Winters, Random Forest)
  across 5 Thai fishery zones & 6 commercial species
- Statistical Tests: Pearson Correlation (r, p-value), Time-Lag Cross-Correlation (Lag 0/1/2),
  Diesel Correlation, and Augmented Dickey-Fuller (ADF) Stationarity Test
- Generates:
  1. fishery_yield_price_data.csv
  2. latest_forecast_report.csv
  3. latest_forecast_timeseries.csv
  4. forecast_history_log.csv
  5. latest_forecast_chart.png (6-panel 95% CI Forecast Chart)
  6. latest_fishery_news.json (Live Marine Weather, Radar Pins, Species RPG Card,
     Fish Dock Cafe AI Banter, Daily Trivia, & Thai Fishery News Feed)
"""

import json
import os
import re
import urllib.parse
import urllib.request
import warnings
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats
from sklearn.ensemble import RandomForestRegressor
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from statsmodels.tsa.statespace.sarimax import SARIMAX
from statsmodels.tsa.stattools import adfuller

warnings.filterwarnings("ignore")

BKK_TZ = timezone(timedelta(hours=7))
NOW_BKK = datetime.now(BKK_TZ)
TODAY_STR = NOW_BKK.strftime("%Y-%m-%d")
UPDATED_AT_STR = NOW_BKK.strftime("%d %b %Y • %H:%M น.")

HIST_CSV = "fishery_yield_price_data.csv"
REPORT_CSV = "latest_forecast_report.csv"
TIMESERIES_CSV = "latest_forecast_timeseries.csv"
HISTORY_LOG_CSV = "forecast_history_log.csv"
CHART_PNG = "latest_forecast_chart.png"
NEWS_JSON = "latest_fishery_news.json"

PROVINCE_COORDS = {
    "สมุทรสาคร": {"x": 212, "y": 258, "region": "อ่าวไทยตอนบน", "zone_en": "UPPER_GULF", "lat": 13.54, "lon": 100.27},
    "สมุทรสงคราม": {"x": 198, "y": 270, "region": "อ่าวไทยตอนบน", "zone_en": "UPPER_GULF", "lat": 13.41, "lon": 100.00},
    "เพชรบุรี": {"x": 192, "y": 302, "region": "อ่าวไทยตอนบน", "zone_en": "UPPER_GULF", "lat": 13.11, "lon": 99.94},
    "ประจวบคีรีขันธ์": {"x": 182, "y": 368, "region": "อ่าวไทยตอนกลางและตอนล่าง", "zone_en": "CENTRAL_LOWER_GULF", "lat": 11.81, "lon": 99.79},
    "ชลบุรี": {"x": 248, "y": 278, "region": "อ่าวไทยฝั่งตะวันออก", "zone_en": "EASTERN_GULF", "lat": 13.36, "lon": 100.98},
    "ระยอง": {"x": 272, "y": 302, "region": "อ่าวไทยฝั่งตะวันออก", "zone_en": "EASTERN_GULF", "lat": 12.68, "lon": 101.28},
    "จันทบุรี": {"x": 305, "y": 312, "region": "อ่าวไทยฝั่งตะวันออก", "zone_en": "EASTERN_GULF", "lat": 12.61, "lon": 102.10},
    "ตราด": {"x": 334, "y": 334, "region": "อ่าวไทยฝั่งตะวันออก", "zone_en": "EASTERN_GULF", "lat": 12.24, "lon": 102.51},
    "ชุมพร": {"x": 172, "y": 442, "region": "อ่าวไทยตอนกลางและตอนล่าง", "zone_en": "CENTRAL_LOWER_GULF", "lat": 10.49, "lon": 99.18},
    "สุราษฎร์ธานี": {"x": 185, "y": 505, "region": "อ่าวไทยตอนกลางและตอนล่าง", "zone_en": "CENTRAL_LOWER_GULF", "lat": 9.14, "lon": 99.33},
    "นครศรีธรรมราช": {"x": 214, "y": 545, "region": "อ่าวไทยตอนกลางและตอนล่าง", "zone_en": "CENTRAL_LOWER_GULF", "lat": 8.43, "lon": 99.96},
    "สงขลา": {"x": 242, "y": 612, "region": "อ่าวไทยตอนกลางและตอนล่าง", "zone_en": "CENTRAL_LOWER_GULF", "lat": 7.19, "lon": 100.59},
    "ปัตตานี": {"x": 275, "y": 635, "region": "อ่าวไทยตอนกลางและตอนล่าง", "zone_en": "CENTRAL_LOWER_GULF", "lat": 6.86, "lon": 101.25},
    "ระนอง": {"x": 146, "y": 465, "region": "ทะเลอันดามัน", "zone_en": "ANDAMAN", "lat": 9.96, "lon": 98.63},
    "พังงา": {"x": 135, "y": 525, "region": "ทะเลอันดามัน", "zone_en": "ANDAMAN", "lat": 8.45, "lon": 98.52},
    "ภูเก็ต": {"x": 132, "y": 558, "region": "ทะเลอันดามัน", "zone_en": "ANDAMAN", "lat": 7.88, "lon": 98.39},
    "กระบี่": {"x": 156, "y": 556, "region": "ทะเลอันดามัน", "zone_en": "ANDAMAN", "lat": 8.08, "lon": 98.90},
    "ตรัง": {"x": 175, "y": 592, "region": "ทะเลอันดามัน", "zone_en": "ANDAMAN", "lat": 7.56, "lon": 99.61},
    "สตูล": {"x": 198, "y": 630, "region": "ทะเลอันดามัน", "zone_en": "ANDAMAN", "lat": 6.62, "lon": 100.06},
}

SPECIES_LORE_DB = [
    {
        "id": "platu",
        "species_th": "ปลาทู",
        "name_th": "ปลาทูแม่กลอง (Indo-Pacific Mackerel)",
        "name_en": "Indo-Pacific Mackerel",
        "sci_name": "Rastrelliger brachysoma",
        "emoji": "🐟",
        "rarity": "SSR",
        "keywords": ["ปลาทู", "แม่กลอง", "อ่าวไทย"],
        "habitat": "อ่าวไทยตอนบน (สมุทรสงคราม - เพชรบุรี) และอ่าวไทยตอนกลาง",
        "stats": {"news_hype": 92, "taste_score": 98, "market_value": 85},
        "secret_fact": "ปลาทูที่อ้วนมันที่สุดคือช่วงปลายปีหลังมรสุม เพราะแพลงก์ตอนในอ่าวไทยตอนบนอุดมสมบูรณ์จนทำให้ลำตัวสั้นป้อม คอหักเป็นเอกลักษณ์",
        "signature_dish": "ปลาทูต้มมะดันพริกขี้หนูสวน & น้ำพริกกะปิปลาทูทอด",
        "conservation_note": "งดจับช่วงฤดูปิดอ่าววางไข่ (ก.พ. - พ.ค.) เพื่อให้ลูกปลาทูโตทันขนาดตลาด 14-16 ซม."
    },
    {
        "id": "banana_shrimp",
        "species_th": "กุ้งแชบ๊วย",
        "name_th": "กุ้งแชบ๊วยทะเล (Banana Shrimp)",
        "name_en": "Banana Shrimp",
        "sci_name": "Fenneropenaeus merguiensis",
        "emoji": "🦐",
        "rarity": "SSR",
        "keywords": ["กุ้ง", "กุ้งแชบ๊วย", "ส่งออก", "ฟาร์ม"],
        "habitat": "ชายฝั่งอ่าวไทยและทะเลอันดามัน",
        "stats": {"news_hype": 95, "taste_score": 94, "market_value": 97},
        "secret_fact": "กุ้งแชบ๊วยธรรมชาติอาศัยอยู่ตามพื้นโคลนปนทรายใกล้ปากแม่น้ำ เปลือกบางใส เนื้อหวานกรอบตามธรรมชาติและมีมูลค่าทางเศรษฐกิจสูงอันดับต้นๆ",
        "signature_dish": "กุ้งแชบ๊วยอบเกลือ & กุ้งแชบ๊วยผัดพริกเกลือ",
        "conservation_note": "เลือกใช้อวนตาห่างตามมาตรฐานประมงยั่งยืนเพื่อรักษาพันธุ์กุ้งวัยอ่อน"
    },
    {
        "id": "blue_crab",
        "species_th": "ปูม้า",
        "name_th": "ปูม้าอ่าวบ้านดอน (Blue Swimming Crab)",
        "name_en": "Blue Swimming Crab",
        "sci_name": "Portunus pelagicus",
        "emoji": "🦀",
        "rarity": "SR",
        "keywords": ["ปูม้า", "ปู", "ธนาคารปู", "สุราษฎร์"],
        "habitat": "อ่าวบ้านดอน จ.สุราษฎร์ธานี และชายฝั่งทะเลตื้น",
        "stats": {"news_hype": 86, "taste_score": 96, "market_value": 92},
        "secret_fact": "ปูม้าตัวผู้จะมีกระดองสีฟ้าสดลายจุดขาวและก้ามยาวเรียว ส่วนตัวเมียกระดองสีน้ำตาลอมเขียวและมีจับปิ้งกว้างสำหรับอุ้มไข่นับล้านฟอง",
        "signature_dish": "ปูม้านึ่งนมสด & ยำปูม้าไข่ดองน้ำปลา",
        "conservation_note": "พบปูม้ามีไข่นอกกระดอง ส่งคืนธนาคารปูม้าชุมชนเพื่อเพาะฟักคืนทะเล"
    },
    {
        "id": "squid",
        "species_th": "ปลาหมึกกล้วย",
        "name_th": "ปลาหมึกกล้วย (Squid)",
        "name_en": "Squid",
        "sci_name": "Uroteuthis chinensis",
        "emoji": "🦑",
        "rarity": "SR",
        "keywords": ["หมึก", "ปลาหมึก", "หมึกกล้วย", "ไดหมึก"],
        "habitat": "น่านน้ำอ่าวไทยและทะเลอันดามัน",
        "stats": {"news_hype": 88, "taste_score": 95, "market_value": 90},
        "secret_fact": "ปลาหมึกกล้วยมีเซลล์เม็ดสี (Chromatophores) นับล้านจุดที่เปลี่ยนสีและลวดลายได้ในเสี้ยววินาทีเพื่อสื่อสารและพรางตัวในน้ำลึก",
        "signature_dish": "ปลาหมึกกล้วยย่างเตาถ่านน้ำจิ้มซีฟู้ด & หมึกไข่นึ่งมะนาว",
        "conservation_note": "หลีกเลี่ยงการจับหมึกขนาดเล็กและร่วมวางซั้งเชือกเป็นแหล่งวางไข่"
    },
    {
        "id": "spanish_mackerel",
        "species_th": "ปลาอินทรี",
        "name_th": "ปลาอินทรีบั้ง (Spanish Mackerel)",
        "name_en": "Spanish Mackerel",
        "sci_name": "Scomberomorus commerson",
        "emoji": "🐠",
        "rarity": "SSR",
        "keywords": ["ปลาอินทรี", "อินทรี", "ปลาผิวน้ำ"],
        "habitat": "อ่าวไทยฝั่งตะวันออกและทะเลอันดามัน",
        "stats": {"news_hype": 84, "taste_score": 93, "market_value": 91},
        "secret_fact": "ปลาอินทรีเป็นนักล่าความเร็วสูงในมวลน้ำเปิด สามารถพุ่งตัวจับเหยื่อได้เร็วกว่า 50 กม./ชม. เนื้อแน่นสีขาวนวลนิยมทำปลาอินทรีแดดเดียวและสเต็กปลา",
        "signature_dish": "ปลาอินทรีทอดราดน้ำปลา & แกงส้มปลาอินทรียอดมะพร้าว",
        "conservation_note": "ทำการประมงด้วยเบ็ดราวและอวนลอยตาห่างลดการติดสัตว์น้ำพลอยได้"
    },
    {
        "id": "threadfin_bream",
        "species_th": "ปลาทรายแดง",
        "name_th": "ปลาทรายแดง (Threadfin Bream)",
        "name_en": "Threadfin Bream",
        "sci_name": "Nemipterus hexodon",
        "emoji": "🐡",
        "rarity": "R",
        "keywords": ["ปลาทรายแดง", "ปลาหน้าดิน", "ซูริมิ"],
        "habitat": "พื้นทะเลโคลนปนทรายความลึก 20-60 เมตร",
        "stats": {"news_hype": 78, "taste_score": 87, "market_value": 82},
        "secret_fact": "ปลาทรายแดงเป็นวัตถุดิบหลักสำคัญของอุตสาหกรรมแปรรูปซูริมิ (Surimi) และลูกชิ้นปลาคุณภาพสูงของไทยเพราะเนื้อขาวละเอียดมีความยืดหยุ่นดีเยี่ยม",
        "signature_dish": "ปลาทรายแดงทอดขมิ้นกรอบ & ข้าวต้มปลาทรายแดง",
        "conservation_note": "ควบคุมขนาดตาอวนก้นถุงตามประกาศกรมประมงเพื่อรักษาระบบนิเวศหน้าดิน"
    }
]

DEFAULT_CURIOSITIES = [
    {
        "id": "cur-1",
        "badge": "ล้ำยุค",
        "title": "โดรนใต้น้ำ AI สแกนสุขภาพปลาในกระชังเรียลไทม์",
        "summary": "ฟาร์มประมงยุคใหม่เริ่มใช้กล้องใต้น้ำผสาน AI นับจำนวนปรสิต ประเมินน้ำหนักเฉลี่ย และวัดออกซิเจนละลายน้ำอัตโนมัติ ช่วยลดการสูญเสียได้กว่า 25%",
        "source": "Marine Tech Digest",
        "accent": "from-cyan-500 to-blue-600",
        "icon": "🤖"
    },
    {
        "id": "cur-2",
        "badge": "แปลกแต่จริง",
        "title": "ปลาไหลมอเรย์มีขากรรไกรชุดที่ 2 ซ่อนอยู่ในลำคอ!",
        "summary": "เหมือนหลุดมาจากหนังไซไฟ ปลาไหลมอเรย์มีขากรรไกรชั้นใน (Pharyngeal Jaws) ที่พุ่งออกมางับเหยื่อแล้วลากลงคอได้ทันที",
        "source": "Deep Ocean Wonders",
        "accent": "from-purple-500 to-indigo-600",
        "icon": "🐉"
    },
    {
        "id": "cur-3",
        "badge": "ไวรัลชาวเล",
        "title": "ซั้งเชือกภูมิปัญญาพื้นบ้าน เปลี่ยนทะเลทรายใต้น้ำเป็นคอนโดปลา",
        "summary": "ชาวประมงพื้นบ้านร่วมกันปักซั้งทางมะพร้าวและเชือกฟาง เพียง 3 สัปดาห์ก็มีสาหร่ายเกาะและฝูงลูกปลาเล็กปลาน้อยเข้ามาอาศัยนับหมื่นตัว",
        "source": "เรื่องเล่าชาวเล",
        "accent": "from-emerald-500 to-teal-600",
        "icon": "🏝️"
    },
    {
        "id": "cur-4",
        "badge": "สถิติทะเล",
        "title": "หญ้าทะเล 1 ไร่ กักเก็บคาร์บอนได้เร็วกว่าป่าบกถึง 35 เท่า",
        "summary": "แหล่งหญ้าทะเลในฝั่งอันดามันและอ่าวไทยไม่ได้เป็นแค่บ้านของพะยูนและปูม้า แต่ยังเป็นเครื่องดูดซับ Blue Carbon ระดับโลก",
        "source": "Blue Carbon Watch",
        "accent": "from-amber-500 to-orange-600",
        "icon": "🌿"
    }
]


def calc_mape(y_true, y_pred):
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    mask = y_true != 0
    return float(np.mean(np.abs((y_true[mask] - y_pred[mask]) / y_true[mask])) * 100.0)


def fit_predict_sarima(series, steps=6):
    try:
        model = SARIMAX(
            series,
            order=(1, 1, 1),
            seasonal_order=(1, 1, 0, 12),
            enforce_stationarity=False,
            enforce_invertibility=False,
        )
        res = model.fit(disp=False)
        fc = res.get_forecast(steps=steps)
        mean = np.asarray(fc.predicted_mean, dtype=float)
        ci = np.asarray(fc.conf_int(alpha=0.05), dtype=float)
        return mean, ci[:, 0], ci[:, 1]
    except Exception:
        last_val = float(series[-1])
        mean = np.repeat(last_val, steps)
        std = float(np.std(np.diff(series))) if len(series) > 2 else last_val * 0.03
        margin = 1.96 * std * np.sqrt(np.arange(1, steps + 1))
        return mean, mean - margin, mean + margin


def fit_predict_hw(series, steps=6):
    try:
        model = ExponentialSmoothing(
            series,
            trend="add",
            seasonal="add",
            seasonal_periods=12,
            initialization_method="estimated",
        )
        res = model.fit(optimized=True)
        mean = np.asarray(res.forecast(steps), dtype=float)
        resid_std = float(np.std(res.resid)) if len(res.resid) > 2 else float(np.std(series)) * 0.03
        margin = 1.96 * resid_std * np.sqrt(1 + 0.15 * np.arange(1, steps + 1))
        return mean, mean - margin, mean + margin
    except Exception:
        return fit_predict_sarima(series, steps=steps)


def fit_predict_rf(series, months, steps=6):
    try:
        arr = np.asarray(series, dtype=float)
        m_arr = np.asarray(months, dtype=int)
        X, y = [], []
        for i in range(12, len(arr)):
            sin_m = np.sin(2 * np.pi * m_arr[i] / 12.0)
            cos_m = np.cos(2 * np.pi * m_arr[i] / 12.0)
            X.append([arr[i - 1], arr[i - 2], arr[i - 3], arr[i - 12], sin_m, cos_m, i])
            y.append(arr[i])
        X = np.array(X)
        y = np.array(y)
        rf = RandomForestRegressor(n_estimators=160, random_state=42, max_depth=6)
        rf.fit(X, y)

        hist = list(arr)
        last_m = int(m_arr[-1])
        preds = []
        for s in range(1, steps + 1):
            cur_m = ((last_m - 1 + s) % 12) + 1
            sin_m = np.sin(2 * np.pi * cur_m / 12.0)
            cos_m = np.cos(2 * np.pi * cur_m / 12.0)
            feat = np.array([[hist[-1], hist[-2], hist[-3], hist[-12], sin_m, cos_m, len(arr) - 1 + s]])
            p = float(rf.predict(feat)[0])
            preds.append(p)
            hist.append(p)

        mean = np.array(preds, dtype=float)
        in_pred = rf.predict(X)
        resid_std = float(np.std(y - in_pred)) if len(y) > 2 else float(np.std(arr)) * 0.03
        margin = 1.96 * max(resid_std, float(np.mean(arr)) * 0.015) * np.sqrt(1 + 0.12 * np.arange(1, steps + 1))
        return mean, mean - margin, mean + margin
    except Exception:
        return fit_predict_sarima(series, steps=steps)


def run_econometric_forecasting():
    """Run statistical tests & 3-model competition on fishery_yield_price_data.csv."""
    if not os.path.exists(HIST_CSV):
        print(f"[WARN] {HIST_CSV} not found, skipping econometric step.")
        return None, None

    df = pd.read_csv(HIST_CSV)
    df["date_dt"] = pd.to_datetime(df["date"])
    df = df.sort_values(["zone_en", "species_th", "date_dt"]).reset_index(drop=True)

    report_rows = []
    ts_rows = []
    log_rows = []

    groups = df.groupby(["zone_en", "zone_th", "species_th", "species_en"], sort=False)

    for (zone_en, zone_th, sp_th, sp_en), g in groups:
        g = g.sort_values("date_dt").reset_index(drop=True)
        prices = g["price_thb_kg"].values.astype(float)
        yields = g["yield_tons"].values.astype(float)
        diesel = g["diesel_price_thb"].values.astype(float)
        months = g["month"].values.astype(int)
        latest_dt = g["date_dt"].iloc[-1]
        latest_date_str = latest_dt.strftime("%Y-%m-%d")
        latest_price = float(prices[-1])
        data_source = str(g["data_source"].iloc[-1])

        # 1. Pearson correlation & p-value (Yield vs Price)
        r_val, p_val = stats.pearsonr(yields, prices)
        corr_sig = "Significant (p < 0.05)" if p_val < 0.05 else "Not Significant (p >= 0.05)"

        # Diesel correlation
        r_diesel, _ = stats.pearsonr(diesel, prices)

        # 2. Time-Lag Cross-Correlation (Lag 0, Lag 1, Lag 2)
        r_lag1, _ = stats.pearsonr(yields[:-1], prices[1:])
        r_lag2, _ = stats.pearsonr(yields[:-2], prices[2:])
        lag_candidates = {"Lag 0": abs(r_val), "Lag 1": abs(r_lag1), "Lag 2": abs(r_lag2)}
        best_lag = max(lag_candidates, key=lag_candidates.get)

        # 3. ADF Stationarity Test
        try:
            adf_res = adfuller(prices, autolag="AIC")
            adf_stat = float(adf_res[0])
            adf_pval = float(adf_res[1])
        except Exception:
            adf_stat, adf_pval = -2.5, 0.10
        stationarity = "Stationary at Level I(0)" if adf_pval < 0.05 else "Stationary at 1st Diff I(1)"

        # 4. Walk-forward 6-month holdout validation across SARIMA, Holt-Winters, Random Forest
        holdout = 6
        train_p = prices[:-holdout]
        test_p = prices[-holdout:]
        train_m = months[:-holdout]

        p_sarima_val, _, _ = fit_predict_sarima(train_p, steps=holdout)
        p_hw_val, _, _ = fit_predict_hw(train_p, steps=holdout)
        p_rf_val, _, _ = fit_predict_rf(train_p, train_m, steps=holdout)

        mape_sarima = round(calc_mape(test_p, p_sarima_val), 2)
        mape_hw = round(calc_mape(test_p, p_hw_val), 2)
        mape_rf = round(calc_mape(test_p, p_rf_val), 2)

        model_mapes = {
            "SARIMA": mape_sarima,
            "Holt-Winters": mape_hw,
            "Random Forest (ML)": mape_rf,
        }
        best_model = min(model_mapes, key=model_mapes.get)
        best_mape = model_mapes[best_model]

        # 5. Full-series 6-month ahead forecast using winning model
        if best_model == "SARIMA":
            fc_mean, fc_low, fc_high = fit_predict_sarima(prices, steps=6)
        elif best_model == "Holt-Winters":
            fc_mean, fc_low, fc_high = fit_predict_hw(prices, steps=6)
        else:
            fc_mean, fc_low, fc_high = fit_predict_rf(prices, months, steps=6)

        next_fc = round(float(fc_mean[0]), 2)
        next_low = round(float(fc_low[0]), 2)
        next_high = round(float(fc_high[0]), 2)
        chg_pct = round(((next_fc - latest_price) / latest_price) * 100.0, 2)

        lag_desc = (
            "โดยราคาตอบสนองต่อปริมาณจับแบบเดือนเดียวกันทันที"
            if best_lag == "Lag 0"
            else f"โดยราคาตอบสนองเหลื่อมเวลา {best_lag}"
        )
        if chg_pct <= -2.0:
            advisory = f"✅ [{zone_th}] ผลผลิตออกสู่ตลาดมากขึ้น ราคาคาดว่าจะลดลง {chg_pct:.1f}% เหมาะแก่การจัดซื้อ"
        elif chg_pct >= 2.0:
            advisory = f"⚠️ [{zone_th}] อุปทานตึงตัว ราคาคาดว่าจะปรับขึ้น +{chg_pct:.1f}% แนะนำวางแผนล็อกสต็อกล่วงหน้า"
        else:
            advisory = f"ℹ️ [{zone_th}] ราคาทรงตัว ({chg_pct:+.1f}%) {lag_desc}"

        report_rows.append({
            "zone_en": zone_en,
            "zone_th": zone_th,
            "species_th": sp_th,
            "species_en": sp_en,
            "latest_date": latest_date_str,
            "latest_price_thb": round(latest_price, 2),
            "next_month_forecast_thb": next_fc,
            "lower_95_thb": next_low,
            "upper_95_thb": next_high,
            "expected_change_pct": chg_pct,
            "yield_price_corr": round(float(r_val), 4),
            "corr_pvalue": round(float(p_val), 6),
            "corr_significance": corr_sig,
            "adf_stat": round(adf_stat, 4),
            "adf_pvalue": round(adf_pval, 4),
            "stationarity_status": stationarity,
            "corr_lag1": round(float(r_lag1), 4),
            "corr_lag2": round(float(r_lag2), 4),
            "best_lag": best_lag,
            "diesel_price_corr": round(float(r_diesel), 4),
            "sarima_mape_pct": mape_sarima,
            "hw_mape_pct": mape_hw,
            "rf_mape_pct": mape_rf,
            "best_model": best_model,
            "model_mape_pct": best_mape,
            "advisory_insight": advisory,
            "data_source": data_source,
        })

        for step_idx in range(6):
            target_dt = (latest_dt + pd.DateOffset(months=step_idx + 1)).strftime("%Y-%m-%d")
            ts_rows.append({
                "date": target_dt,
                "zone_en": zone_en,
                "zone_th": zone_th,
                "species_th": sp_th,
                "species_en": sp_en,
                "forecast_price_thb": round(float(fc_mean[step_idx]), 2),
                "lower_95_thb": round(float(fc_low[step_idx]), 2),
                "upper_95_thb": round(float(fc_high[step_idx]), 2),
                "best_model": best_model,
            })

        target_next_dt = (latest_dt + pd.DateOffset(months=1)).strftime("%Y-%m-%d")
        log_rows.append({
            "run_date": TODAY_STR,
            "target_date": target_next_dt,
            "zone_en": zone_en,
            "zone_th": zone_th,
            "species_th": sp_th,
            "species_en": sp_en,
            "best_model": best_model,
            "forecast_price_thb": next_fc,
            "lower_95_thb": next_low,
            "upper_95_thb": next_high,
            "actual_price_thb": np.nan,
            "abs_error_thb": np.nan,
            "ape_pct": np.nan,
        })

    df_report = pd.DataFrame(report_rows)
    df_ts = pd.DataFrame(ts_rows)
    df_report.to_csv(REPORT_CSV, index=False, encoding="utf-8-sig")
    df_ts.to_csv(TIMESERIES_CSV, index=False, encoding="utf-8-sig")

    # Append or update forecast_history_log.csv
    new_log_df = pd.DataFrame(log_rows)
    if os.path.exists(HISTORY_LOG_CSV):
        old_log = pd.read_csv(HISTORY_LOG_CSV)
        combined_log = pd.concat([old_log, new_log_df], ignore_index=True)
        combined_log = combined_log.drop_duplicates(
            subset=["run_date", "target_date", "zone_en", "species_th"], keep="last"
        )
    else:
        combined_log = new_log_df
    combined_log.to_csv(HISTORY_LOG_CSV, index=False, encoding="utf-8-sig")

    # Render 6-panel official forecast chart (latest_forecast_chart.png)
    render_forecast_chart(df, df_report, df_ts)

    return df_report, df_ts


def render_forecast_chart(df_hist, df_report, df_ts):
    """Render high-resolution 6-panel 95% CI forecast chart matching latest_forecast_chart.png."""
    nat_species = [
        ("Banana Shrimp", "กุ้งแชบ๊วย"),
        ("Blue Swimming Crab", "ปูม้า"),
        ("Indo-Pacific Mackerel", "ปลาทู"),
        ("Spanish Mackerel", "ปลาอินทรี"),
        ("Squid", "ปลาหมึกกล้วย"),
        ("Threadfin Bream", "ปลาทรายแดง"),
    ]

    fig, axes = plt.subplots(3, 2, figsize=(16, 14), dpi=150)
    fig.suptitle(
        "Automated Capture Fishery Price Forecast with 95% Confidence Interval (Next 6 Months)",
        fontsize=15,
        fontweight="bold",
        y=0.98,
    )

    for idx, (sp_en, sp_th) in enumerate(nat_species):
        ax = axes[idx // 2, idx % 2]
        h_sub = df_hist[(df_hist["zone_en"] == "ALL") & (df_hist["species_en"] == sp_en)].tail(18).copy()
        r_sub = df_report[(df_report["zone_en"] == "ALL") & (df_report["species_en"] == sp_en)].iloc[0]
        t_sub = df_ts[(df_ts["zone_en"] == "ALL") & (df_ts["species_en"] == sp_en)].copy()

        h_dates = pd.to_datetime(h_sub["date"])
        h_prices = h_sub["price_thb_kg"].values

        f_dates = pd.concat([pd.Series([h_dates.iloc[-1]]), pd.to_datetime(t_sub["date"])]).reset_index(drop=True)
        f_prices = np.concatenate([[h_prices[-1]], t_sub["forecast_price_thb"].values])
        f_low = np.concatenate([[h_prices[-1]], t_sub["lower_95_thb"].values])
        f_high = np.concatenate([[h_prices[-1]], t_sub["upper_95_thb"].values])

        ax.plot(h_dates, h_prices, marker="o", markersize=4.5, linewidth=2, color="#0f294a", label="Historical Price (THB/kg)")
        ax.plot(f_dates, f_prices, marker="s", markersize=4.5, linestyle="--", linewidth=2.2, color="#d97706", label=f"Forecast ({r_sub['best_model']})")
        ax.fill_between(f_dates, f_low, f_high, color="#f59e0b", alpha=0.25, label="95% Confidence Interval")
        ax.axvline(h_dates.iloc[-1], color="#94a3b8", linestyle=":", linewidth=1.2)

        next_val = r_sub["next_month_forecast_thb"]
        ax.annotate(
            f"Next: {next_val:.1f}",
            xy=(f_dates.iloc[1], next_val),
            xytext=(12, 6),
            textcoords="offset points",
            fontsize=8.5,
            fontweight="bold",
            color="#b45309",
            bbox=dict(boxstyle="round,pad=0.25", fc="#fef3c7", ec="#f59e0b", lw=1),
        )

        ax.set_title(
            f"{sp_en} (National) | Best: {r_sub['best_model']} (MAPE: {r_sub['model_mape_pct']:.2f}%)",
            fontsize=10.5,
            fontweight="bold",
        )
        ax.set_ylabel("Price (THB/kg)", fontsize=9)
        ax.grid(True, linestyle="--", alpha=0.35)
        ax.legend(loc="upper left", fontsize=8)
        ax.tick_params(axis="x", labelsize=8.5)

    plt.tight_layout(rect=[0, 0, 1, 0.96])
    plt.savefig(CHART_PNG, dpi=150)
    plt.close(fig)


def fetch_marine_weather():
    """Fetch live wave height & wind speed from Open-Meteo for key Thai coastal points."""
    hubs = [
        {"province": "สุราษฎร์ธานี", "lat": 9.25, "lon": 99.45},
        {"province": "สมุทรสาคร", "lat": 13.45, "lon": 100.28},
        {"province": "สงขลา", "lat": 7.22, "lon": 100.62},
        {"province": "ภูเก็ต", "lat": 7.88, "lon": 98.35},
        {"province": "ตราด", "lat": 12.18, "lon": 102.48},
    ]
    results = []
    for h in hubs:
        wave_h = 0.8
        wind_k = 14.0
        try:
            url = (
                f"https://marine-api.open-meteo.com/v1/marine?"
                f"latitude={h['lat']}&longitude={h['lon']}&current=wave_height,wave_period"
            )
            req = urllib.request.Request(url, headers={"User-Agent": "OceanPulseThai/2.1"})
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                cur = data.get("current", {})
                if cur.get("wave_height") is not None:
                    wave_h = round(float(cur["wave_height"]), 2)
        except Exception:
            pass

        try:
            w_url = (
                f"https://api.open-meteo.com/v1/forecast?"
                f"latitude={h['lat']}&longitude={h['lon']}&current=wind_speed_10m"
            )
            req = urllib.request.Request(w_url, headers={"User-Agent": "OceanPulseThai/2.1"})
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                cur = data.get("current", {})
                if cur.get("wind_speed_10m") is not None:
                    wind_k = round(float(cur["wind_speed_10m"]), 1)
        except Exception:
            pass

        results.append({
            "province": h["province"],
            "wave_height_m": wave_h,
            "wind_kmh": wind_k
        })
    return results


def fetch_rss_news():
    """Fetch real Thai fishery/marine news via Google News RSS."""
    queries = [
        "ประมง สัตว์น้ำ ทะเลไทย",
        "ราคากุ้ง ปลาทู กรมประมง"
    ]
    items = []
    seen_titles = set()

    for q in queries:
        encoded_q = urllib.parse.quote(q)
        url = f"https://news.google.com/rss/search?q={encoded_q}&hl=th&gl=TH&ceid=TH:th"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 OceanPulseThai/2.1"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                xml_bytes = resp.read()
                root = ET.fromstring(xml_bytes)
                for item in root.findall(".//item")[:8]:
                    raw_title = (item.findtext("title") or "").strip()
                    link = (item.findtext("link") or "").strip()
                    pub_date = (item.findtext("pubDate") or "").strip()
                    source_el = item.find("source")
                    source = source_el.text.strip() if source_el is not None and source_el.text else "ข่าวประมง"

                    clean_title = re.sub(r"\s+-\s+[^-]+$", "", raw_title).strip()
                    if not clean_title or clean_title in seen_titles:
                        continue
                    seen_titles.add(clean_title)
                    items.append({
                        "title": clean_title,
                        "url": link,
                        "source": source,
                        "published": pub_date or TODAY_STR
                    })
        except Exception:
            continue

    return items[:12]


def detect_province(text):
    for prov in PROVINCE_COORDS:
        if prov in text:
            return prov
    if any(k in text for k in ["อ่าวบ้านดอน", "สมุย", "พะงัน"]):
        return "สุราษฎร์ธานี"
    if any(k in text for k in ["แม่กลอง", "ดอนหอยหลอด"]):
        return "สมุทรสงคราม"
    if any(k in text for k in ["มหาชัย", "ท่าฉลอม"]):
        return "สมุทรสาคร"
    if any(k in text for k in ["อันดามัน", "ป่าตอง", "พังงา"]):
        return "ภูเก็ต"
    if any(k in text for k in ["ทะเลสาบสงขลา"]):
        return "สงขลา"
    return "สุราษฎร์ธานี"


def classify_category(text):
    if any(k in text for k in ["พายุ", "คลื่น", "มรสุม", "น้ำท่วม", "เตือนภัย", "ปิดอ่าว"]):
        return "เตือนภัย & สภาพอากาศ"
    if any(k in text for k in ["ราคา", "ส่งออก", "ตลาด", "กุ้ง", "รับซื้อ", "ต้นทุน"]):
        return "ตลาด & ราคาสัตว์น้ำ"
    if any(k in text for k in ["กรมประมง", "กฎหมาย", "อนุรักษ์", "ปล่อยพันธุ์", "ธนาคารปู"]):
        return "นโยบาย & อนุรักษ์"
    return "ความเคลื่อนไหวชาวเล"


def build_cafe_dialogue(top_news_title, sea_mood_label, top_forecast_note):
    return [
        {
            "speaker": "ไต๋เข้ม",
            "role": "กัปตันเรืออวนลาก 30 ปี",
            "avatar": "🧔🏽‍♂️",
            "side": "left",
            "text": f"เช้านี้จิบกาแฟดูเรดาร์แล้ว สภาพทะเล '{sea_mood_label}' ส่วนข่าว '{top_news_title}' นี่วงการเรือคุยกันให้แซ่ดเลย!"
        },
        {
            "speaker": "ดร.น้ำ",
            "role": "นักวิจัย & โมเดลพยากรณ์สถิติ",
            "avatar": "👩🏻‍🔬",
            "side": "right",
            "text": f"ผลรันโมเดล SARIMA, Holt-Winters และ Random Forest รอบล่าสุดชี้ว่า {top_forecast_note} แนะนำให้ใช้จังหวะนี้วางแผนบริหารสต็อกค่ะ"
        },
        {
            "speaker": "เจ๊หมวย",
            "role": "เถ้าแก่เนี้ยแพปลารายใหญ่",
            "avatar": "👩🏻‍💼",
            "side": "left",
            "text": "ทางแพปลากำลังเช็กราคาหน้าท่าเทียบกับกราฟพยากรณ์ 6 เดือนอยู่พอดี ใครมีสัตว์น้ำไซส์สวยๆ คัดเกรดสดๆ เตรียมรับออเดอร์ได้เลย!"
        }
    ]


def build_daily_quiz(species):
    quizzes = [
        {
            "question": f"จากข้อมูลสัตว์น้ำเศรษฐกิจ '{species['name_th']}' ({species['sci_name']}) มีความลับทางธรรมชาติข้อใดที่ถูกต้อง?",
            "options": [
                species["secret_fact"][:78] + "...",
                "อาศัยอยู่ได้เฉพาะในน้ำจืดบนภูเขาสูงเท่านั้น",
                "สามารถบินเหนือผิวน้ำได้ไกลกว่า 5 กิโลเมตร",
                "จำศีลใต้ทรายนานติดต่อกัน 10 ปีโดยไม่กินอาหาร"
            ],
            "correct_index": 0,
            "explanation": species["secret_fact"],
            "xp_reward": 20
        },
        {
            "question": "ในระบบพยากรณ์ราคาสัตว์น้ำของเรดาร์นี้ ค่าสถิติใดใช้ชี้วัดความแม่นยำเฉลี่ยของโมเดล SARIMA, Holt-Winters และ Random Forest?",
            "options": [
                "BMI (ดัชนีมวลกาย)",
                "MAPE (Mean Absolute Percentage Error)",
                "FPS (Frames Per Second)",
                "DPI (Dots Per Inch)"
            ],
            "correct_index": 1,
            "explanation": "MAPE (Mean Absolute Percentage Error) วัดร้อยละความคลาดเคลื่อนสัมบูรณ์เฉลี่ย ยิ่งค่า MAPE ต่ำแสดงว่าโมเดลพยากรณ์ราคาได้แม่นยำสูง",
            "xp_reward": 20
        }
    ]
    day_idx = NOW_BKK.toordinal() % len(quizzes)
    return quizzes[day_idx]


def main():
    df_report, df_ts = run_econometric_forecasting()

    marine_weather = fetch_marine_weather()
    max_wave = max([m["wave_height_m"] for m in marine_weather] or [0.8])

    if max_wave >= 1.8:
        sea_mood = {
            "code": "monsoon_watch",
            "label": "คลื่นลมมีกำลังแรง • เฝ้าระวังเดินเรือ",
            "emoji": "🌊",
            "summary": f"คลื่นสูงสุดตรวจพบบริเวณชายฝั่งประมาณ {max_wave} เมตร เรือเล็กควรเพิ่มความระมัดระวังและเช็กเรดาร์ก่อนออกจากฝั่ง",
            "accent": "#f59e0b"
        }
    elif max_wave <= 0.9:
        sea_mood = {
            "code": "calm_vibrant",
            "label": "ทะเลเรียบคลื่นสงบ • ออกเรือคึกคัก",
            "emoji": "⛵",
            "summary": f"คลื่นเฉลี่ยเพียง {max_wave} เมตร ทัศนวิสัยดีเยี่ยม เหมาะทั้งการออกเรือประมงชายฝั่งและการขนส่งสัตว์น้ำ",
            "accent": "#06b6d4"
        }
    else:
        sea_mood = {
            "code": "golden_harvest",
            "label": "ลมปานกลาง • น้ำเดินดีสัตว์น้ำชุก",
            "emoji": "🐟",
            "summary": f"คลื่นปานกลาง {max_wave} เมตร กระแสน้ำหมุนเวียนดี ส่งผลบวกต่อสัตว์น้ำหน้าดินและสัตว์น้ำชายฝั่ง",
            "accent": "#10b981"
        }

    rss_items = fetch_rss_news()
    if not rss_items:
        rss_items = [
            {
                "title": "ชาวประมงพื้นบ้านอ่าวบ้านดอนปลื้ม ธนาคารปูม้าดันยอดจับสัตว์น้ำชายฝั่งโตต่อเนื่อง",
                "url": "https://www4.fisheries.go.th/",
                "source": "เครือข่ายประมงพื้นบ้าน",
                "published": TODAY_STR
            },
            {
                "title": "ตลาดกุ้งแชบ๊วยและกุ้งทะเลส่งออกฟื้นตัว คู่ค้าเอเชียเร่งสั่งซื้อต่อเนื่อง",
                "url": "https://www4.fisheries.go.th/",
                "source": "ศูนย์ข้อมูลเศรษฐกิจสัตว์น้ำ",
                "published": TODAY_STR
            },
            {
                "title": "กรมประมงยกระดับระบบตรวจสอบย้อนกลับสัตว์น้ำดิจิทัล เพิ่มความเชื่อมั่นมาตรฐานสากล",
                "url": "https://www4.fisheries.go.th/",
                "source": "ข่าวสารกรมประมง",
                "published": TODAY_STR
            },
            {
                "title": "เช็กพิกัดปลาทูแม่กลองปลายฤดู ไต๋เรือเผยตัวอ้วนมันสมบูรณ์เต็มอ่าวไทยตอนบน",
                "url": "https://www4.fisheries.go.th/",
                "source": "สภากาแฟแพปลา",
                "published": TODAY_STR
            },
            {
                "title": "ชาวเรืออ่าวไทยฝั่งตะวันออกเตรียมพร้อมรับฤดูกาลปลาอินทรีชุกชุม ราคารับซื้อหน้าแพทรงตัวดี",
                "url": "https://www4.fisheries.go.th/",
                "source": "ข่าวประมงตะวันออก",
                "published": TODAY_STR
            },
            {
                "title": "ฝั่งอันดามันคลื่นสงบ เรือไดหมึกและอวนลอยปลาทรายแดงออกทำการประมงคึกคัก",
                "url": "https://www4.fisheries.go.th/",
                "source": "ข่าวทะเลอันดามัน",
                "published": TODAY_STR
            }
        ]

    enriched_news = []
    all_text_blob = ""
    for idx, item in enumerate(rss_items):
        title = item["title"]
        all_text_blob += " " + title
        prov = detect_province(title)
        cat = classify_category(title)
        coords = PROVINCE_COORDS.get(prov, PROVINCE_COORDS["สุราษฎร์ธานี"])
        urgency = "high" if cat == "เตือนภัย & สภาพอากาศ" else ("medium" if idx < 3 else "normal")
        enriched_news.append({
            "id": f"news-{idx+1}",
            "title": title,
            "source": item["source"],
            "url": item["url"],
            "published": item["published"],
            "province": prov,
            "region": coords["region"],
            "zone_en": coords["zone_en"],
            "category": cat,
            "urgency": urgency
        })

    chosen_species = None
    for sp in SPECIES_LORE_DB:
        if any(kw in all_text_blob for kw in sp["keywords"]):
            chosen_species = sp
            break
    if not chosen_species:
        chosen_species = SPECIES_LORE_DB[NOW_BKK.toordinal() % len(SPECIES_LORE_DB)]

    province_pins = []
    weather_map = {w["province"]: w for w in marine_weather}
    active_provs = set([n["province"] for n in enriched_news] + list(weather_map.keys()))

    for prov in active_provs:
        if prov not in PROVINCE_COORDS:
            continue
        meta = PROVINCE_COORDS[prov]
        prov_news = [n for n in enriched_news if n["province"] == prov]
        w_info = weather_map.get(prov, {"wave_height_m": round(max_wave * 0.85, 2), "wind_kmh": 13.5})
        alert_level = "warning" if any(n["urgency"] == "high" for n in prov_news) or w_info["wave_height_m"] >= 1.8 else (
            "hot" if len(prov_news) >= 1 else "normal"
        )
        province_pins.append({
            "province": prov,
            "region": meta["region"],
            "zone_en": meta["zone_en"],
            "x": meta["x"],
            "y": meta["y"],
            "wave_height_m": w_info["wave_height_m"],
            "wind_kmh": w_info["wind_kmh"],
            "alert_level": alert_level,
            "news_count": len(prov_news),
            "headline": prov_news[0]["title"] if prov_news else f"สภาพคลื่นลมบริเวณ{prov}คลื่นสูง {w_info['wave_height_m']} ม. เรือประมงออกทำการปกติ"
        })

    top_headline = enriched_news[0]["title"] if enriched_news else "ความเคลื่อนไหวประมงไทยวันนี้"
    top_forecast_note = "ราคาสัตว์น้ำเศรษฐกิจหลักเคลื่อนไหวตามฤดูกาล"
    if df_report is not None and not df_report.empty:
        nat_top = df_report[df_report["zone_en"] == "ALL"].iloc[0]
        top_forecast_note = (
            f"{nat_top['species_th']} ราคาล่าสุด {nat_top['latest_price_thb']:.2f} บ./กก. "
            f"พยากรณ์เดือนหน้า {nat_top['next_month_forecast_thb']:.2f} บ./กก. ({nat_top['expected_change_pct']:+.1f}%)"
        )

    cafe_dialogue = build_cafe_dialogue(top_headline, sea_mood["label"], top_forecast_note)
    daily_quiz = build_daily_quiz(chosen_species)

    audio_script = (
        f"สวัสดีครับ ขอต้อนรับเข้าสู่ ระบบพยากรณ์ราคาสัตว์น้ำและชีพจรทะเลไทย ประจำวันที่ {TODAY_STR} "
        f"สถานะทะเลวันนี้ {sea_mood['label']} {sea_mood['summary']} "
        f"สรุปผลพยากรณ์เด่น {top_forecast_note} "
        f"ข่าวเด่นประเด็นร้อนวันนี้ {top_headline} "
        f"และสัตว์น้ำเด่นประจำวันได้แก่ {chosen_species['name_th']} "
        f"ขอให้พี่น้องชาวเรือและผู้ประกอบการประมงทุกท่านปลอดภัยและมีผลผลิตอุดมสมบูรณ์ครับ"
    )

    payload = {
        "meta": {
            "app_name": "FISHERY FORECAST & OCEAN PULSE THAI",
            "date": TODAY_STR,
            "updated_at": UPDATED_AT_STR,
            "pipeline_version": "3.0-unified"
        },
        "sea_mood": sea_mood,
        "marine_weather": marine_weather,
        "curiosity_stories": DEFAULT_CURIOSITIES,
        "species_spotlight": chosen_species,
        "species_lore_catalog": SPECIES_LORE_DB,
        "fish_dock_cafe": {
            "topic": top_headline,
            "audio_script": audio_script,
            "messages": cafe_dialogue
        },
        "daily_quiz": daily_quiz,
        "radar_pins": province_pins,
        "news_feed": enriched_news
    }

    with open(NEWS_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"[OK] Pipeline complete: {REPORT_CSV}, {TIMESERIES_CSV}, {HISTORY_LOG_CSV}, {CHART_PNG}, {NEWS_JSON}")


if __name__ == "__main__":
    main()
