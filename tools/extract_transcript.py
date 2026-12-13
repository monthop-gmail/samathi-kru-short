#!/usr/bin/env python3
"""แยกถอดเทปหลักสูตรครูสมาธิ (PDF) เป็นไฟล์ข้อความรายบทเรียน

    python3 tools/extract_transcript.py [source/ครูสมาธิ_ถอดเทป_all_new.pdf]

ผลลัพธ์ → transcript/NNN.md (บทละไฟล์) และ transcript/index.md (สารบัญ: หัวข้อ ความยาว หน้า PDF)

ต้นฉบับใช้ฉบับ _all_new (export จาก Word) เพราะฉบับ _all เก่ามีวรรณยุกต์เป็นตัวควบคุม (\\x17, \\x1e)
ข้อความที่ PyMuPDF ดึงได้มีสระอำแตก เช่น "ท า" "น ้า" → แก้ใน normalize()
บทเรียนในต้นฉบับคั่นด้วยแถว ##### ; ต้องมี PyMuPDF (import fitz)
"""
import os, re, sys
import fitz

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "source", "ครูสมาธิ_ถอดเทป_all_new.pdf")
OUT = os.path.join(ROOT, "transcript")
SEP = re.compile(r"^\s*#{5,}\s*$")

def normalize(t):
    # สระอำแตกเป็น พยัญชนะ + (วรรณยุกต์) + ช่องว่าง + (วรรณยุกต์) + า  เช่น "ท า" "น ้า" "ต ่า"
    # คำไทยไม่ขึ้นต้นด้วย "า" จึงแทนได้ทุกที่
    t = re.sub(r"([ก-ฮ])([่-๋]?) ([่-๋]?)า", lambda m: m.group(1) + (m.group(2) or m.group(3)) + "ำ", t)
    t = t.replace(" ", " ")
    return t

def paragraphs(lines):
    """รวมบรรทัดที่ PDF ตัดกลางย่อหน้า: บรรทัดว่างคือจบย่อหน้า, บรรทัดผู้พูด (หลวงพ่อ : …) ขึ้นย่อหน้าใหม่"""
    out, cur = [], []
    for ln in lines:
        s = ln.strip()
        if not s:
            if cur: out.append(" ".join(cur)); cur = []
            continue
        if re.match(r"^(หลวงพ่อ|นักศึกษา|พระเลขาฯ?|ผู้ถาม|ถาม|ตอบ)\s*:", s) and cur:
            out.append(" ".join(cur)); cur = []
        cur.append(s)
    if cur: out.append(" ".join(cur))
    fix = []
    for p in out:
        p = re.sub(r"[ \t]{2,}", "  ", p)  # คงช่องว่างคู่ไว้ เป็นจุดหยุดประโยคของคนถอดเทป
        p = re.sub(r"^(หลวงพ่อ|นักศึกษา|พระเลขาฯ?|ผู้ถาม)\s*:\s*", r"**\1:** ", p)
        fix.append(p)
    return fix

def main():
    doc = fitz.open(SRC)
    lines, page_of = [], []
    for i, pg in enumerate(doc, 1):
        pl = normalize(pg.get_text()).split("\n")
        while pl and not pl[0].strip(): pl.pop(0)  # บรรทัดว่างต้นหน้า ไม่ใช่การจบย่อหน้า
        for ln in pl:
            lines.append(ln); page_of.append(i)
    sections, cur, start = [], [], 1
    for ln, pg in zip(lines, page_of):
        if SEP.match(ln):
            if any(l.strip() for l in cur): sections.append((start, pg, cur))
            cur, start = [], pg
        else:
            if not cur: start = pg
            cur.append(ln)
    if any(l.strip() for l in cur): sections.append((start, page_of[-1], cur))

    os.makedirs(OUT, exist_ok=True)
    for f in os.listdir(OUT):
        if re.fullmatch(r"\d{3}\.md", f): os.remove(os.path.join(OUT, f))
    idx = ["# สารบัญถอดเทปหลักสูตรครูสมาธิ", "",
           f"สร้างโดย `tools/extract_transcript.py` จาก `{os.path.relpath(SRC, ROOT)}` ห้ามแก้ด้วยมือ", "",
           "| ไฟล์ | รหัส | หัวข้อ | ตัวอักษร | หน้า PDF |", "|---|---|---|---|---|"]
    for n, (p0, p1, body) in enumerate(sections, 1):
        raw = [l for l in body if l.strip()]
        head = raw[0].strip() if raw and len(raw[0].strip()) < 80 else ""
        if head: body = body[body.index(raw[0]) + 1:]
        paras = [""] + paragraphs(body) if head else paragraphs(body)
        head = re.sub(r"\s{2,}", " ", head)
        m = re.match(r"^([0-9๐-๙]+(?:\.[0-9๐-๙]+)+)\s+(.*)$", head)
        code, title = (m.group(1), m.group(2).strip()) if m else ("", head or "(ไม่มีหัวข้อ)")
        bodyp = paras[1:] if head else paras
        text = "\n\n".join(bodyp)
        name = f"{n:03d}.md"
        with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
            f.write(f"# {title}\n\n")
            f.write(f"<!-- ถอดเทปครูสมาธิ บทที่ {n} · รหัส {code or '-'} · PDF หน้า {p0}–{p1} -->\n\n{text}\n")
        idx.append(f"| [{name}]({name}) | {code} | {title} | {len(text):,} | {p0}–{p1} |")
    with open(os.path.join(OUT, "index.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(idx) + "\n")
    print(f"{len(sections)} บท → {os.path.relpath(OUT, ROOT)}/")

if __name__ == "__main__":
    main()
