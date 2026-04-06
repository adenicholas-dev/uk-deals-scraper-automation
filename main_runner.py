#!/usr/bin/env python3
"""
Master Runner
=============
Runs all 22 scrapers, feeds results into the deals bank, then pushes to AC.

Usage:
    python main_runner.py                    # full run + AC push
    python main_runner.py --no-push          # scrape only, skip AC push
    python main_runner.py --push-only        # skip scraping, just push to AC
    python main_runner.py --scraper ao       # run one scraper only
    python main_runner.py --dry-run          # preview AC output without pushing
    python main_runner.py --resume           # continue interrupted run
"""


from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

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

from deals_bank import DealsBank

RESUME_LOG = Path(__file__).parent / "resume_log.json"

# ---------------------------------------------------------------------------
# Scraper registry
# OUTPUT PATTERNS: use glob patterns that match actual filenames each scraper saves
# ---------------------------------------------------------------------------
SCRAPERS = [
    {
        "key":       "ao",
        "script":    "ao_scraper.py",
        "args":      [],
        "output":    "ao_deals_*.csv",
        "is_amazon": False,
    },
    {
        "key":       "amazon",
        "script":    "amazon_scraper.py",
        "args":      ["--mode", "deals"],   # "deals" only — much faster, avoids 1hr timeout
        "output":    "amazon_deals_*.csv",
        "is_amazon": True,
    },
    {
        "key":       "argos",
        "script":    "argos_scraper.py",
        "args":      [],
        "output":    "argos_deals_*.csv",
        "is_amazon": False,
    },
    {
        "key":       "currys",
        "script":    "currys_scraper.py",
        "args":      [],
        "output":    "currys_deals_*.csv",
        "is_amazon": False,
    },
    {
        "key":       "johnlewis",
        "script":    "johnlewis_scraper.py",
        "args":      [],
        "output":    "jl_deals_*.csv",
        "is_amazon": False,
    },
    {
        "key":       "richersounds",
        "script":    "richersounds_scraper.py",
        "args":      [],
        "output":    "richersounds_deals_*.csv",
        "is_amazon": False,
        "default_category": "electrics",   # fallback for unmapped Richersounds categories
    },
    {
        "key":       "marks",
        "script":    "marks_scraper.py",
        "args":      [],
        "output":    "marks_deals_*.csv",
        "is_amazon": False,
        "default_category": "home_appliances",  # marks has no category column
    },
    {
        "key":       "euronics",
        "script":    "euronics_scraper.py",
        "args":      [],
        "output":    "euronics_deals*.csv",      # no underscore before * — matches euronics_deals.csv AND euronics_deals_timestamp.csv
        "is_amazon": False,
    },
    {
        "key":       "hughes",
        "script":    "hughes_scraper.py",
        "args":      [],
        "output":    "hughes_deals*.csv",
        "is_amazon": False,
    },
    {
        "key":       "appliances",
        "script":    "appliance_scraper.py",
        "args":      [],
        "output":    "appliance_deals_*.csv",
        "is_amazon": False,
    },
    {
        "key":       "maplin",
        "script":    "maplin_scraper.py",
        "args":      [],
        "output":    "maplin_deals*.csv",
        "is_amazon": False,
    },
    {
        "key":       "qvc",
        "script":    "QVC_scraper.py",
        "args":      [],
        "output":    "qvc_deals_*.csv",
        "is_amazon": False,
        "default_category": "electrics",   # QVC has no category column
    },
    {
        "key":       "box",
        "script":    "BOX_SCRAPER.py",
        "args":      [],
        "output":    "box_deals*.csv",           # matches box_deals.csv and box_deals_timestamp.csv
        "is_amazon": False,
    },
    {
        "key":       "ebuyer",
        "script":    "ebuyer_scraper.py",
        "args":      [],
        "output":    "ebuyer_deals*.csv",
        "is_amazon": False,
    },
    {
        "key":       "littlewoods",
        "script":    "littlewoods_scraper.py",
        "args":      [],
        "output":    "littlewoods_deals*.csv",
        "is_amazon": False,
    },
    {
        "key":       "very",
        "script":    "very_scraper.py",
        "args":      [],
        "output":    "very_deals*.csv",
        "is_amazon": False,
    },
    {
        "key":       "costco",
        "script":    "costco_scraper.py",
        "args":      [],
        "output":    "costco_all_deals_*.csv",   # actual filename pattern costco uses
        "is_amazon": False,
    },
    {
        "key":       "tesco",
        "script":    "TESCO_SCRAPER.py",
        "args":      [],
        "output":    "tesco_deals_*.csv",
        "is_amazon": False,
    },
    {
        "key":       "overclockers",
        "script":    "overclocker_scraper.py",
        "args":      [],
        "output":    "oc_deals_*.csv",
        "is_amazon": False,
    },
    {
        "key":       "game",
        "script":    "GAME_SCRAPER.py",
        "args":      [],
        "output":    "game_deals*.csv",
        "is_amazon": False,
    },
    {
        "key":       "harrods",
        "script":    "harrods_scraper.py",
        "args":      ["--use-scrapfly", "--all-products"],
        "output":    "harrods_deals_*.csv",
        "is_amazon": False,
    },
    {
        "key":       "selfridges",
        "script":    "selfridges_scraper.py",
        "args":      [],
        "output":    "selfridges_deals_*.csv",
        "is_amazon": False,
    },
]

