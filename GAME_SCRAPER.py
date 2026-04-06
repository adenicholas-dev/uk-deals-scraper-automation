#!/usr/bin/env python3
"""
GAME UK Deals Hunter  v1
=========================
Scrapes the following categories from game.co.uk:
  • /consoles/playstation/ps5
  • /playstation/playstation-vr2
  • /pc-gaming/gaming-pcs
  • /pc-gaming/accessories/gaming-monitors
  • /accessories/gaming-desks
  • /pc-gaming/accessories/microphones
  • /tech/drones
  • /tech/headphones-and-earbuds
  • /tech/televisions
  • /tech/mobile-phones/new-mobile-phones
  • /tech/smart-tech/smart-home
  • /tech/smart-tech/smart-watches

APPROACH:
  Server-side rendered HTML — blocked by anti-bot, so we use ScrapFly
  with asp=true and render_js=false (HTML is SSR).

  All product data lives in li-* attributes on each <li> element.
  Discount % sort is supported natively via ?sort=discountpercent_desc.
  No pagination — all products load on one page per category.

  Sale detection:
    current price  → <span class="CurrencySizeLarge curprice">
    original price → <span class="s-smalltext"> inside .RefandPrice
    discount %     → .discount-percentage-off text

Requirements:
    pip install requests beautifulsoup4 lxml python-dotenv

Set your ScrapFly key in .env:
    SCRAPFLY_API_KEY=scp-live-xxxxxxxxxxxx

Usage:
    python game_deals_hunter.py
    python game_deals_hunter.py --category ps5 televisions
    python game_deals_hunter.py --discounts-only --min-discount 10
    python game_deals_hunter.py --list-categories
    python game_deals_hunter.py --category ps5 --debug
    python game_deals_hunter.py --api-key scp-live-xxxx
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

BASE_URL         = "https://www.game.co.uk"
SCRAPFLY_URL     = "https://api.scrapfly.io/scrape"
REQ_DELAY        = 2.5
SCRAPFLY_API_KEY = os.getenv("SCRAPFLY_API_KEY", "YOUR_SCRAPFLY_API_KEY")

# ── Categories ────────────────────────────────────────────────────────────────

CATEGORIES = {
    "ps5":          "/consoles/playstation/ps5",
    "vr2":          "/playstation/playstation-vr2",
    "gaming-pcs":   "/pc-gaming/gaming-pcs",
    "monitors":     "/pc-gaming/accessories/gaming-monitors",
    "gaming-desks": "/accessories/gaming-desks",
    "microphones":  "/pc-gaming/accessories/microphones",
    "drones":       "/tech/drones",
    "headphones":   "/tech/headphones-and-earbuds",
    "televisions":  "/tech/televisions",
    "mobiles":      "/tech/mobile-phones/new-mobile-phones",
    "smart-home":   "/tech/smart-tech/smart-home",
    "smart-watches":"/tech/smart-tech/smart-watches",
}


# ── Helpers ───────────────────────────────────────────────────────────────────

def parse_price(text: Optional[str]) -> Optional[float]:
    if not text:
        return None
    cleaned = re.sub(r"[^\d.]", "", text.replace(",", ""))
    try:
        return float(cleaned) if cleaned else None
    except ValueError:
        return None


def parse_discount_pct(text: Optional[str]) -> Optional[float]:
    """Extract numeric discount % from strings like '(25% off)'."""
    if not text:
        return None
    m = re.search(r"(\d+(?:\.\d+)?)\s*%", text)
    return float(m.group(1)) if m else None


# ── Accessory / unwanted item filter ─────────────────────────────────────────

# Keywords that identify lighting products (smart-home category is full of these)
LIGHTING_KEYWORDS = {
    "bulb", "lamp", "desk lamp", "floor lamp", "table lamp",
    "light bar", "light bars", "light strip", "led strip", "strip light",
    "rope light", "string light", "string lights", "neon led",
    "spotlight", "spotlights", "outdoor light", "outdoor lights",
    "light panel", "light panels", "backlight", "sync box",
    "floor light", "wall light", "smart light", "ambiance light",
    "linear outdoor", "permanent outdoor", "rgbic neon",
    "tv backlight", "rgb tv", "play white", "play hdmi",
    "bridge uk",  # Philips Hue hub — not a product
}

# Keywords that identify earbuds / earphones (headphones category is ~80% these)
EARBUDS_KEYWORDS = {
    "earbud", "earbuds", "earphone", "earphones", "earpod", "earpods",
    "tws", "true wireless", "in-ear", "in ear",
    "wired ear", "wireless ear",
}

# Keywords for cases, storage, charging accessories
ACCESSORY_KEYWORDS = {
    "carry case", "hard case", "protective case",
    "charging station", "storage and charging", "charging dock",
    "charging stand", "wall charger", "usb charger",
    "controller stand", "headset stand",
    "screen protector", "tempered glass",
    "cable", "adapter", "dongle",
}

def is_unwanted(title: str, category: str) -> bool:
    """Return True if this product should be filtered out."""
    t = title.lower()

    # Always filter lighting from any category
    if any(kw in t for kw in LIGHTING_KEYWORDS):
        return True

    # Always filter earbuds/earphones — they appear in headphones AND smart-watches
    if any(kw in t for kw in EARBUDS_KEYWORDS):
        return True

    # Always filter generic accessories
    if any(kw in t for kw in ACCESSORY_KEYWORDS):
        return True

    return False


def extract_product(li, category_name: str) -> Optional[dict]:
    """Parse one <li> product element into a clean product dict."""

    # ── Core fields from li-* attributes (fast & reliable) ───────────────────
    title   = li.get("li-name", "").strip()
    if not title:
        return None

    brand      = li.get("li-brand", "")
    product_id = li.get("li-productid", "")
    sku        = li.get("li-sku", "")
    variant    = li.get("li-variant", "")
    image_url  = li.get("li-imageurl", "")

    href = li.get("li-url", "")
    url  = href if href.startswith("http") else BASE_URL + href

    # ── Prices — parse from HTML (li-price is always current, no sale info) ──
    price_block = li.find("div", class_="s-producttext-price")
    if not price_block:
        return None

    # Current price
    cur_tag       = price_block.find("span", class_="curprice")
    current_price = parse_price(cur_tag.get_text() if cur_tag else None)
    if not current_price or current_price <= 0:
        return None

    # Original (was) price — inside .RefandPrice > span.s-smalltext
    ref_div    = price_block.find("div", class_="RefandPrice")
    orig_tag   = ref_div.find("span", class_="s-smalltext") if ref_div else None
    prev_price = parse_price(orig_tag.get_text() if orig_tag else None)

    on_sale      = bool(prev_price and prev_price > current_price)
    saving       = round(prev_price - current_price, 2) if on_sale else None
    discount_pct = round((saving / prev_price) * 100, 1) if on_sale and prev_price else None

    # Discount % already displayed — cross-check / use as fallback
    pct_div = price_block.find("div", class_="discount-percentage-off")
    if pct_div and discount_pct is None:
        discount_pct = parse_discount_pct(pct_div.get_text())
        on_sale      = bool(discount_pct)

    return {
        "category":       category_name,
        "title":          title,
        "brand":          brand,
        "product_id":     product_id,
        "sku":            sku,
        "variant":        variant,
        "url":            url,
        "current_price":  current_price,
        "previous_price": prev_price,
        "saving":         saving,
        "discount_pct":   discount_pct,
        "currency":       "GBP",
        "on_sale":        on_sale,
        "image_url":      image_url,
    }


# ── Scraper ───────────────────────────────────────────────────────────────────

class GameScraper:

    def __init__(self,
                 api_key,
                 min_saving=0.0,
                 min_discount_pct=0.0,
                 min_price=0.0,
                 only_discounted=False,
                 debug=False,
                 debug_dir="game_debug"):

        self.api_key          = api_key
        self.min_saving       = min_saving
        self.min_discount_pct = min_discount_pct
        self.min_price        = min_price
        self.only_discounted  = only_discounted
        self.debug            = debug
        self.debug_dir        = debug_dir

        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "game-deals-hunter/1.0"})

        if self.debug:
            os.makedirs(self.debug_dir, exist_ok=True)

    def _fetch(self, path: str) -> Optional[str]:
        """Fetch a category page via ScrapFly, sorted by discount % high→low."""
        # Use native discount sort so best deals come first
        sep    = "&" if "?" in path else "?"
        target = f"{BASE_URL}{path}{sep}sort=discountpercent_desc"

        if self.debug:
            print(f"    ScrapFly -> {target}")

        params = {
            "key":       self.api_key,
            "asp":       "true",
            "country":   "gb",
            "render_js": "false",   # SSR — no JS rendering needed
            "retry":     "true",
            "format":    "raw",
            "url":       target,
            "headers[accept]":          "text/html,application/xhtml+xml,*/*",
            "headers[accept-language]": "en-GB,en;q=0.9",
        }
        try:
            r = self.session.get(SCRAPFLY_URL, params=params, timeout=120)
            r.raise_for_status()
            sf     = r.json()
            result = sf.get("result", {})
            status = result.get("status_code", 0)
            body   = result.get("content", "")
            if status not in (200, 0):
                print(f"    ScrapFly HTTP {status} for {target}")
                return None
            return body
        except (requests.exceptions.RequestException, json.JSONDecodeError) as exc:
            print(f"    ScrapFly error: {exc}")
            return None

    def _parse(self, html: str) -> tuple:
        """Return (list of <li> product tags, total count int)."""
        soup = BeautifulSoup(html, "lxml")

        # All product <li> items — they carry li-productid attribute
        items = soup.select("ul#navlist > li[li-productid]")

        # Use actual parsed count as the truth — data-defaultpagelength is
        # just a page-size config, not the real product count for the category
        total = len(items)

        return items, total

    def _passes(self, p: dict) -> bool:
        if is_unwanted(p["title"], p["category"]):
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

        html = self._fetch(path)
        if html is None:
            print(f"    Fetch failed — skipping")
            return []

        if self.debug:
            safe  = re.sub(r"[^a-z0-9]", "_", path.strip("/"))[:50]
            fname = os.path.join(self.debug_dir, f"{safe}.html")
            with open(fname, "w", encoding="utf-8") as f:
                f.write(html)

        items, total = self._parse(html)
        print(f"    {total} products listed | {len(items)} parsed from HTML")

        results  = []
        seen_ids = set()
        kept = skipped = dupes = 0

        for li in items:
            pid = li.get("li-productid", "")
            if pid and pid in seen_ids:
                dupes += 1
                continue
            if pid:
                seen_ids.add(pid)

            parsed = extract_product(li, cat_name)
            if parsed is None:
                skipped += 1
                continue
            if self._passes(parsed):
                results.append(parsed)
                kept += 1
            else:
                skipped += 1

        print(f"    kept={kept}  skipped={skipped}  dupes={dupes}")

        if self.debug and results:
            print("\n    Sample (first 3 kept):")
            for p in results[:3]:
                sale_info = (
                    f"  was=£{p['previous_price']}  "
                    f"save=£{p['saving']}  {p['discount_pct']}% off"
                ) if p["on_sale"] else "  (no discount)"
                print(f"      • {p['title'][:65]}")
                print(f"        now=£{p['current_price']}{sale_info}")
            print()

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
    print("  GAME UK — RESULTS SUMMARY")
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
            print(f"    {cat:<22}  {cnt} deals")

        top = sorted(discounted,
                     key=lambda x: (x["discount_pct"] or 0, x["saving"] or 0),
                     reverse=True)[:15]
        print(f"\n  TOP 15 DEALS BY DISCOUNT %\n")
        print(f"  {'%OFF':>6}  {'NOW':>8}  {'WAS':>8}  {'SAVE':>7}  "
              f"{'BRAND':<14}  TITLE")
        print(f"  {'-'*6}  {'-'*8}  {'-'*8}  {'-'*7}  {'-'*14}  {'-'*40}")
        for p in top:
            pct  = f"{p['discount_pct']}%"        if p["discount_pct"]   else "-"
            prev = f"£{p['previous_price']:.2f}"  if p["previous_price"] else "-"
            sav  = f"£{p['saving']:.2f}"          if p["saving"]         else "-"
            print(
                f"  {pct:>6}  £{p['current_price']:>7.2f}  {prev:>8}  "
                f"{sav:>7}  {str(p['brand'])[:14]:<14}  {p['title'][:40]}"
            )

    print(bar)


# ── CLI ───────────────────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="GAME UK Deals Hunter v1",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--api-key", default=None,
                   help="ScrapFly API key (overrides SCRAPFLY_API_KEY env var)")
    p.add_argument(
        "--category", "-c", nargs="+", metavar="NAME",
        help=f"Categories to scrape. Choices: {', '.join(CATEGORIES)}"
    )
    p.add_argument("--discounts-only", action="store_true",
                   help="Only return products with a reduced sale price")
    p.add_argument("--min-saving",   type=float, default=0.0,  metavar="GBP")
    p.add_argument("--min-discount", type=float, default=0.0,  metavar="PCT")
    p.add_argument("--min-price",    type=float, default=0.0,  metavar="GBP")
    p.add_argument("--output", "-o", default=None, metavar="FILE",
                   help="Output file (.csv or .json). Default: both with timestamp.")
    p.add_argument("--list-categories", action="store_true")
    p.add_argument("--debug",           action="store_true")
    p.add_argument("--debug-dir",       default="game_debug", metavar="DIR")
    return p


def main():
    args = build_parser().parse_args()

    if args.list_categories:
        print(f"\n  {'KEY':<18}  URL")
        print(f"  {'-'*18}  {'-'*55}")
        for key, path in CATEGORIES.items():
            print(f"  {key:<18}  {BASE_URL}{path}")
        print()
        return

    api_key = args.api_key or SCRAPFLY_API_KEY
    if api_key == "YOUR_SCRAPFLY_API_KEY":
        sys.exit(
            "ERROR: No ScrapFly API key found.\n"
            "  Set SCRAPFLY_API_KEY=your_key in a .env file, or pass --api-key"
        )

    print(f"\n{'='*72}")
    print(f"  GAME UK Deals Hunter v1  —  "
          f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*72}")
    cats_label = ", ".join(args.category) if args.category else "ALL"
    print(f"  Categories        : {cats_label}")
    print(f"  Min price         : £{args.min_price}")
    print(f"  Min saving        : £{args.min_saving}")
    print(f"  Min discount      : {args.min_discount}%")
    print(f"  Discounts only    : {args.discounts_only}")
    print(f"{'='*72}")

    scraper = GameScraper(
        api_key          = api_key,
        min_saving       = args.min_saving,
        min_discount_pct = args.min_discount,
        min_price        = args.min_price,
        only_discounted  = args.discounts_only,
        debug            = args.debug,
        debug_dir        = args.debug_dir,
    )

    products = scraper.run(args.category)

    # Sort by discount % then £ saving, both descending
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
        save_csv(products,  f"game_deals_{ts}.csv")
        save_json(products, f"game_deals_{ts}.json")


if __name__ == "__main__":
    main()