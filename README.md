# reset-ld — รีเซ็ต Guest บน LDPlayer9

โปรแกรมหน้าต่าง (PySide6) สำหรับ **รีเซ็ต guest ของเกมบน LDPlayer9** ทีละ instance
สั่งงานผ่าน `ldconsole.exe` ทั้งหมด

เป้าหมาย: ทำให้เกมออก **guest account ใหม่** (ไม่ชนกับ instance อื่น / ไม่ติดบัญชีเดิม)

---

## มี 2 โหมด — เลือกให้ตรงกับเกม

### โหมด 1 · เปลี่ยน identity (ไม่ต้อง root)
สุ่ม **ตัวตนของเครื่อง** ใหม่: IMEI, IMSI, SIM serial, MAC, รุ่น/ยี่ห้อ, เบอร์โทร
(เลือกเปิด-ปิดแต่ละอย่างได้) มี option `pm clear` ล้างข้อมูลแอปด้วย

- ✅ เหมาะกับเกมที่ดู **ลายนิ้วมือเครื่อง** (device fingerprint)
- ⚠️ **ไม่ได้ผลกับบางเกม** (เช่น TSOC) เพราะเกมพวกนั้นผูก guest กับ id ที่ซ่อนในข้อมูลแอป ไม่ใช่ IMEI

### โหมด 2 · ล้าง guest — ลบ cache (ต้อง root) ⭐ สำหรับ TSOC
เปิด root ชั่วคราว → **ลบไฟล์ที่เก็บ id ของ guest** → ปิด root → รีสตาร์ท
เกมจะสร้าง device id + guest ใหม่ตอน login ครั้งถัดไป

- ✅ เหมาะกับ **TSOC (`com.playpark.tsoc`)** และเกมที่ใช้ QuickGame SDK
- ✅ **ไม่ต้อง `pm clear`** → ไม่ต้องโหลด data เกมใหม่
- 🔒 โปรแกรมเปิด/ปิด root ให้เอง และ **ปิด root เสมอ** ก่อนเปิดเกม (เพราะเกมแบน root)

> **เลือกไม่ถูก?** ถ้าเล่น TSOC ใช้ **โหมด 2**

---

## วิธีใช้

1. เปิดโปรแกรม (`reset-ld.exe` หรือ `python -m reset_ld`)
2. **ติ๊ก instance** ที่จะ reset — ติ๊กได้หลายตัว หรือกด **เลือกทั้งหมด**
   (กด **Refresh** ถ้าไม่เห็น · โปรแกรมจำตัวที่ติ๊กไว้ให้ครั้งหน้า)
3. เลือก **โหมด**
   - โหมด 1: ติ๊กฟิลด์ที่อยากสุ่ม
   - โหมด 2: ใส่ **package** ของเกม (ค่าเริ่มต้น `com.playpark.tsoc`)
4. กด **RESET GUEST** ครั้งเดียว → ยืนยัน → โปรแกรมทำ **ทีละ instance ตามลำดับ** ดูความคืบหน้าใน log
   - ตัวไหนพลาด จะข้ามไปทำตัวถัดไป แล้วสรุปท้าย log ว่าตัวไหนสำเร็จ/ล้มเหลว
   - กด **หยุด** = หยุดหลังจากตัวที่กำลังทำอยู่เสร็จ (ไม่ตัดกลางคัน เพื่อไม่ให้ค้าง root เปิดไว้)
   - ✅ **ปิด instance หลังทำเสร็จ** (ติ๊กไว้เป็นค่าเริ่มต้น) = ทำเสร็จตัวไหนปิดตัวนั้นก่อนเริ่มตัวถัดไป
     → มี emulator เปิดอยู่ **ทีละตัวเท่านั้น** ไม่กิน RAM (ตัวที่พลาดก็ถูกปิด + ปิด root ให้ด้วย)
5. **เปิด instance + เกม → login แบบ guest ใหม่** ได้เลย (ทุก instance ที่ reset)

