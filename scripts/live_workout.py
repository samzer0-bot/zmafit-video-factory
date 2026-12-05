"""بث مباشر طويل: «تمرّن معي» من 1 إلى 6 ساعات — صوت حماسي حلال وخالٍ من حقوق النشر.

    python scripts/live_workout.py --hours 6            # ينتج out/live/hour_1.mp4 ... hour_6.mp4
    python scripts/live_workout.py --hours 1 --minutes 3 # معاينة سريعة (3 دقائق من الساعة الأولى)

الصوت: بدون أي موسيقى أو آلات. فقط:
  - تعليق حماسي بصوت مدرّب عربي (edge-tts) — صوت مُولَّد، لا يوجد عليه Content ID.
  - صافرات العدّ التنازلي (إشارات مؤقّت، ليست موسيقى).
  - (اختياري) أناشيد صوتية بدون إيقاع إن وضعتها أنت في assets/nasheed/*.mp3 وكانت مرخّصة لك.
الصورة: رسومات التمارين من assets/anatomy (ملك القناة) + مؤقّت + شريط تقدّم.

كل ساعة = مقدمة 60ث + 52 جولة (40ث تمرين + 20ث راحة) + 3 استراحات ماء 120ث + خاتمة 60ث = 60 دقيقة بالضبط.
كل المقاطع بنفس الترميز (H.264 30fps، مفتاح كل ثانيتين، AAC 44.1k) لتُدمج وتُبث بـ copy بدون إعادة ترميز.
"""
import argparse, asyncio, hashlib, json, math, os, random, subprocess, sys, time
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

REPO = Path(__file__).resolve().parent.parent
IMG = REPO / "assets" / "anatomy"
FONTS = REPO / "assets" / "fonts"
NASHEED = REPO / "assets" / "nasheed"
OUT = REPO / "out" / "live"
CACHE = OUT / "_cache"

W, H, FPS, SR = 1920, 1080, 30, 44100
WORK, REST, WATER, INTRO, OUTRO = 40, 20, 120, 60, 60
BLOCKS, SETS = 52, 4                      # 52 جولة على 4 مجموعات (13 لكل مجموعة)
BRAND = os.environ.get("LIVE_BRAND", "Muscle Arabia")
SITE = os.environ.get("LIVE_SITE", "zermixmusclearabia.com")
BRAND_SPOKEN = os.environ.get("LIVE_BRAND_SPOKEN", "مَسِل أرابيا")
VOICE = os.environ.get("TTS_VOICE", "ar-EG-ShakirNeural")
VOICE_ALT = "ar-SA-HamedNeural"
RATE, PITCH = os.environ.get("TTS_RATE", "+12%"), os.environ.get("TTS_PITCH", "+2Hz")

BG, PANEL, YEL, GRN, WHITE, GREY = (12, 12, 14), (26, 26, 30), (255, 210, 0), (40, 200, 110), (255, 255, 255), (150, 150, 158)

# ---------------- التمارين (مفتاح الصورة: الاسم، العضلات) ----------------
EX = {
    "squat": ("سكوات", "الفخذ الأمامي والمؤخرة"),
    "pushup": ("ضغط", "الصدر والترايسبس"),
    "lunge": ("طعنات أمامية", "الفخذ والمؤخرة"),
    "climber": ("متسلّق الجبل", "البطن والكارديو"),
    "pike": ("ضغط بايك", "الأكتاف"),
    "vup": ("رفع الأرجل V", "عضلات البطن"),
    "highplank": ("بلانك عالي", "الجذع كامل"),
    "crunch": ("كرانش", "البطن العلوي"),
    "pushup3q": ("ضغط بطيء", "الصدر والأكتاف"),
    "kickback": ("ركلة خلفية", "عضلات المؤخرة"),
    "decline": ("ضغط مائل للأسفل", "أعلى الصدر"),
    "jacks": ("قفز جامبنج جاك", "كارديو كامل الجسم"),
    "sidelunge": ("طعنات جانبية", "الفخذ الداخلي"),
    "stepup": ("صعود على صندوق", "الأرجل"),
    "sumo": ("سكوات سومو", "الفخذ الداخلي"),
    "wallsit": ("الجلوس على الحائط", "ثبات الفخذ"),
    "high_knee_hold": ("رفع الركبة عالياً", "البطن والتوازن"),
    "standing_side_crunch": ("كرانش جانبي واقف", "الخواصر"),
    "skater_hop": ("قفز المتزلج", "الأرجل والكارديو"),
    "curtsy_lunge": ("طعنة متقاطعة", "المؤخرة الجانبية"),
    "calfraise": ("رفع السمانة", "عضلة السمانة"),
    "bench_dip": ("غطس على الكرسي", "الترايسبس"),
    "pushup_down": ("ضغط نزول بطيء", "الصدر"),
    "hip_thrust": ("رفع الحوض", "عضلات المؤخرة"),
    "bulgarian_split_squat": ("سكوات بلغاري", "الفخذ والمؤخرة"),
    "goblet_squat": ("سكوات جوبلت", "الأرجل"),
    "db_lunge": ("طعنات بالدمبل", "الأرجل"),
    "bicep_curl": ("ثني البايسبس", "البايسبس"),
    "shoulder_press": ("ضغط الأكتاف", "الأكتاف"),
    "db_row": ("سحب الدمبل", "الظهر"),
    "db_fly": ("تفتيح بالدمبل", "الصدر"),
    "overhead_triceps": ("ترايسبس خلف الرأس", "الترايسبس"),
}

