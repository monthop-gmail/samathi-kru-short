#!/usr/bin/env python3
"""ประกอบคลิปสั้นแนวตั้ง 1080×1920 จาก episodes/<ตอน>/shots.json

    python3 tools/build_short.py PILOT01 --fonts .work/fonts [--audio เทป.wav] [--tts-voice th-TH-NiwatNeural]

shots.json ต้องมี:
  beats: [{"id": "S01", "say": "ข้อความที่พูด", "sub": "ซับ (ถ้าต่างจาก say)", "emph": ["คำเน้น"], "bridge": true?}, …]
  hook:  ข้อความพาดหัว 3–4 วินาทีแรก (ขึ้นบรรทัดด้วย \\n)
ภาพต่อฉาก: vid/<id>.webm|mp4 (จาก comfy_gen.py i2v) ถ้าไม่มีใช้ img/<id>.png แบบซูมช้า

เสียง:
  ไม่ใส่ --audio → เสียงสังเคราะห์ชั่วคราว (edge-tts) พร้อมป้าย "เสียงชั่วคราว" บนจอ
  --audio + beats[].start/end (วินาทีในไฟล์เทป) → ตัดเสียงจริงจากเทปตามช่วง (ยังไม่ทำ: รอเทป)
ผลลัพธ์ → episodes/<ตอน>/out/<ตอน>_<name>.mp4 ; ไฟล์ทำงานอยู่ใน out/_work/
ต้องมี ffmpeg/ffprobe และ edge-tts
"""
import argparse, asyncio, hashlib, json, math, os, re, struct, subprocess, sys, wave

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
W, H, FPS, SR = 1080, 1920, 30, 24000
GAP, BRIDGE_GAP = 0.45, 1.2

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("ep"); ap.add_argument("--fonts", required=True); ap.add_argument("--name", default="temp_voice")
ap.add_argument("--tts-voice", default="th-TH-NiwatNeural"); ap.add_argument("--rate", default="-10%"); ap.add_argument("--pitch", default="-6Hz")
ap.add_argument("--audio", default=None)
A = ap.parse_args()
A.fonts = os.path.abspath(A.fonts)

def ep_dir(ep):
    base = os.path.join(ROOT, "episodes")
    if os.path.isdir(os.path.join(base, ep)): return os.path.join(base, ep)
    hit = [d for d in sorted(os.listdir(base)) if d.startswith(ep)]
    if len(hit) == 1: return os.path.join(base, hit[0])
    sys.exit(f"ไม่พบตอน {ep}")
ED = ep_dir(A.ep); EPN = os.path.basename(ED).split("_")[0]
SH = json.load(open(os.path.join(ED, "shots.json"), encoding="utf-8"))
OUT = os.path.join(ED, "out"); WORK = os.path.join(OUT, "_work"); os.makedirs(WORK, exist_ok=True)

def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode: sys.exit(f"คำสั่งล้มเหลว: {' '.join(cmd[:6])}…\n{r.stderr[-1500:]}")
    return r.stdout

def probe(p):
    return float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p]).strip() or 0)

# ------------------------------------------------------------------ เสียง
async def tts(text, out):
    import edge_tts
    tmp = out + ".mp3"
    await edge_tts.Communicate(text, A.tts_voice, rate=A.rate, pitch=A.pitch).save(tmp)
    run(["ffmpeg", "-y", "-i", tmp, "-ar", str(SR), "-ac", "1", out]); os.remove(tmp)

def read_pcm(p):
    with wave.open(p) as w: return w.readframes(w.getnframes())

def silence(sec): return b"\x00\x00" * int(sec * SR)

def bell(sec=4.0):
    """เสียงระฆังสังเคราะห์: ฮาร์มอนิกไม่ลงตัวแบบระฆังโลหะ ค่อย ๆ จางหาย"""
    parts = [(220, 1.0, 1.2), (440 * 1.19, 0.5, 1.8), (220 * 2.76, 0.35, 2.6), (220 * 5.4, 0.15, 4.0)]
    out = bytearray()
    for i in range(int(sec * SR)):
        t = i / SR
        v = sum(a * math.exp(-t * d) * math.sin(2 * math.pi * f * t) for f, a, d in parts)
        out += struct.pack("<h", int(max(-1, min(1, v * 0.45)) * 32767))
    return bytes(out)

