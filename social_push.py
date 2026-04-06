#!/usr/bin/env python3
"""
Seeitkeepit — Branded Social Image + Video Generator + Slack Pusher
=====================================================================
Formats produced per deal:
  Images -> Reel (1080x1920)  |  Story (1080x1920)
  Videos -> Reel (1080x1920, animated)  |  Story (1080x1920, animated)

Saturday run:
  Picks 35 best deals from the bank (fresh after scraper run),
  mixed across categories, assigns Sat–Fri x 5 time slots,
  generates + posts Reel image, Story image, Reel video, Story video
  for each deal to #seeitkeepit-social with scheduled date/time label.

Usage:
  python social_push.py              # full week (35 deals) -> post all to Slack
  python social_push.py --test       # 1 deal, save locally, skip Slack
  python social_push.py --top 10     # override number of deals
  python social_push.py --save       # save locally AND post to Slack

Requirements:
  pip install Pillow requests imageio[ffmpeg] numpy python-dotenv
"""

import os, sqlite3, requests, argparse, math, time, tempfile, sys as _sys
from pathlib import Path
from io import BytesIO
from datetime import datetime, timedelta
from PIL import Image, ImageDraw, ImageFont, ImageFilter

# ── Env loading ───────────────────────────────────────────────────────────────
from pathlib import Path as _Path
import os as _os
_env_path = _Path(__file__).parent / ".env"
if _env_path.exists():
    with open(_env_path) as _f:
        for _line in _f:
            _line = _line.strip()
            if _line and not _line.startswith("#") and "=" in _line:
                _k, _, _v = _line.partition("=")
                _os.environ.setdefault(_k.strip(), _v.strip())

# ── CONFIG ────────────────────────────────────────────────────────────────────
DB_PATH        = Path(__file__).parent / "deals_bank.db"
OUTPUT_DIR     = Path(__file__).parent / "social_posts"
VIDEO_DURATION = 10
VIDEO_FPS      = 30

# 5 post times per day
POST_TIMES = ["9:30 AM", "12:30 PM", "3:30 PM", "6:30 PM", "9:30 PM"]

# Category mix for 35 deals across 7 days
CATEGORY_QUOTAS = {
    "electrics":       20,
    "home_appliances": 8,
    "home_kitchen":    7,
}

# ── COLOURS ───────────────────────────────────────────────────────────────────
NAVY          = (27,  58,  107)
ORANGE        = (240, 125,  56)
WHITE         = (255, 255, 255)
RED           = (220,  38,  38)

REEL_BG       = (254, 154,  30)
REEL_CARD_BG  = (255, 255, 255)
REEL_BLOB     = ( 76,  72,  61)

STORY_BG_TOP  = (255, 255, 255)
STORY_BLOB    = (134, 130, 120)
STORY_ORANGE  = (234, 105,  40)

# ── FONTS ─────────────────────────────────────────────────────────────────────
def _find_font(bold=True):
    if _sys.platform == "win32":
        win = os.environ.get("WINDIR", "C:\\Windows")
        paths = (
            [os.path.join(win, "Fonts", f) for f in
             ["arialbd.ttf", "calibrib.ttf", "verdanab.ttf"]]
            if bold else
            [os.path.join(win, "Fonts", f) for f in ["arial.ttf", "calibri.ttf"]]
        )
    elif _sys.platform == "darwin":
        paths = (
            ["/Library/Fonts/Arial Bold.ttf", "/System/Library/Fonts/Helvetica.ttc"]
            if bold else
            ["/Library/Fonts/Arial.ttf", "/System/Library/Fonts/Helvetica.ttc"]
        )
    else:
        paths = (
            ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
             "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
             "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf"]
            if bold else
            ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
             "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"]
        )
    for p in paths:
        if os.path.exists(p): return p
    return None

FONT_BOLD    = _find_font(bold=True)
FONT_REGULAR = _find_font(bold=False)
OUTPUT_DIR.mkdir(exist_ok=True)


# ── HELPERS ───────────────────────────────────────────────────────────────────