HOURS = [
    ("الساعة الأولى: حرق الجسم كامل", ["jacks", "squat", "pushup", "lunge", "climber", "highplank", "skater_hop", "crunch"]),
    ("الساعة الثانية: الأرجل والمؤخرة", ["squat", "lunge", "sumo", "hip_thrust", "sidelunge", "curtsy_lunge", "wallsit", "calfraise", "stepup", "kickback"]),
    ("الساعة الثالثة: الصدر والأكتاف والذراعين", ["pushup", "pike", "bench_dip", "decline", "pushup_down", "shoulder_press", "bicep_curl", "overhead_triceps", "db_fly", "db_row"]),
    ("الساعة الرابعة: البطن والجذع", ["crunch", "vup", "highplank", "climber", "standing_side_crunch", "high_knee_hold", "pushup3q"]),
    ("الساعة الخامسة: كارديو و هيت", ["jacks", "skater_hop", "climber", "squat", "high_knee_hold", "lunge", "pushup"]),
    ("الساعة السادسة: تحدّي الأبطال", ["bulgarian_split_squat", "goblet_squat", "db_lunge", "pushup", "db_row", "shoulder_press", "vup", "climber", "jacks", "hip_thrust"]),
]

GO = ["يلا يا بطل! {n}!", "{n}! ابدأ الآن!", "انطلق! {n}!", "{n}! أعطني كل ما عندك!", "يلا! {n}! بقوة!"]
MID = ["كمّل! لا تتوقف!", "نصف الوقت! استمر!", "أنت أقوى مما تظن!", "تنفّس، وركّز على الحركة!",
       "الألم مؤقت، والنتيجة باقية!", "ممتاز! حافظ على الأداء!", "ما في استسلام!", "قاوم! أنت قدّها!"]
LAST = ["آخر عشر ثواني! أقوى ما عندك!", "عشر ثواني! لا تتوقف!", "النهاية قريبة! كمّل!"]
REST_TXT = ["راحة. التمرين الجاي: {n}", "خذ نفس. استعد لـ {n}", "أحسنت! الجاي: {n}"]
QUOTES = [
    "الاستمرارية تصنع الأبطال، مش الحماس المؤقت.",
    "جسمك أمانة، فاحفظها بالحركة والأكل الطيب.",
    "كل تمرين اليوم هو خطوة نحو نسخة أقوى منك.",
    "النتيجة لا تأتي في يوم، لكنها تأتي كل يوم بشكل أقرب.",
    "لا تقارن بدايتك بنهاية غيرك. استمر.",
    "القوي ليس من لا يتعب، بل من يكمل وهو تعبان.",
    "اشرب ماء، تنفّس، وارجع أقوى.",
    "الانضباط هو أن تتمرن حتى عندما لا تشعر بالرغبة.",
    "المؤمن القوي خير وأحب إلى الله من المؤمن الضعيف.",
    "صحتك استثمار، لا تؤجله إلى الغد.",
    "اليوم تتعب، وغداً تفتخر.",
    "كل نقطة عرق اليوم تقرّبك من هدفك.",
]
NUM = ["الأولى", "الثانية", "الثالثة", "الرابعة"]


# ---------------- الخطوط والرسم ----------------
@lru_cache(maxsize=None)
def font(name, size):
    return ImageFont.truetype(str(FONTS / name), size)


def _rtl(s):
    return dict(direction="rtl", language="ar") if not s.isascii() else {}


