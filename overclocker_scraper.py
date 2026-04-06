#!/usr/bin/env python3
"""
Overclockers UK Deals Hunter  v3  (ScrapFly edition)
======================================================
Scrapes 4 core categories:
  • /pc-systems   (PC Systems)
  • /gaming       (Gaming)
  • /monitors     (Monitors)
  • /deals        (Deals / Sale)

APPROACH:
  Overclockers UK blocks plain requests (Cloudflare / anti-bot).
  We use ScrapFly with asp=true (Anti Scraping Protection bypass)
  and country=gb.  No JS rendering needed — HTML is server-side rendered.
  Pagination via ?page=N.  No native discount sort — we rank post-scrape.

  Availability:
    availability_status_available  → In Stock  ✓ keep
    anything else                  → skip (built-to-order, pre-order, OOS etc.)

Requirements:
    pip install requests beautifulsoup4 lxml python-dotenv

Set your ScrapFly key in .env:
    SCRAPFLY_API_KEY=scp-live-xxxxxxxxxxxx

Usage:
    python overclockers_deals_hunter.py
    python overclockers_deals_hunter.py --category pc-systems monitors
    python overclockers_deals_hunter.py --discounts-only --min-discount 5
    python overclockers_deals_hunter.py --list-categories
    python overclockers_deals_hunter.py --category gaming --debug
    python overclockers_deals_hunter.py --api-key scp-live-xxxx
"""

import argparse
import csv
import json
import os
import re
import sys
import time
from datetime import datetime
from typing import Optional

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

try:
    import requests
except ImportError:
    sys.exit("ERROR: pip install requests")

try:
    from bs4 import BeautifulSoup
except ImportError:
    sys.exit("ERROR: pip install beautifulsoup4 lxml")


# ── Constants ─────────────────────────────────────────────────────────────────

BASE_URL         = "https://www.overclockers.co.uk"
SCRAPFLY_URL     = "https://api.scrapfly.io/scrape"
REQ_DELAY        = 2.5  # polite delay between ScrapFly requests (seconds)
SCRAPFLY_API_KEY = os.getenv("SCRAPFLY_API_KEY", "YOUR_SCRAPFLY_API_KEY")

# ── Categories ────────────────────────────────────────────────────────────────

CATEGORIES = {
    "pc-systems": "/pc-systems",
    "gaming":     "/gaming",
    "monitors":   "/monitors",
    "deals":      "/deals",
}

# ── Accessory / consumable filter ─────────────────────────────────────────────
# Comprehensive list tailored for PC systems, gaming, and monitors.
# Any product whose title contains one of these substrings is excluded.

