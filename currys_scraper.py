#!/usr/bin/env python3
"""
Currys PC World Deals Hunter  (ScrapFly edition - v3)
======================================================
Scrapes discounted, in-stock, non-refurbished electronics from currys.co.uk
Selectors verified from live HTML debug dump (Feb 2026).

Requirements:
    pip install requests beautifulsoup4 lxml python-dotenv

Create a .env file in the same folder with:
    SCRAPFLY_API_KEY=your_key_here

Usage:
    python currys_deals_hunter.py                            # all categories
    python currys_deals_hunter.py --electronics-only         # tech only
    python currys_deals_hunter.py --discounts-only           # on-sale items only
    python currys_deals_hunter.py --min-saving 20            # £20+ saving
    python currys_deals_hunter.py --min-discount 10          # 10%+ off
    python currys_deals_hunter.py --min-price 100            # £100+ items
    python currys_deals_hunter.py --category laptops tvs     # specific categories
    python currys_deals_hunter.py --output deals.json        # JSON output
    python currys_deals_hunter.py --list-categories          # show all keys
    python currys_deals_hunter.py --category laptops --debug # debug mode
"""

import argparse
import csv
import html as html_module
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


# --------------------------------------------------------------------------
# Configuration  — KEY FIXES HERE
# --------------------------------------------------------------------------

# FIX 1: Read SCRAPFLY_KEY OR SCRAPFLY_API_KEY from .env
SCRAPFLY_API_KEY = os.getenv("SCRAPFLY_KEY") or os.getenv("SCRAPFLY_API_KEY") or "YOUR_SCRAPFLY_API_KEY"
SCRAPFLY_URL     = "https://api.scrapfly.io/scrape"

BASE_URL  = "https://www.currys.co.uk"
PAGE_SIZE = 20
MAX_PAGES = 10    # FIX 2: Reduced from 50 → 10 (was causing 1hr+ timeouts)
REQ_DELAY = 2.0

CURRYS_HEADERS = {
    "accept":          "text/html,application/xhtml+xml,*/*;q=0.8",
    "accept-language": "en-GB,en;q=0.9",
    "referer":         "https://www.currys.co.uk/",
}


# --------------------------------------------------------------------------
# Category map  (key -> URL path)
# --------------------------------------------------------------------------

CATEGORIES = {
    # ── Computing ─────────────────────────────────────────────────────────
    "laptops":             "computing/laptops/laptops",
    "tablets":             "computing/ipad-tablets-and-ereaders/tablets",
    "desktop-pcs":         "computing/desktop-pcs/desktops",
    "monitors":            "computing/computer-monitors/pc-monitors",
    "printers":            "computing/printers-scanners-and-ink/printers",

    # ── TV & Audio ────────────────────────────────────────────────────────
    "tvs":                 "tv-and-audio/televisions/tvs",
    "headphones":          "tv-and-audio/headphones/headphones",
    "soundbars":           "tv-and-audio/sound-bars",
    "speakers":            "tv-and-audio/speakers",
    "smart-speakers":      "smart-tech/smart-home/home-voice-control",

    # ── Phones ────────────────────────────────────────────────────────────
    "mobile-phones":       "phones/mobile-phones/mobile-phones",

    # ── Smart Tech ────────────────────────────────────────────────────────
    "smart-watches":       "smart-tech/smart-watches-and-fitness/smart-watches",
    "ai-glasses":          "smart-tech/ai-glasses/ai-glasses",
    "smart-home":          "smart-tech/smart-home/smart-home",
    "cameras":             "smart-tech/cameras/cameras",
    "drones":              "home-and-outdoor/hobbies-and-toys/smart-toys-and-gadgets/drones",

    # ── Gaming ────────────────────────────────────────────────────────────
    "gaming-consoles":     "gaming/consoles/consoles",
    "gaming-laptops":      "gaming/pc-gaming/gaming-laptops",
    "gaming-desktops":     "gaming/pc-gaming/gaming-desktops",
    "gaming-monitors":     "gaming/pc-gaming/gaming-monitors",
    "gaming-chairs":       "gaming/pc-gaming/gaming-furniture/gaming-chairs",

    # ── Eco Transport ─────────────────────────────────────────────────────
    "electric-scooters":   "home-and-outdoor/electric-mobility/electric-scooters",
    "electric-bikes":      "home-and-outdoor/electric-mobility/electric-bikes",
    "hoverboards":         "home-and-outdoor/electric-mobility/hoverboards",

    # ── Garden & Outdoors ─────────────────────────────────────────────────
    "power-tools":         "home-and-outdoor/garden-and-outdoors/power-tools",
    "garden-tools":        "home-and-outdoor/garden-and-outdoors/garden-tools",
    "lawn-mowers":         "home-and-outdoor/garden-and-outdoors/lawnmowers",
    "pressure-washers":    "home-and-outdoor/garden-and-outdoors/pressure-washers",

    # ── Appliances ────────────────────────────────────────────────────────
    "washing-machines":    "appliances/laundry/washing-machines",
    "fridge-freezers":     "appliances/refrigeration/fridge-freezers",
    "dishwashers":         "appliances/dishwashers/dishwashers",
    "vacuum-cleaners":     "appliances/floorcare/vacuum-cleaners",
    "microwaves":          "appliances/microwaves/microwaves",
    "tumble-dryers":       "appliances/laundry/tumble-dryers",
    "coffee-machines":     "appliances/coffee-machines/coffee-machines",
    "air-fryers":          "appliances/cooking/air-fryers",
}

