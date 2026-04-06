#!/usr/bin/env python3
"""
Marks Electrical UK – Deals Hunter  v2  (ScrapFly Edition)
===========================================================
Switched from raw requests to ScrapFly for reliable bot bypass.

Install:
    pip install requests beautifulsoup4

Run:
    python marks_scraper.py
"""

import re
import json
import csv
import os
import time
from datetime import datetime
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import Optional

import requests
from bs4 import BeautifulSoup

# ── Load .env ──────────────────────────────────────────────────────────────────
_env_path = Path(__file__).parent / ".env"
if _env_path.exists():
    with open(_env_path) as _f:
        for _line in _f:
            _line = _line.strip()
            if _line and not _line.startswith("#") and "=" in _line:
                _k, _, _v = _line.partition("=")
                os.environ.setdefault(_k.strip(), _v.strip())

# ── ScrapFly ───────────────────────────────────────────────────────────────────
SCRAPFLY_KEY = os.environ.get("SCRAPFLY_KEY", "")
SCRAPFLY_URL = "https://api.scrapfly.io/scrape"

if not SCRAPFLY_KEY:
    import sys
    sys.exit("ERROR: SCRAPFLY_KEY not found in .env")

# ── Config ─────────────────────────────────────────────────────────────────────
MIN_PRICE              = 50.0
MAX_PRICE              = 5000.0
MIN_DISCOUNT_PCT       = 20.0
DELAY_BETWEEN_PAGES    = 1.5
MAX_PAGES_PER_CATEGORY = 50

BASE_URL = "https://markselectrical.co.uk"

REFURBISHED_KEYWORDS = {
    "refurbished", "graded", "used", "reconditioned",
    "returned", "open box", "ob -", "clearance"
}

CATEGORIES = [
    ("Washing Machines",         "/laundry/washing-machines"),
    ("Washer Dryers",            "/laundry/washer-dryers"),
    ("Tumble Dryers",            "/laundry/tumble-dryers"),
    ("Dishwashers",              "/dishwashers"),
    ("Fridge Freezers",          "/refrigeration/fridge-freezers"),
    ("American Fridge Freezers", "/refrigeration/american-fridge-freezers"),
    ("Fridges",                  "/refrigeration/fridges"),
    ("Freezers",                 "/refrigeration/freezers"),
    ("Televisions",              "/tv-and-entertainment/televisions"),
    ("Sound Bars",               "/tv-and-entertainment/home-cinema/sound-bars"),
    ("Range Cookers",            "/cooking/range-cookers"),
    ("Ovens",                    "/cooking/ovens"),
    ("Microwaves",               "/cooking/microwaves"),
    ("Coffee Machines",          "/small-appliances/coffee-machines/freestanding"),
    ("Air Fryers",               "/small-appliances/small-cooking-appliances/air-fryers"),
]


# ── ScrapFly fetch ─────────────────────────────────────────────────────────────
def fetch_page(url: str) -> Optional[str]:
    """Fetch a page via ScrapFly with UK proxy and bot bypass."""
    params = {
        "key":       SCRAPFLY_KEY,
        "url":       url,
        "asp":       "true",
        "render_js": "false",
        "country":   "gb",
        "retry":     "true",
    }
    try:
        r = requests.get(SCRAPFLY_URL, params=params, timeout=60)
        if not r.ok:
            print(f"[ScrapFly] HTTP {r.status_code}")
            return None
        data    = r.json()
        result  = data.get("result", {})
        status  = result.get("status_code", 0)
        content = result.get("content", "")
        if status == 200 and content:
            return content
        print(f"[ScrapFly] Page returned status {status}")
        return None
    except Exception as e:
        print(f"[ScrapFly] Error: {e}")
        return None


# ── Data model ─────────────────────────────────────────────────────────────────
@dataclass
class Deal:
    source:       str
    title:        str
    url:          str
    image_url:    str
    now_price:    float
    was_price:    float
    saving:       float
    discount_pct: float
    currency:     str = "GBP"
    scraped_at:   str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))