# ---------------------------------------------------------------------------
# Column normaliser
# ---------------------------------------------------------------------------
COLUMN_ALIASES = {
    "title":         "title",
    "product_title": "title",
    "name":          "title",
    "product_name":  "title",
    "now_price":     "now_price",
    "price":         "now_price",
    "current_price": "now_price",
    "sale_price":    "now_price",
    "our_price":     "now_price",   # Richersounds
    "final_price":   "now_price",   # Costco checkout price
    "was_price":     "was_price",
    "rrp_price":     "was_price",
    "rrp":           "was_price",
    "original_price":"was_price",
    "old_price":     "was_price",
    "previous_price":"was_price",   # John Lewis, Very
    "full_price":    "was_price",   # Harrods
    "shelf_price":   "was_price",   # Costco
    "saving":        "saving",
    "savings":       "saving",
    "save":          "saving",
    "save_amount":   "saving",
    "discount_pct":  "discount_pct",
    "discount":      "discount_pct",
    "discount_%":    "discount_pct",
    "pct_off":       "discount_pct",
    "discount_percent": "discount_pct",  # Appliance Direct
    "url":           "url",
    "product_url":   "url",
    "link":          "url",
    "image_url":     "image_url",
    "image":         "image_url",
    "img_url":       "image_url",
    "thumbnail":     "image_url",
    "source":        "source",
    "category":      "source",
    "retailer":      "source",
    "currency":      "currency",
    "scraped_at":    "scraped_at",
}


