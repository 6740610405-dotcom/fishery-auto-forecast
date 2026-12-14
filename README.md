# 🐟 ระบบพยากรณ์ราคาสัตว์น้ำเศรษฐกิจและวิเคราะห์ความสัมพันธ์ข้อมูลประมงทะเล (Automated Fishery Price Forecasting)

[![Auto Fishery Data & Forecast Pipeline](https://github.com/6740610405-dotcom/fishery-auto-forecast/actions/workflows/auto_run_schedule.yml/badge.svg)](https://github.com/6740610405-dotcom/fishery-auto-forecast/actions/workflows/auto_run_schedule.yml)

ระบบดึงข้อมูลสถิติการประมงอัตโนมัติ วิเคราะห์ความสัมพันธ์แบบเหลื่อมเวลา (Time-Lag Cross-Correlation) ทดสอบนัยสำคัญทางสถิติ (`p-value`, `ADF Test`) และเปรียบเทียบโมเดลพยากรณ์ราคาสัตว์น้ำเศรษฐกิจ 6 ชนิดหลักของไทย ได้แก่ **ปลาทู, ปลาหมึกกล้วย, ปูม้า, กุ้งแชบ๊วย, ปลาอินทรี และปลาทรายแดง**

---

## 🏗️ โครงสร้างไฟล์ในระบบ

| ไฟล์ | หน้าที่การทำงาน |
| :--- | :--- |
| `index.html` | หน้าเว็บแดชบอร์ดเชิงโต้ตอบ (Interactive Dashboard) แสดงกราฟวิเคราะห์ความสัมพันธ์ ตารางเปรียบเทียบ 3 โมเดล พยากรณ์ล่วงหน้า 6 เดือน และศูนย์ดาวน์โหลดข้อมูล |
| `auto_fishery_pipeline.py` | สคริปต์หลักสำหรับดึงข้อมูลจาก `data.go.th` คัดกรองข้อมูล (Sanity Check) ทดสอบสถิติ (ADF & p-value) และเปรียบเทียบโมเดล SARIMA, Holt-Winters และ Random Forest |
| `.github/workflows/auto_run_schedule.yml` | ระบบตั้งเวลาทำงานอัตโนมัติผ่าน GitHub Actions ทุกวันที่ 5 ของเดือน (และสั่งรันด้วยมือผ่านปุ่ม `Run workflow` ได้ตลอดเวลา) |
| `fishery_yield_price_data.csv` | ฐานข้อมูลหลักปริมาณสัตว์น้ำขึ้นท่า (ตัน) และราคาเฉลี่ย (บาท/กก.) |
| `latest_forecast_report.csv` | รายงานสรุปค่าพยากรณ์เดือนถัดไป ช่วงความเชื่อมั่น 95% CI ค่าสถิติ (`r`, `p-value`, `ADF`) และค่า `MAPE` ของทั้ง 3 โมเดล |
| `latest_forecast_timeseries.csv` | ข้อมูลอนุกรมเวลาพยากรณ์ล่วงหน้า 6 เดือนรายชนิดสัตว์น้ำ |
| `forecast_history_log.csv` | บันทึกประวัติเปรียบเทียบราคาพยากรณ์กับราคาจริงที่เกิดขึ้นย้อนหลัง |
| `requirements.txt` | รายการไลบรารี Python ที่ใช้ในการประมวลผล |

---

## ⚙️ วิธีสั่งรันทดสอบระบบด้วยตนเองบน GitHub
1. ไปที่แท็บ **Actions** ด้านบนของ Repository
2. เลือกเวิร์กโฟลว์ **Auto Fishery Data & Forecast Pipeline**
3. กดปุ่ม **Run workflow** → **Run workflow** เพื่อสั่งให้ระบบดึงข้อมูล วิเคราะห์สถิติ และอัปเดตไฟล์ CSV/กราฟใหม่ทันที