def write_wav(p, pcm):
    with wave.open(p, "wb") as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm)

async def narration():
    beats = SH["beats"]; pcm = silence(0.6); spans = []
    for i, b in enumerate(beats):
        key = hashlib.sha1(repr((b["say"], A.tts_voice, A.rate, A.pitch)).encode()).hexdigest()[:12]
        wav = os.path.join(WORK, f"tts_{key}.wav")
        if not os.path.exists(wav): await tts(b["say"].replace("…", " … "), wav)
        gap = BRIDGE_GAP if (i + 1 < len(beats) and beats[i + 1].get("bridge")) or b.get("bridge") else GAP
        if b.get("bridge"): pcm += silence(0.3)
        s = len(pcm) / 2 / SR; pcm += read_pcm(wav); e = len(pcm) / 2 / SR
        spans.append((s, e)); pcm += silence(gap)
    bell_at = len(pcm) / 2 / SR - 0.4
    pcm += bell(4.5)
    p = os.path.join(WORK, "voice.wav"); write_wav(p, pcm)
    return p, spans, bell_at, len(pcm) / 2 / SR

# ------------------------------------------------------------------ ภาพ
def media(sid):
    for d, exts in (("vid", ("webm", "mp4")), ("img", ("png", "jpg"))):
        for x in exts:
            p = os.path.join(ED, d, f"{sid}.{x}")
            if os.path.exists(p): return p
    sys.exit(f"ไม่มีภาพหรือวิดีโอของ {sid} ใน vid/ หรือ img/")