ELECTRONICS_CATEGORIES = [
    "laptops", "tablets", "desktop-pcs", "monitors",
    "tvs", "headphones", "soundbars", "speakers", "smart-speakers",
    "mobile-phones", "smart-watches", "ai-glasses", "smart-home",
    "cameras", "drones",
    "gaming-consoles", "gaming-laptops", "gaming-desktops", "gaming-monitors",
    "electric-scooters", "electric-bikes", "hoverboards",
    "power-tools", "pressure-washers", "lawn-mowers",
]


# --------------------------------------------------------------------------
# Exclusion keyword filters
# --------------------------------------------------------------------------

REFURBISHED_KW = {
    "refurbished", "refurb", "pre-owned", "pre owned",
    "pre-loved", "preloved", "reconditioned", "renewed",
    "open box", "open-box", "grade a", "grade b", "like new",
}

ACCESSORY_KW = {
    "case", "cover", "screen protector", "tempered glass",
    "stylus", "skin", "pouch", "sleeve",
    "charger", "cable", "adapter", "adaptor", "power bank",
    "extension lead", "plug",
    "mouse", "keyboard", "webcam", "usb hub", "docking station",
    "hdmi", "display port",
    "stand", "mount", "bracket", "wall mount", "arm",
    "earbud tip", "ear tip", "ear cushion", "replacement pad",
    "controller", "headset", "gaming headset", "capture card",
    "cooling pad", "mouse mat", "mousepad",
    "lens cap", "lens filter", "camera bag", "tripod", "memory card",
    "sd card", "camera strap",
    "cleaning kit", "cleaning spray", "screen cleaner",
    "strap", "band", "replacement", "spare", "refill",
    "drill bit", "saw blade", "sanding disc", "bit set",
    "helmet", "lock", "lights", "mudguard", "basket",
    "remote", "aerial", "antenna", "satellite",
    "ink cartridge", "toner", "paper", "ink",
}


def is_refurbished(title: str) -> bool:
    t = title.lower()
    return any(kw in t for kw in REFURBISHED_KW)


def is_accessory(title: str) -> bool:
    t = title.lower()
    return any(kw in t for kw in ACCESSORY_KW)


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def parse_price_text(text: str) -> Optional[float]:
    if not text:
        return None
    cleaned = re.sub(r"[^\d.]", "", text.strip())
    try:
        return float(cleaned) if cleaned else None
    except ValueError:
        return None


def parse_datalayer(raw: str) -> dict:
    if not raw:
        return {}
    try:
        decoded = html_module.unescape(raw)
        arr = json.loads(decoded)
        if isinstance(arr, list) and arr:
            return arr[0]
    except (json.JSONDecodeError, IndexError, TypeError):
        pass
    return {}


# --------------------------------------------------------------------------
# Product card extractor
# --------------------------------------------------------------------------

