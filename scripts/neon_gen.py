"""3D mannequin images for the neon template — Cloudflare Workers AI (FLUX.2 klein, free tier).

    python scripts/neon_gen.py neon/plan.json neon_out/

plan.json: {"master": "prompt of the neutral mannequin", "shots": [{"id", "pose", "photo"(opt), "glow"(opt), "variants"}]}
- master.png is drawn first from text; every shot uses it as image 0 so the same mannequin appears everywhere.
- "photo" (assets/anatomy/refs/<file>) is passed as image 1 to copy an exact body position.
"""
import base64, io, json, os, sys, time, urllib.request, uuid
from pathlib import Path
from PIL import Image

REPO = Path(__file__).resolve().parent.parent
REFS = REPO / "assets" / "anatomy" / "refs"
CF_ACC = os.environ.get("CF_ACCOUNT_ID", ""); CF_TOK = os.environ.get("CF_API_TOKEN", "")
URL = "https://api.cloudflare.com/client/v4/accounts/{}/ai/run/@cf/black-forest-labs/flux-2-klein-4b"

STYLE = ("Photorealistic 3D render, Blender/Octane look. A smooth, matte, light silver-grey FACELESS male anatomy mannequin "
         "(no eyes, no hair, no mouth, egg-shaped head) with an athletic bodybuilder physique and clearly sculpted muscles, "
         "no clothes, no genitals, smooth groin like a mannequin, bare mannequin feet. "
         "Equipment is black rubber plates with a dark steel bar. Dark charcoal studio, seamless dark floor, soft top light, "
         "cool blue rim light from behind, soft contact shadow. Full body visible with margin above the head and below the feet, "
         "centered, vertical 9:16 framing. No text, no logo, no watermark, no people, no gym background.")


def png(im, side):
    im = im.convert("RGB"); im.thumbnail((side, side)); b = io.BytesIO(); im.save(b, "PNG"); return b.getvalue()


def call(prompt, images, seed, dest, w=768, h=1344):
    b = uuid.uuid4().hex; body = b""
    for k, v in {"prompt": prompt, "width": str(w), "height": str(h), "seed": str(seed)}.items():
        body += f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
    for i, data in enumerate(images):
        body += (f"--{b}\r\nContent-Disposition: form-data; name=\"input_image_{i}\"; filename=\"r{i}.png\"\r\n"
                 f"Content-Type: image/png\r\n\r\n").encode() + data + b"\r\n"
    body += f"--{b}--\r\n".encode()
    req = urllib.request.Request(URL.format(CF_ACC), data=body,
                                 headers={"Authorization": f"Bearer {CF_TOK}", "Content-Type": f"multipart/form-data; boundary={b}"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=240) as r:
                img = (json.loads(r.read()).get("result") or {}).get("image")
            if img:
                dest.write_bytes(base64.b64decode(img)); return True
        except Exception as ex:                                  # noqa: BLE001
            msg = getattr(ex, "read", lambda: b"")()[:300]
            print("  ! cloudflare:", ex, msg)
            if b"daily free allocation" in msg: sys.exit("quota exhausted for today")
        time.sleep(5 * (attempt + 1))
    return False


def main():
    plan = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    out = Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
    if not (CF_ACC and CF_TOK): sys.exit("CF_ACCOUNT_ID / CF_API_TOKEN missing")
    master = out / "master.png"
    if not master.exists():
        print("• master")
        call(STYLE + " Pose: " + plan["master"], [], 1234, master)
    mref = png(Image.open(master), 640)
    for s in plan["shots"]:
        for v in range(s.get("variants", 2)):
            dest = out / f"{s['id']}_{v + 1}.png"
            if dest.exists(): continue
            imgs = [mref]
            if s.get("from") and (out / f"{s['from']}.png").exists():
                imgs.append(png(Image.open(out / f"{s['from']}.png"), 768))
                lead = ("Image 0 is the CHARACTER and STYLE reference. Image 1 is the OTHER FRAME of the SAME shot: keep exactly "
                        "the same camera angle, framing, zoom, lighting, floor and equipment as image 1, same mannequin; change ONLY "
                        "the body position as described. ")
            elif s.get("photo") and (REFS / s["photo"]).exists():
                imgs.append(png(Image.open(REFS / s["photo"]), 640))
                lead = ("Image 0 is the CHARACTER and STYLE reference: draw exactly this mannequin, same material, lighting and studio. "
                        "Image 1 is a POSE reference photo only: copy its body position, limb angles, camera angle and equipment, "
                        "but NOT the person, clothes or room. ")
            else:
                lead = ("Image 0 is the CHARACTER and STYLE reference: draw exactly this mannequin, same material, lighting and "
                        "studio, in a NEW body position. ")
            glow = (f" The {s['glow']} glow bright electric blue from inside, like neon light under the skin; "
                    "every other muscle stays silver-grey.") if s.get("glow") else ""
            print(f"• {s['id']} v{v + 1}")
            call(lead + STYLE + " Pose: " + s["pose"] + glow, imgs, 777 + v * 101 + len(s["id"]), dest)
    print("done:", sorted(p.name for p in out.glob("*.png")))


if __name__ == "__main__":
    main()