ACCESSORY_KEYWORDS = {
    # ── Cables & connectivity ─────────────────────────────────────────────────
    "hdmi cable", "displayport cable", " dp cable", "usb cable", "usb-c cable",
    "usb type-c cable", "thunderbolt cable", "ethernet cable", "network cable",
    "power cable", "extension cable", "kvm cable", "vga cable", "dvi cable",
    "cable management", "cable sleeve", "cable tie", "cable reel",

    # ── Adapters & dongles ────────────────────────────────────────────────────
    " adapter", " adaptor", " dongle", " converter", " splitter",
    "hdmi adapter", "usb hub", "usb dock", "docking station",
    "displayport adapter",

    # ── Monitor accessories (not monitors themselves) ─────────────────────────
    "monitor arm", "monitor mount", "monitor stand", "wall mount",
    "vesa mount", "desk mount", "articulating arm", "monitor riser",
    "screen protector", "monitor filter", "privacy filter",
    "anti-glare filter", "anti-glare screen", "screen cleaner",
    "monitor cleaner",

    # ── Input devices & peripherals ───────────────────────────────────────────
    "gaming mouse", "optical mouse", "wireless mouse", "wired mouse",
    "gaming keyboard", "mechanical keyboard", "wireless keyboard",
    "gaming headset", "headphone", "earphone", "earbud", "in-ear",
    "gaming microphone", " microphone", " webcam",
    "capture card", "stream deck", "elgato",
    "controller", "gamepad", "joystick", "flight stick",
    "steering wheel", "racing wheel", "arcade stick", "fight stick",

    # ── Mouse & desk accessories ──────────────────────────────────────────────
    "mouse mat", "mousepad", "mouse pad", "desk mat", "wrist rest",
    "mouse bungee", "mouse feet", "mouse skate",

    # ── PC consumables & maintenance ──────────────────────────────────────────
    "thermal paste", "thermal compound", "thermal pad", "thermal grease",
    "case fan", "fan blade", "fan controller", "fan splitter",
    "fan guard", "fan grille",
    "dust filter", "air filter", "cleaning kit", "compressed air",
    "isopropyl", "alcohol wipe",

    # ── Cooling accessories (not full coolers/AIOs) ───────────────────────────
    "radiator fan", "coolant", " reservoir", " pump",
    "water block", " tubing", " fitting", "drain plug", "fill port","water cooler"

    # ── Storage consumables ───────────────────────────────────────────────────
    "memory card", " sd card", "microsd", "usb stick", "usb drive",
    "flash drive", "pen drive", "White WD Black SN7100 4TB SSD NVME M.2 2280 PCIe 4.0 Solid State Drive"

    # ── Lighting & cosmetics ──────────────────────────────────────────────────
    "led strip", "rgb strip", "rgb controller", "argb controller",
    "case badge", "case decal", "cable comb", "cable mod", "sleeved cable",

    # ── Power accessories ─────────────────────────────────────────────────────
    "power bank", " ups ", "surge protector", "extension lead",
    "extension cord", "power strip", "psu cable", "atx cable",
    "modular cable", "pcie cable",

    # ── Small PC parts ────────────────────────────────────────────────────────
    " standoff", "pcie riser", "riser card",
    "gpu support", "gpu brace", "sag bracket",
    "hard drive tray", "drive caddy", "hdd bracket",
    "hdd screw", "ssd screw",

    # ── Gaming peripheral extras ──────────────────────────────────────────────
    "controller charger", "controller stand", "controller grip",
    "headset stand", "headset hanger",

    # ── Bags & carrying ───────────────────────────────────────────────────────
    "laptop bag", "laptop sleeve", "laptop case", "backpack",
    "carry case", "transit case", "gaming bag",

    # ── Furniture ────────────────────────────────────────────────────────────
    "desk riser", "laptop stand", "tablet stand",
    "phone stand", "game rack", "game storage",
    "gaming chair", "desk chair",

    # ── Software / codes / cards ──────────────────────────────────────────────
    "gift card", " voucher", "subscription", "game code", "cd key",
    "windows key", "antivirus", "software licence", "software license",
    "operating system key",

    # ── Printer & office ──────────────────────────────────────────────────────
    "ink cartridge", "toner cartridge", "printer paper", "label printer",

    # ── Refurbished markers ───────────────────────────────────────────────────
    "refurbished", "pre-owned", "open box", "open-box",
    "grade a -", "grade b -", "reconditioned", "renewed",
    "pre-loved", "preloved",
}

IN_STOCK_STATUS = "availability_status_available"


# ── Helpers ───────────────────────────────────────────────────────────────────

def is_accessory(title: str) -> bool:
    tl = f" {title.lower()} "   # pad so word-boundary checks work
    return any(kw in tl for kw in ACCESSORY_KEYWORDS)


def parse_price(text: Optional[str]) -> Optional[float]:
    if not text:
        return None
    cleaned = re.sub(r"[^\d.]", "", text.replace(",", ""))
    try:
        return float(cleaned) if cleaned else None
    except ValueError:
        return None


def extract_analytics(tag) -> dict:
    """Pull the first product dict from the data-analytics JSON attribute."""
    raw = tag.get("data-analytics", "")
    if not raw:
        return {}
    try:
        data     = json.loads(raw.replace("&quot;", '"'))
        products = data.get("products", [])
        return products[0] if products else {}
    except (json.JSONDecodeError, IndexError):
        return {}


def get_availability_status(box) -> Optional[str]:
    """Return the data-qa availability key from the inner status span."""
    avail = box.find("availability-product")
    if not avail:
        return None
    for span in avail.find_all("span"):
        qa = span.get("data-qa", "")
        if qa.startswith("availability_status_"):
            return qa
    return None