# ── Helpers ────────────────────────────────────────────────────────────────────
def parse_price(text: str) -> Optional[float]:
    if not text:
        return None
    m = re.search(r"[\d,]+\.?\d*", text.replace(",", ""))
    return float(m.group().replace(",", "")) if m else None


def is_refurbished(name: str) -> bool:
    name_lower = name.lower()
    return any(kw in name_lower for kw in REFURBISHED_KEYWORDS)


# ── Page parser ────────────────────────────────────────────────────────────────
def parse_listing_page(html: str, category_name: str, category_path: str) -> tuple[list[Deal], int]:
    soup      = BeautifulSoup(html, "html.parser")
    deals     = []
    raw_count = 0

    for atb in soup.select("a.add-to-basket"):
        if atb.find_parent(class_=lambda c: c and "d-md-none" in c):
            continue

        raw_count += 1

        try:
            sku = name = None
            ecom_raw = atb.get("data-ecommerce", "")
            if ecom_raw:
                try:
                    ecom = json.loads(ecom_raw.replace("'", '"'))
                    sku, name = ecom.get("id"), ecom.get("name")
                except json.JSONDecodeError:
                    m = re.search(r"'id'\s*:\s*'([^']+)'", ecom_raw)
                    sku = m.group(1) if m else None
                    m = re.search(r"'name'\s*:\s*'([^']+)'", ecom_raw)
                    name = m.group(1) if m else None

            if not sku:
                m = re.search(r"/item/([A-Z0-9]+)", atb.get("href", ""), re.I)
                sku = m.group(1).upper() if m else "UNKNOWN"
            if not name:
                name = atb.get("title", "Unknown Product")

            if is_refurbished(name):
                continue

            card = atb.parent
            for _ in range(15):
                if card is None:
                    break
                if card.select_one(".retail-price-block") and card.select_one(
                    ".stock-level-good, .stock-level-bad, .stock-level-low"
                ):
                    break
                card = card.parent

            if not card:
                continue

            retail_block = card.select_one(".retail-price-block")
            if not retail_block:
                continue

            now_price   = parse_price(getattr(retail_block.select_one(".sell-price"),  "get_text", lambda: "")())
            was_price   = parse_price(getattr(retail_block.select_one(".was-price"),   "get_text", lambda: "")())
            save_amount = parse_price(getattr(retail_block.select_one(".sale-saving"), "get_text", lambda: "")())

            if not now_price or not was_price or was_price <= now_price:
                continue

            computed_save = round(was_price - now_price, 2)
            if save_amount is None or abs(save_amount - computed_save) > 1.0:
                save_amount = computed_save

            discount_pct = round((save_amount / was_price) * 100, 1)

            if not (MIN_PRICE <= now_price <= MAX_PRICE):
                continue
            if discount_pct < MIN_DISCOUNT_PCT:
                continue

            in_stock = card.select_one(".stock-level-good") is not None
            if not in_stock:
                continue

            # Image
            image_url = ""
            img_el = card.select_one("img.product-image, img[src*='markselectrical']")
            if img_el:
                image_url = img_el.get("src", "") or img_el.get("data-src", "") or ""

            product_url = f"{BASE_URL}/item/{sku.lower()}"

            deals.append(Deal(
                source       = category_name,
                title        = name,
                url          = product_url,
                image_url    = image_url,
                now_price    = now_price,
                was_price    = was_price,
                saving       = save_amount,
                discount_pct = discount_pct,
            ))

        except Exception as e:
            print(f"    ⚠ Skipping product: {e}")

    return deals, raw_count


