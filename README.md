# 🐟 ระบบพยากรณ์ราคาสัตว์น้ำเศรษฐกิจ & เรดาร์ประมงทะเลไทย (v4.1)

[![Unified Fishery Forecast & Ocean Pulse v4.1](https://github.com/6740610405-dotcom/fishery-auto-forecast/actions/workflows/auto_run_schedule.yml/badge.svg)](https://github.com/6740610405-dotcom/fishery-auto-forecast/actions/workflows/auto_run_schedule.yml)

ระบบพยากรณ์ราคาสัตว์น้ำเศรษฐกิจ 6 ชนิดหลักของไทย (**ปลาทู, กุ้งแชบ๊วย, ปูม้า, ปลาหมึกกล้วย, ปลาอินทรี และปลาทรายแดง**) ครอบคลุม 5 โซนน่านน้ำ ผสานการวิเคราะห์เศรษฐมิติ (Time-Lag Cross-Correlation, `p-value`, `ADF Test`), โมเดลพยากรณ์ 4 ชุด (**SARIMAX (Exog), Holt-Winters, Random Forest (Exog) และ Weighted Ensemble**), ระบบตรวจความแม่นยำย้อนหลัง (Backtesting) และเรดาร์คลื่นลม-ข่าวประมงรายวัน

---

## ✨ สิ่งที่อัปเกรดในเวอร์ชัน 4.1
* **ควบคุมเสถียรภาพ SARIMAX (Z-score Clipping `[-2.5, 2.5]`):** ป้องกันราคาพยากรณ์ดีดเกินจริงเมื่อราคาน้ำมันดีเซลสดผันผวนรุนแรงนอกกรอบข้อมูลย้อนหลัง
* **แดชบอร์ด `index.html` v4.1 เต็มรูปแบบ:**
  * เปรียบเทียบครบ **4 โมเดล** (รวม `Weighted Ensemble`) ทั้งกราฟ MAPE และตารางรายชนิด
  * กราฟ **Backtesting Accuracy** เทียบราคาจริงกับราคาพยากรณ์ย้อนหลังพร้อมอัตราเข้ากรอบ 95% CI
  * **เครื่องคำนวณต้นทุนจัดซื้อ (Procurement Cost Simulator)** เทียบซื้อวันนี้ vs รอเดือนหน้า
  * **แผนที่จริง Leaflet.js 19 จังหวัดชายฝั่ง + ชั้นข้อมูลเขตปิดอ่าว 4 โซน** พร้อมแถบราคาน้ำมันดีเซลอ้างอิงสด
  * ระบบ **Cache-Busting** (`?v=timestamp`) โหลดข้อมูลล่าสุดเสมอไม่ค้างแคชเบราว์เซอร์
* **คัดกรองข่าวและคลื่นลมแม่นยำขึ้น:** ข่าวระดับประเทศถูกจัดเป็น `"ภาพรวมประเทศ"` แทนการปักหมุดจังหวัดเดียว และแยกค่าคลื่นเฉลี่ยกับคลื่นสูงสุดชัดเจน
* **แจ้งเตือนครบทุกช่องทาง:** รองรับ **Discord, Telegram, Make.com/n8n** และยิงตรง **LINE Messaging API (`api.line.me`)** พร้อมล้างแถวรอผลซ้ำใน `forecast_history_log.csv` อัตโนมัติ

---

## 🏗️ โครงสร้างไฟล์ในระบบ

| ไฟล์ | หน้าที่การทำงาน |
| :--- | :--- |
| `index.html` | แดชบอร์ดเชิงโต้ตอบ v4.1 (แผนที่ Leaflet.js, กราฟ 4 โมเดล, Backtesting, เครื่องคำนวณต้นทุน, ข่าว & ควิซ) |
| `auto_fishery_pipeline.py` | สคริปต์หลังบ้าน v4.1 ดึงราคาน้ำมันดีเซล, คลื่นลม Open-Meteo, ข่าว RSS, เทรน 4 โมเดล, Backtesting และส่งแจ้งเตือน |
| `.github/workflows/auto_run_schedule.yml` | GitHub Actions รันอัตโนมัติ 2 ตารางเวลา: `daily-pulse` ทุกวัน 07:00 น. และ `full` ทุกวันที่ 1 ของเดือน 08:00 น. |
| `fishery_yield_price_data.csv` | ฐานข้อมูลหลักปริมาณสัตว์น้ำขึ้นท่า (ตัน), ราคาเฉลี่ย (บาท/กก.), ราคาน้ำมันดีเซล และฤดูปิดอ่าว |
| `monthly_manual_updates.csv` | ไฟล์สำหรับกรอกข้อมูลราคาจริงเดือนใหม่ด้วยตนเอง (หรือเชื่อมผ่าน `GOOGLE_SHEETS_CSV_URL`) |
| `latest_forecast_report.csv` | รายงานสรุปค่าพยากรณ์เดือนถัดไป 95% CI, ค่าสถิติ (`r`, `p-value`, `ADF`) และ `MAPE` ทั้ง 4 โมเดล |
| `latest_forecast_timeseries.csv` | ข้อมูลอนุกรมเวลาพยากรณ์ล่วงหน้า 6 เดือนรายโซนและชนิดสัตว์น้ำ (180 แถว) |
| `forecast_history_log.csv` | ประวัติเปรียบเทียบราคาพยากรณ์กับราคาจริงย้อนหลัง (Backtesting & Live Reconciliation) |
| `latest_fishery_news.json` | ข้อมูลคลื่นลม 5 สถานี, พิกัด 19 จังหวัด, เขตปิดอ่าว 4 โซน, ราคาน้ำมันดีเซลสด และข่าวประมงล่าสุด |
| `latest_forecast_chart.png` | กราฟมาตรฐาน 6 ชนิดสัตว์น้ำภาพรวมประเทศพร้อมช่วงความเชื่อมั่น 95% CI |
| `requirements.txt` | รายการไลบรารี Python 6 ตัวที่ใช้จริงในการประมวลผล |

---

## ⚙️ วิธีสั่งรันและอัปเดตข้อมูลปีใหม่
1. **เติมราคาจริงเดือนล่าสุด:** แก้ไขไฟล์ `monthly_manual_updates.csv` (ลบเครื่องหมาย `#` หน้าแถวข้อมูล) หรือตั้งค่า Secret `GOOGLE_SHEETS_CSV_URL`
2. **สั่งรันผ่าน GitHub Actions:** ไปที่แท็บ **Actions** → เลือก **Unified Fishery Forecast & Ocean Pulse v4.1** → กด **Run workflow** → เลือกโหมด `full` (หรือ `daily-pulse` เพื่ออัปเดตข่าว/คลื่นลมไว)
3. **ตั้งค่าแจ้งเตือนอัตโนมัติ (Settings → Secrets and variables → Actions):**
   * `NOTIFY_WEBHOOK_URL`: ลิงก์ Webhook ของ Discord / Make.com / Telegram หรือ `https://api.line.me/v2/bot/message/push`
   * `LINE_CHANNEL_TOKEN` และ `LINE_USER_ID`: *(กรณีใช้ LINE Messaging API โดยตรง)*
   * `TELEGRAM_CHAT_ID`: *(กรณีใช้ Telegram)*
