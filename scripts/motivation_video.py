"""فيديو تحفيز سينمائي (أسلوب «ROYALTY» / «MIX») — حلال وبدون حقوق نشر.

    python scripts/motivation_video.py royalty     # «ملوك الحديد» — صالة مظلمة، ألوان باردة
    python scripts/motivation_video.py warrior     # «روح المحارب» — ألوان ذهبية دافئة

الصورة: لقطات Pexels (رخصة حرة للاستعمال التجاري، بدون Content ID) + تلوين سينمائي + خط عربي ضخم.
الصوت: خطبة تحفيزية بصوت عربي عميق (edge-tts، صوت مولّد) + صدى خفيف + جو رياح هادئ. بدون أي موسيقى.
المخرجات: out/motivation/<preset>.mp4 + .jpg (صورة مصغرة) + .json (عنوان ووصف ووسوم).
"""
import asyncio, hashlib, json, os, random, subprocess, sys, time, wave
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
REPO = Path(__file__).resolve().parent.parent
FONTS = REPO / "assets" / "fonts"
OUT = REPO / "out" / "motivation"
W, H, FPS, SR = 1920, 1080, 30, 44100
PAUSE = 1.3
BRAND = os.environ.get("LIVE_BRAND", "Muscle Arabia")

PRESETS = {
 "royalty": dict(
  title="ملوك الحديد", en="IRON KINGS", accent=(235, 235, 240),
  voice="ar-SA-HamedNeural", rate="-6%", pitch="-8Hz",
  grade="eq=contrast=1.28:brightness=-0.05:saturation=0.45,colorbalance=rs=-0.05:bs=0.08:rm=-0.03:bm=0.05,vignette=PI/4.2",
  queries=["bodybuilder gym dark", "man lifting weights gym", "weightlifting dark gym", "deadlift barbell",
           "man training gym night", "muscular man workout", "dumbbell curl gym", "pull ups gym",
           "bench press gym", "athlete tired gym", "boxing training dark", "man sweating workout"],
  lines=[
   "اسمع جيداً.", "الملوك لا يولدون على العروش.", "الملوك يُصنعون هنا، تحت الحديد.",
   "كل صباح، يختار الناس الراحة.", "وأنت؟ أنت تختار الطريق الصعب.",
   "لأنك تعرف أن الطريق السهل لا يصنع رجلاً.",
   "لا أحد سيأتي لينقذك.", "لا أحد سيحمل الوزن عنك.", "هذه معركتك أنت.",
   "عندما يقول جسمك: توقّف.", "عقلك يقول: تكرار واحد آخر.", "وهذا التكرار الأخير هو الذي يصنع الفرق.",
   "النجاح لا يحب الكلام.", "النجاح يحب العرق.", "يحب الصمت، والعمل، والصبر.",
   "تذكّر لماذا بدأت.", "تذكّر الليالي التي شككت فيها في نفسك.", "تذكّر كل من قال لك: لن تستطيع.",
   "اليوم، أنت تثبت لهم العكس.", "لا بالكلام، بل بالفعل.",
   "الألم الذي تشعر به اليوم، هو القوة التي ستشعر بها غداً.",
   "الحديد لا يكذب.", "مئة كيلو تبقى مئة كيلو.", "إما أن ترفعها، أو لا.", "لا مجاملة. لا أعذار.",
   "الانضباط هو أن تفعل ما يجب، حتى عندما لا تريد.",
   "الحماس يأتي ويذهب.", "لكن الانضباط يبقى.",
   "كن الشخص الذي يصل أولاً، ويخرج آخراً.", "كن الشخص الذي لا يعرف كلمة: غداً.",
   "جسدك أمانة من الله.", "فاحفظه، وقوِّه، واجعله يخدم أهدافك.",
   "المؤمن القوي خير وأحب إلى الله من المؤمن الضعيف.",
   "قوّتك ليست في عضلاتك فقط.", "قوّتك في إرادتك.", "في صبرك.", "في قدرتك على النهوض بعد كل سقوط.",
   "سقطت؟ قم.", "تعبت؟ تنفّس، ثم قم.", "فشلت؟ تعلّم، ثم قم.",
   "لأن الملوك لا يبقون على الأرض.",
   "أنظر إلى المرآة.", "هذا هو الشخص الوحيد الذي يجب أن تتفوّق عليه.", "ليس غيره.",
   "كل يوم، كن أفضل بواحد بالمئة.", "وبعد سنة، لن تعرف نفسك.",
   "الآن.", "ضع السماعات.", "أمسك الحديد.", "وابدأ.", "لأن العرش… ينتظرك.",
  ]),
 "warrior": dict(
  title="روح المحارب", en="WARRIOR MINDSET", accent=(255, 214, 120),
  voice="ar-EG-ShakirNeural", rate="-4%", pitch="-10Hz",
  grade="eq=contrast=1.2:brightness=-0.03:saturation=0.85,colorbalance=rs=0.12:gs=0.04:bs=-0.12:rh=0.08:bh=-0.08,vignette=PI/4",
  queries=["man running desert", "athlete sunset training", "man running mountain", "boxer training sunset",
           "man training outdoor sunrise", "sprint athlete", "man climbing mountain", "warrior silhouette",
           "man push ups outdoor", "athlete beach running sunset", "martial arts training", "man walking desert"],
  lines=[
   "في داخلك محارب.", "لكنه نائم.", "واليوم… سنوقظه.",
   "المحارب لا ينتظر الظروف المثالية.", "المحارب يصنع ظروفه بنفسه.",
   "البرد؟ لا يهم.", "التعب؟ لا يهم.", "الناس؟ لا يهم.", "المهم هو الهدف.",
   "كل محارب عظيم بدأ ضعيفاً.", "بدأ وحيداً.", "بدأ وهو لا يملك إلا الإصرار.",
   "والإصرار… يكفي.",
   "عندما تركض والهواء يحرق صدرك.", "عندما ترتجف قدماك.", "هنا بالضبط، يولد المحارب.",
   "لا تهرب من الألم.", "الألم معلّم.", "يعلّمك من أنت حقاً.",
   "المعركة الحقيقية ليست في الخارج.", "المعركة في رأسك.", "الصوت الذي يقول لك: استسلم.",
   "اجعله يصمت.", "بكل خطوة. بكل تكرار. بكل نفس.",
   "الصبر سلاح المحارب.", "والصبر مفتاح كل نصر.", "إن مع العسر يسراً.",
   "لن ترى النتيجة اليوم.", "ولا غداً.", "لكنها قادمة.", "مثل الشمس بعد أطول ليل.",
   "المحارب لا يبحث عن التصفيق.", "يتدرّب في الظلام.", "ليلمع في النور.",
   "كل قطرة عرق، دَين تدفعه اليوم.", "لتحصد قوّتك غداً.",
   "توقّف عن انتظار الحافز.", "الحافز للضعفاء.", "المحارب لديه عادة.", "لديه نظام.", "لديه هدف لا يتنازل عنه.",
   "انهض قبل الشمس.", "وأنهِ يومك وأنت فخور.",
   "تذكّر: جسدك يستطيع أكثر بكثير مما يقوله لك عقلك.",
   "تجاوز الحدّ.", "ثم تجاوزه مرة أخرى.",
   "أنت لم تُخلق لتكون عادياً.", "أنت خُلقت لتقاتل.", "لتصبر.", "لتنتصر.",
   "استيقظ أيها المحارب.", "المعركة بدأت.",
  ]),
}