def extract_product(card, category_name: str) -> Optional[dict]:
    product_id = card.get("data-pid", "")

    dl           = parse_datalayer(card.get("data-productdatalayer", ""))
    avail_list   = dl.get("availability", [])
    payment_list = []

    in_stock = False
    if avail_list:
        status = avail_list[0].get("availabilityStatus", "")
        if status in ("shipping", "clickAndCollect", "inStore"):
            in_stock = True
        shipping = avail_list[0].get("shipping", [])
        if shipping and isinstance(shipping, list):
            payment_list = shipping[0].get("payment", [])

    if card.select_one(".out-of-stock-btn") or card.select_one(".outof-stock-listview"):
        in_stock = False

    if not in_stock:
        return None

    current_price = None
    if payment_list and isinstance(payment_list, list):
        raw_amount = payment_list[0].get("amount")
        if raw_amount is not None:
            try:
                current_price = float(raw_amount)
            except (ValueError, TypeError):
                pass

    if current_price is None:
        for sel in (".sales .value", ".sales", ".inner-price", ".price-sales-standard"):
            el = card.select_one(sel)
            if el:
                current_price = parse_price_text(el.get_text(strip=True))
                if current_price is not None:
                    break

    if not current_price or current_price <= 0:
        return None

    prev_price = None
    price_date_el = card.select_one(".price-date")
    if price_date_el:
        date_text = price_date_el.get_text(strip=True)
        match = re.search(r"Was\s+£([\d,.]+)", date_text, re.IGNORECASE)
        if match:
            prev_price = parse_price_text(match.group(1))

    saving  = None
    on_sale = False
    save_el = card.select_one(".primary-save-price")
    if save_el:
        saving = parse_price_text(save_el.get_text(strip=True))
        if saving and saving > 0:
            on_sale = True

    if saving and prev_price is None:
        prev_price = round(current_price + saving, 2)

    discount_pct = None
    if saving and prev_price and prev_price > 0:
        discount_pct = round((saving / prev_price) * 100, 1)

    if not on_sale and payment_list and isinstance(payment_list, list):
        for offer in payment_list[0].get("offer", []):
            if isinstance(offer, dict) and offer.get("type", "").lower() == "price drop":
                try:
                    pct = float(offer.get("offerReduction", 0))
                    if pct > 0 and pct < 100:
                        on_sale      = True
                        discount_pct = pct
                        if prev_price is None:
                            prev_price = round(current_price / (1 - pct / 100), 2)
                        if saving is None:
                            saving = round(prev_price - current_price, 2)
                except (ValueError, TypeError):
                    pass
                break

    promo_el  = card.select_one(".prod-discount") or card.select_one(".promo-short-desc")
    promotion = promo_el.get_text(strip=True) if promo_el else ""

    title = ""
    for sel in (
        ".pdp-grid-product-name",
        ".list-product-tile-name",
        "a.outer-anchor",
        ".product-tile .pdp-link a",
    ):
        el = card.select_one(sel)
        if el:
            title = el.get_text(strip=True)
            if title:
                break

    if not title:
        title = dl.get("productName", "") or dl.get("name", "")

    if not title:
        btn = card.select_one("button.add-to-cart")
        if btn:
            lbl = btn.get("aria-label", "")
            match = re.search(r"\[(.+?)\]", lbl)
            if match:
                title = match.group(1)

    if not title:
        return None

    brand    = ""
    brand_el = card.select_one(".brand-wrap") or card.select_one(".search-brand")
    if brand_el:
        brand = brand_el.get_text(strip=True)
    if not brand:
        brand = dl.get("brand", "")

    url    = ""
    dl_url = dl.get("url", "") or dl.get("productUrl", "")
    if dl_url:
        url = dl_url if dl_url.startswith("http") else BASE_URL + dl_url

    if not url:
        link_el = (
            card.select_one("a.outer-anchor") or
            card.select_one("a[href*='/p/']") or
            card.select_one(".pdp-grid-product-name a") or
            card.select_one(".list-product-tile-name a") or
            card.select_one("a[href]")
        )
        if link_el:
            href = link_el.get("href", "")
            if href and not href.startswith("#") and not href.startswith("javascript"):
                url = href if href.startswith("http") else BASE_URL + href

    if not url and product_id:
        url = f"{BASE_URL}/p/{product_id}"

    avg_rating   = None
    review_count = 0

    rating_el = card.select_one(".ratings") or card.select_one(".average-reviews")
    if rating_el:
        rating_text = rating_el.get("aria-label", "") or rating_el.get_text()
        match = re.search(r"([\d.]+)\s*(?:out of|/)\s*5", rating_text, re.IGNORECASE)
        if match:
            try:
                avg_rating = float(match.group(1))
            except ValueError:
                pass

    count_el = card.select_one(".rating-count") or card.select_one(".customer_rating")
    if count_el:
        match = re.search(r"\d+", count_el.get_text())
        if match:
            try:
                review_count = int(match.group())
            except ValueError:
                pass

    img_el    = card.select_one(".tile-image img") or card.select_one("img")
    image_url = ""
    if img_el:
        image_url = img_el.get("src") or img_el.get("data-src") or img_el.get("data-lazy-src") or ""
        # Fix relative URLs — add Currys base domain
        if image_url and image_url.startswith("/"):
            image_url = "https://www.currys.co.uk" + image_url

    return {
        "category":       category_name,
        "title":          title,
        "brand":          brand,
        "product_id":     product_id,
        "url":            url,
        "current_price":  current_price,
        "previous_price": prev_price,
        "saving":         saving,
        "discount_pct":   discount_pct,
        "currency":       "GBP",
        "on_sale":        on_sale,
        "in_stock":       True,
        "promotion":      promotion,
        "avg_rating":     avg_rating,
        "review_count":   review_count,
        "image_url":      image_url,
    }


