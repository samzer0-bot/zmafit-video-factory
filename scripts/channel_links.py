"""روابط القناة والموقع لنهاية الفيديو والوصف.

- candidates(lang): فيديوهات طويلة منشورة (عامة) من نفس القناة، ليقترح Gemini واحداً منها في نهاية الفيديو.
  المصدر: خلاصة RSS المجانية لكل قناة + ذاكرة دائمة في assets/anatomy/channel_videos.json (تكبر مع الوقت).
  كل فيديو يُفحص عبر oEmbed قبل اقتراحه، فلا نحيل أبداً إلى فيديو خاص أو محذوف.
- find_article(lang, keywords): مقال الموقع المطابق للتمرين من فهرس assets/anatomy/site_articles.json، وإلا None.

كل شيء هنا اختياري: أي خطأ شبكة يُرجع قائمة فارغة/None ولا يوقف إنتاج الفيديو.
"""
import json, re, urllib.request, urllib.error
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import config

CACHE = config.ASSETS / "anatomy" / "channel_videos.json"
CHANNEL_IDS = {"ar": "UCNIz_WGUSFF0BBv6nT9X3DA",   # Muscle Arabia (@zermixmusclearabia)
               "en": "UCEPSieKoG_toOVVYpfcbDFQ"}   # ZMAFIT (@zmafit)
# ليست دروساً: البث المباشر وفيديوهات التحفيز الطويلة
SKIP = re.compile(r"بث مباشر|🔴|بدون موسيقى|تحفيز|\blive\b|no music|motivation|\bhours\b|ساعات", re.I)
UA = {"User-Agent": "Mozilla/5.0 (video-factory)"}
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}


def _open(url, timeout=20):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout)


def load():
    try: return json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception: return {}


def save(data):
    CACHE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def is_short(v):
    return v.get("short") or "#shorts" in v.get("title", "").lower()


def parse_feed(xml_text):
    """يحوّل خلاصة RSS ليوتيوب إلى {id: {title, published, short}}."""
    out = {}
    root = ET.fromstring(xml_text)
    for e in root.findall("a:entry", NS):
        vid = e.findtext("yt:videoId", "", NS)
        if not vid: continue
        link = (e.find("a:link", NS).get("href") if e.find("a:link", NS) is not None else "") or ""
        out[vid] = {"title": e.findtext("a:title", "", NS).strip(), "published": e.findtext("a:published", "", NS),
                    "short": "/shorts/" in link}
    return out


def refresh(lang, data):
    """يضيف آخر فيديوهات القناة العامة من RSS إلى الذاكرة."""
    cid = CHANNEL_IDS.get(lang)
    if not cid: return data
    try:
        with _open(f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}") as r:
            feed = parse_feed(r.read().decode("utf-8"))
        ch = data.setdefault(lang, {})
        for vid, v in feed.items():
            ch[vid] = {**ch.get(vid, {}), **v, "short": v["short"] or ch.get(vid, {}).get("short", False)}
        print(f"  RSS: {len(feed)} فيديو من القناة ({lang})")
    except Exception as e:
        print(f"  ! تعذّر قراءة RSS ({e}) — نستعمل الذاكرة فقط")
    return data


def is_public(vid):
    """True إذا كان الفيديو عاماً أو غير مدرج (رابطه يعمل). خطأ شبكة عام ⇒ None (غير معروف)."""
    try:
        with _open(f"https://www.youtube.com/oembed?format=json&url=https://www.youtube.com/watch?v={vid}", 15):
            return True
    except urllib.error.HTTPError as e:
        return False if e.code in (400, 401, 403, 404) else None
    except Exception:
        return None


def candidates(lang, limit=12, exclude=()):
    """أحدث الفيديوهات الطويلة العامة (دروس، ليست بثاً أو تحفيزاً) — [{id, title}]."""
    data = refresh(lang, load())
    ch = data.get(lang, {})
    longs = sorted(((vid, v) for vid, v in ch.items() if not is_short(v) and not SKIP.search(v.get("title", ""))
                    and vid not in exclude), key=lambda x: x[1].get("published", ""), reverse=True)
    out, unknown, gone = [], 0, []
    for vid, v in longs:
        if len(out) >= limit: break
        ok = is_public(vid)
        if ok is False: gone.append(vid); continue
        if ok is None: unknown += 1
        out.append({"id": vid, "title": v["title"]})
    for vid in gone: ch.pop(vid, None)          # صار خاصاً أو حُذف: يعود تلقائياً من RSS إن نُشر من جديد
    if gone: print(f"  أُزيلت {len(gone)} فيديوهات لم تعد عامة")
    if unknown == len(out) and out: print("  ! oEmbed غير متاح — لم نتحقق من عمومية الفيديوهات")
    try: save(data)
    except Exception as e: print(f"  ! تعذّر حفظ ذاكرة الفيديوهات: {e}")
    return out