def text(d, xy, s, size, fill=WHITE, name="Cairo-Black.ttf", anchor="ra"):
    f = font(name, size)
    d.text(xy, s, font=f, fill=fill, anchor=anchor, **_rtl(s))


def fit(d, s, maxw, size, name="Cairo-Black.ttf"):
    while size > 30 and d.textlength(s, font=font(name, size), **_rtl(s)) > maxw:
        size -= 4
    return size


@lru_cache(maxsize=None)
def card(key, size):
    im = Image.open(IMG / f"{key}.jpg").convert("RGB")
    im.thumbnail((size, size), Image.LANCZOS)
    c = Image.new("RGB", (size, size), WHITE)
    c.paste(im, ((size - im.width) // 2, (size - im.height) // 2))
    m = Image.new("L", (size, size), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, size - 1, size - 1), 36, fill=255)
    return c, m


def base():
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    for y in range(H):                                   # تدرّج خفيف
        k = y / H
        d.line([(0, y), (W, y)], fill=(int(12 + 14 * k), int(12 + 10 * k), int(14 + 8 * k)))
    d.rectangle((0, 0, W, 86), fill=(0, 0, 0))
    lbl = "بث مباشر — تمرّن معي"
    text(d, (W - 40, 12), lbl, 44, YEL)
    lw = d.textlength(lbl, font=font("Cairo-Black.ttf", 44), **_rtl(lbl))
    d.ellipse((W - 70 - lw - 26, 30, W - 70 - lw, 56), fill=(230, 40, 40))
    d.text((40, 20), BRAND.upper(), font=font("Anton-Regular.ttf", 46), fill=WHITE)
    return im, d


def screen_block(hour_title, key, phase, rnd, total, nxt=None):
    """شاشة جولة: phase = work | rest. أثناء الراحة نعرض التمرين القادم."""
    im, d = base()
    show = nxt if phase == "rest" and nxt else key
    col = YEL if phase == "work" else GRN
    c, m = card(show, 900)
    d.rounded_rectangle((52, 120, 52 + 916, 120 + 916), 44, fill=col)
    im.paste(c, (60, 128), m)
    x = W - 70
    text(d, (x, 120), hour_title, fit(d, hour_title, 820, 46, "Cairo-Bold.ttf"), GREY, "Cairo-Bold.ttf")
    pill = "تمرين" if phase == "work" else "راحة — التالي"
    pw = d.textlength(pill, font=font("Cairo-Black.ttf", 56), **_rtl(pill)) + 70
    d.rounded_rectangle((x - pw, 200, x, 290), 45, fill=col)
    text(d, (x - 35, 205), pill, 56, (0, 0, 0))
    name, musc = EX[show]
    text(d, (x, 310), name, fit(d, name, 840, 104), WHITE)
    text(d, (x, 450), musc, 50, col, "Cairo-Bold.ttf")
    lbl = f"الجولة {rnd} من {total}"
    text(d, (x, 900), lbl, 44, GREY, "Cairo-Bold.ttf")
    if phase == "work" and nxt:
        s = f"التالي: {EX[nxt][0]}"
        text(d, (x, 960), s, 40, GREY, "Cairo-Bold.ttf")
    # مكان المؤقت (الأرقام تُرسم بـ ffmpeg)
    d.rounded_rectangle((1110, 560, 1810, 880), 40, fill=PANEL, outline=col, width=6)
    d.rectangle((0, H - 22, W, H), fill=(40, 40, 46))
    return im, col


def screen_card(title, lines, col=YEL, sub=None):
    im, d = base()
    text(d, (W // 2, 190), title, fit(d, title, 1700, 96), col, anchor="ma")
    y = 360
    for ln in lines:
        sz = fit(d, ln, 1600, 64, "Cairo-Bold.ttf")
        text(d, (W // 2, y), ln, sz, WHITE, "Cairo-Bold.ttf", anchor="ma")
        y += sz + 40
    if sub:
        text(d, (W // 2, 960), sub, 44, GREY, "Cairo-Bold.ttf", anchor="ma")
    d.rounded_rectangle((W // 2 - 250, 700, W // 2 + 250, 900), 40, fill=PANEL, outline=col, width=6)
    d.rectangle((0, H - 22, W, H), fill=(40, 40, 46))
    return im


# ---------------- الصوت ----------------
def _decode(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).copy()


TTS_OK = [True]


def tts(s):
    """يرجع موجة صوتية (numpy) أو None إن تعذّر الصوت. مخزّن مؤقتاً حسب النص."""
    CACHE.mkdir(parents=True, exist_ok=True)
    p = CACHE / (hashlib.md5(f"{VOICE}|{RATE}|{s}".encode()).hexdigest() + ".mp3")
    if not (p.exists() and p.stat().st_size > 1000) and TTS_OK[0]:
        import edge_tts
        for i, v in enumerate([VOICE, VOICE, VOICE_ALT]):
            try:
                asyncio.run(asyncio.wait_for(edge_tts.Communicate(s, v, rate=RATE, pitch=PITCH).save(str(p)), 45))
                if p.stat().st_size > 1000:
                    break
            except Exception as e:                       # noqa: BLE001
                print(f"  ! tts ({v}):", str(e)[:70])
                time.sleep(2 + 2 * i)
        else:
            if os.environ.get("LIVE_REQUIRE_TTS") == "1":
                raise SystemExit("تعذّر توليد الصوت — أوقفنا الإنتاج حتى لا يخرج فيديو صامت.")
            print("  ! الصوت غير متاح — نكمل بالصافرات فقط")
            TTS_OK[0] = False
    if p.exists() and p.stat().st_size > 1000:
        return _decode(p)
    return None


def beep(f=880, d=0.18, v=0.35):
    t = np.arange(int(SR * d)) / SR
    env = np.minimum(1, np.minimum(t / 0.01, (d - t) / 0.04))
    return (v * env * np.sin(2 * np.pi * f * t)).astype(np.float32)


def whistle(d=0.55):                                     # صافرة بداية (إشارة مدرّب، ليست لحناً)
    t = np.arange(int(SR * d)) / SR
    trill = 1 + 0.5 * (np.sin(2 * np.pi * 28 * t) > 0)
    w = np.sin(2 * np.pi * 2600 * t) * 0.6 + np.sin(2 * np.pi * 3100 * t) * 0.25
    env = np.minimum(1, np.minimum(t / 0.02, (d - t) / 0.06))
    return (0.28 * env * w * trill / 1.5).astype(np.float32)


def put(track, clip, at):
    if clip is None:
        return
    i = int(at * SR)
    n = min(len(clip), len(track) - i)
    if n > 0:
        track[i:i + n] += clip[:n]


def countdown(track, end):                               # 3-2-1 ثم صافرة
    for k in (3, 2, 1):
        put(track, beep(880), end - k)
    put(track, beep(1320, 0.45), end - 0.05)


class Nasheed:
    """أناشيد صوتية اختيارية من assets/nasheed — تُشغَّل بصوت منخفض تحت التعليق."""
    def __init__(self):
        fs = sorted(NASHEED.glob("*.mp3")) + sorted(NASHEED.glob("*.wav")) if NASHEED.exists() else []
        self.bed = np.concatenate([_decode(f) for f in fs]) if fs else None
        self.pos = 0
        if fs:
            print(f"  ✓ أناشيد: {len(fs)} ملف ({len(self.bed) / SR / 60:.1f} دقيقة)")

    def take(self, n):
        if self.bed is None:
            return None
        idx = (np.arange(n) + self.pos) % len(self.bed)
        self.pos = (self.pos + n) % len(self.bed)
        return self.bed[idx] * float(os.environ.get("NASHEED_VOL", "0.22"))


def finish(track, bed):
    if bed is not None:
        track += bed[:len(track)]
    peak = np.abs(track).max() or 1
    return np.clip(track / max(1.0, peak / 0.95), -1, 1)


# ---------------- الترميز ----------------
ENC = ["-c:v", "libx264", "-preset", os.environ.get("LIVE_PRESET", "veryfast"), "-tune", "stillimage",
       "-crf", "27", "-maxrate", "2500k", "-bufsize", "5000k", "-pix_fmt", "yuv420p", "-r", str(FPS),
       "-g", str(FPS * 2), "-keyint_min", str(FPS * 2), "-sc_threshold", "0",
       "-c:a", "aac", "-b:a", "128k", "-ar", str(SR), "-ac", "2"]


def encode(png, wav_data, dur, out, col, timer=True):
    wav = out.with_suffix(".wav")
    pcm = (np.repeat(wav_data[:, None], 2, 1) * 32767).astype("<i2")
    import wave
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())
    hexc = "0x%02X%02X%02X" % col
    digits = str(FONTS / "Anton-Regular.ttf")
    if timer:
        mm = f"%{{eif\\:floor(max(0\\,ceil({dur}-t))/60)\\:d}}\\:%{{eif\\:mod(max(0\\,ceil({dur}-t))\\,60)\\:d\\:2}}"
        vf = (f"[0:v][1:v]overlay=x='-w+w*t/{dur}':y=H-22:shortest=1,"
              f"drawtext=fontfile='{digits}':text='{mm}':fontsize=230:fontcolor={hexc}:"
              f"x=1460-tw/2:y=720-th/2[v]")
    else:
        vf = "[0:v][1:v]overlay=x='-w+w*t/%s':y=H-22:shortest=1[v]" % dur
    if png.name.startswith("card"):                     # مؤقت الشاشات الكاملة في المنتصف
        vf = vf.replace("x=1460-tw/2:y=720-th/2", "x=(W-tw)/2:y=800-th/2").replace("fontsize=230", "fontsize=150")
    cmd = ["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", str(FPS), "-t", str(dur), "-i", str(png),
           "-f", "lavfi", "-t", str(dur), "-i", f"color=c={hexc}:s={W}x22:r={FPS}",
           "-i", str(wav), "-filter_complex", vf, "-map", "[v]", "-map", "2:a", "-t", str(dur), *ENC, str(out)]
    subprocess.run(cmd, check=True)
    wav.unlink()


# ---------------- بناء الساعة ----------------
def build_hour(h, limit_s=None, nasheed=None):
    title, pool = HOURS[h % len(HOURS)]
    rng = random.Random(1000 + h)
    order = []
    while len(order) < BLOCKS:
        p = pool[:]; rng.shuffle(p)
        if order and p[0] == order[-1]:
            p.append(p.pop(0))
        order += p
    order = order[:BLOCKS]
    seg_dir = OUT / f"hour_{h + 1}_parts"
    seg_dir.mkdir(parents=True, exist_ok=True)
    segs, elapsed = [], 0.0

    def add(png_img, audio, dur, col, timer=True, tag="b"):
        nonlocal elapsed
        i = len(segs)
        png = seg_dir / f"{tag}{i:03d}.png"
        png_img.save(png)
        out = seg_dir / f"{i:03d}.mp4"
        bed = nasheed.take(len(audio)) if nasheed else None
        encode(png, finish(audio, bed), dur, out, col, timer)
        png.unlink()
        segs.append(out)
        elapsed += dur
        return limit_s is not None and elapsed >= limit_s

    # مقدمة
    a = np.zeros(SR * INTRO, np.float32)
    put(a, tts(f"بسم الله. أهلاً بكم في البث المباشر مع {BRAND_SPOKEN}. "
               f"{title}. ساعة كاملة من التمرين معاً: أربعون ثانية تمرين، وعشرون ثانية راحة. "
               f"جهّز مكانك، واشرب ماء، ونبدأ خلال دقيقة."), 1.5)
    put(a, tts("اشترك في القناة، وفعّل الجرس، واكتب في التعليقات من أي بلد تتمرن معنا!"), 32)
    countdown(a, INTRO)
    first = EX[order[0]][0]
    if add(screen_card(title, ["40 ثانية تمرين  •  20 ثانية راحة", f"أول تمرين: {first}",
                              "اشرب ماء • جهّز مكانك • لا تنسَ الإحماء"], sub=f"{SITE}  •  اشترك وفعّل الجرس"),
           a, INTRO, YEL, tag="card"):
        return finalize(h, segs)

    per_set = BLOCKS // SETS
    for b, key in enumerate(order):
        nxt = order[b + 1] if b + 1 < len(order) else None
        name = EX[key][0]
        # تمرين
        a = np.zeros(SR * WORK, np.float32)
        put(a, whistle(), 0)
        put(a, tts(rng.choice(GO).format(n=name)), 0.7)
        put(a, tts(rng.choice(MID)), 18 + rng.random() * 3)
        put(a, tts(rng.choice(LAST)), WORK - 10.5)
        countdown(a, WORK)
        im, col = screen_block(title, key, "work", b + 1, BLOCKS, nxt)
        if add(im, a, WORK, col):
            return finalize(h, segs)
        last_in_set = (b + 1) % per_set == 0
        if last_in_set and b + 1 < BLOCKS:               # استراحة ماء
            s = (b + 1) // per_set
            q1, q2 = rng.sample(QUOTES, 2)
            a = np.zeros(SR * WATER, np.float32)
            put(a, tts(f"أحسنت! انتهت المجموعة {NUM[s - 1]}. استراحة دقيقتين، اشرب ماء."), 1)
            put(a, tts(q1), 20)
            put(a, tts("إذا استفدت، اضغط لايك وشارك البث مع صاحبك اللي يحتاج يتحرك!"), 50)
            put(a, tts(q2), 80)
            put(a, tts(f"استعد. التمرين الجاي: {EX[nxt][0]}"), WATER - 14)
            countdown(a, WATER)
            if add(screen_card("استراحة ماء — دقيقتين", [q1, q2, f"التالي: {EX[nxt][0]}"], GRN,
                               sub=f"المجموعة {NUM[s - 1]} انتهت  •  اضغط لايك وشارك البث"),
                   a, WATER, GRN, tag="card"):
                return finalize(h, segs)
        elif nxt:                                        # راحة قصيرة
            a = np.zeros(SR * REST, np.float32)
            put(a, tts(rng.choice(REST_TXT).format(n=EX[nxt][0])), 1)
            countdown(a, REST)
            im, col = screen_block(title, key, "rest", b + 1, BLOCKS, nxt)
            if add(im, a, REST, col):
                return finalize(h, segs)

    # خاتمة (الجولة الأخيرة بلا راحة: 20ث تُضاف للخاتمة)
    d = OUTRO + REST
    a = np.zeros(SR * d, np.float32)
    nh = HOURS[(h + 1) % len(HOURS)][0]
    put(a, tts(f"ما شاء الله عليك! أنهيت {title.split(':')[0]}. خذ نفس عميق، وامشِ قليلاً."), 1.5)
    put(a, tts(f"بعد قليل: {nh}. ابقَ معنا، واشترك في القناة ليصلك كل بث جديد."), 30)
    countdown(a, d)
    add(screen_card("أحسنت يا بطل!", [f"أنهيت {title.split(':')[0]}", f"التالي: {nh.split(': ')[-1]}",
                                       "اشترك • لايك • شارك البث"], sub=SITE), a, d, YEL, tag="card")
    return finalize(h, segs)


def finalize(h, segs):
    out = OUT / f"hour_{h + 1}.mp4"
    lst = OUT / f"hour_{h + 1}.txt"
    lst.write_text("".join(f"file '{s.resolve()}'\n" for s in segs))
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-c", "copy", "-movflags", "+faststart", str(out)], check=True)
    for s in segs:
        s.unlink()
    lst.unlink()
    (OUT / f"hour_{h + 1}_parts").rmdir()
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                "default=nw=1:nk=1", str(out)], capture_output=True, text=True).stdout)
    print(f"✓ {out.name}: {dur / 60:.1f} دقيقة، {out.stat().st_size / 1e6:.0f} MB")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=int, default=6)
    ap.add_argument("--start", type=int, default=1, help="ابدأ من الساعة رقم")
    ap.add_argument("--minutes", type=float, default=None, help="معاينة: قصّ كل ساعة إلى هذا العدد من الدقائق")
    ap.add_argument("--full", action="store_true", help="ادمج كل الساعات في ملف واحد live_full.mp4")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    nasheed = Nasheed()
    files = []
    for h in range(a.start - 1, a.start - 1 + a.hours):
        t0 = time.time()
        print(f"\n== {HOURS[h % len(HOURS)][0]} ==")
        files.append(build_hour(h, a.minutes * 60 if a.minutes else None, nasheed))
        print(f"   الوقت: {(time.time() - t0) / 60:.1f} دقيقة")
    if a.full and len(files) > 1:
        lst = OUT / "full.txt"
        lst.write_text("".join(f"file '{f.resolve()}'\n" for f in files))
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                        "-c", "copy", "-movflags", "+faststart", str(OUT / "live_full.mp4")], check=True)
        lst.unlink()
        print(f"✓ live_full.mp4: {(OUT / 'live_full.mp4').stat().st_size / 1e9:.2f} GB")
    meta = {
        "title": f"🔴 بث مباشر: تمرّن معي {a.hours} ساعات بدون موسيقى | {BRAND}",
        "description": ("تمرّن معنا في بث مباشر طويل: 40 ثانية تمرين و20 ثانية راحة، مع مدرّب يحمّسك بالصوت — "
                        "بدون موسيقى.\n\n" + "\n".join(f"⏱️ {t}" for t, _ in HOURS[:a.hours]) +
                        f"\n\n🌐 {SITE}\n#تمارين #لياقة #تمرين_منزلي #بث_مباشر #بدون_موسيقى"),
        "tags": ["تمارين", "تمرين منزلي", "لياقة بدنية", "بث مباشر", "تمرن معي", "بدون موسيقى", "حرق الدهون", "home workout"],
    }
    (OUT / "live_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
