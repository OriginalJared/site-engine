#!/usr/bin/env python3
"""Make tall 2:3 Pinterest pin images (1000x1500) for guides that have a Pexels scene photo.

Runs in the GitHub Action before the generator. For each data/guides/*.json with a "photo",
downloads the photo, adds a dark gradient, a kicker, the headline and the site name, and
writes pins/<slug>.jpg. Skips pins that are already up to date (data/pins-state.json).
Never fails the build.
"""
import hashlib, io, json, os, re, sys, textwrap, urllib.request, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "pins"
STATE = ROOT / "data" / "pins-state.json"
W, H = 1000, 1500
UA = {"User-Agent": "Mozilla/5.0 (pin-maker)"}

SITES = {
    "freedomprepared.com": {"accent": (178, 34, 52), "kickers": {"survival": "SURVIVAL GUIDE", "": "PREPAREDNESS GUIDE"},
                            "brand": "FREEDOM PREPARED", "flag": True},
    "halcottmagazine.com": {"accent": (232, 185, 35), "kickers": {"": "BUYING GUIDE"},
                            "brand": "HALCOTT MAGAZINE", "flag": False},
}


def fetch(url, timeout=30):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def load_font(size, cache={}):
    from PIL import ImageFont
    if "path" not in cache:
        path = ""
        fp = ROOT / ".cache" / "Oswald-Bold.ttf"
        try:
            if not fp.exists():
                css = fetch("https://fonts.googleapis.com/css?family=Oswald:700").decode()   # old-style API returns TTF
                m = re.search(r"url\((https://[^)]+\.ttf)\)", css)
                if m:
                    fp.parent.mkdir(exist_ok=True)
                    fp.write_bytes(fetch(m.group(1)))
            if fp.exists():
                path = str(fp)
        except Exception as e:
            print(f"pins: Oswald download failed ({e}); using fallback font")
        if not path:
            for c in ["/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf",
                      "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]:
                if os.path.exists(c):
                    path = c
                    break
        cache["path"] = path
    return ImageFont.truetype(cache["path"], size) if cache["path"] else ImageFont.load_default()


def split_title(title):
    t = title.strip()
    if ":" in t:
        a, b = t.split(":", 1)
        return a.strip(), b.strip()
    return t, ""


def wrap_to_fit(draw, text, max_w, start, min_size, max_lines):
    size = start
    while size >= min_size:
        f = load_font(size)
        words, lines, cur = text.split(), [], ""
        for w in words:
            trial = (cur + " " + w).strip()
            if draw.textlength(trial, font=f) <= max_w:
                cur = trial
            else:
                if cur:
                    lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        if len(lines) <= max_lines and all(draw.textlength(l, font=f) <= max_w for l in lines):
            return f, lines, size
        size -= 4
    f = load_font(min_size)
    return f, textwrap.wrap(text, 22)[:max_lines], min_size


def render(photo_bytes, site, kicker, head, sub):
    from PIL import Image, ImageDraw, ImageFilter
    cfg = SITES[site]
    bg = Image.open(io.BytesIO(photo_bytes)).convert("RGB")
    s = max(W / bg.width, H / bg.height)
    bg = bg.resize((int(bg.width * s) + 1, int(bg.height * s) + 1), Image.LANCZOS)
    l, t = (bg.width - W) // 2, (bg.height - H) // 2
    img = bg.crop((l, t, l + W, t + H))
    # dark gradient over the lower 70% for text legibility
    grad = Image.new("L", (1, H))
    for y in range(H):
        p = max(0.0, (y - H * 0.28) / (H * 0.72))
        grad.putpixel((0, y), int(235 * min(1.0, p ** 0.9)))
    shade = Image.new("RGB", (W, H), (8, 14, 26))
    img = Image.composite(shade, img, grad.resize((W, H)))
    d = ImageDraw.Draw(img)
    # top stripe
    if cfg["flag"]:
        for i, c in enumerate([(178, 34, 52), (244, 241, 234), (42, 77, 143)]):
            d.rectangle([i * W // 3, 0, (i + 1) * W // 3, 14], fill=c)
    else:
        d.rectangle([0, 0, W, 14], fill=cfg["accent"])
    pad = 70
    # headline block, laid out bottom-up
    hf, hl, hs = wrap_to_fit(d, head.upper(), W - 2 * pad, 132, 72, 4)
    sf, sl, ss = wrap_to_fit(d, sub, W - 2 * pad, 46, 34, 3) if sub else (None, [], 0)
    kf = load_font(34)
    brand_h = 120
    y = H - brand_h - 40
    sub_h = len(sl) * int(ss * 1.25)
    head_h = len(hl) * int(hs * 1.05)
    y_sub = y - sub_h
    y_head = y_sub - 28 - head_h
    y_kick = y_head - 30 - 58
    # kicker pill
    kw = d.textlength(kicker, font=kf) + 48
    d.rounded_rectangle([pad, y_kick, pad + kw, y_kick + 58], radius=10, fill=cfg["accent"])
    d.text((pad + 24, y_kick + 9), kicker, font=kf, fill=(20, 20, 20) if not cfg["flag"] else (255, 255, 255))
    for i, line in enumerate(hl):
        d.text((pad, y_head + i * int(hs * 1.05)), line, font=hf, fill=(255, 255, 255))
    for i, line in enumerate(sl):
        d.text((pad, y_sub + i * int(ss * 1.25)), line, font=sf, fill=(214, 220, 230))
    # brand bar
    d.rectangle([0, H - brand_h, W, H], fill=(8, 14, 26))
    d.rectangle([0, H - brand_h, W, H - brand_h + 4], fill=cfg["accent"])
    bt = site.upper()
    bsz = 52
    bf = load_font(bsz)
    while d.textlength(bt, font=bf) > W - 2 * pad and bsz > 24:
        bsz -= 2
        bf = load_font(bsz)
    d.text(((W - d.textlength(bt, font=bf)) / 2, H - brand_h + (brand_h - bsz) / 2 - 4), bt, font=bf, fill=(244, 241, 234))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=86, optimize=True, progressive=True)
    return out.getvalue()


def main(local_photo=None):
    try:
        import PIL  # noqa
    except ImportError:
        print("pins: Pillow not installed; skipping.")
        return 0
    site = ""
    sm = ROOT / "sitemap.xml"
    for p in [ROOT / "CNAME", sm]:
        if p.exists():
            m = re.search(r"(freedomprepared\.com|halcottmagazine\.com)", p.read_text(errors="ignore"))
            if m:
                site = m.group(1)
                break
    if not site:
        site = "freedomprepared.com" if (ROOT / "data" / "products" / "bug-out-bags.json").exists() else "halcottmagazine.com"
    cfg = SITES[site]
    try:
        state = json.loads(STATE.read_text()) if STATE.exists() else {}
    except Exception:
        state = {}
    OUT.mkdir(exist_ok=True)
    try:
        overrides = json.loads((ROOT / "data" / "pins.json").read_text(encoding="utf-8"))
    except Exception:
        overrides = {}
    made = 0
    for gp in sorted((ROOT / "data" / "guides").glob("*.json")):
        try:
            g = json.loads(gp.read_text(encoding="utf-8"))
        except Exception:
            continue
        photo = g.get("photo") or {}
        url = str(photo.get("url") or "")
        if not url.startswith("https://images.pexels.com/"):
            continue
        slug = g.get("slug") or gp.stem
        ov = overrides.get(slug) or {}
        head, sub = split_title(ov.get("headline") or g.get("title") or slug)
        if ov.get("sub"):
            sub = ov["sub"]
        kicker = cfg["kickers"].get(str(g.get("kind") or ""), cfg["kickers"][""])
        sig = hashlib.sha1(json.dumps([url, head, sub, kicker, 3]).encode()).hexdigest()[:12]
        target = OUT / f"{slug}.jpg"
        if state.get(slug) == sig and target.exists():
            continue
        try:
            if local_photo:
                pb = pathlib.Path(local_photo).read_bytes()
            else:
                pb = fetch(url.split("?", 1)[0] + "?auto=compress&cs=tinysrgb&w=1000&h=1500&fit=crop")
            target.write_bytes(render(pb, site, kicker, head, sub))
            state[slug] = sig
            made += 1
        except Exception as e:
            print(f"pins: {slug} failed ({e})")
    STATE.write_text(json.dumps(state, indent=1, sort_keys=True) + "\n")
    print(f"pins: made {made} new pin image(s) for {site}.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else None))