ARTICLES = config.ASSETS / "anatomy" / "site_articles.json"
# كلمات عامة لا تحدد موضوعاً (لا نطابق عليها)
GENERIC = set("""home workout workouts exercise exercises muscle muscles training train guide bodyweight build building best
without with equipment the and for how your you from into full body complete plan program beginner beginners strength
strong stronger fast real moves move progression progressions mistake myth these this that their what which why really
actually more most than are does its it's get bigger big gain growth size tone toning burn fat loss vs versus
تمارين تمرين لتمرين التمرين البيت بيت في بدون معدات اجهزه عضلات العضلات عضله بناء الجسم كامل برنامج مبتدئين للمبتدئين
حركات حركه قوي قويه صحيحه طريقه دليل اخطاء خطا خرافات خرافه وزن بوزن تضخيم تكبير شد تقويه حرق ام مقابل او هل افضل""".split())


def _norm(t):
    t = t.lower()
    t = re.sub("[أإآ]", "ا", t); t = t.replace("ة", "ه").replace("ى", "ي")
    t = re.sub("[\u064b-\u0652\u0640]", "", t)          # التشكيل والتطويل
    return t


def _tokens(s):
    out = []
    for t in re.split(r"[\s\-_:،,./؟?!()«»\"'–&]+", _norm(s)):
        for pre in ("لل", "ال", "بال", "وال"):
            if t.startswith(pre) and len(t) - len(pre) >= 3: t = t[len(pre):]; break
        if re.fullmatch(r"[a-z]+[^s]s", t) and len(t) >= 4: t = t[:-1]   # glutes ← glute, legs ← leg
        if len(t) >= 3: out.append(t)
    return out


SUFFIXES = {"s", "es", "ing", "ed", "er", "ers", "ين", "ان", "ات", "ه", "ي", "يه"}


def _same(a, b):
    """نفس الكلمة أو صيغة منها (ذراع/ذراعين، squat/squats) — لا مجرد بداية مشتركة (plan ≠ plank)."""
    if a == b: return True
    s, l = sorted((a, b), key=len)
    return len(s) >= 3 and l.startswith(s) and l[len(s):] in SUFFIXES


def find_article(lang, keywords):
    """أنسب مقال تمارين في موقع القناة لكلمات Gemini (أهمها أولاً) — من فهرس محلي، لأن الموقعين يحجبان خوادم GitHub.
    يُرجع None إن لم تطابق أي كلمة محددة (ليست عامة) عنوانَ مقال."""
    try: arts = json.loads(ARTICLES.read_text(encoding="utf-8")).get(lang, [])
    except Exception: return None
    kws = [k for k in (keywords or []) if isinstance(k, str) and k.strip()][:4]
    weighted = []                                            # (كلمة، وزن): الكلمة الأولى أهم
    for i, k in enumerate(kws):
        for t in _tokens(k):
            if t not in GENERIC and t not in [w for w, _ in weighted]: weighted.append((t, len(kws) - i))
    if not weighted: return None
    best, best_score = None, 0
    for a in arts:                                           # الترتيب: الأحدث أولاً، فالتعادل للأحدث
        tt = set(_tokens(a.get("title", ""))) | set(_tokens(a.get("url", "").rsplit("/", 2)[-2]))
        score = sum(w for t, w in weighted if any(_same(t, x) for x in tt))
        if score > best_score: best, best_score = a, score
    return best


def with_utm(url, fmt):
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}utm_source=youtube&utm_medium=video&utm_campaign={'shorts' if fmt == 'shorts' else 'long'}"


def pick(nexts, chosen_id, text=""):
    """الفيديو الذي اختاره Gemini؛ إن أخطأ المعرّف: الأقرب لنص الختام، وإلا الأحدث."""
    if not nexts: return None
    for v in nexts:
        if v["id"] == (chosen_id or "").strip(): return v
    words = set(_tokens(text))
    scored = sorted(nexts, key=lambda v: -len(words & set(_tokens(v["title"]))))
    return scored[0]