@lru_cache(maxsize=None)
def font(name, size):
    return ImageFont.truetype(str(FONTS / name), size)


def _rtl(s):
    return dict(direction="rtl", language="ar") if not s.isascii() else {}


def glow_text(img, xy, s, size, fill, name="Cairo-Black.ttf", anchor="mm", glow=18, glow_a=170):
    """نص أبيض بتوهّج خفيف وظل (نفس أسلوب صور التحفيز)."""
    f = font(name, size)
    lay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    d.text(xy, s, font=f, fill=fill + (glow_a,), anchor=anchor, **_rtl(s))
    lay = lay.filter(ImageFilter.GaussianBlur(glow))
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).text((xy[0] + 5, xy[1] + 7), s, font=f, fill=(0, 0, 0, 200), anchor=anchor, **_rtl(s))
    sh = sh.filter(ImageFilter.GaussianBlur(6))
    img.alpha_composite(sh); img.alpha_composite(lay)
    ImageDraw.Draw(img).text(xy, s, font=f, fill=fill + (255,), anchor=anchor, **_rtl(s))


def fit(s, maxw, size, name="Cairo-Black.ttf"):
    d = ImageDraw.Draw(Image.new("L", (1, 1)))
    while size > 40 and d.textlength(s, font=font(name, size), **_rtl(s)) > maxw:
        size -= 4
    return size


