# samathi-kru-short

ระบบผลิตคลิปสั้นแนวตั้ง (9:16, ≤ 60 วินาที) จากถอดเทปคำสอนสมาธิ ตามโมเดล "1+5 นาที":
ฟังเรื่องเล่าสั้น แล้วทำสมาธิ 5 นาทีต่อใน PWA

repo นี้เก็บเฉพาะระบบ (กฎการทำงาน เครื่องมือ) เนื้อหาคำสอนเก็บใน repo ส่วนตัวแยกต่างหาก ดู `CLAUDE.md`

```
python3 tools/extract_transcript.py     # PDF ถอดเทป → transcript/NNN.md (ต้องมี PyMuPDF)
tools/content-git.sh status             # git ของ repo เนื้อหา
```