def extract_product(box, category_name: str) -> Optional[dict]:
    """Parse one <ck-product-box> element into a product dict."""

    analytics = extract_analytics(box)

    # Title
    title_tag = box.find(attrs={"data-qa": "ck-product-box-product-name"})
    title     = title_tag.get_text(strip=True) if title_tag else analytics.get("name", "")
    if not title:
        return None

    # Stock — only keep "In Stock"
    if get_availability_status(box) != IN_STOCK_STATUS:
        return None

    # SKU
    sku_tag = box.find(attrs={"data-qa": "ck-product-box-sku"})
    sku     = sku_tag.get_text(strip=True) if sku_tag else analytics.get("id", "")

    # Brand
    brand = analytics.get("brand", "")

    # URL
    link_tag = box.find("a", class_="js-gtm-product-link")
    href     = link_tag["href"] if link_tag and link_tag.get("href") else ""
    url      = href if href.startswith("http") else BASE_URL + href

    # Prices
    price_block = box.find(attrs={"data-qa": "component price"})
    if not price_block:
        return None

    current_tag  = price_block.find(attrs={"data-qa": "price-current"})
    original_tag = price_block.find(attrs={"data-qa": "price-original"})

    current_price = parse_price(current_tag.get_text() if current_tag else None)
    if not current_price or current_price <= 0:
        return None

    prev_price   = parse_price(original_tag.get_text() if original_tag else None)
    on_sale      = bool(prev_price and prev_price > current_price)
    saving       = round(prev_price - current_price, 2) if on_sale else None
    discount_pct = round((saving / prev_price) * 100, 1) if on_sale and prev_price else None

    # Image
    img_tag   = box.find("img", attrs={"data-qa": "component ck-img"})
    image_url = img_tag["src"] if img_tag and img_tag.get("src") else ""

    # Rating (count filled stars)
    rating_tag = box.find("rating-selector")
    avg_rating = None
    if rating_tag:
        active = rating_tag.find_all(
            "span",
            class_=lambda c: c and "rating-selector__step--active" in c,
        )
        if active:
            avg_rating = float(len(active))

    return {
        "category":       category_name,
        "title":          title,
        "brand":          brand,
        "sku":            sku,
        "url":            url,
        "current_price":  current_price,
        "previous_price": prev_price,
        "saving":         saving,
        "discount_pct":   discount_pct,
        "currency":       "GBP",
        "on_sale":        on_sale,
        "in_stock":       True,
        "avg_rating":     avg_rating,
        "image_url":      image_url,
    }


# ── Scraper ───────────────────────────────────────────────────────────────────

