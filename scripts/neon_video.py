"""Neon 3D template (v1): grey 3D mannequin on a dark studio + blue neon overlays.

    python neon_video.py spec.json out.mp4

spec: brand, handle, site, lang (en|ar), scenes[]
  hook     : img, lines[], say
  exercise : a, b (start / end position images), name, sets, fx[] (ring|depth|arrow|spine), say
  outro    : lines[], say
Images: 9:16, light-grey mannequin on a dark background (made by neon_gen.py).
"""
import asyncio, json, math, os, shutil, subprocess, sys, time
from functools import lru_cache
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageChops

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
IMG = Path(os.environ.get("NEON_IMG", REPO / "neon_out"))
FONTS = Path(os.environ.get("FONTS_DIR", REPO / "assets" / "fonts"))
W, H, FPS = 1080, 1920, 30
BG = (14, 16, 22)
NEON = (64, 150, 255)          # blue glow
NEON2 = (70, 235, 140)         # green (second accent, used for the "good form" cue)
VOICES = {"en": ("en-US-AndrewNeural", "+6%"), "ar": ("ar-EG-ShakirNeural", "+8%")}


def ease(t): return 1 - (1 - min(1, max(0, t))) ** 3


def _dur(p):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                 "default=nw=1:nk=1", str(p)], capture_output=True, text=True, check=True).stdout)


def speak(text, lang, out):
    voice, rate = VOICES[lang]
    for attempt in range(4):
        try:
            import edge_tts
            asyncio.run(asyncio.wait_for(edge_tts.Communicate(text, voice, rate=rate).save(str(out)), timeout=45))
            if Path(out).stat().st_size > 1000: return _dur(out)
        except Exception as e:                                  # noqa: BLE001
            print("  ! tts", attempt + 1, str(e)[:80]); time.sleep(2 + 2 * attempt)
    from gtts import gTTS
    gTTS(text=text, lang=lang).save(str(out)); return _dur(out)


def font(name, size): return ImageFont.truetype(str(FONTS / name), int(size))


# ---------------- images ----------------
@lru_cache(maxsize=None)
def plate(name):
    """Image fitted to the 9:16 frame on the studio colour + the figure's bounding box (frame coords)."""
    im = Image.open(IMG / name).convert("RGB")
    sc = max(W / im.width, H / im.height)
    im = im.resize((round(im.width * sc), round(im.height * sc)), Image.LANCZOS)
    x0, y0 = (im.width - W) // 2, (im.height - H) // 2
    im = im.crop((x0, y0, x0 + W, y0 + H))
    a = np.asarray(im).astype(np.float32)
    lum = a @ np.array([.3, .59, .11])
    bgl = np.percentile(lum, 20)
    m = lum > bgl + 38
    m[:int(H * .04)] = False; m[int(H * .97):] = False
    ys, xs = np.nonzero(m)
    box = (np.percentile(xs, 1), np.percentile(ys, .5), np.percentile(xs, 99), np.percentile(ys, 99.5)) if len(xs) > 500 \
        else (W * .25, H * .15, W * .75, H * .9)
    # cool grade: push shadows to blue, keep the mannequin silvery
    g = a / 255
    g = g * np.array([0.93, 0.97, 1.06]) + np.array([0, 0.005, 0.02])
    g = np.clip(g, 0, 1) ** 1.05
    return Image.fromarray((g * 255).astype(np.uint8)), box


def camera(img, z, dx=0., dy=0.):
    if z <= 1.0005 and not dx and not dy: return img
    w, h = W / z, H / z
    cx, cy = W / 2 + dx, H / 2 + dy
    return img.resize((W, H), Image.BILINEAR, box=(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2))


def cam_pt(p, z, dx=0., dy=0.):
    return ((p[0] - (W / 2 + dx)) * z + W / 2, (p[1] - (H / 2 + dy)) * z + H / 2)