# --------------------------------------------------------------------------
# Scraper class
# --------------------------------------------------------------------------

class CurrysScraper:

    def __init__(
        self,
        api_key:          str,
        min_saving:       float = 0.0,
        min_discount_pct: float = 0.0,
        min_price:        float = 0.0,
        only_discounted:  bool  = False,
        excl_refurbished: bool  = True,
        excl_accessories: bool  = True,
        debug:            bool  = False,
        debug_dir:        str   = "currys_debug",
    ):
        self.api_key          = api_key
        self.min_saving       = min_saving
        self.min_discount_pct = min_discount_pct
        self.min_price        = min_price
        self.only_discounted  = only_discounted
        self.excl_refurbished = excl_refurbished
        self.excl_accessories = excl_accessories
        self.debug            = debug
        self.debug_dir        = debug_dir
        self.session          = requests.Session()
        self.session.headers.update({"User-Agent": "currys-deals-hunter/3.0"})

        if self.debug:
            os.makedirs(self.debug_dir, exist_ok=True)

    def _get_page(self, cat_path: str, start: int) -> Optional[BeautifulSoup]:
        target = f"{BASE_URL}/{cat_path}?start={start}&sz={PAGE_SIZE}"

        params = {
            "key":        self.api_key,
            "asp":        "true",
            "country":    "gb",
            "render_js":  "true",
            "retry":      "true",
            "format":     "raw",
            "url":        target,
        }
        for k, v in CURRYS_HEADERS.items():
            params[f"headers[{k}]"] = v

        try:
            r = self.session.get(SCRAPFLY_URL, params=params, timeout=60)
            r.raise_for_status()

            sf_data = r.json()
            result  = sf_data.get("result", {})
            status  = result.get("status_code", 0)
            body    = result.get("content", "")

            if status == 403:
                print(f"\n    WARNING: 403 - Cloudflare blocked")
                return None
            if status == 404:
                print(f"\n    WARNING: 404 - check category URL path")
                return None
            if status not in (200, 0):
                print(f"\n    WARNING: HTTP {status}")
                return None
            if not body:
                print(f"\n    WARNING: Empty response body")
                return None

            return BeautifulSoup(body, "lxml")

        except requests.exceptions.HTTPError as exc:
            print(f"\n    ScrapFly HTTP error {exc.response.status_code}")
            return None
        except requests.exceptions.RequestException as exc:
            print(f"\n    Request error: {exc}")
            return None

    def _passes_filters(self, product: dict) -> bool:
        if self.excl_refurbished and is_refurbished(product["title"]):
            return False
        if self.excl_accessories and is_accessory(product["title"]):
            return False
        if product["current_price"] < self.min_price:
            return False
        if self.only_discounted and not product["on_sale"]:
            return False
        if self.min_saving > 0 and (product["saving"] or 0) < self.min_saving:
            return False
        if self.min_discount_pct > 0 and (product["discount_pct"] or 0) < self.min_discount_pct:
            return False
        return True

    @staticmethod
    def _get_total(soup: BeautifulSoup) -> int:
        text = soup.get_text(" ", strip=True)
        for pattern in (r"(\d[\d,]*)\s+items", r"(\d[\d,]*)\s+products?"):
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                return int(match.group(1).replace(",", ""))
        el = soup.select_one(".js-product-count")
        if el:
            match = re.search(r"\d+", el.get_text())
            if match:
                return int(match.group())
        return 0

    def fetch_category(self, cat_name: str, cat_path: str) -> list:
        print(f"\n[->] {cat_name}  ({cat_path})")
        results          = []
        start            = 0
        total            = None
        page_num         = 1
        seen_ids         = set()
        consecutive_zero = 0      # FIX 3: track pages with 0 kept deals
        MAX_ZERO_PAGES   = 4      # stop after 4 consecutive zero-deal pages

        while page_num <= MAX_PAGES:
            print(f"    page {page_num} (start={start})...", end=" ", flush=True)
            soup = self._get_page(cat_path, start)

            if soup is None:
                break

            if total is None:
                total = self._get_total(soup)
                if total:
                    print(f"[{total} total]", end=" ")

            cards = [
                el for el in soup.select("div.product[data-productdatalayer]")
                if el.get("data-productdatalayer", "").strip() not in ("", "[]")
            ]

            if not cards:
                print("no cards found - done.")
                break

            kept     = 0
            no_parse = 0
            filtered = 0

            for card in cards:
                pid = card.get("data-pid", "")
                if pid and pid in seen_ids:
                    continue
                if pid:
                    seen_ids.add(pid)

                product = extract_product(card, cat_name)
                if product is None:
                    no_parse += 1
                    continue
                if self._passes_filters(product):
                    results.append(product)
                    kept += 1
                else:
                    filtered += 1

            diag_parts = []
            if no_parse:
                diag_parts.append(f"{no_parse} failed parse")
            if filtered:
                diag_parts.append(f"{filtered} filtered")
            diag = f" ({', '.join(diag_parts)})" if diag_parts else ""
            print(f"-> {len(cards)} cards, {kept} kept{diag}")

            # FIX 3: Early exit after MAX_ZERO_PAGES consecutive pages with 0 kept
            if kept == 0:
                consecutive_zero += 1
                if consecutive_zero >= MAX_ZERO_PAGES:
                    print(f"    {MAX_ZERO_PAGES} consecutive pages with 0 deals — stopping early")
                    break
            else:
                consecutive_zero = 0   # reset when deals found

            start    += PAGE_SIZE
            page_num += 1

            if total and start >= total:
                break
            if len(cards) < PAGE_SIZE:
                break

            fail_rate = no_parse / len(cards) if cards else 0
            if fail_rate > 0.75:
                print(f"    Stopping early — {int(fail_rate*100)}% failed parse")
                break

            time.sleep(REQ_DELAY)

        return results

    def run(self, selected: Optional[list] = None) -> list:
        cats = {}
        if selected:
            for key in selected:
                if key in CATEGORIES:
                    cats[key] = CATEGORIES[key]
                else:
                    print(f"WARNING: Unknown category '{key}'")
        else:
            cats = dict(CATEGORIES)

        all_products = []
        for name, path in cats.items():
            all_products.extend(self.fetch_category(name, path))
            time.sleep(REQ_DELAY)

        return all_products