class OverclockersScraper:

    def __init__(self,
                 api_key,
                 min_saving=0.0,
                 min_discount_pct=0.0,
                 min_price=50.0,
                 only_discounted=False,
                 excl_accessories=True,
                 debug=False,
                 debug_dir="oc_debug"):

        self.min_saving       = min_saving
        self.min_discount_pct = min_discount_pct
        self.min_price        = min_price
        self.only_discounted  = only_discounted
        self.excl_accessories = excl_accessories
        self.debug            = debug
        self.debug_dir        = debug_dir

        self.api_key = api_key
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "oc-deals-hunter/3.0"})

        if self.debug:
            os.makedirs(self.debug_dir, exist_ok=True)

    def _fetch(self, path: str, page: int) -> Optional[str]:
        """Fetch a category page via ScrapFly (anti-bot bypass, no JS needed)."""
        sep    = "&" if "?" in path else "?"
        target = f"{BASE_URL}{path}{sep}page={page}"

        if self.debug:
            print(f"    ScrapFly -> {target}")

        params = {
            "key":       self.api_key,
            "asp":       "true",      # Anti Scraping Protection bypass
            "country":   "gb",        # UK IP for correct pricing/content
            "render_js": "false",     # HTML is server-side — no JS needed (saves credits)
            "retry":     "true",
            "format":    "raw",
            "url":       target,
            "headers[accept]":          "text/html,application/xhtml+xml,*/*",
            "headers[accept-language]": "en-GB,en;q=0.9",
        }
        try:
            r   = self.session.get(SCRAPFLY_URL, params=params, timeout=120)
            r.raise_for_status()
            sf      = r.json()
            result  = sf.get("result", {})
            status  = result.get("status_code", 0)
            body    = result.get("content", "")
            if status not in (200, 0):
                print(f"    ScrapFly HTTP {status} for {target}")
                return None
            return body
        except (requests.exceptions.RequestException, json.JSONDecodeError) as exc:
            print(f"    ScrapFly error: {exc}")
            return None

    def _parse(self, html: str) -> tuple:
        soup      = BeautifulSoup(html, "lxml")
        count_tag = soup.find(class_="js-products-results-count")
        total     = 0
        if count_tag:
            try:
                total = int(count_tag.get_text(strip=True).replace(",", ""))
            except ValueError:
                pass
        boxes = soup.find_all("ck-product-box")
        return boxes, total

    def _passes(self, p: dict) -> bool:
        if self.excl_accessories and is_accessory(p["title"]):
            return False
        if p["current_price"] < self.min_price:
            return False
        if self.only_discounted and not p["on_sale"]:
            return False
        if self.min_saving > 0 and (p["saving"] or 0) < self.min_saving:
            return False
        if self.min_discount_pct > 0 and (p["discount_pct"] or 0) < self.min_discount_pct:
            return False
        return True

    def fetch_category(self, cat_name: str, path: str) -> list:
        print(f"\n[->] {cat_name}  ({BASE_URL}{path})")
        results  = []
        seen_ids = set()
        page     = 1
        ipp      = None
        total    = 0

        while True:
            html = self._fetch(path, page)
            if html is None:
                print(f"    page {page} — fetch failed, stopping")
                break

            if self.debug:
                safe  = re.sub(r"[^a-z0-9]", "_", path.strip("/"))[:40]
                fname = os.path.join(self.debug_dir, f"{safe}_p{page}.html")
                with open(fname, "w", encoding="utf-8") as f:
                    f.write(html)

            boxes, total_count = self._parse(html)

            if page == 1:
                total       = total_count
                ipp         = max(len(boxes), 1)
                total_pages = max(1, -(-total // ipp))
                print(f"    {total} items | {total_pages} page(s) | ~{ipp} per page")

            kept = skipped = dupes = 0
            for box in boxes:
                sku_tag = box.find(attrs={"data-qa": "ck-product-box-sku"})
                uid     = sku_tag.get_text(strip=True) if sku_tag else ""

                if uid and uid in seen_ids:
                    dupes += 1
                    continue
                if uid:
                    seen_ids.add(uid)

                parsed = extract_product(box, cat_name)
                if parsed is None:
                    skipped += 1
                    continue
                if self._passes(parsed):
                    results.append(parsed)
                    kept += 1
                else:
                    skipped += 1

            fetched = (page - 1) * ipp + len(boxes)
            print(f"    page {page}/{total_pages}  "
                  f"kept={kept}  skipped={skipped}  dupes={dupes}  "
                  f"got={len(boxes)}  total_fetched={fetched}/{total}")

            if self.debug and page == 1 and results:
                print("\n    Sample (first 3 kept):")
                for p in results[:3]:
                    sale_info = (
                        f"  was=£{p['previous_price']}  "
                        f"save=£{p['saving']}  {p['discount_pct']}% off"
                    ) if p["on_sale"] else "  (no discount)"
                    print(f"      • {p['title'][:65]}")
                    print(f"        now=£{p['current_price']}{sale_info}")
                print()

            # Stop when all products fetched or no boxes returned
            if not boxes or fetched >= total:
                break

            page += 1
            time.sleep(REQ_DELAY)

        return results

    def run(self, selected: Optional[list] = None) -> list:
        cats = {}
        if selected:
            for key in selected:
                if key in CATEGORIES:
                    cats[key] = CATEGORIES[key]
                else:
                    print(f"WARNING: unknown category '{key}' — skipping")
        else:
            cats = dict(CATEGORIES)

        all_products = []
        for name, path in cats.items():
            all_products.extend(self.fetch_category(name, path))
            time.sleep(REQ_DELAY)

        return all_products


# ── Output ────────────────────────────────────────────────────────────────────

def save_csv(products: list, path: str):
    if not products:
        print("  No products to write.")
        return
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(products[0].keys()))
        writer.writeheader()
        writer.writerows(products)
    print(f"  CSV   ->  {path}  ({len(products)} products)")


def save_json(products: list, path: str):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(products, f, indent=2, ensure_ascii=False)
    print(f"  JSON  ->  {path}  ({len(products)} products)")


def print_summary(products: list):
    if not products:
        print("\nNo matching products found.")
        return

    discounted   = [p for p in products if p["on_sale"]]
    total_saving = sum((p["saving"] or 0) for p in discounted)
    bar          = "=" * 72

    print(f"\n{bar}")
    print("  OVERCLOCKERS UK — RESULTS SUMMARY")
    print(bar)
    print(f"  Total products found      : {len(products)}")
    print(f"  Products on sale          : {len(discounted)}")
    print(f"  Combined potential saving : £{total_saving:,.2f}")

    if discounted:
        print("\n  Deals by category:")
        by_cat = {}
        for p in discounted:
            by_cat[p["category"]] = by_cat.get(p["category"], 0) + 1
        for cat, cnt in sorted(by_cat.items(), key=lambda x: -x[1]):
            print(f"    {cat:<20}  {cnt} deals")

        top = sorted(discounted,
                     key=lambda x: (x["discount_pct"] or 0, x["saving"] or 0),
                     reverse=True)[:15]
        print("\n  TOP 15 DEALS BY DISCOUNT %\n")
        print(f"  {'%OFF':>6}  {'NOW':>9}  {'WAS':>9}  {'SAVE':>7}  "
              f"{'BRAND':<16}  TITLE")
        print(f"  {'-'*6}  {'-'*9}  {'-'*9}  {'-'*7}  {'-'*16}  {'-'*40}")
        for p in top:
            pct  = f"{p['discount_pct']}%"       if p["discount_pct"]   else "-"
            prev = f"£{p['previous_price']:.2f}" if p["previous_price"] else "-"
            sav  = f"£{p['saving']:.2f}"         if p["saving"]         else "-"
            print(
                f"  {pct:>6}  £{p['current_price']:>8.2f}  {prev:>9}  "
                f"{sav:>7}  {str(p['brand'])[:16]:<16}  {p['title'][:40]}"
            )

    print(bar)


# ── CLI ───────────────────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Overclockers UK Deals Hunter v3",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--api-key", default=None,
                   help="ScrapFly API key (overrides SCRAPFLY_API_KEY env var)")
    p.add_argument(
        "--category", "-c", nargs="+", metavar="NAME",
        help=f"Categories to scrape. Choices: {', '.join(CATEGORIES)}"
    )
    p.add_argument(
        "--discounts-only", action="store_true",
        help="Only return products with a reduced sale price"
    )
    p.add_argument("--min-saving",   type=float, default=0.0,  metavar="GBP")
    p.add_argument("--min-discount", type=float, default=0.0,  metavar="PCT")
    p.add_argument("--min-price",    type=float, default=50.0, metavar="GBP")
    p.add_argument(
        "--include-accessories", action="store_true",
        help="Disable the accessory/consumable keyword filter"
    )
    p.add_argument("--output", "-o", default=None, metavar="FILE",
                   help="Output file (.csv or .json). Default: both with timestamp.")
    p.add_argument("--list-categories", action="store_true")
    p.add_argument("--debug",           action="store_true")
    p.add_argument("--debug-dir",       default="oc_debug", metavar="DIR")
    return p


