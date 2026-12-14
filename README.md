# การวิเคราะห์ความสัมพันธ์และพยากรณ์แนวโน้มปริมาณผลผลิตและราคาสัตว์น้ำเศรษฐกิจจากการประมงด้วยเทคนิคอนุกรมเวลา
**Correlation Analysis and Trend Forecasting of Yield and Price for Economic Capture Fisheries Using Time Series Techniques**

## 📊 กราฟพยากรณ์แนวโน้มราคาสัตว์น้ำล่วงหน้า 6 เดือน (อัปเดตอัตโนมัติ)
![Latest Forecast Chart](latest_forecast_chart.png)

## 📁 รายละเอียดไฟล์ในระบบ
* **`fishery_yield_price_data.csv`** — ชุดข้อมูลปริมาณผลผลิต (ตัน) และราคาตลาด (บาท/กก.) รายเดือน
* **`latest_forecast_report.csv`** — ตารางสรุปค่าสหสัมพันธ์ (Correlation) และผลพยากรณ์เดือนถัดไป
* **`auto_fishery_pipeline.py`** — โค้ดดึงข้อมูล วิเคราะห์ความสัมพันธ์ และเปรียบเทียบโมเดล SARIMA กับ Holt-Winters อัตโนมัติ