# ---------------- glow drawing ----------------
def glow(layer, radius=(6, 18, 40), boost=(1.0, .9, .7)):
    """layer: RGBA strokes → RGBA with bloom."""
    big = layer.width * layer.height > 900_000
    src = layer.resize((layer.width // 2, layer.height // 2), Image.BILINEAR) if big else layer
    a = np.asarray(src).astype(np.float32)
    al = a[..., 3:4] / 255
    pm = Image.fromarray(np.clip(a[..., :3] * al, 0, 255).astype(np.uint8))      # premultiplied colour
    am = src.getchannel("A")
    out = Image.new("RGBA", src.size, (0, 0, 0, 0))
    for r, k in zip(radius, boost):
        rad = r / 2 if big else r
        c = np.asarray(pm.filter(ImageFilter.GaussianBlur(rad))).astype(np.float32)
        aa = np.asarray(am.filter(ImageFilter.GaussianBlur(rad))).astype(np.float32)[..., None]
        col = np.clip(c / np.maximum(aa / 255, 1e-3), 0, 255)
        aa = np.clip(aa * k * 2.6, 0, 255)
        out = Image.alpha_composite(out, Image.fromarray(np.concatenate([col, aa], -1).astype(np.uint8), "RGBA"))
    if big: out = out.resize(layer.size, Image.BILINEAR)
    return Image.alpha_composite(out, layer)


@lru_cache(maxsize=128)
def neon_text(lines, fname, size, maxw, color=NEON, core=(255, 255, 255)):
    """Glowing multi-line title as RGBA (cached)."""
    lines = list(lines)
    while True:
        f = font(fname, size)
        if all(f.getlength(l) <= maxw for l in lines) or size < 40: break
        size -= 4
    lh = int(size * 1.02)
    pad = 130
    tw = int(max(f.getlength(l) for l in lines)) + pad * 2
    th = lh * len(lines) + pad * 2
    col = Image.new("RGBA", (tw, th), (0, 0, 0, 0)); d = ImageDraw.Draw(col)
    for i, l in enumerate(lines):
        x = (tw - f.getlength(l)) / 2
        d.text((x, pad + i * lh), l, font=f, fill=color + (255,), stroke_width=max(3, size // 22), stroke_fill=color + (255,))
    bloom = glow(col, (6, 16, 34), (.9, .5, .28))
    d2 = ImageDraw.Draw(bloom)
    for i, l in enumerate(lines):
        x = (tw - f.getlength(l)) / 2
        d2.text((x, pad + i * lh), l, font=f, fill=core + (255,))
    return bloom


def paste_c(fr, layer, cx, cy, alpha=1., scale=1.):
    if scale != 1:
        layer = layer.resize((max(1, int(layer.width * scale)), max(1, int(layer.height * scale))), Image.BILINEAR)
    if alpha < 1:
        a = layer.getchannel("A").point(lambda v: int(v * alpha)); layer = layer.copy(); layer.putalpha(a)
    fr.alpha_composite(layer, (int(cx - layer.width / 2), int(cy - layer.height / 2)))


def dashed(d, p1, p2, col, w, dash=34, gap=22, frac=1.):
    L = math.dist(p1, p2) * frac
    if L < 1: return
    ux, uy = (p2[0] - p1[0]) / math.dist(p1, p2), (p2[1] - p1[1]) / math.dist(p1, p2)
    s = 0.
    while s < L:
        e = min(L, s + dash)
        d.line([(p1[0] + ux * s, p1[1] + uy * s), (p1[0] + ux * e, p1[1] + uy * e)], fill=col, width=w)
        s = e + gap


def arrow_head(d, tip, ang, s, col):
    a1, a2 = ang + 2.5, ang - 2.5
    d.polygon([tip, (tip[0] + s * math.cos(a1), tip[1] + s * math.sin(a1)),
               (tip[0] + s * math.cos(a2), tip[1] + s * math.sin(a2))], fill=col)


def fx_layer(fx, box, t, phase, z, dx, dy):
    """Animated neon overlays positioned from the figure's bounding box."""
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    x0, y0, x1, y1 = box; bw, bh = x1 - x0, y1 - y0
    on = ease(t / .5)
    C = NEON + (255,)
    for kind in fx:
        if kind == "ring":            # glowing floor ring under the feet
            cx, cy = cam_pt(((x0 + x1) / 2, y1 - bh * .01), z, dx, dy)
            rx = bw * .42 * z * (0.6 + .4 * on) * (1 + .04 * math.sin(t * 6)); ry = rx * .26
            d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), outline=C, width=9)
        elif kind == "depth":         # dashed depth line at hip height
            yy = y0 + bh * .56
            p1, p2 = cam_pt((x0 - bw * .18, yy), z, dx, dy), cam_pt((x1 + bw * .18, yy), z, dx, dy)
            dashed(d, p1, p2, C, 10, frac=on)
        elif kind == "arrow":         # vertical motion arrow following the rep
            down = phase < .5
            xx = x1 + bw * .16
            ya, yb = y0 + bh * .22, y0 + bh * .62
            p1, p2 = cam_pt((xx, ya), z, dx, dy), cam_pt((xx, yb), z, dx, dy)
            if not down: p1, p2 = p2, p1
            dashed(d, p1, p2, C, 10, dash=26, gap=18, frac=on)
            arrow_head(d, p2, math.atan2(p1[1] - p2[1], p1[0] - p2[0]), 42, C)
        elif kind == "spine":         # neutral spine cue (green)
            p1, p2 = cam_pt((x0 + bw * .45, y0 + bh * .08), z, dx, dy), cam_pt((x0 + bw * .52, y0 + bh * .5), z, dx, dy)
            d.line([p1, p2], fill=NEON2 + (255,), width=10)
            for p in (p1, p2): d.ellipse((p[0] - 14, p[1] - 14, p[0] + 14, p[1] + 14), fill=NEON2 + (255,))
    return glow(lay, (5, 14, 30))


# ---------------- frames ----------------
def vignette():
    yy, xx = np.mgrid[0:H, 0:W]
    r = np.sqrt(((xx - W / 2) / (W * .75)) ** 2 + ((yy - H * .45) / (H * .7)) ** 2)
    v = np.clip(1 - .55 * np.clip(r - .45, 0, 1), 0, 1)
    return Image.fromarray((v * 255).astype(np.uint8))


VIG = None


def finish(fr):
    global VIG
    VIG = VIG or vignette()
    rgb = fr.convert("RGB")
    return Image.composite(rgb, Image.new("RGB", (W, H), (0, 0, 0)), VIG)


def watermark(fr, spec):
    f = font("Oswald-Bold.ttf", 34)
    d = ImageDraw.Draw(fr)
    s = spec.get("handle", "@zmafit")
    d.text((W - 40 - f.getlength(s), H - 150), s, font=f, fill=(255, 255, 255, 170))


def rep_phase(t, period=2.6):
    """0 = start position, 1 = end position; holds at both ends, quick moves between."""
    u = (t % period) / period
    if u < .30: return 0.
    if u < .50: return ease((u - .30) / .20)
    if u < .80: return 1.
    return 1 - ease((u - .80) / .20)


def exercise_frame(spec, sc, t, idx):
    A, boxA = plate(sc["a"]); B, boxB = plate(sc.get("b", sc["a"]))
    p = rep_phase(t)
    base = Image.blend(A, B, p) if p not in (0., 1.) else (A if p == 0 else B)
    box = tuple(boxA[i] * (1 - p) + boxB[i] * p for i in range(4))
    z = 1.02 + .07 * (t / max(sc["dur"], .1)) + .05 * (1 - ease(t / .6))
    lim = (W - W / z) / 2 - 1
    dx = max(-lim, min(lim, (12 if idx % 2 else -12) * t))
    fr = camera(base, z, dx, 0).convert("RGBA")
    if t > .4: fr.alpha_composite(fx_layer(tuple(sc.get("fx", ["ring", "arrow"])), box, t - .4, p, z, dx, 0))
    # title (exercise name) – drops in, top area
    title = neon_text(tuple(sc["name"].upper().split("|")), "Anton-Regular.ttf", 150, W - 160)
    k = ease(t / .45)
    paste_c(fr, title, W / 2, 300 - (1 - k) * 60, alpha=k, scale=.92 + .08 * k)
    # sets "3 X 12" – bottom left, typed in
    if t > .6 and sc.get("sets"):
        s = sc["sets"].upper(); n = min(len(s), int((t - .6) * 18) + 1)
        st = neon_text((s[:n],), "Anton-Regular.ttf", 92, 600)
        fr.alpha_composite(st, (40 - 70, H - 380 - 70))
    if sc.get("cue") and t > 1.2:
        cue = neon_text((sc["cue"].upper(),), "Oswald-Bold.ttf", 64, W - 200, color=NEON2)
        paste_c(fr, cue, W / 2, H - 560, alpha=ease((t - 1.2) / .4))
    watermark(fr, spec)
    return fr


def hook_frame(spec, sc, t, idx):
    A, box = plate(sc["img"])
    z = 1.10 - .08 * ease(t / max(sc["dur"], .1))
    fr = camera(A, z).convert("RGBA")
    # pulsing glow on the highlighted muscles: brighten the blue/green parts of the render
    lines = tuple(l.upper() for l in sc["lines"])
    tl = neon_text(lines, "Anton-Regular.ttf", 165, W - 140)
    k = ease(t / .5)
    paste_c(fr, tl, W / 2, 330, alpha=k, scale=1.15 - .15 * k)
    watermark(fr, spec)
    return fr


def outro_frame(spec, sc, t, idx):
    fr = Image.new("RGBA", (W, H), BG + (255,))
    if sc.get("img"):
        A, _ = plate(sc["img"]); fr = camera(A, 1.04 + .03 * t).convert("RGBA")
        fr.alpha_composite(Image.new("RGBA", (W, H), (0, 0, 0, 120)))
    k = ease(t / .5)
    paste_c(fr, neon_text(tuple(l.upper() for l in sc["lines"]), "Anton-Regular.ttf", 140, W - 160), W / 2, H * .36, alpha=k)
    # search-bar style handle pill
    f = font("Oswald-Bold.ttf", 58); s = spec.get("handle", "@zmafit")
    bw = f.getlength(s) + 150; bx, by = (W - bw) / 2, H * .55
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    d.rounded_rectangle((bx, by, bx + bw, by + 110), radius=55, outline=NEON + (255,), width=8)
    lay = glow(lay, (6, 16, 34)); d = ImageDraw.Draw(lay)
    d.rounded_rectangle((bx + 8, by + 8, bx + bw - 8, by + 102), radius=48, fill=(10, 14, 24, 255))
    d.text((bx + 75, by + 18), s, font=f, fill=(255, 255, 255, 255))
    paste_c(fr, lay, W / 2, H / 2 + (1 - k) * 80, alpha=k)
    if spec.get("site") and t > .5:
        f2 = font("Oswald-Medium.ttf", 44); s2 = spec["site"]
        ImageDraw.Draw(fr).text(((W - f2.getlength(s2)) / 2, by + 150), s2, font=f2, fill=(170, 190, 230, 255))
    return fr


KINDS = {"hook": hook_frame, "exercise": exercise_frame, "outro": outro_frame}


def render(spec, out_path, workdir=None):
    lang = spec.get("lang", "en")
    wd = Path(workdir or (REPO / "work_neon")); shutil.rmtree(wd, ignore_errors=True); wd.mkdir(parents=True)
    scenes = spec["scenes"]; voice = []
    for i, sc in enumerate(scenes):
        sc.setdefault("dur", 3.0)
        if sc.get("say") and not os.environ.get("NO_VOICE"):
            mp3 = wd / f"v_{i:02d}.mp3"
            sc["dur"] = max(sc.get("min", 2.4), speak(sc["say"], lang, mp3) + .45)
            voice.append((i, mp3))
    total = sum(s["dur"] for s in scenes); starts = []; t0 = 0.; frame = 0
    for i, sc in enumerate(scenes):
        starts.append(t0); n = int(round(sc["dur"] * FPS)); fn = KINDS[sc.get("type", "exercise")]
        for j in range(n):
            t = j / FPS
            fr = finish(fn(spec, sc, t, i))
            if i and j < 5:                                     # flash cut between scenes
                fr = Image.blend(fr, Image.new("RGB", (W, H), (120, 170, 255)), (5 - j) / 5 * .55)
            fr.save(wd / f"f_{frame:05d}.jpg", quality=90); frame += 1
        t0 += sc["dur"]
        print(f"  scene {i + 1}/{len(scenes)} ok ({sc['dur']:.1f}s)")
    # audio: voice + whoosh at each cut + soft low drone bed
    inputs = ["-f", "lavfi", "-i", f"sine=f=55:d={total},volume=0.035", "-f", "lavfi", "-i", f"sine=f=82.5:d={total},volume=0.02"]
    filt, parts, idx = [], ["[1]", "[2]"], 3
    for i, mp3 in voice:
        inputs += ["-i", str(mp3)]; ms = int((starts[i] + .2) * 1000)
        filt.append(f"[{idx}]aresample=44100,volume=1.5,adelay={ms}|{ms}[a{idx}]"); parts.append(f"[a{idx}]"); idx += 1
    for ct in starts[1:]:
        inputs += ["-f", "lavfi", "-i", "anoisesrc=d=0.45:c=pink:a=0.6"]; ms = int(max(0, ct - .15) * 1000)
        filt.append(f"[{idx}]highpass=f=500,lowpass=f=6000,afade=t=in:d=0.2,afade=t=out:st=0.2:d=0.25,volume=0.25,adelay={ms}|{ms}[a{idx}]")
        parts.append(f"[a{idx}]"); idx += 1
    fc = (";".join(filt) + ";" if filt else "") + f"{''.join(parts)}amix=inputs={len(parts)}:normalize=0:duration=first,aformat=channel_layouts=stereo[aout]"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-framerate", str(FPS), "-i", str(wd / "f_%05d.jpg"), *inputs,
                    "-filter_complex", fc, "-map", "0:v", "-map", "[aout]", "-c:v", "libx264", "-preset", "medium",
                    "-crf", "19", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.2f}", str(out_path)], check=True)
    return out_path


if __name__ == "__main__":
    render(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig")), sys.argv[2])