# --------------------------------------------------------------------------
# Output helpers
# --------------------------------------------------------------------------

def save_json(products: list, path: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(products, f, indent=2, ensure_ascii=False)
    print(f"\nJSON saved -> {path}  ({len(products)} products)")


def save_csv(products: list, path: str) -> None:
    if not products:
        print("\nNothing to save.")
        return
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(products[0].keys()))
        writer.writeheader()
        writer.writerows(products)
    print(f"\nCSV saved -> {path}  ({len(products)} products)")


def print_summary(products: list) -> None:
    if not products:
        print("\nNo matching products found.")
        return

    discounted   = [p for p in products if p["on_sale"]]
    total_saving = sum((p["saving"] or 0) for p in discounted)
    bar          = "=" * 68

    print(f"\n{bar}")
    print("  CURRYS PC WORLD DEALS - RESULTS")
    print(bar)
    print(f"  Total products            : {len(products)}")
    print(f"  Currently on sale         : {len(discounted)}")
    print(f"  Combined potential saving : £{total_saving:,.2f}")

    if discounted:
        print("\n  Deals by category:")
        by_cat = {}
        for p in discounted:
            by_cat[p["category"]] = by_cat.get(p["category"], 0) + 1
        for cat, cnt in sorted(by_cat.items(), key=lambda x: -x[1]):
            print(f"    {cat:<28}  {cnt}")

        top = sorted(discounted, key=lambda x: x["discount_pct"] or 0, reverse=True)[:15]
        print("\n  TOP 15 DEALS BY DISCOUNT %\n")
        print(f"  {'%OFF':>6}  {'NOW':>8}  {'WAS':>8}  {'SAVE':>6}  {'BRAND':<14}  TITLE")
        print(f"  {'-'*6}  {'-'*8}  {'-'*8}  {'-'*6}  {'-'*14}  {'-'*40}")
        for p in top:
            pct  = f"{p['discount_pct']}%" if p["discount_pct"] else "-"
            prev = f"£{p['previous_price']:.0f}" if p["previous_price"] else "-"
            sav  = f"£{p['saving']:.0f}" if p["saving"] else "-"
            now  = f"£{p['current_price']:.2f}"
            print(f"  {pct:>6}  {now:>8}  {prev:>8}  {sav:>6}  "
                  f"{str(p['brand'])[:14]:<14}  {p['title'][:50]}")
    print(bar)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Currys PC World Deals Hunter v3",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--api-key",             default=None)
    p.add_argument("--category", "-c",      nargs="+", metavar="NAME")
    p.add_argument("--electronics-only",    action="store_true")
    p.add_argument("--discounts-only",      action="store_true")
    p.add_argument("--min-saving",          type=float, default=5.0, metavar="GBP")
    p.add_argument("--min-discount",        type=float, default=5.0, metavar="PCT")
    p.add_argument("--min-price",           type=float, default=50.0, metavar="GBP")
    p.add_argument("--include-refurbished", action="store_true")
    p.add_argument("--include-accessories", action="store_true")
    p.add_argument("--output", "-o",        default=None, metavar="FILE")
    p.add_argument("--list-categories",     action="store_true")
    p.add_argument("--debug",               action="store_true")
    p.add_argument("--debug-dir",           default="currys_debug", metavar="DIR")
    return p