def read_csv(filepath: str) -> list[dict]:
    deals = []
    try:
        with open(filepath, encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                normalised = {}
                for col, val in row.items():
                    std = COLUMN_ALIASES.get(col.lower().strip().replace(" ", "_"), col)
                    normalised[std] = val
                deals.append(normalised)
    except Exception as e:
        print(f"    [ERROR] Could not read {filepath}: {e}")
    return deals


def read_json(filepath: str) -> list[dict]:
    try:
        with open(filepath, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return data
        # Appliance Direct wraps deals in {"good_deals": [...]}
        if isinstance(data, dict):
            for key in ("good_deals", "deals", "products", "results"):
                if key in data and isinstance(data[key], list):
                    return data[key]
        return []
    except Exception as e:
        print(f"    [ERROR] Could not read {filepath}: {e}")
        return []


def find_latest_output(pattern: str) -> str:
    files = glob.glob(pattern)
    if not files:
        return ""
    return max(files, key=os.path.getctime)


# ---------------------------------------------------------------------------
# Run one scraper
# ---------------------------------------------------------------------------
def run_scraper(scraper: dict, python_exe: str) -> list[dict]:
    key     = scraper["key"]
    script  = scraper["script"]
    args    = scraper.get("args", [])
    pattern = scraper["output"]

    if not Path(script).exists():
        print(f"  [SKIP] {script} not found in current directory")
        return []

    print(f"\n  Running {key} ({script})...")
    start = time.time()

    sub_env = os.environ.copy()
    for k in ("SCRAPFLY_KEY", "AC_API_URL", "AC_API_KEY"):
        if k in os.environ:
            sub_env[k] = os.environ[k]

    try:
        result = subprocess.run(
            [python_exe, script] + args,
            capture_output=False,
            timeout=3600,
            env=sub_env,
        )
        elapsed = time.time() - start
        if result.returncode != 0:
            print(f"  [ERROR] {key} exited with code {result.returncode}")
            return []
        print(f"  [OK] {key} finished in {elapsed:.0f}s")
    except subprocess.TimeoutExpired:
        print(f"  [TIMEOUT] {key} exceeded 1 hour -- skipping")
        return []
    except Exception as e:
        print(f"  [ERROR] {key} failed: {e}")
        return []

    output_file = find_latest_output(pattern)
    if not output_file:
        # Try JSON fallback
        json_pattern = pattern.replace(".csv", ".json").replace("*.csv", "*.json")
        output_file  = find_latest_output(json_pattern)

    if not output_file:
        print(f"  [WARN] No output file found for pattern: {pattern}")
        return []

    print(f"  Reading {output_file}...")
    if output_file.endswith(".json"):
        deals = read_json(output_file)
    else:
        deals = read_csv(output_file)

    print(f"  Found {len(deals)} deals in output file")
    return deals


# ---------------------------------------------------------------------------
# Resume log helpers
# ---------------------------------------------------------------------------
def load_completed() -> list[str]:
    if RESUME_LOG.exists():
        try:
            return json.loads(RESUME_LOG.read_text())
        except Exception:
            pass
    return []


def mark_completed(key: str, completed: list[str]) -> None:
    if key not in completed:
        completed.append(key)
    RESUME_LOG.write_text(json.dumps(completed))


def clear_resume_log() -> None:
    if RESUME_LOG.exists():
        RESUME_LOG.unlink()


# ---------------------------------------------------------------------------
# Master runner
# ---------------------------------------------------------------------------
def run_all(args) -> None:
    bar = "=" * 68
    print(f"\n{bar}")
    print(f"  DEALS MASTER RUNNER  --  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    if getattr(args, 'resume', False):
        print(f"  MODE: RESUME (keeping existing bank data)")
    print(f"{bar}")

    python_exe = sys.executable
    bank       = DealsBank()

    if args.push_only:
        pass
    elif getattr(args, 'resume', False):
        completed = load_completed()
        if completed:
            print(f"  Resuming — {len(completed)} scraper(s) already done: {', '.join(completed)}")
        else:
            print(f"  Resume flag set but no log found — starting fresh")
            bank.wipe()
    else:
        bank.wipe()
        clear_resume_log()
        completed = []

    if not getattr(args, 'resume', False):
        completed = []

    if args.push_only:
        scrapers_to_run = []
    elif args.scraper:
        scrapers_to_run = [s for s in SCRAPERS if s["key"] in args.scraper]
        if not scrapers_to_run:
            print(f"ERROR: No scraper found with key '{args.scraper}'")
            sys.exit(1)
    else:
        scrapers_to_run = SCRAPERS

    total_inserted = 0
    failed         = []

    for scraper in scrapers_to_run:
        key = scraper["key"]

        if key in completed:
            print(f"\n  [RESUME] Skipping {key} — already completed")
            continue

        deals = run_scraper(scraper, python_exe)

        if deals:
            # Inject default_category for scrapers with no category column (e.g. QVC)
            default_cat = scraper.get("default_category")
            if default_cat:
                for d in deals:
                    src = d.get("source") or d.get("category") or ""
                    if not src or str(src).strip() == "":
                        d["source"] = default_cat
            inserted = bank.insert_deals(
                deals,
                is_amazon=scraper["is_amazon"],
            )
            total_inserted += inserted
        else:
            if Path(scraper["script"]).exists():
                failed.append(key)

        mark_completed(key, completed)

    print(f"\n{bar}")
    print(f"  Scraping complete")
    print(f"  Total deals banked : {total_inserted}")
    if failed:
        print(f"  Failed scrapers    : {', '.join(failed)}")
    bank.stats()

    # ── Deduplication ────────────────────────────────────────────────────
    if not args.scraper:
        print("\n  Running deduplication...")
        bank.deduplicate()

    print(f"{bar}\n")

    if not args.no_push and not args.scraper:
        print("  Starting AC push...")
        try:
            from ac_push import push_to_ac
            push_to_ac(dry_run=args.dry_run)
        except Exception as e:
            print(f"  [ERROR] AC push failed: {e}")
    elif args.dry_run:
        from ac_push import push_to_ac
        push_to_ac(dry_run=True)
    else:
        print("  AC push skipped (--no-push or single scraper mode)")

    # ── Slack digest via Make.com ─────────────────────────────────────────
    if not args.no_push and not args.scraper:
        print("\n  Starting Slack digest...")
        try:
            from slack_push import build_and_send, MAKE_WEBHOOK_URL
            if MAKE_WEBHOOK_URL:
                build_and_send(top_n=int(os.getenv("SLACK_TOP_N", "99999")))
            else:
                print("  [SKIP] MAKE_WEBHOOK_URL not set in .env — skipping Slack push")
                print("         Add MAKE_WEBHOOK_URL=https://hook.us2.make.com/... to enable")
        except Exception as e:
            print(f"  [ERROR] Slack push failed: {e}")

    # ── Social videos (Reel + Story) → #seeitkeepit-social ───────────────────
    if not args.no_push and not args.scraper:
        print("\n  Starting Social Push (Reel + Story videos)...")
        try:
            from social_push import run_social_push
            run_social_push(total=35)
        except Exception as e:
            print(f"  [ERROR] Social push failed: {e}")

    if not args.push_only and not args.scraper:
        clear_resume_log()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description="Deals Master Runner")
    ap.add_argument("--no-push",    action="store_true")
    ap.add_argument("--push-only",  action="store_true")
    ap.add_argument("--scraper",    nargs="+", metavar="KEY")
    ap.add_argument("--dry-run",    action="store_true")
    ap.add_argument("--resume",     action="store_true",
                    help="Resume interrupted run — keeps bank data, skips completed scrapers")
    args = ap.parse_args()
    run_all(args)


if __name__ == "__main__":
    main()