"""
ระบบดึงข้อมูล วิเคราะห์ความสัมพันธ์ และพยากรณ์ราคาสัตว์น้ำเศรษฐกิจอัตโนมัติ
(Automated Fishery Data Pipeline & Time Series Forecasting)
"""

import os
import requests
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from bs4 import BeautifulSoup
from statsmodels.tsa.statespace.sarimax import SARIMAX
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from sklearn.metrics import mean_squared_error, mean_absolute_percentage_error
import warnings

warnings.filterwarnings("ignore")

MASTER_CSV = "fishery_yield_price_data.csv"
FORECAST_CSV = "latest_forecast_report.csv"
CHART_PNG = "latest_forecast_chart.png"


# ==============================================================================
# ส่วนที่ 1: ดึงข้อมูลจริงอัตโนมัติ (Automated Data Ingestion)
# ==============================================================================
def fetch_from_data_go_th(keyword="ปริมาณสัตว์น้ำ"):
    """
    ดึงข้อมูลชุดสถิติประมงผ่าน Open Data API ของภาครัฐ (data.go.th CKAN API)
    """
    api_url = "https://data.go.th/api/3/action/package_search"
    params = {"q": keyword, "rows": 5}
    try:
        resp = requests.get(api_url, params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        if data.get("success"):
            results = data["result"]["results"]
            print(f"[API] พบชุดข้อมูลที่เกี่ยวข้องบน data.go.th จำนวน {len(results)} รายการ")
            for pkg in results:
                for res in pkg.get("resources", []):
                    fmt = str(res.get("format", "")).upper()
                    url = res.get("url", "")
                    if fmt in ["CSV", "XLSX", "XLS"] and url.startswith("http"):
                        print(f"  -> พบไฟล์ข้อมูล: {pkg.get('title')} ({fmt})")
                        return url, fmt
    except Exception as e:
        print(f"[Warning] ไม่สามารถเชื่อมต่อ data.go.th API ได้ชั่วคราว: {e}")
    return None, None


def scrape_market_price_table(url):
    """
    ตัวอย่างการดึงตารางราคาสัตว์น้ำจากหน้าเว็บไซต์ (Web Scraping)
    """
    try:
        headers = {"User-Agent": "Mozilla/5.0"}
        resp = requests.get(url, headers=headers, timeout=15)
        resp.raise_for_status()
        tables = pd.read_html(resp.text)
        if tables:
            print(f"[Scraping] ดึงตารางข้อมูลสำเร็จ ({len(tables[0])} แถว)")
            return tables[0]
    except Exception as e:
        print(f"[Warning] ข้ามการดึงตารางเว็บ ({url}): {e}")
    return None


def update_master_dataset():
    """
    รวมข้อมูลใหม่เข้ากับฐานข้อมูลหลัก (Master CSV) และทำความสะอาดข้อมูลอัตโนมัติ
    """
    # 1. ทดลองค้นหาและดึงข้อมูลล่าสุดจาก API ภาครัฐ
    resource_url, fmt = fetch_from_data_go_th("สถิติการประมง")

    # 2. โหลดฐานข้อมูลหลักที่มีอยู่
    if os.path.exists(MASTER_CSV):
        df = pd.read_csv(MASTER_CSV)
    else:
        raise FileNotFoundError(f"ไม่พบไฟล์ฐานข้อมูลตั้งต้น {MASTER_CSV}")

    # หากดึงไฟล์ใหม่จาก API ได้สำเร็จ สามารถเขียนโค้ดแปลงคอลัมน์และนำมาต่อท้าย (concat) ที่นี่
    # ตัวอย่างการทำความสะอาดและเรียงลำดับข้อมูลอัตโนมัติ:
    df["date"] = pd.to_datetime(df["date"])
    df = df.drop_duplicates(subset=["date", "species_en"], keep="last")
    df = df.sort_values(["species_en", "date"]).reset_index(drop=True)

    # เติมค่าว่างอัตโนมัติ (Linear Interpolation) หากบางเดือนเว็บราชการยังไม่รายงานตัวเลข
    df["yield_tons"] = df.groupby("species_en")["yield_tons"].transform(
        lambda s: s.interpolate(method="linear")
    )
    df["price_thb_kg"] = df.groupby("species_en")["price_thb_kg"].transform(
        lambda s: s.interpolate(method="linear")
    )

    df.to_csv(MASTER_CSV, index=False, encoding="utf-8-sig")
    print(f"[Data] อัปเดตและทำความสะอาดข้อมูลเรียบร้อย (รวม {len(df)} แถว)")
    return df


# ==============================================================================
# ส่วนที่ 2: วิเคราะห์ความสัมพันธ์และพยากรณ์แนวโน้มอัตโนมัติ (Auto Time Series)
# ==============================================================================
def run_automated_analysis(df, forecast_horizon=6):
    report_rows = []
    plot_data = {}

    for sp_en, group in df.groupby("species_en", sort=False):
        sub = group.set_index("date").sort_index()
        sp_th = sub["species_th"].iloc[0]

        # คำนวณค่าสหสัมพันธ์ (Pearson Correlation)
        corr_lag0 = sub["yield_tons"].corr(sub["price_thb_kg"])
        corr_lag1 = sub["yield_tons"].shift(1).corr(sub["price_thb_kg"])

        # แบ่งข้อมูล 12 เดือนล่าสุดไว้ทดสอบความแม่นยำ (Backtesting)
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

        # เลือกโมเดลที่แม่นยำที่สุด (MAPE ต่ำสุด) เพื่อพยากรณ์อนาคตจริง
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
            }
        )
        plot_data[sp_en] = (sub, future_forecast, best_model_name, best_mape)

    report_df = pd.DataFrame(report_rows)
    report_df.to_csv(FORECAST_CSV, index=False, encoding="utf-8-sig")
    print(f"[Forecast] บันทึกรายงานพยากรณ์ล่วงหน้า {forecast_horizon} เดือน ลงไฟล์ {FORECAST_CSV}")
    return report_df, plot_data


# ==============================================================================
# ส่วนที่ 3: สร้างกราฟอัปเดตล่าสุดอัตโนมัติ (Auto Visualization)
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
# ส่วนที่ 4: ส่งแจ้งเตือนสรุปผลเข้ามือถือผ่าน Discord / Telegram / LINE Webhook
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
            f"- {r['species_th']}: ปัจจุบัน {r['latest_price_thb']} บ. -> คาดการณ์เดือนหน้า {r['next_month_forecast_thb']} บ. ({arrow} {r['expected_change_pct']}%)"
        )
    msg = "\n".join(lines)
    try:
        requests.post(webhook_url, json={"content": msg}, timeout=10)
        print("[Notify] ส่งแจ้งเตือนเข้ามือถือเรียบร้อยแล้ว")
    except Exception as e:
        print(f"[Warning] ส่งแจ้งเตือนไม่สำเร็จ: {e}")


if __name__ == "__main__":
    print("=== เริ่มต้นการทำงานระบบวิเคราะห์ข้อมูลประมงอัตโนมัติ ===")
    dataset = update_master_dataset()
    summary_report, charts_info = run_automated_analysis(dataset, forecast_horizon=6)
    generate_dashboard_chart(charts_info)
    send_notification(summary_report)
    print("=== เสร็จสิ้นกระบวนการทั้งหมดอัตโนมัติ ===")
