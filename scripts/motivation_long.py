"""تحفيز سينمائي طويل (6 ساعات) بنفس أسلوب «ملوك الحديد» و«روح المحارب» — بدون موسيقى.

    python scripts/motivation_long.py --part 3      # ينتج الجزء 3 من 12 (كل جزء 30 دقيقة = 3 فصول)
    python scripts/motivation_long.py --thumb       # الصورة المصغرة + العنوان والوصف

كل فصل له موضوع مختلف (36 موضوعاً)، وجمله يكتبها Gemini حتى لا يتكرر الكلام طوال 6 ساعات.
الصورة 1280x720 بمعدل بت محدود حتى يبقى الملف الكامل أقل من 2GB (حد إصدارات GitHub).
"""
import argparse, json, os, random, re, subprocess, sys, wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import motivation_video as mv                                     # noqa: E402

OUT = mv.REPO / "out" / "long"
W, H, FPS, SR = 1280, 720, 24, mv.SR
PART_S, PARTS, CH_PER_PART = int(os.environ.get("LONG_PART_S", 1800)), 12, 3
PAUSE = 1.2

THEMES = [
    "الانضباط أهم من الحماس", "البداية من الصفر", "الصبر على النتائج", "الألم مؤقت والفخر دائم",
    "لا أعذار", "المنافسة مع نفسك فقط", "النهوض بعد السقوط", "قوة العادة اليومية",
    "التدريب في الظلام لتلمع في النور", "الجسد أمانة", "العقل يستسلم قبل الجسد", "التكرار الأخير",
    "الاستيقاظ المبكر", "الوحدة في طريق النجاح", "اترك منطقة الراحة", "الثقة تُبنى بالفعل",
    "من يسخرون منك اليوم", "الفشل معلّم", "الجوع للنجاح", "روح المحارب",
    "الحديد لا يكذب", "التغذية والانضباط في الأكل", "النوم والاستشفاء جزء من القوة", "الاستمرار عندما يتوقف الجميع",
    "صناعة نسخة أقوى منك", "التركيز على الهدف", "الشكر على نعمة الصحة", "الصمت والعمل",
    "التحدي الحقيقي في رأسك", "كل يوم واحد بالمئة", "القوة ليست في العضلات فقط", "لا تنتظر الظروف المثالية",
    "الالتزام عندما لا يراك أحد", "لماذا بدأت", "رسالة إلى نفسك بعد سنة", "العرش ينتظرك",
]
LOOKS = [
    dict(name="royalty", voice="ar-SA-HamedNeural", rate="-6%", pitch="-8Hz", accent=(235, 235, 240),
         grade=mv.PRESETS["royalty"]["grade"], queries=mv.PRESETS["royalty"]["queries"]),
    dict(name="warrior", voice="ar-EG-ShakirNeural", rate="-4%", pitch="-10Hz", accent=(255, 214, 120),
         grade=mv.PRESETS["warrior"]["grade"], queries=mv.PRESETS["warrior"]["queries"]),
]
EXTRA_Q = ["gym workout cinematic", "athlete training slow motion", "man boxing bag", "kettlebell workout",
           "battle ropes workout", "man jumping rope", "calisthenics park", "sprinting track", "squat barbell gym",
           "man stretching sunrise", "rowing machine gym", "man running city night", "push ups gym floor"]