def main() -> None:
    args    = build_parser().parse_args()
    api_key = args.api_key or SCRAPFLY_API_KEY

    if args.list_categories:
        print(f"\n  {'KEY':<24}  URL PATH")
        for key, path in CATEGORIES.items():
            marker = " *" if key in ELECTRONICS_CATEGORIES else "  "
            print(f"{marker} {key:<24}  {path}")
        return

    if api_key == "YOUR_SCRAPFLY_API_KEY":
        sys.exit(
            "ERROR: No ScrapFly API key found.\n"
            "  Add SCRAPFLY_KEY=your_key to your .env file"
        )

    selected = args.category
    if args.electronics_only:
        selected = ELECTRONICS_CATEGORIES

    print(f"\n{'='*68}")
    print(f"  Currys Deals Hunter v3  -  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*68}")
    print(f"  Categories       : {', '.join(selected) if selected else 'ALL'}")
    print(f"  Max pages/cat    : {MAX_PAGES}  (stops early if 4 consecutive zero-deal pages)")
    print(f"  Min saving       : £{args.min_saving}")
    print(f"  Min discount     : {args.min_discount}%")
    print(f"  Min price        : £{args.min_price}")
    print(f"{'='*68}")

    scraper = CurrysScraper(
        api_key          = api_key,
        min_saving       = args.min_saving,
        min_discount_pct = args.min_discount,
        min_price        = args.min_price,
        only_discounted  = args.discounts_only,
        excl_refurbished = not args.include_refurbished,
        excl_accessories = not args.include_accessories,
        debug            = args.debug,
        debug_dir        = args.debug_dir,
    )

    products  = scraper.run(selected)
    print_summary(products)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    csv_file  = f"currys_deals_{timestamp}.csv"
    json_file = f"currys_deals_{timestamp}.json"

    if args.output:
        if args.output.endswith(".json"):
            save_json(products, args.output)
        else:
            save_csv(products, args.output)
    else:
        save_csv(products, csv_file)
        save_json(products, json_file)


if __name__ == "__main__":
    main()