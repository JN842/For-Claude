# ข้อมูล spread รายวัน (17 ธ.ค. 2021 – 17 ธ.ค. 2026) — ชุดข้อมูลแทน (proxy) จากแหล่งฟรี

ข้อสำคัญ: Singapore GRM, crack ของสิงคโปร์ (Gasoil 10ppm / Mogas 92 เทียบ Dubai) และราคา HDPE / PP / PX / Naphtha CFR Asia
เป็นข้อมูลที่ Platts, Argus และ ICIS ขายแบบสมัครสมาชิก ไม่มีแหล่งฟรีให้ข้อมูลรายวันย้อนหลังหลายปี
ไฟล์ชุดนี้จึงใช้ **ข้อมูลแทนที่เปิดให้ใช้ฟรี** ทิศทางมักไปทางเดียวกับตัวจริง แต่ **ระดับราคาต่างกัน** อย่านำไปใช้แทนตัวเลขของ Platts โดยตรง

## refining_cracks_daily_proxy.csv  (USD/bbl, ที่มา: U.S. EIA spot prices)
- `brent_usd_bbl` ราคา Brent spot
- ราคาน้ำมันสำเร็จรูป spot (แปลงจาก $/gal × 42): gasoline ของ USGC และ NYH, ULSD (ดีเซล) ของ USGC และ NYH, Jet ของ USGC
- `*_crack_vs_brent` = ราคาน้ำมันสำเร็จรูป − Brent
- `usgc_321_crack_vs_brent` = (2×gasoline + 1×ULSD)/3 − Brent ใช้เป็นตัวแทนค่าการกลั่นอย่างง่าย
- ข้อมูลล่าสุดของ EIA อยู่ที่ 15 ธ.ค. 2026

## petchem_spreads_daily_proxy_china.csv  (ราคาปิดของสัญญาฟิวเจอร์สจีนที่เป็นสัญญาหลัก, ที่มา: Sina Finance)
- `dce_pp_cny_t` PP ตลาด Dalian, `dce_lldpe_cny_t` LLDPE ตลาด Dalian (ไม่มีสัญญา HDPE ซื้อขาย ใช้ LLDPE แทนกลุ่ม PE)
- `czce_px_cny_t` PX ตลาด Zhengzhou (เริ่มซื้อขาย 15 ก.ย. 2023 ช่วงก่อนหน้านั้นจึงว่าง)
- `ine_sc_crude_cny_bbl` น้ำมันดิบ INE Shanghai → `_cny_t` คูณ 7.33 bbl/t
- `*_minus_crude_cny_t / _usd_t` = ราคาผลิตภัณฑ์ − น้ำมันดิบ ใช้ **น้ำมันดิบแทน naphtha** เพราะไม่มีข้อมูล naphtha รายวันที่ฟรี
  spread เหล่านี้จึงสูงกว่า spread เทียบ naphtha จริงอยู่ราว 50–100 $/t
- `usdcny` อัตราแลกเปลี่ยนจาก Yahoo Finance
- ข้อควรระวัง: สัญญาต่อเนื่อง (continuous) อาจกระโดดในวันที่เปลี่ยนสัญญาหลัก และแถวของวันล่าสุดอาจเป็นราคาเบื้องต้น

สร้างไฟล์ใหม่ได้ด้วย `build_spreads.py`