# ---------------- الكلام (Gemini) ----------------
def lines_for(theme, n=170):
    try:
        import ai
        prompt = (f"اكتب {n} جملة لخطبة تحفيزية رياضية طويلة بالعربية الفصحى البسيطة عن موضوع: «{theme}».\n"
                  "- كل جملة قصيرة (من 3 إلى 12 كلمة)، بأسلوب خطابي عميق مثل فيديوهات تحفيز الجيم.\n"
                  "- الجمل متسلسلة كأنها خطاب واحد له بداية وتصاعد ونهاية قوية.\n"
                  "- خاطب المستمع مباشرة (أنت). لا تكرر الجمل.\n"
                  "- لا تقتبس آيات ولا أحاديث، ولا تذكر أسماء أشخاص حقيقيين أو علامات تجارية، ولا موسيقى.\n"
                  'أعد JSON فقط بالشكل: {"lines": ["...", "..."]}')
        r = ai.ask({"contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"responseMimeType": "application/json", "temperature": 0.9}})
        txt = r["candidates"][0]["content"]["parts"][0]["text"]
        out = [re.sub(r"\s+", " ", l).strip() for l in json.loads(txt)["lines"] if isinstance(l, str)]
        out = [l for l in out if 2 <= len(l.split()) <= 18]
        if len(out) >= 40:
            return out
        print("  ! Gemini أعاد جملاً قليلة:", len(out))
    except Exception as e:                                         # noqa: BLE001
        print("  ! Gemini:", str(e)[:150])
    if os.environ.get("REQUIRE_AI") == "1":
        raise SystemExit("تعذّر توليد الكلام من Gemini")
    pool = mv.PRESETS["royalty"]["lines"] + mv.PRESETS["warrior"]["lines"]
    return random.Random(theme).sample(pool, len(pool))


# ---------------- الرسم ----------------
def wrap(s, size):
    d = ImageDraw.Draw(Image.new("L", (1, 1)))
    if d.textlength(s, font=mv.font("Cairo-Black.ttf", size), **mv._rtl(s)) <= 1650:
        return [s]
    w = s.split(); k = len(w) // 2
    return [" ".join(w[:k]), " ".join(w[k:])]


def overlay(path, line=None, title=None, sub=None, accent=(255, 255, 255)):
    im = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    if title:
        mv.glow_text(im, (960, 440), title, mv.fit(title, 1700, 190), (255, 255, 255), glow=26)
        mv.glow_text(im, (960, 640), sub, 70, accent, glow=14)
    else:
        rows = wrap(line, 92)
        for i, r in enumerate(rows):
            y = 880 - (len(rows) - 1 - i) * 115
            mv.glow_text(im, (960, y), r, mv.fit(r, 1700, 92), (255, 255, 255), glow=14, glow_a=120)
    ImageDraw.Draw(im).text((40, 30), mv.BRAND.upper(), font=mv.font("Anton-Regular.ttf", 38), fill=(255, 255, 255, 150))
    im.resize((W, H), Image.LANCZOS).save(path)


ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "27", "-maxrate", "480k", "-bufsize", "960k",
       "-pix_fmt", "yuv420p", "-r", str(FPS), "-g", str(FPS * 2), "-keyint_min", str(FPS * 2), "-sc_threshold", "0", "-an"]


def scene(clip, png, dur, grade, out, k, rng):
    zoom = 1.06 + 0.04 * (k % 2)
    sw, sh = int(W * zoom) // 2 * 2, int(H * zoom) // 2 * 2
    dx = "(iw-ow)*t/%.2f" % dur if k % 3 else "(iw-ow)*(1-t/%.2f)" % dur
    vf = (f"[0:v]scale={sw}:{sh}:force_original_aspect_ratio=increase,crop={sw}:{sh},"
          f"crop={W}:{H}:x='{dx}':y=(ih-oh)/2,setsar=1,fps={FPS},{grade},"
          f"fade=t=in:st=0:d=0.3[b];[b][1:v]overlay=0:0:format=auto,format=yuv420p[v]")
    ss = f"{rng.uniform(0, 6):.2f}"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-stream_loop", "-1", "-ss", ss, "-i", str(clip),
                    "-loop", "1", "-i", str(png), "-filter_complex", vf, "-map", "[v]",
                    "-t", f"{dur:.3f}", *ENC, str(out)], check=True)