def overlay_png(path, line, P, first=False):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if first:
        glow_text(im, (W // 2, 450), P["title"], fit(P["title"], 1700, 230), (255, 255, 255), glow=26)
        glow_text(im, (W // 2, 640), P["en"], 92, P["accent"], "Anton-Regular.ttf", glow=14)
    else:
        glow_text(im, (W // 2, 860), line, fit(line, 1650, 96), (255, 255, 255), glow=14, glow_a=120)
    d = ImageDraw.Draw(im)
    d.text((40, 30), BRAND.upper(), font=font("Anton-Regular.ttf", 38), fill=(255, 255, 255, 150))
    im.save(path)


# ---------------- الصوت ----------------
def _decode(p):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).copy()


TTS_OK = [True]


def speak(text, P, cache):
    p = cache / (hashlib.md5(f"{P['voice']}{P['rate']}{P['pitch']}{text}".encode()).hexdigest() + ".mp3")
    if not (p.exists() and p.stat().st_size > 1000) and not TTS_OK[0]:
        return np.zeros(int(SR * (0.5 + 0.42 * len(text.split()))), np.float32)
    if not (p.exists() and p.stat().st_size > 1000):
        import edge_tts
        for i, v in enumerate([P["voice"], P["voice"], P["voice"], "ar-SA-HamedNeural"]):
            try:
                asyncio.run(asyncio.wait_for(edge_tts.Communicate(text, v, rate=P["rate"], pitch=P["pitch"]).save(str(p)), 45))
                if p.stat().st_size > 1000:
                    break
            except Exception as e:                       # noqa: BLE001
                print("  ! tts:", str(e)[:70]); time.sleep(2 + 2 * i)
        else:
            if os.environ.get("REQUIRE_TTS") == "1":
                raise SystemExit("تعذّر توليد الصوت")
            TTS_OK[0] = False
            return np.zeros(int(SR * (0.5 + 0.42 * len(text.split()))), np.float32)   # معاينة صامتة
    return _decode(p)


def wind(n, seed):
    """جو رياح/عاصفة خفيف (ضوضاء مفلترة) — ليس موسيقى."""
    rng = np.random.default_rng(seed)
    x = np.cumsum(rng.standard_normal(n)).astype(np.float32)
    x -= np.convolve(x, np.ones(4410) / 4410, mode="same")
    x /= (np.abs(x).max() or 1)
    t = np.arange(n) / SR
    return x * (0.5 + 0.5 * np.sin(2 * np.pi * t / 23) ** 2) * 0.05


def echo(v):
    out = v.copy()
    for dly, g in ((0.09, 0.22), (0.19, 0.12), (0.31, 0.06)):
        k = int(dly * SR); out[k:] += v[:-k] * g
    return out


# ---------------- اللقطات ----------------
def get_clips(P, n, work):
    work.mkdir(parents=True, exist_ok=True)
    clips = sorted(work.glob("clip_*.mp4"))
    if len(clips) >= n:
        return clips[:n]
    if not os.environ.get("PEXELS_API_KEY"):
        print("  ! لا يوجد PEXELS_API_KEY — لقطات تجريبية للمعاينة")
        for i in range(n):
            c = work / f"clip_{i:02d}.mp4"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                            f"testsrc2=s=1280x720:r=30:d=8,hue=h={i * 30}", str(c)], check=True)
        return sorted(work.glob("clip_*.mp4"))
    import stock
    used, out = set(), []
    qs = P["queries"][:]
    i = 0
    while len(out) < n and i < n * 4:
        q = qs[i % len(qs)]; i += 1
        got = stock._search(q, "landscape", False, used, 1280)
        if not got:
            continue
        _, link, vid, _ = got
        used.add(vid)
        dest = work / f"clip_{len(out):02d}.mp4"
        try:
            stock._download(link, dest); out.append(dest)
            print(f"  ✓ لقطة {len(out)}: {q} (pexels#{vid})")
        except Exception as e:                           # noqa: BLE001
            print("  ! تنزيل:", e)
    if not out:
        raise SystemExit("لم تُجلب أي لقطة من Pexels")
    return out


ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-r", str(FPS),
       "-g", str(FPS * 2), "-an"]


def scene(clip, png, dur, grade, out, k):
    zoom = 1.06 + 0.04 * (k % 2)
    sw, sh = int(W * zoom) // 2 * 2, int(H * zoom) // 2 * 2
    dx = "(iw-ow)*t/%.2f" % dur if k % 3 else "(iw-ow)*(1-t/%.2f)" % dur     # حركة كاميرا بطيئة
    vf = (f"[0:v]scale={sw}:{sh}:force_original_aspect_ratio=increase,crop={sw}:{sh},"
          f"crop={W}:{H}:x='{dx}':y=(ih-oh)/2,setsar=1,fps={FPS},{grade},"
          f"fade=t=in:st=0:d=0.35[b];[b][1:v]overlay=0:0:format=auto,format=yuv420p[v]")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-stream_loop", "-1", "-i", str(clip), "-loop", "1", "-i", str(png),
                    "-filter_complex", vf, "-map", "[v]", "-t", f"{dur:.3f}", *ENC, str(out)], check=True)