# ── Category scraper ───────────────────────────────────────────────────────────
def scrape_category(name: str, path: str) -> list[Deal]:
    print(f"\n📦  {name}")
    all_deals:       list[Deal] = []
    seen:            set[str]   = set()
    base_url = BASE_URL + path
    consecutive_empty = 0           # pages with products but 0 deals
    MAX_EMPTY_PAGES   = 5           # stop after 5 consecutive zero-deal pages

    for page_num in range(1, MAX_PAGES_PER_CATEGORY + 1):
        url = base_url if page_num == 1 else f"{base_url}?pagenumber={page_num}"
        print(f"    page {page_num} …", end=" ", flush=True)

        html = fetch_page(url)
        if html is None:
            print("fetch failed — stopping")
            break

        deals, raw_count = parse_listing_page(html, name, path)

        if raw_count == 0:
            print("no products — done")
            break

        new = [d for d in deals if d.title not in seen]

        if page_num > 1 and len(deals) > 0 and all(d.title in seen for d in deals):
            print("all SKUs already seen — pagination loop, done")
            break

        seen.update(d.title for d in new)
        all_deals.extend(new)
        print(f"{len(new)} deals  ({raw_count} products on page)")

        # Early-exit: stop if too many consecutive pages have products but no deals
        if len(new) == 0:
            consecutive_empty += 1
            if consecutive_empty >= MAX_EMPTY_PAGES:
                print(f"    {MAX_EMPTY_PAGES} consecutive pages with 0 deals — stopping early")
                break
        else:
            consecutive_empty = 0   # reset counter when we find deals

        time.sleep(DELAY_BETWEEN_PAGES)

    return all_deals


# ── Output ─────────────────────────────────────────────────────────────────────
def print_summary(deals: list[Deal]) -> None:
    if not deals:
        print("\n⚠  No deals found matching your filters.")
        return
    w = 74
    print(f"\n{'═'*w}")
    print(f"  🏷  MARKS ELECTRICAL — TOP DEALS  ({len(deals)} total)")
    print(f"  Filters: £{MIN_PRICE:.0f}–£{MAX_PRICE:.0f}  |  min {MIN_DISCOUNT_PCT:.0f}% off  |  in-stock only  |  no refurbs")
    print(f"{'═'*w}")
    print(f"  {'%OFF':>5}  {'SAVE':>7}  {'NOW':>7}  {'WAS':>7}  PRODUCT")
    print(f"  {'─'*5}  {'─'*7}  {'─'*7}  {'─'*7}  {'─'*40}")
    for d in sorted(deals, key=lambda x: x.discount_pct, reverse=True)[:25]:
        print(
            f"  {d.discount_pct:>5.1f}%  "
            f"£{d.saving:>6.0f}  "
            f"£{d.now_price:>6.0f}  "
            f"£{d.was_price:>6.0f}  "
            f"{d.title[:46]}"
        )
    if len(deals) > 25:
        print(f"\n  … and {len(deals)-25} more in the output files.")
    print(f"{'═'*w}\n")


def save_results(deals: list[Deal]) -> None:
    deals.sort(key=lambda d: d.discount_pct, reverse=True)
    ts       = datetime.now().strftime("%Y%m%d_%H%M%S")
    csv_path = f"marks_deals_{ts}.csv"
    json_path = f"marks_deals_{ts}.json"

    if deals:
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(asdict(deals[0]).keys()))
            writer.writeheader()
            writer.writerows(asdict(d) for d in deals)
        print(f"  CSV  → {csv_path}  ({len(deals)} deals)")

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump([asdict(d) for d in deals], f, indent=2, ensure_ascii=False)
    print(f"  JSON → {json_path}  ({len(deals)} deals)")

    print(f"\n  Done. {len(deals)} deal(s) saved.")


# ── Main ───────────────────────────────────────────────────────────────────────
def main():
    print("=" * 74)
    print("  Marks Electrical UK — Deals Hunter v2 (ScrapFly)")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  ScrapFly key: {SCRAPFLY_KEY[:12]}...")
    print("=" * 74)

    all_deals = []
    for cat_name, cat_path in CATEGORIES:
        try:
            all_deals.extend(scrape_category(cat_name, cat_path))
        except Exception as e:
            print(f"\n  [ERROR] {cat_name} crashed: {e}")
            print(f"  Saving {len(all_deals)} deals collected so far...")
            break

    print_summary(all_deals)
    save_results(all_deals)


if __name__ == "__main__":
    main()