def render_shot(src, out, sec, fade_out=False):
    frames = max(int(round(sec * FPS)), 2)
    vf = []
    if src.endswith((".webm", ".mp4")):
        slow = min(max(sec / (probe(src) or sec), 1.0), 1.6)
        vf += [f"setpts={slow:.4f}*PTS", f"fps={FPS}",
               f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H}",
               f"tpad=stop_mode=clone:stop_duration={sec:.2f}"]
        inp = ["-i", src]
    else:
        vf += [f"scale={W*2}:{H*2}:force_original_aspect_ratio=increase,crop={W*2}:{H*2}",
               f"zoompan=z='1.0+0.08*on/{frames}':x='(iw-iw/zoom)/2':y='(ih-ih/zoom)/2':d={frames}:s={W}x{H}:fps={FPS}"]
        inp = ["-loop", "1", "-i", src]
    if fade_out: vf.append(f"fade=t=out:st={max(sec - 2.5, 0):.2f}:d=2.5")
    vf.append("format=yuv420p")
    run(["ffmpeg", "-y", *inp, "-an", "-vf", ",".join(vf), "-frames:v", str(frames), "-r", str(FPS),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", out])

# ------------------------------------------------------------------ ซับ
def ts(t): return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"

def chunk(text, maxlen=24):
    words, lines, cur = re.split(r"(\s+)", text), [], ""
    for w in words:
        if len(cur) + len(w) > maxlen and cur.strip(): lines.append(cur.strip()); cur = ""
        cur += w
    if cur.strip(): lines.append(cur.strip())
    return lines

def write_ass(path, spans, total, temp):
    hl = "{\\c&H4FD7FF&}"  # สีทองอ่อน (BGR) สำหรับคำเน้น
    L = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "WrapStyle: 2", "", "[V4+ Styles]",
         "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
         # ซับกลางจอค่อนล่าง (เหนือโซนแคปชันของแพลตฟอร์ม) เว้นขอบขวาให้ปุ่มแอป
         "Style: Sub,Sarabun SemiBold,64,&H00FFFFFF,&H000000FF,&H00101010,&H78000000,0,0,0,0,100,100,0,0,1,4,2,2,90,150,560,1",
         "Style: Hook,Sarabun Bold,88,&H00FFFFFF,&H000000FF,&H00101010,&H64000000,1,0,0,0,100,100,1,0,1,5,3,8,90,150,330,1",
         "Style: Tag,Sarabun SemiBold,34,&H30FFFFFF,&H000000FF,&H00000000,&H90000000,0,0,0,0,100,100,0,0,3,10,0,8,90,150,150,1",
         "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    if temp:
        L.append(f"Dialogue: 3,{ts(0)},{ts(total)},Tag,,0,0,0,,เสียงชั่วคราว (สังเคราะห์) · รอเทปจริงจากสถาบันฯ")
    if SH.get("hook"):
        L.append(f"Dialogue: 2,{ts(0.2)},{ts(min(4.2, spans[0][1] + 0.5))},Hook,,0,0,0,,{{\\fad(300,400)}}" + SH["hook"].replace("\n", "\\N"))
    for b, (s, e) in zip(SH["beats"], spans):
        parts = chunk(b.get("sub", b["say"]).replace("…", "… "))
        pairs = [parts[i:i + 2] for i in range(0, len(parts), 2)]  # ทีละ 1–2 บรรทัด
        n = sum(len("".join(p)) for p in pairs) or 1; t = s
        for p in pairs:
            d = (e - s) * len("".join(p)) / n
            txt = "\\N".join(p)
            for w in b.get("emph", []): txt = txt.replace(w, f"{hl}{w}{{\\c&HFFFFFF&}}")
            L.append(f"Dialogue: 0,{ts(t)},{ts(t + d)},Sub,,0,0,0,,{txt}"); t += d
    open(path, "w", encoding="utf-8").write("\n".join(L) + "\n")

# ------------------------------------------------------------------ ประกอบ
async def main():
    if A.audio: sys.exit("ยังไม่รองรับ --audio (รอเทปจริงแล้วจะเพิ่ม start/end ต่อ beat)")
    voice, spans, bell_at, total = await narration()
    print(f"เสียง {total:.1f} วินาที, {len(spans)} ช่วง", flush=True)
    clips = []
    for i, (b, (s, e)) in enumerate(zip(SH["beats"], spans)):
        start = 0 if i == 0 else s - (GAP / 2)
        end = total if i == len(spans) - 1 else spans[i + 1][0] - (GAP / 2)
        sec = round(end - start, 3); src = media(b["id"])
        sig = hashlib.sha1(repr((src, os.path.getmtime(src), sec, b.get("bridge"))).encode()).hexdigest()[:12]
        out = os.path.join(WORK, f"shot_{sig}.mp4")
        if not os.path.exists(out): render_shot(src, out, sec, fade_out=bool(b.get("bridge")))
        clips.append(out)
    lst = os.path.join(WORK, "list.txt")
    open(lst, "w").write("".join(f"file '{os.path.basename(c)}'\n" for c in clips))
    video = os.path.join(WORK, "video.mp4")
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", video])
    ass = os.path.join(WORK, "subs.ass"); write_ass(ass, spans, total, temp=not A.audio)
    final = os.path.join(OUT, f"{EPN}_{A.name}.mp4")
    # เสียง: loudnorm ราว −14 LUFS ตามสเปกแพลตฟอร์ม
    run(["ffmpeg", "-y", "-i", video, "-i", voice, "-filter_complex",
         f"[0:v]ass={os.path.basename(ass)}:fontsdir={A.fonts}[v];[1:a]aformat=channel_layouts=mono,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000,aformat=channel_layouts=stereo[a]",
         "-map", "[v]", "-map", "[a]", "-shortest", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
         "-pix_fmt", "yuv420p", "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", final + ".part.mp4"])
    os.replace(final + ".part.mp4", final)
    print(f"✓ {os.path.relpath(final, ROOT)} ({probe(final):.1f} วินาที)")

os.chdir(WORK)
asyncio.run(main())