def main():
    args = build_parser().parse_args()

    if args.list_categories:
        print(f"\n  {'KEY':<16}  URL")
        print(f"  {'-'*16}  {'-'*50}")
        for key, path in CATEGORIES.items():
            print(f"  {key:<16}  {BASE_URL}{path}")
        print()
        return

    print(f"\n{'='*72}")
    print(f"  Overclockers UK Deals Hunter v3  —  "
          f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*72}")
    cats_label = ", ".join(args.category) if args.category else "ALL"
    print(f"  Categories        : {cats_label}")
    print(f"  Min price         : £{args.min_price}")
    print(f"  Min saving        : £{args.min_saving}")
    print(f"  Min discount      : {args.min_discount}%")
    print(f"  Discounts only    : {args.discounts_only}")
    print(f"  Filter accessories: {not args.include_accessories}")
    print(f"{'='*72}")

    api_key = args.api_key or SCRAPFLY_API_KEY
    if api_key == "YOUR_SCRAPFLY_API_KEY":
        sys.exit(
            "ERROR: No ScrapFly API key found.\n"
            "  Set SCRAPFLY_API_KEY=your_key in a .env file, or pass --api-key"
        )

    scraper = OverclockersScraper(
        api_key          = api_key,
        min_saving       = args.min_saving,
        min_discount_pct = args.min_discount,
        min_price        = args.min_price,
        only_discounted  = args.discounts_only,
        excl_accessories = not args.include_accessories,
        debug            = args.debug,
        debug_dir        = args.debug_dir,
    )

    products = scraper.run(args.category)

    # Sort by discount % then by £ saving, both descending
    products.sort(
        key=lambda x: (x["discount_pct"] or 0, x["saving"] or 0),
        reverse=True,
    )

    print_summary(products)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    print()
    if args.output:
        if args.output.endswith(".json"):
            save_json(products, args.output)
        else:
            save_csv(products, args.output)
    else:
        save_csv(products,  f"oc_deals_{ts}.csv")
        save_json(products, f"oc_deals_{ts}.json")


if __name__ == "__main__":
    main()