# ---------------- جزء واحد (30 دقيقة) ----------------
def build_part(p):
    rng = random.Random(9000 + p)
    look = LOOKS[p % 2]
    work = OUT / f"_part{p}"; cache = work / "tts"; cache.mkdir(parents=True, exist_ok=True)
    P = dict(look)
    q = look["queries"] + EXTRA_Q
    rng.shuffle(q)
    clips = mv.get_clips(dict(queries=q), 45, work / "clips")

    # الجدول الزمني: لكل فصل بطاقة عنوان ثم الجمل حتى يكتمل 10 دقائق
    items, t = [], 0.0
    ch_len = PART_S / CH_PER_PART
    for c in range(CH_PER_PART):
        idx = (p - 1) * CH_PER_PART + c
        theme = THEMES[idx % len(THEMES)]
        print(f"== الفصل {idx + 1}: {theme}")
        items.append(dict(kind="title", title=theme, sub=f"الفصل {idx + 1} من {PARTS * CH_PER_PART}", dur=7.0, v=None))
        t_ch = 7.0
        lines = lines_for(theme)
        for line in (lines * 3):                                   # نادراً: إن قصرت الجمل نعيدها بدل تجميد الصورة
            v = mv.speak(line, P, cache)
            d = len(v) / SR + PAUSE
            if t_ch + d > ch_len - 2:
                break
            items.append(dict(kind="line", line=line, dur=d, v=v)); t_ch += d
        items[-1]["dur"] += ch_len - t_ch                          # يكمّل الفصل إلى 10 دقائق بالضبط
        t += ch_len

    # الصوت
    track = np.zeros(int(SR * PART_S) + SR, np.float32)
    t = 0.0
    for it in items:
        if it["v"] is not None:
            v = mv.echo(it["v"]); i = int((t + 0.2) * SR); track[i:i + len(v)] += v[:len(track) - i]
        t += it["dur"]
    track = track[:int(SR * PART_S)]
    track += mv.wind(len(track), p)
    track /= max(1.0, np.abs(track).max() / 0.95)
    wav = work / "audio.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.repeat(track[:, None], 2, 1) * 32767).astype("<i2").tobytes())

    # الصورة
    segs = []
    for k, it in enumerate(items):
        png = work / f"o{k:04d}.png"
        if it["kind"] == "title":
            overlay(png, title=it["title"], sub=it["sub"], accent=look["accent"])
        else:
            overlay(png, line=it["line"])
        seg = work / f"s{k:04d}.mp4"
        scene(rng.choice(clips), png, it["dur"], look["grade"], seg, k, rng)
        png.unlink(); segs.append(seg)
        if k % 25 == 0:
            print(f"  مشهد {k + 1}/{len(items)}")
    lst = work / "list.txt"
    lst.write_text("".join(f"file '{s.resolve()}'\n" for s in segs))
    out = OUT / f"part_{p:02d}.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(wav),
                    "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "80k", "-ar", str(SR),
                    "-t", str(PART_S), str(out)], check=True)
    print(f"✓ {out.name}: {out.stat().st_size / 1e6:.0f} MB")


def thumb():
    OUT.mkdir(parents=True, exist_ok=True)
    src = next(iter(sorted((OUT).glob("_part*/clips/clip_00.mp4"))), None)
    P = dict(mv.PRESETS["royalty"], title="6 ساعات تحفيز", thumb_lines=["6 ساعات", "تحفيز"], en="6 HOURS - NO MUSIC")
    if src is None:
        src = mv.get_clips(P, 1, OUT / "_thumbclip")[0]
    mv.thumbnail(src, P, OUT / "motivation_6h.jpg")
    meta = {
        "title": "6 ساعات تحفيز رياضي بدون موسيقى 🔥 ملوك الحديد | Gym Motivation No Music",
        "description": ("6 ساعات كاملة من الكلام التحفيزي الرياضي بصوت عميق — بدون موسيقى.\n"
                        "36 فصلاً، كل فصل عن موضوع مختلف: الانضباط، الصبر، النهوض بعد السقوط، روح المحارب...\n"
                        "شغّله في الجيم أو وأنت تشتغل، وخلّ الحديد يتكلم. 💪\n\n"
                        + "\n".join(f"{(i * 10) // 60}:{(i * 10) % 60:02d}:00 {t}" for i, t in enumerate(THEMES)) +
                        "\n\nاشترك وفعّل الجرس.\n#تحفيز #تحفيز_رياضي #بدون_موسيقى #جيم #كمال_اجسام #gym_motivation"),
        "tags": ["تحفيز", "تحفيز رياضي", "6 ساعات تحفيز", "بدون موسيقى", "تحفيز جيم", "كمال اجسام",
                 "gym motivation", "motivation no music", "6 hours motivation"],
    }
    (OUT / "motivation_6h.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", type=int)
    ap.add_argument("--thumb", action="store_true")
    a = ap.parse_args()
    if a.thumb:
        thumb()
    else:
        build_part(a.part)