def thumbnail(clip, P, out):
    tmp = out.with_suffix(".frame.jpg")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "2", "-i", str(clip), "-frames:v", "1", "-vf",
                    f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},{P['grade']}", str(tmp)], check=True)
    im = Image.open(tmp).convert("RGBA").resize((1280, 720))
    sc = 1280 / W
    # عنوان ضخم على اليمين (أسلوب الصور المرجعية)
    grad = Image.new("L", (1280, 1), 0)
    for x in range(1280):
        grad.putpixel((x, 0), int(170 * max(0, (x - 500) / 780)))
    im.alpha_composite(Image.merge("RGBA", [Image.new("L", (1280, 720), 0)] * 3 + [grad.resize((1280, 720))]))
    words = P.get("thumb_lines") or P["title"].split()
    size = min(fit(w_, 660, 200) for w_ in words)
    ys = [190, 420] if len(words) == 2 else [300]
    for w_, y in zip(words, ys):
        glow_text(im, (1230, y), w_, size, (255, 255, 255), anchor="rm", glow=20)
    glow_text(im, (1230, ys[-1] + 190), P["en"], 70, P["accent"], "Anton-Regular.ttf", anchor="rm", glow=10)
    im.convert("RGB").save(out, quality=92)
    tmp.unlink()


def build(name):
    P = PRESETS[name]
    work = OUT / f"_work_{name}"; cache = work / "tts"; cache.mkdir(parents=True, exist_ok=True)
    lines = P["lines"]
    print(f"== {P['title']} ({len(lines)} جملة) ==")
    voices = [speak(l, P, cache) for l in lines]
    intro = 5.0
    durs = [intro] + [len(v) / SR + PAUSE for v in voices]
    total = sum(durs) + 3.0
    durs[-1] += 3.0
    clips = get_clips(P, min(30, len(durs)), work / "clips")
    rng = random.Random(name)
    order = clips[:]; rng.shuffle(order)

    # الصوت
    track = np.zeros(int(SR * total) + SR, np.float32)
    t = intro
    for v in voices:
        v = echo(v); i = int((t + 0.25) * SR); track[i:i + len(v)] += v; t += len(v) / SR + PAUSE
    track += wind(len(track), 7)
    track /= max(1.0, np.abs(track).max() / 0.95)
    wav = work / "audio.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.repeat(track[:, None], 2, 1) * 32767).astype("<i2").tobytes())

    # المشاهد
    segs = []
    for k, d in enumerate(durs):
        png = work / f"o{k:03d}.png"
        overlay_png(png, lines[k - 1] if k else "", P, first=(k == 0))
        seg = work / f"s{k:03d}.mp4"
        scene(order[k % len(order)], png, d, P["grade"], seg, k)
        segs.append(seg); png.unlink()
        print(f"  مشهد {k + 1}/{len(durs)}", end="\r")
    lst = work / "list.txt"
    lst.write_text("".join(f"file '{s.resolve()}'\n" for s in segs))
    mp4 = OUT / f"{name}.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(wav),
                    "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest",
                    "-af", "afade=t=out:st=%.2f:d=2.5" % (total - 2.5), "-movflags", "+faststart", str(mp4)], check=True)
    thumbnail(order[0], P, OUT / f"{name}.jpg")
    meta = {
        "title": f"{P['title']} 🔥 {P['en']} | تحفيز رياضي بدون موسيقى",
        "description": (f"{P['title']} — كلام تحفيزي رياضي بصوت عميق، بدون موسيقى.\n"
                        "شغّله وأنت تتمرن، وخلّ الحديد يتكلم. 💪\n\n"
                        "اشترك في القناة وفعّل الجرس ليصلك كل جديد.\n\n"
                        "#تحفيز #تحفيز_رياضي #جيم #كمال_اجسام #بدون_موسيقى #gym_motivation"),
        "tags": ["تحفيز", "تحفيز رياضي", "تحفيز جيم", "بدون موسيقى", "كمال اجسام", "gym motivation",
                 "motivation no music", P["en"].lower()],
        "lines": lines,
    }
    (OUT / f"{name}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n✓ {mp4.name}: {total / 60:.1f} دقيقة، {mp4.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    for n in (sys.argv[1:] or list(PRESETS)):
        build(n)