> ขั้น 1–4 โปรแกรมทำให้หมด เหลือแค่ขั้น 5 ที่ต้องกด login เองในเกม
> (guest ใหม่ถูกสร้างตอน login จริง โปรแกรมกดแทนในเกมไม่ได้)

---

## ข้อกำหนดก่อนใช้

- **LDPlayer9** ติดตั้งอยู่ (โปรแกรมหา `ldconsole.exe` ให้อัตโนมัติ หรือตั้งเองใน **ตั้งค่า**)
- **ADB debugging** — โปรแกรม **เปิดให้เองอัตโนมัติ** ทุก instance ก่อน reset
  (ถ้าปิดอยู่ adb จะมองไม่เห็น instance → reset ไม่ผ่าน) ·
  ถ้าเปิดเองไม่ได้: LDPlayer → ตั้งค่า instance → อื่นๆ → ADB debugging → เปิดการเชื่อมต่อในเครื่อง
- **โหมด 2 เท่านั้น:** เปิด root ให้ instance นั้นได้
  (LDPlayer → ตั้งค่า instance → เปิด "root") — โปรแกรมจะ toggle on/off ให้เอง
- ตั้งค่าถูกเก็บที่ `%APPDATA%\reset-ld\config.json`

---

## ตั้งค่า (ปุ่ม "ตั้งค่า")

| หัวข้อ | ความหมาย |
|--------|----------|
| `ldconsole.exe` | path ของ LDPlayer (auto-detect ได้) |
| รอ boot นานสุด | เวลารอเครื่องบูตเสร็จ (วินาที) |
| ไฟล์ที่ลบ (โหมดล้าง guest) | รายการไฟล์ที่โหมด 2 จะลบ — 1 path ต่อบรรทัด ใช้ `{pkg}` แทนชื่อ package |

ไฟล์เริ่มต้นที่ลบ (ชุด TSOC / QuickGame SDK):

```
/data/data/{pkg}/shared_prefs/qk_sdk.xml          ← device id ของ SDK
/data/data/{pkg}/shared_prefs/qg_Users.xml        ← บัญชีที่จำไว้
/data/data/{pkg}/shared_prefs/gs_common_prefs.xml ← session / auto-login
/sdcard/Android/data/{pkg}/files/Setting.txt      ← credential auto-login
```

---

## ทำไม TSOC ต้องใช้โหมด root (เบื้องหลัง)

ทดสอบจริงแล้ว: TSOC ผูก guest กับ **`qk_sdk_device_id`** ที่ QuickGame SDK
สุ่มครั้งเดียวแล้ว cache ไว้ใน `shared_prefs` (ไม่ใช่ IMEI/รุ่น) พอ clone instance มา
ค่านี้เลยเหมือนกัน → ทุก instance login เป็น **บัญชีเดียวกัน** → ชนกัน

- เปลี่ยน IMEI/รุ่น (โหมด 1) → **ไม่ช่วย** เพราะเกมไม่ได้ดูค่าพวกนั้น
- `android_id` (SSAID) ของ Android 8+ อยู่ใน data partition **แก้ไม่ได้ถ้าไม่ root**
- ลบไฟล์ cache (โหมด 2) → แอป gen `qk_sdk_device_id` ใหม่ → **guest ใหม่** ✅

> พิสูจน์: 2 instance ที่เป็น clone มี account เดียวกัน `20164270@quick`
> หลังลบ cache ตัวหนึ่ง → ได้ account ใหม่ `20192224@quick` ไม่ชนแล้ว

---

## สำหรับนักพัฒนา

```bash
pip install -r requirements-dev.txt
python -m reset_ld        # รันจาก source
python -m pytest          # รัน test (33 ตัว)
./build.ps1               # build เป็น dist/reset-ld.exe (ดับเบิลคลิกรันได้)
```

โครงสร้าง: `identity.py` (สุ่มค่า) · `ldconsole.py` (คุม ldconsole) ·
`reset.py` (flow ทั้งสองโหมด) · `config.py` (ตั้งค่า) · `ui/` (หน้าต่าง PySide6)
ทุกส่วนแยก logic ออกจาก Qt เพื่อเทสต์ได้