def load_font(path, size):
    try:    return ImageFont.truetype(path, size)
    except: return ImageFont.load_default()


def fetch_product_image(url, max_size, retries=3):
    """Fetch a product image with retry + backoff to handle transient failures."""
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/122.0.0.0 Safari/537.36"
        )
    }
    for attempt in range(1, retries + 1):
        try:
            r = requests.get(url, timeout=15, headers=headers)
            r.raise_for_status()
            img = Image.open(BytesIO(r.content)).convert("RGBA")
            img.thumbnail(max_size, Image.LANCZOS)
            return img
        except Exception as e:
            if attempt < retries:
                wait = attempt * 3   # 3s, 6s between retries
                print(f"\n    [img] attempt {attempt} failed ({e}) — retrying in {wait}s...",
                      end=" ", flush=True)
                time.sleep(wait)
            else:
                print(f"\n    [img] all {retries} attempts failed for: {url}")
    return None


def draw_strikethrough_price(draw, x, y, text, font, color):
    draw.text((x, y), text, font=font, fill=color)
    bbox = draw.textbbox((x, y), text, font=font)
    my = (bbox[1] + bbox[3]) // 2
    draw.line([(bbox[0], my), (bbox[2], my)], fill=color,
              width=max(2, (bbox[3] - bbox[1]) // 10))


def draw_discount_badge(draw, cx, cy, r, pct):
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=RED)
    fp = load_font(FONT_BOLD, int(r * 0.55))
    fo = load_font(FONT_BOLD, int(r * 0.38))
    pt = f"{int(pct)}%"; ot = "OFF"
    pb = draw.textbbox((0, 0), pt, font=fp)
    ob = draw.textbbox((0, 0), ot, font=fo)
    th = (pb[3] - pb[1]) + (ob[3] - ob[1]) + 4
    py = cy - th // 2
    draw.text((cx - (pb[2] - pb[0]) // 2, py), pt, font=fp, fill=WHITE)
    draw.text((cx - (ob[2] - ob[0]) // 2, py + (pb[3] - pb[1]) + 4), ot, font=fo, fill=WHITE)


def _fit_text(draw, text, max_w, max_lines, size_start=52, size_min=18):
    for size in range(size_start, size_min - 1, -2):
        font = load_font(FONT_BOLD, size)
        words = text.upper().split()
        lines, cur = [], ""
        for w in words:
            test = (cur + " " + w).strip()
            if draw.textbbox((0, 0), test, font=font)[2] > max_w:
                if cur: lines.append(cur)
                cur = w
            else:
                cur = test
        if cur: lines.append(cur)
        if len(lines) <= max_lines:
            return lines[:max_lines], font
    font = load_font(FONT_BOLD, size_min)
    words = text.upper().split(); lines, cur = [], ""
    for w in words:
        test = (cur + " " + w).strip()
        if draw.textbbox((0, 0), test, font=font)[2] > max_w:
            if cur: lines.append(cur)
            cur = w
        else:
            cur = test
    if cur: lines.append(cur)
    return lines[:max_lines], font


def bezier_blob(cx, cy, radii, steps=120):
    n = len(radii)
    ab = [2 * math.pi * i / n for i in range(n)]
    pts = []
    for i in range(steps):
        a = 2 * math.pi * i / steps
        w = [math.exp(-8 * min((a - b) % (2 * math.pi), (b - a) % (2 * math.pi)) ** 2) for b in ab]
        tot = sum(w)
        r = sum(radii[j] * w[j] for j in range(n)) / tot
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _ease_out(t):
    return 1 - (1 - t) ** 3


def _composite(bg, layers):
    out = bg.copy().convert("RGBA")
    for layer, lx, ly, alpha in layers:
        lyr = layer.copy()
        if alpha < 1.0:
            r2, g2, b2, a2 = lyr.split()
            a2 = a2.point(lambda p: int(p * alpha))
            lyr = Image.merge("RGBA", (r2, g2, b2, a2))
        out.alpha_composite(lyr, (int(lx), int(ly)))
    return out.convert("RGB")


# ── REEL ──────────────────────────────────────────────────────────────────────

def _reel_make_bg(W, H):
    return Image.new("RGB", (W, H), REEL_BG)


def _reel_make_header_layer(W, H):
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw  = ImageDraw.Draw(layer)
    f_brand = load_font(FONT_BOLD, 88)
    brand   = "Seeitkeepit"
    bb = draw.textbbox((0, 0), brand, font=f_brand)
    draw.text(((W - (bb[2] - bb[0])) // 2, 60), brand, font=f_brand, fill=WHITE)
    f_sub = load_font(FONT_BOLD, 64)
    for i, word in enumerate(["T O D A Y ' S", "D E A L"]):
        wb = draw.textbbox((0, 0), word, font=f_sub)
        draw.text(((W - (wb[2] - wb[0])) // 2, 185 + i * 90), word, font=f_sub, fill=WHITE)
    return layer


def _reel_make_card_layer(W, H, prod):
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw  = ImageDraw.Draw(layer)
    card_x1, card_y1 = 90,  390
    card_x2, card_y2 = 990, 1160
    draw.rounded_rectangle([card_x1, card_y1, card_x2, card_y2], radius=32, fill=WHITE)
    if prod:
        card_w = card_x2 - card_x1
        card_h = card_y2 - card_y1
        px = card_x1 + (card_w - prod.width) // 2
        py = card_y1 + (card_h - prod.height) // 2
        layer.paste(prod.convert("RGBA"), (px, py), prod.convert("RGBA"))
    return layer


def _reel_make_price_layer(W, H, deal):
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw  = ImageDraw.Draw(layer)

    # Panel occupies bottom portion; safe zone keeps 450px clear for Instagram UI
    panel_top = 1180
    SAFE_ZONE = 450
    panel_bot = H - SAFE_ZONE
    draw.rectangle([0, panel_top, W, H], fill=REEL_BG + (255,))

    title    = deal["title"]
    now_text = f"£{deal['now_price']:,.0f}"
    was_text = f"£{deal['was_price']:,.0f}"

    f_now  = load_font(FONT_BOLD, 110)
    f_was  = load_font(FONT_BOLD, 55)
    btn_h  = 90
    btn_gap = 16  # gap between was-price and button

    lines, f_title = _fit_text(draw, title, 920, 2, size_start=54, size_min=24)
    lh      = draw.textbbox((0, 0), "A", font=f_title)[3] + 12
    now_bb  = draw.textbbox((0, 0), now_text, font=f_now)
    was_bb  = draw.textbbox((0, 0), was_text, font=f_was)

    title_h = len(lines) * lh
    now_h   = now_bb[3] - now_bb[1]
    was_h   = was_bb[3] - was_bb[1]
    total_h = title_h + 10 + now_h + 12 + was_h + btn_gap + btn_h

    # Centre the whole block vertically in the visible panel area
    panel_h = panel_bot - panel_top
    ty = panel_top + max(20, (panel_h - total_h) // 2)

    # Title lines
    for line in lines:
        lb = draw.textbbox((0, 0), line, font=f_title)
        draw.text(((W - (lb[2] - lb[0])) // 2, ty), line, font=f_title, fill=WHITE)
        ty += lh
    ty += 10

    # NOW price
    nb = draw.textbbox((0, 0), now_text, font=f_now)
    draw.text(((W - (nb[2] - nb[0])) // 2, ty), now_text, font=f_now, fill=WHITE)
    ty += now_h + 12

    # WAS price (strikethrough)
    wb = draw.textbbox((0, 0), was_text, font=f_was)
    draw_strikethrough_price(draw, (W - (wb[2] - wb[0])) // 2, ty, was_text, f_was, WHITE)
    ty += was_h + btn_gap

    # BUY NOW button — always flows below the prices, never overlaps
    btn_w, btn_r = 500, 45
    btn_x     = (W - btn_w) // 2
    btn_color = (190, 80, 10)
    draw.rounded_rectangle([btn_x, ty, btn_x + btn_w, ty + btn_h],
                           radius=btn_r, fill=btn_color + (255,))
    f_btn = load_font(FONT_BOLD, 44)
    bt    = "BUY NOW"
    bb    = draw.textbbox((0, 0), bt, font=f_btn)
    draw.text((btn_x + (btn_w - (bb[2] - bb[0])) // 2,
               ty    + (btn_h - (bb[3] - bb[1])) // 2),
              bt, font=f_btn, fill=WHITE)

    return layer


def make_reel_image(deal):
    W, H = 1080, 1920
    bg   = _reel_make_bg(W, H)
    prod = fetch_product_image(deal.get("image_url", ""), (820, 760))
    hl   = _reel_make_header_layer(W, H)
    cl   = _reel_make_card_layer(W, H, prod)
    pl   = _reel_make_price_layer(W, H, deal)
    return _composite(bg, [(hl, 0, 0, 1.0), (cl, 0, 0, 1.0), (pl, 0, 0, 1.0)])


def make_reel_video(deal, fps=VIDEO_FPS):
    try:
        import imageio, numpy as np
    except ImportError:
        print("    imageio/numpy missing. pip install imageio[ffmpeg] numpy")
        return None

    W, H = 1080, 1920
    bg   = _reel_make_bg(W, H)
    prod = fetch_product_image(deal.get("image_url", ""), (820, 760))
    hl   = _reel_make_header_layer(W, H)
    cl   = _reel_make_card_layer(W, H, prod)
    pl   = _reel_make_price_layer(W, H, deal)

    tmp_fd, tmp = tempfile.mkstemp(suffix=".mp4")
    os.close(tmp_fd)

    try:
        writer = imageio.get_writer(
            tmp, fps=fps, codec="libx264",
            macro_block_size=1,
            output_params=["-pix_fmt", "yuv420p", "-crf", "18"]
        )

        total  = VIDEO_DURATION * fps
        P1_END = 1.0
        P2_END = 2.5
        P3_END = 4.0
        P4_END = 5.5

        for fi in range(total):
            t = fi / fps
            if t < P1_END:
                frame = bg.copy()
            elif t < P2_END:
                p = _ease_out((t - P1_END) / (P2_END - P1_END))
                frame = _composite(bg, [(hl, 0, 0, p)])
            elif t < P3_END:
                p     = _ease_out((t - P2_END) / (P3_END - P2_END))
                slide = int((1.0 - p) * W)
                frame = _composite(bg, [(hl, 0, 0, 1.0), (cl, slide, 0, 1.0)])
            elif t < P4_END:
                p    = _ease_out((t - P3_END) / (P4_END - P3_END))
                rise = int((1.0 - p) * (H // 3))
                frame = _composite(bg, [
                    (hl, 0, 0, 1.0), (cl, 0, 0, 1.0), (pl, 0, rise, p),
                ])
            else:
                frame = _composite(bg, [
                    (hl, 0, 0, 1.0), (cl, 0, 0, 1.0), (pl, 0, 0, 1.0),
                ])
            writer.append_data(np.array(frame))

        writer.close()
        return open(tmp, "rb").read()

    except Exception as e:
        print(f"    Reel video failed: {e}")
        return None
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


# ── STORY ─────────────────────────────────────────────────────────────────────

def _story_make_bg(W, H):
    img  = Image.new("RGB", (W, H), STORY_BG_TOP)
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 1060, W, H], fill=STORY_ORANGE)
    return img


def _story_make_logo_layer(W, H):
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw  = ImageDraw.Draw(layer)
    f_logo = load_font(FONT_BOLD, 96)
    sw = draw.textbbox((0, 0), "Seeit",  font=f_logo)[2]
    kw = draw.textbbox((0, 0), "keepit", font=f_logo)[2]
    lx = (W - sw - kw) // 2
    draw.text((lx,      55), "Seeit",  font=f_logo, fill=NAVY)
    draw.text((lx + sw, 55), "keepit", font=f_logo, fill=STORY_ORANGE)
    return layer


def _story_make_product_layer(W, H, prod):
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw  = ImageDraw.Draw(layer)
    panel_top = 370
    panel_bot = 1080
    arch_cx   = W // 2
    arch_cy   = panel_top
    arch_r    = W // 2 + 30
    draw.ellipse(
        [arch_cx - arch_r, arch_cy - arch_r, arch_cx + arch_r, arch_cy + arch_r],
        fill=STORY_BLOB + (255,)
    )
    draw.rectangle([0, arch_cy, W, panel_bot], fill=STORY_BLOB + (255,))
    if prod:
        panel_h = panel_bot - panel_top
        px = (W - prod.width) // 2
        py = panel_top + (panel_h - prod.height) // 2 + 30
        layer.paste(prod.convert("RGBA"), (px, py), prod.convert("RGBA"))
    return layer


def _story_make_price_layer(W, H, deal):
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw  = ImageDraw.Draw(layer)
    band_top = 1080
    draw.rectangle([0, band_top, W, H], fill=STORY_ORANGE + (255,))

    now_text = f"£{deal['now_price']:,.0f}"
    was_text = f"£{deal['was_price']:,.0f}"

    f_now = load_font(FONT_BOLD, 120)
    f_was = load_font(FONT_BOLD, 55)

    price_x = 55
    was_y   = band_top + 60
    draw_strikethrough_price(draw, price_x, was_y, was_text, f_was, WHITE)
    was_bb = draw.textbbox((price_x, was_y), was_text, font=f_was)
    now_y  = was_bb[3] + 10
    draw.text((price_x, now_y), now_text, font=f_now, fill=WHITE)

    lines, f_t = _fit_text(draw, deal["title"], 480, 3, size_start=52, size_min=24)
    lh  = draw.textbbox((0, 0), "A", font=f_t)[3] + 14
    ty  = band_top + 70
    for line in lines:
        draw.text((580, ty), line, font=f_t, fill=WHITE)
        ty += lh

    # BUY NOW button
    btn_w, btn_h, btn_r = 540, 95, 47
    btn_x     = (W - btn_w) // 2
    btn_y     = H - 220
    btn_color = (170, 70, 20)
    draw.rounded_rectangle([btn_x, btn_y, btn_x + btn_w, btn_y + btn_h],
                           radius=btn_r, fill=btn_color + (255,))
    f_btn = load_font(FONT_BOLD, 46)
    bt    = "BUY NOW"
    bb    = draw.textbbox((0, 0), bt, font=f_btn)
    draw.text((btn_x + (btn_w - (bb[2] - bb[0])) // 2,
               btn_y + (btn_h - (bb[3] - bb[1])) // 2),
              bt, font=f_btn, fill=WHITE)

    return layer


def make_story_image(deal):
    W, H = 1080, 1920
    bg   = _story_make_bg(W, H)
    prod = fetch_product_image(deal.get("image_url", ""), (880, 580))
    ll   = _story_make_logo_layer(W, H)
    pl   = _story_make_product_layer(W, H, prod)
    prl  = _story_make_price_layer(W, H, deal)
    return _composite(bg, [(pl, 0, 0, 1.0), (ll, 0, 0, 1.0), (prl, 0, 0, 1.0)])


def make_story_video(deal, fps=VIDEO_FPS):
    try:
        import imageio, numpy as np
    except ImportError:
        print("    imageio/numpy missing.")
        return None

    W, H = 1080, 1920
    bg   = _story_make_bg(W, H)
    prod = fetch_product_image(deal.get("image_url", ""), (880, 580))
    ll   = _story_make_logo_layer(W, H)
    pl   = _story_make_product_layer(W, H, prod)
    prl  = _story_make_price_layer(W, H, deal)

    tmp_fd, tmp = tempfile.mkstemp(suffix=".mp4")
    os.close(tmp_fd)

    try:
        writer = imageio.get_writer(
            tmp, fps=fps, codec="libx264",
            macro_block_size=1,
            output_params=["-pix_fmt", "yuv420p", "-crf", "18"]
        )

        total  = VIDEO_DURATION * fps
        P1_END = 1.0
        P2_END = 2.5
        P3_END = 4.0
        P4_END = 5.5

        for fi in range(total):
            t = fi / fps
            if t < P1_END:
                frame = bg.copy()
            elif t < P2_END:
                p = _ease_out((t - P1_END) / (P2_END - P1_END))
                frame = _composite(bg, [(ll, 0, 0, p)])
            elif t < P3_END:
                p    = _ease_out((t - P2_END) / (P3_END - P2_END))
                rise = int((1.0 - p) * 300)
                frame = _composite(bg, [(pl, 0, rise, p), (ll, 0, 0, 1.0)])
            elif t < P4_END:
                p = _ease_out((t - P3_END) / (P4_END - P3_END))
                frame = _composite(bg, [
                    (pl, 0, 0, 1.0), (ll, 0, 0, 1.0), (prl, 0, 0, p),
                ])
            else:
                frame = _composite(bg, [
                    (pl, 0, 0, 1.0), (ll, 0, 0, 1.0), (prl, 0, 0, 1.0),
                ])
            writer.append_data(np.array(frame))

        writer.close()
        return open(tmp, "rb").read()

    except Exception as e:
        print(f"    Story video failed: {e}")
        return None
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


# ── SLACK POSTING ─────────────────────────────────────────────────────────────

def _slack_post_message(text):
    """
    Post a plain text message to the channel.
    Returns the message timestamp (ts) on success, or None on failure.
    This ts is used as thread_ts so all deal uploads go into one thread.
    """
    token   = os.getenv("SLACK_BOT_TOKEN", "")
    channel = os.getenv("SLACK_CHANNEL_ID", "C0AHZDL9F6C")

    if not token:
        print("    SLACK_BOT_TOKEN not set in .env")
        return None

    try:
        r = requests.post(
            "https://slack.com/api/chat.postMessage",
            headers={"Authorization": f"Bearer {token}"},
            json={"channel": channel, "text": text},
            timeout=30,
        )
        data = r.json()
        if not data.get("ok"):
            print(f"    Slack postMessage error: {data.get('error')}")
            return None
        return data["ts"]
    except Exception as e:
        print(f"    Slack postMessage exception: {e}")
        return None


def _slack_upload(file_bytes, filename, comment="", thread_ts=None):
    """Upload a single file (image or video) directly to Slack.
    If thread_ts is provided, the file is posted into that thread."""
    token   = os.getenv("SLACK_BOT_TOKEN", "")
    channel = os.getenv("SLACK_CHANNEL_ID", "C0AHZDL9F6C")

    if not token:
        print("    SLACK_BOT_TOKEN not set in .env")
        return False

    try:
        # Step 1 — get upload URL
        r = requests.post(
            "https://slack.com/api/files.getUploadURLExternal",
            headers={"Authorization": f"Bearer {token}"},
            data={"filename": filename, "length": len(file_bytes)},
            timeout=30,
        )
        data = r.json()
        if not data.get("ok"):
            print(f"    Slack getUploadURL error: {data.get('error')}")
            return False

        upload_url = data["upload_url"]
        file_id    = data["file_id"]

        # Step 2 — upload bytes
        r = requests.post(
            upload_url,
            data=file_bytes,
            headers={"Content-Type": "application/octet-stream"},
            timeout=120,
        )
        if r.status_code not in (200, 201, 204):
            print(f"    Slack upload failed: {r.status_code} {r.text}")
            return False

        # Step 3 — complete and post to channel (or thread)
        payload = {
            "files":      [{"id": file_id, "title": filename}],
            "channel_id": channel,
        }
        if comment:
            payload["initial_comment"] = comment
        if thread_ts:
            payload["thread_ts"] = thread_ts

        r = requests.post(
            "https://slack.com/api/files.completeUploadExternal",
            headers={"Authorization": f"Bearer {token}"},
            json=payload,
            timeout=30,
        )
        data = r.json()
        if not data.get("ok"):
            print(f"    Slack completeUpload error: {data.get('error')}")
            return False

        return True

    except Exception as e:
        print(f"    Slack upload exception: {e}")
        return False


def post_deal_to_slack(deal, reel_img, story_img, reel_vid, story_vid, scheduled_dt, thread_ts=None):
    """
    Post all four assets for a deal to Slack in order:
      1. Reel image  (.jpg)  — labelled with scheduled date/time
      2. Story image (.jpg)
      3. Reel video  (.mp4)  — labelled with scheduled date/time + URL as first comment
      4. Story video (.mp4)  — labelled with scheduled date/time + URL as first comment
    """
    deal_id   = deal["id"]
    title     = deal["title"]
    now_price = f"£{deal['now_price']:,.2f}"
    was_price = f"£{deal['was_price']:,.2f}"
    saving    = f"£{deal['saving']:,.2f}" if "saving" in deal else ""
    pct       = f"{int(deal['discount_pct'])}% off" if "discount_pct" in deal else ""
    category  = deal.get("category", "")
    url       = deal.get("url", deal.get("affiliate_url", ""))

    # Pricing summary line
    price_line = f"NOW: {now_price}  |  WAS: {was_price}"
    if saving:
        price_line += f"  |  Save {saving}"
    if pct:
        price_line += f" ({pct})"

    # Full comment used on image and videos
    def _full_comment(asset_type):
        lines = [
            f"{asset_type} {title}",
            price_line,
            category,
            f"POST AT: {scheduled_dt}",
        ]
        if url:
            lines.append(f"POST AS FIRST COMMENT: {url}")
        return "\n".join(lines)

    img_comment     = _full_comment("INSTAGRAM POST —")
    story_comment   = _full_comment("FACEBOOK POST —")
    reel_comment    = _full_comment("INSTAGRAM REEL —")
    story_v_comment = _full_comment("FACEBOOK STORY —")

    assets = [
        (reel_img,  f"instagram_post_{deal_id}.jpg",  img_comment),
        (story_img, f"facebook_post_{deal_id}.jpg",   story_comment),
        (reel_vid,  f"instagram_reel_{deal_id}.mp4",  reel_comment),
        (story_vid, f"facebook_story_{deal_id}.mp4",  story_v_comment),
    ]

    all_ok = True
    for asset, filename, comment in assets:
        if asset is None:
            print(f"    Skipping {filename} (not generated)")
            all_ok = False
            continue

        # Convert PIL image to JPEG bytes if needed
        if isinstance(asset, Image.Image):
            buf = BytesIO()
            asset.save(buf, format="JPEG", quality=92)
            file_bytes = buf.getvalue()
        else:
            file_bytes = asset

        print(f"    Uploading {filename}...", end=" ", flush=True)
        ok = _slack_upload(file_bytes, filename, comment, thread_ts=thread_ts)
        print("ok" if ok else "fail")
        if not ok:
            all_ok = False
        time.sleep(3)   # brief gap between uploads

    return all_ok


# ── DATABASE ──────────────────────────────────────────────────────────────────

def get_weekly_deals(total=35):
    """
    Pull deals from the bank mixed across categories.
    Quota: 20 electrics, 8 home_appliances, 7 home_kitchen.
    Interleaves categories so each day gets a mix, not all one type.
    """
    if not DB_PATH.exists():
        print(f"DB not found at {DB_PATH}"); return []

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    buckets = {}
    for cat, quota in CATEGORY_QUOTAS.items():
        rows = conn.execute("""
            SELECT *,
                (discount_pct*0.4)+(MIN(saving,1000)/10.0*0.4)
                +(MIN(was_price,1000)/10.0*0.2) AS value_score
            FROM deals
            WHERE category = ?
              AND now_price > 0 AND was_price > 0 AND discount_pct >= 30
              AND image_url IS NOT NULL AND image_url != ''
            ORDER BY value_score DESC
            LIMIT ?
        """, (cat, quota)).fetchall()
        buckets[cat] = [dict(r) for r in rows]

    conn.close()

    interleaved = []
    cats = list(buckets.keys())
    while any(buckets[c] for c in cats):
        for c in cats:
            if buckets[c]:
                interleaved.append(buckets[c].pop(0))

    return interleaved[:total]


def _get_next_saturday():
    """Returns this Saturday's date. If today IS Saturday, returns today."""
    today      = datetime.now().date()
    days_ahead = (5 - today.weekday()) % 7
    return today + timedelta(days=days_ahead)


def build_weekly_schedule(deals):
    """
    Assign each deal a date + time for Sat–Fri.
    Returns list of (deal, scheduled_datetime_str) tuples.
    """
    next_saturday = _get_next_saturday()
    schedule = []
    for idx, deal in enumerate(deals):
        day_offset = idx // len(POST_TIMES)
        time_slot  = idx  % len(POST_TIMES)
        post_date  = next_saturday + timedelta(days=day_offset)
        # Cross-platform day formatting (%-d not supported on Windows)
        day_name   = post_date.strftime("%A %d %b").replace(" 0", " ").strip()
        scheduled  = f"{day_name} @ {POST_TIMES[time_slot]}"
        schedule.append((deal, scheduled))
    return schedule


# ── MAIN ──────────────────────────────────────────────────────────────────────

def run_social_push(total=35, test=False, save=False):
    """Entry point callable from main_runner.py or CLI."""
    deals = get_weekly_deals(1 if test else total)
    if not deals:
        print("  [Social] No deals found — skipping."); return

    schedule      = build_weekly_schedule(deals)
    next_saturday = _get_next_saturday()
    week_str      = next_saturday.strftime("%d %b %Y").lstrip("0")

    print(f"\n  🎬 Social Push — week of {week_str} (Sat–Fri)")
    print(f"     {len(schedule)} deal(s) | "
          f"20 electrics / 8 appliances / 7 kitchen (mixed daily)\n")

    # Post the thread header message once; all deals go into that thread
    thread_ts = None
    if not test:
        header = f"🎬 Social Media Posts — Week of {week_str} (Sat–Fri)\n{len(schedule)} deals across 7 days"
        print(f"  Posting thread header to Slack...", end=" ", flush=True)
        thread_ts = _slack_post_message(header)
        print(f"ts={thread_ts}" if thread_ts else "failed — uploads will go to channel root")

    for idx, (deal, scheduled_dt) in enumerate(schedule):
        print(f"  [{idx+1}/{len(schedule)}] {deal['title'][:55]}...")
        print(f"     📅 {scheduled_dt}  |  {deal['category']}")

        print("     Generating Reel image...",  end=" ", flush=True)
        reel_img  = make_reel_image(deal);  print("done")
        print("     Generating Story image...", end=" ", flush=True)
        story_img = make_story_image(deal); print("done")
        print("     Encoding Reel video...",    end=" ", flush=True)
        reel_vid  = make_reel_video(deal);  print("done" if reel_vid  else "fail")
        print("     Encoding Story video...",   end=" ", flush=True)
        story_vid = make_story_video(deal); print("done" if story_vid else "fail")

        # Save locally in test mode or when --save is passed
        if test or save:
            reel_img.save(OUTPUT_DIR  / f"Reel_{deal['id']}.jpg",  quality=92)
            story_img.save(OUTPUT_DIR / f"Story_{deal['id']}.jpg", quality=92)
            if reel_vid:  (OUTPUT_DIR / f"Reel_{deal['id']}.mp4").write_bytes(reel_vid)
            if story_vid: (OUTPUT_DIR / f"Story_{deal['id']}.mp4").write_bytes(story_vid)
            print(f"     Saved to {OUTPUT_DIR}")

        # Post all 4 assets to Slack in the week thread (skipped in --test mode)
        if not test:
            print("     Posting to Slack...")
            post_deal_to_slack(deal, reel_img, story_img, reel_vid, story_vid, scheduled_dt, thread_ts=thread_ts)
            time.sleep(5)   # gap between deals

        print()

    print("  [Social] Done!\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", action="store_true",
                        help="1 deal, save locally, skip Slack")
    parser.add_argument("--top",  type=int, default=35,
                        help="Number of deals to process (default: 35)")
    parser.add_argument("--save", action="store_true",
                        help="Save locally AND post to Slack")
    args = parser.parse_args()
    run_social_push(total=args.top, test=args.test, save=args.save)


if __name__ == "__main__":
    main()