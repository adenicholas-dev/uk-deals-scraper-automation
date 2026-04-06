#!/usr/bin/env python3
"""
Slack Deals Digest  v2  —  Make.com webhook edition
=====================================================
Generates HTML deal cards from deals_bank.db and posts them
to #seeitkeepit-deals via Make.com webhook in batches.

Setup:
  Add to .env:
    MAKE_WEBHOOK_URL=os.getenv("MAKE_WEBHOOK_URL")
    SLACK_TOP_N=20

Usage:
  python slack_push.py               # post all categories
  python slack_push.py --dry-run     # preview in terminal only
  python slack_push.py --top 10      # top 10 per category
"""

import argparse
import os
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path

try:
    import requests
except ImportError:
    sys.exit("ERROR: pip install requests")

# ── Env loading ────────────────────────────────────────────────────────────────
_env = Path(__file__).parent / ".env"
if _env.exists():
    for _line in _env.read_text().splitlines():
        if "=" in _line and not _line.startswith("#"):
            _k, _, _v = _line.partition("=")
            os.environ.setdefault(_k.strip(), _v.strip())

MAKE_WEBHOOK_URL = os.getenv(
    "SLACK_WEBHOOK_URL",
    "os.getenv("MAKE_WEBHOOK_URL")"
)
TOP_N       = int(os.getenv("SLACK_TOP_N", "20"))
BATCH_SIZE  = 10     # cards per Slack message
BATCH_DELAY = 1.0    # seconds between messages

CATEGORIES = {
    "electrics":       {"emoji": "🔌", "label": "Electronics & Tech"},
    "home_appliances": {"emoji": "🏠", "label": "Home Appliances"},
    "home_kitchen":    {"emoji": "🍳", "label": "Home & Kitchen"},
    "toys":            {"emoji": "🧸", "label": "Toys & Games"},
}


# ── Database ───────────────────────────────────────────────────────────────────

def get_top_deals(category: str, limit: int) -> list:
    db_path = Path(__file__).parent / "deals_bank.db"
    if not db_path.exists():
        return []
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("""
        SELECT title, source, now_price, was_price, saving, discount_pct, url, image_url,
            ROUND(
                (discount_pct * 0.4)
                + (MIN(saving, 1000) / 10.0 * 0.4)
                + (MIN(was_price, 1000) / 10.0 * 0.2)
            , 1) AS value_score
        FROM deals
        WHERE category = ?
          AND now_price > 0
          AND was_price > 0
          AND discount_pct >= 30
        ORDER BY value_score DESC
        LIMIT ?
    """, (category, limit)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_stats() -> dict:
    db_path = Path(__file__).parent / "deals_bank.db"
    if not db_path.exists():
        return {}
    conn = sqlite3.connect(db_path)
    stats = {"total": conn.execute("SELECT COUNT(*) FROM deals").fetchone()[0]}
    for cat in CATEGORIES:
        stats[cat] = conn.execute(
            "SELECT COUNT(*) FROM deals WHERE category=?", (cat,)
        ).fetchone()[0]
    conn.close()
    return stats


# ── HTML card ─────────────────────────────────────────────────────────────────

def build_card(deal: dict) -> str:
    """Plain text card — no HTML/CSS (Slack dump format)."""
    title  = deal.get("title", "Unknown")
    now    = deal.get("now_price", 0)
    was    = deal.get("was_price", 0)
    saving = deal.get("saving", 0)
    pct    = deal.get("discount_pct", 0)
    url    = deal.get("url", "#")
    source = deal.get("source", "")

    image  = deal.get("image_url", "")
    img_line = f"{image}\n" if image else ""

    score = deal.get("value_score", 0)

    return (
        f"{title}\n"
        f"Score: {score:.0f}/100 | £{now:.2f} (was £{was:.2f}) | Save £{saving:.2f} ({pct:.0f}% off) | {source}\n"
        f"{img_line}"
        f"{url}\n"
        f"---"
    )


# ── Make.com sender ────────────────────────────────────────────────────────────

def send_to_make(message: str, webhook_url: str) -> bool:
    try:
        r = requests.post(
            webhook_url,
            json={"type": "deals", "message": message},
            headers={"Content-Type": "application/json"},
            timeout=15
        )
        return r.status_code in (200, 204)
    except requests.exceptions.RequestException as e:
        print(f"  ❌  Request failed: {e}")
        return False


# ── Main ───────────────────────────────────────────────────────────────────────

def build_and_send(top_n: int, dry_run: bool = False):
    stats    = get_stats()
    today    = datetime.now().strftime("%d %b %Y")
    messages = []

    # Header
    total      = stats.get("total", 0)
    cat_lines  = "\n".join(
        f"{cfg['emoji']} {cfg['label']}: {stats.get(cat, 0)} deals"
        for cat, cfg in CATEGORIES.items() if stats.get(cat, 0) > 0
    )
    messages.append(f"🛍️ *Deals for {today}*\n{total} deals found today\n\n{cat_lines}")

    # Per category
    for cat, cfg in CATEGORIES.items():
        deals = get_top_deals(cat, top_n)
        if not deals:
            continue

        # Category header message
        messages.append(
            f"\n{'='*50}\n"
            f"{cfg['emoji']} *{cfg['label'].upper()}* — top {len(deals)} deals\n"
            f"{'='*50}"
        )

        # Batch cards BATCH_SIZE at a time
        cards = [build_card(d) for d in deals]
        for i in range(0, len(cards), BATCH_SIZE):
            messages.append("\n".join(cards[i:i + BATCH_SIZE]))

    print(f"\n  📦  {len(messages)} messages to send ({BATCH_SIZE} cards per message)")

    if dry_run:
        print("\n  ── DRY RUN ──────────────────────────────────────")
        for i, msg in enumerate(messages, 1):
            preview = msg[:400] + ("..." if len(msg) > 400 else "")
            print(f"\n  [Msg {i}/{len(messages)}]\n{preview}")
        print("\n  ── END DRY RUN ──────────────────────────────────\n")
        return

    print(f"  Sending to Make.com...")
    sent = fails = 0
    for i, msg in enumerate(messages, 1):
        ok = send_to_make(msg, MAKE_WEBHOOK_URL)
        if ok:
            sent += 1
            print(f"  ✅  [{i}/{len(messages)}] sent")
        else:
            fails += 1
            print(f"  ❌  [{i}/{len(messages)}] failed")
        time.sleep(BATCH_DELAY)

    print(f"\n  Done — {sent} sent, {fails} failed\n")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--top", type=int, default=TOP_N)
    args = p.parse_args()

    print(f"\n  Slack Deals Digest via Make.com — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  Top {args.top} per category | {BATCH_SIZE} cards per message")
    build_and_send(top_n=args.top, dry_run=args.dry_run)


if __name__ == "__main__":
    main()