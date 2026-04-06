#!/usr/bin/env python3
"""
John Lewis Deals Hunter  v4  (pageSize=192 edition)
=====================================================
PAGINATION STRATEGY (confirmed Feb 2026):
  JL supports a pageSize URL param. We request pageSize=192 (the max,
  read from __NEXT_DATA__.flags.pageSize) so each category needs at most
  2 ScrapFly fetches with full JS rendering instead of 9+ cheap API calls.

  Page 1: ?sortBy=discount&pageSize=192  -> up to 192 products in __NEXT_DATA__
  Page 2: ?sortBy=discount&pageSize=192&start=192  -> remainder (if results > 192)

Fixes applied:
  - Added rendering_wait=5000 so ScrapFly waits 5s for JS to fully execute
    before returning HTML (fixes "__NEXT_DATA__ not found" on tvs, laptops etc.)
  - Added wait_for_selector=#__NEXT_DATA__ so ScrapFly won't return until the
    script tag is actually present in the DOM
  - Added response_body_size=10485760 (10MB) to prevent truncated responses
    (fixes "Unterminated string" JSON parse errors on large categories)

Requirements:  pip install requests python-dotenv

Usage:
    python johnlewis_scraper.py
    python johnlewis_scraper.py --electronics-only
    python johnlewis_scraper.py --category laptops tvs
    python johnlewis_scraper.py --min-discount 10 --min-saving 20
    python johnlewis_scraper.py --discounts-only
    python johnlewis_scraper.py --list-categories
    python johnlewis_scraper.py --category laptops --debug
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

SCRAPFLY_API_KEY = os.getenv("SCRAPFLY_API_KEY", "YOUR_SCRAPFLY_API_KEY")
SCRAPFLY_URL     = "https://api.scrapfly.io/scrape"
BASE_URL         = "https://www.johnlewis.com"
PAGE_SIZE        = 192   # max supported by JL (__NEXT_DATA__.flags.pageSize)
REQ_DELAY        = 2.5   # seconds between requests

CATEGORIES = {
    # ── Television & Audio ─────────────────────────────────────────────────
    "tvs":                    "/browse/electricals/televisions/view-all-tvs/_/N-6srf",
    "soundbars-bluray":       "/browse/electricals/dvd-blu-ray-home-cinema-soundbars/_/N-akh",
    "headphones":             "/browse/electricals/headphones/headphones/_/N-al9",
    "speakers-radios":        "/browse/electricals/hi-fi-audio-speakers/_/N-aij",
    "projectors":             "/browse/electricals/projectors/_/N-nvff",

    # ── Computing & Gaming ─────────────────────────────────────────────────
    "laptops":                "/browse/electricals/laptops-macbooks/view-all-laptops-macbooks/_/N-a8f",
    "gaming-laptops":         "/browse/electricals/laptops-macbooks/view-all-laptops-macbooks/gaming/_/N-a8fZlt7y",
    "tablets":                "/browse/electricals/ipad-tablets/view-all-tablets/_/N-5nlv",
    "desktop-pcs":            "/browse/electricals/desktop-pcs-imacs/view-all-desktop-pcs-imacs/_/N-7flr",
    "gaming":                 "/browse/electricals/gaming/_/N-a71",
    "monitors":               "/browse/electricals/monitors/_/N-2pf0",
    "printers":               "/browse/electricals/printing/printers/_/N-5nm6",

    # ── Home Appliances ────────────────────────────────────────────────────
    "laundry":                "/browse/electricals/washing-machines-tumble-dryers/_/N-afh",
    "cooking":                "/browse/electricals/cooking/_/N-adl",
    "fridge-freezers":        "/browse/electricals/fridges-freezers/fridge-freezers/_/N-ads",
    "dishwashers":            "/browse/electricals/dishwashers/_/N-ado",

    # ── Mobile & Smart Tech ────────────────────────────────────────────────
    "mobile-phones":          "/browse/electricals/mobile-phones-accessories/view-all-mobile-phones/_/N-a8v",
    "smart-watches":          "/browse/electricals/smart-watches-wearable-tech/view-all-smart-watches/_/N-5nmc",
    "cameras":                "/browse/electricals/cameras-camcorders/cameras/_/N-ak0",
    "smart-home":             "/browse/electricals/smart-home/_/N-5dl5",
    "smart-speakers":         "/browse/electricals/hi-fi-audio-speakers/speakers/smart/_/N-5dgyZlugy",

    # ── Small Appliances ───────────────────────────────────────────────────
    "air-fryers":             "/browse/electricals/microwaves-cooking-appliances/grills-fryers/air-fryers/_/N-afyZ48rjZno6n",
    "coffee-machines":        "/browse/electricals/coffee-machines/view-all-coffee-machines/_/N-afu",
    "vacuum-cleaners":        "/browse/electricals/vacuum-cleaners/vacuum-cleaners/_/N-aif",
}

ELECTRONICS_CATEGORIES = [
    "tvs", "soundbars-bluray", "headphones", "speakers-radios", "projectors",
    "laptops", "gaming-laptops", "tablets", "desktop-pcs", "gaming", "monitors",
    "mobile-phones", "smart-watches", "cameras", "smart-home", "smart-speakers",
]

REFURBISHED_KW = {
    "refurbished", "refurb", "pre-owned", "pre owned", "pre-loved",
    "preloved", "reconditioned", "renewed", "open box", "open-box",
    "grade a", "grade b", "certified used", "like new",
}

ACCESSORY_KW = {
    "case", "cover", "screen protector", "tempered glass", "stylus",
    "skin", "pouch", "sleeve", "folio", "charger", "cable", "adapter",
    "adaptor", "power bank", "extension lead", "mouse", "keyboard",
    "webcam", "usb hub", "docking station", "stand", "mount", "bracket",
    "wall mount", "earbud tip", "ear tip", "ear cushion", "replacement pad",
    "controller", "capture card", "cooling pad", "mouse mat", "mousepad",
    "lens cap", "lens filter", "camera bag", "tripod", "memory card",
    "sd card", "camera strap", "cleaning kit", "strap", "band",
    "replacement band", "spare", "refill", "ink cartridge", "toner",
    "paper", "remote", "aerial", "antenna",
}


def is_refurbished(title: str) -> bool:
    return any(kw in title.lower() for kw in REFURBISHED_KW)


def is_accessory(title: str) -> bool:
    return any(kw in title.lower() for kw in ACCESSORY_KW)


def parse_price(val) -> Optional[float]:
    if val is None:
        return None
    cleaned = re.sub(r"[^\d.]", "", str(val))
    try:
        return float(cleaned) if cleaned else None
    except ValueError:
        return None


def extract_product(raw: dict, category_name: str) -> Optional[dict]:
    if raw.get("isProductSet", False):
        return None
    title = raw.get("title", "").strip()
    if not title:
        return None
    if raw.get("outOfStock", False):
        return None
    if not raw.get("isAvailableToOrder", False):
        return None
    if raw.get("isInStoreOnly", False):
        return None

    vpr           = raw.get("variantPriceRange", {}) or {}
    price_val     = vpr.get("value", {}) or {}
    current_price = parse_price(price_val.get("min"))
    if not current_price or current_price <= 0:
        return None

    reduction_history = vpr.get("reductionHistory", []) or []
    prev_price   = None
    saving       = None
    discount_pct = None
    on_sale      = False

    if reduction_history:
        rh_display = reduction_history[0].get("display", {}) or {}
        prev_price = parse_price(rh_display.get("min"))

    if prev_price and prev_price > current_price:
        on_sale      = True
        saving       = round(prev_price - current_price, 2)
        discount_pct = round((saving / prev_price) * 100, 1)

    raw_url   = raw.get("url", "")
    url       = raw_url if raw_url.startswith("http") else BASE_URL + raw_url
    image_raw = raw.get("image", "")
    image_url = ("https:" + image_raw) if image_raw.startswith("//") else image_raw

    avg_rating   = raw.get("averageRating") or None
    review_count = raw.get("reviews") or 0
    if avg_rating:
        try:
            avg_rating = float(avg_rating)
        except (ValueError, TypeError):
            avg_rating = None

    return {
        "category":       category_name,
        "title":          title,
        "brand":          raw.get("brand", ""),
        "product_id":     str(raw.get("productId", "")),
        "sku_id":         str(raw.get("defaultSkuId", "")),
        "url":            url,
        "current_price":  current_price,
        "previous_price": prev_price,
        "saving":         saving,
        "discount_pct":   discount_pct,
        "currency":       "GBP",
        "on_sale":        on_sale,
        "in_stock":       True,
        "is_outlet":      raw.get("isOutlet", False),
        "avg_rating":     avg_rating,
        "review_count":   review_count,
        "image_url":      image_url,
    }


class JohnLewisScraper:

    def __init__(self, api_key,
                 min_saving=0.0, min_discount_pct=0.0, min_price=0.0,
                 only_discounted=False,
                 excl_refurbished=True, excl_accessories=True, excl_outlet=True,
                 debug=False, debug_dir="jl_debug"):
        self.api_key          = api_key
        self.min_saving       = min_saving
        self.min_discount_pct = min_discount_pct
        self.min_price        = min_price
        self.only_discounted  = only_discounted
        self.excl_refurbished = excl_refurbished
        self.excl_accessories = excl_accessories
        self.excl_outlet      = excl_outlet
        self.debug            = debug
        self.debug_dir        = debug_dir
        self.session          = requests.Session()
        self.session.headers.update({"User-Agent": "jl-deals-hunter/4.0"})
        if self.debug:
            os.makedirs(self.debug_dir, exist_ok=True)

    def _fetch_html(self, browse_path: str, start: int = 0) -> Optional[str]:
        """Fetch a browse page via ScrapFly with JS rendering."""
        sep    = "&" if "?" in browse_path else "?"
        target = (f"{BASE_URL}{browse_path}{sep}"
                  f"sortBy=discount&pageSize={PAGE_SIZE}"
                  + (f"&start={start}" if start > 0 else ""))

        if self.debug:
            print(f"    Fetching: {target}")

        params = {
            "key":                self.api_key,
            "asp":                "true",
            "country":            "gb",
            "render_js":          "true",
            "retry":              "true",
            "format":             "raw",
            "url":                target,
            "headers[accept]":          "text/html,application/xhtml+xml,*/*",
            "headers[accept-language]": "en-GB,en;q=0.9",
            # FIX 1: Wait 5s after JS execution before returning HTML.
            # Without this, ScrapFly returns the page before React has had
            # time to inject __NEXT_DATA__ into the DOM, causing the
            # "__NEXT_DATA__ not found" errors seen on tvs, laptops, gaming etc.
            "rendering_wait":     "5000",
            # FIX 2: Don't return until #__NEXT_DATA__ script tag is present.
            # Belt-and-braces on top of rendering_wait -- if JS is slow,
            # ScrapFly will keep waiting rather than return an empty shell.
            "wait_for_selector":  "#__NEXT_DATA__",
            # FIX 3: Raise max response size to 10MB (default is ~2MB).
            # Large categories like laptops and gaming have __NEXT_DATA__ blobs
            # that exceed the default cap, causing truncated JSON and the
            # "Unterminated string" parse errors.
            "response_body_size": "10485760",
        }
        try:
            r = self.session.get(SCRAPFLY_URL, params=params, timeout=120)
            r.raise_for_status()
            sf     = r.json()
            res    = sf.get("result", {})
            status = res.get("status_code", 0)
            body   = res.get("content", "")
            if status not in (200, 0):
                print(f"    ScrapFly HTTP {status}")
                return None
            return body
        except (requests.exceptions.RequestException, json.JSONDecodeError) as exc:
            print(f"    ScrapFly error: {exc}")
            return None

    def _extract_next_data(self, html: str) -> Optional[dict]:
        m = re.search(
            r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>(.+?)</script>',
            html, re.DOTALL,
        )
        if not m:
            return None
        raw = m.group(1).strip()
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            # If still truncated after the 10MB cap increase, log clearly
            # so it's obvious which category and where the cut happened
            if "Unterminated string" in str(exc) or "Expecting" in str(exc):
                print(f"    JSON truncated at char {exc.pos} — response still too large, skipping page")
            else:
                print(f"    JSON parse error: {exc}")
            return None

    def _passes_filters(self, p: dict) -> bool:
        if self.excl_refurbished and is_refurbished(p["title"]):
            return False
        if self.excl_accessories and is_accessory(p["title"]):
            return False
        if self.excl_outlet and p.get("is_outlet", False):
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

    def _process_chunk(self, products: list, cat_name: str,
                       seen_ids: set, results: list) -> tuple:
        kept = skipped = 0
        for raw in products:
            if not isinstance(raw, dict):
                continue
            pid = str(raw.get("productId", ""))
            if pid and pid in seen_ids:
                continue
            if pid:
                seen_ids.add(pid)
            parsed = extract_product(raw, cat_name)
            if parsed is None:
                skipped += 1
                continue
            if self._passes_filters(parsed):
                results.append(parsed)
                kept += 1
            else:
                skipped += 1
        return kept, skipped

    def fetch_category(self, cat_name: str, browse_path: str) -> list:
        print(f"\n[->] {cat_name}")
        results  = []
        seen_ids = set()
        start    = 0
        page     = 1

        while True:
            html = self._fetch_html(browse_path, start)
            if html is None:
                print(f"    page {page} — fetch failed, stopping")
                break

            if self.debug:
                safe  = browse_path.replace("/", "_")[:50]
                fname = os.path.join(self.debug_dir, f"{safe}_p{page}.html")
                with open(fname, "w", encoding="utf-8") as f:
                    f.write(html)

            next_data = self._extract_next_data(html)
            if next_data is None:
                print(f"    page {page} — __NEXT_DATA__ not found, stopping")
                break

            pp = next_data.get("props", {}).get("pageProps", {})
            if pp.get("type") == "Error" or "productListingData" not in pp:
                print(f"    page {page} — JL error page, stopping")
                break

            pld = pp["productListingData"]

            if page == 1:
                total_results = int(pld.get("results", 0))
                try:
                    actual_page_size = int(pp["flags"]["pageSize"]["value"])
                except (KeyError, TypeError, ValueError):
                    actual_page_size = PAGE_SIZE
                total_pages = max(1, -(-total_results // actual_page_size))
                print(f"    {total_results} products | {total_pages} page(s) | "
                      f"pageSize={actual_page_size}")

            products_raw = pld.get("products", []) or []
            kept, skipped = self._process_chunk(products_raw, cat_name, seen_ids, results)
            print(f"    page {page}/{total_pages}  kept={kept}  skipped={skipped}  "
                  f"(start={start}, got={len(products_raw)})")

            if self.debug and page == 1 and results:
                print("\n    Sample:")
                for p in results[:3]:
                    print(f"      • {p['title'][:60]}")
                    print(f"        now=£{p['current_price']}  "
                          f"was=£{p['previous_price']}  "
                          f"save=£{p['saving']}  {p['discount_pct']}% off")
                print()

            start += len(products_raw)
            if start >= total_results or not products_raw:
                break

            page += 1
            time.sleep(REQ_DELAY)

        return results

    def run(self, selected=None) -> list:
        cats = {}
        if selected:
            for key in selected:
                if key in CATEGORIES:
                    cats[key] = CATEGORIES[key]
                else:
                    print(f"WARNING: unknown category '{key}'")
        else:
            cats = dict(CATEGORIES)

        all_products = []
        for name, path in cats.items():
            all_products.extend(self.fetch_category(name, path))
            time.sleep(REQ_DELAY)
        return all_products


def save_json(products, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(products, f, indent=2, ensure_ascii=False)
    print(f"  JSON  ->  {path}  ({len(products)} products)")


def save_csv(products, path):
    if not products:
        print("  No products to write.")
        return
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(products[0].keys()))
        writer.writeheader()
        writer.writerows(products)
    print(f"  CSV   ->  {path}  ({len(products)} products)")


def print_summary(products):
    if not products:
        print("\nNo matching products found.")
        return
    discounted   = [p for p in products if p["on_sale"]]
    total_saving = sum((p["saving"] or 0) for p in discounted)
    bar = "=" * 70
    print(f"\n{bar}\n  JOHN LEWIS DEALS — RESULTS\n{bar}")
    print(f"  Total products            : {len(products)}")
    print(f"  On sale                   : {len(discounted)}")
    print(f"  Combined saving           : £{total_saving:,.2f}")

    if discounted:
        print("\n  By category:")
        by_cat = {}
        for p in discounted:
            by_cat[p["category"]] = by_cat.get(p["category"], 0) + 1
        for cat, cnt in sorted(by_cat.items(), key=lambda x: -x[1]):
            print(f"    {cat:<28}  {cnt}")

        top = sorted(discounted, key=lambda x: x["discount_pct"] or 0, reverse=True)[:15]
        print("\n  TOP 15 BY DISCOUNT %\n")
        print(f"  {'%OFF':>6}  {'NOW':>8}  {'WAS':>8}  {'SAVE':>6}  "
              f"{'BRAND':<14}  TITLE")
        print(f"  {'-'*6}  {'-'*8}  {'-'*8}  {'-'*6}  {'-'*14}  {'-'*42}")
        for p in top:
            pct  = f"{p['discount_pct']}%" if p["discount_pct"] else "-"
            prev = f"£{p['previous_price']:.0f}" if p["previous_price"] else "-"
            sav  = f"£{p['saving']:.0f}" if p["saving"] else "-"
            print(f"  {pct:>6}  £{p['current_price']:>7.2f}  {prev:>8}  "
                  f"{sav:>6}  {str(p['brand'])[:14]:<14}  {p['title'][:42]}")
    print(bar)


def build_parser():
    p = argparse.ArgumentParser(description="John Lewis Deals Hunter v4",
                                formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    p.add_argument("--api-key",             default=None)
    p.add_argument("--category", "-c",      nargs="+", metavar="NAME")
    p.add_argument("--electronics-only",    action="store_true")
    p.add_argument("--discounts-only",      action="store_true")
    p.add_argument("--min-saving",          type=float, default=5.0,  metavar="GBP")
    p.add_argument("--min-discount",        type=float, default=5.0,  metavar="PCT")
    p.add_argument("--min-price",           type=float, default=30.0, metavar="GBP")
    p.add_argument("--include-refurbished", action="store_true")
    p.add_argument("--include-accessories", action="store_true")
    p.add_argument("--include-outlet",      action="store_true")
    p.add_argument("--output", "-o",        default=None, metavar="FILE")
    p.add_argument("--list-categories",     action="store_true")
    p.add_argument("--debug",               action="store_true")
    p.add_argument("--debug-dir",           default="jl_debug", metavar="DIR")
    return p


def main():
    args    = build_parser().parse_args()
    api_key = args.api_key or SCRAPFLY_API_KEY

    if args.list_categories:
        print(f"\n  {'KEY':<24}  PATH")
        print(f"  {'-'*24}  {'-'*55}")
        for key, path in CATEGORIES.items():
            marker = " *" if key in ELECTRONICS_CATEGORIES else "  "
            print(f"{marker} {key:<24}  {path}")
        print("\n  * = included in --electronics-only\n")
        return

    if api_key == "YOUR_SCRAPFLY_API_KEY":
        sys.exit("ERROR: No ScrapFly API key.\n"
                 "  Set SCRAPFLY_API_KEY=your_key in .env or pass --api-key")

    selected = args.category
    if args.electronics_only:
        selected = ELECTRONICS_CATEGORIES

    print(f"\n{'='*70}")
    print(f"  John Lewis Deals Hunter v4  —  "
          f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*70}")
    print(f"  Categories  : {', '.join(selected) if selected else 'ALL'}")
    print(f"  Min saving  : £{args.min_saving}   "
          f"Min discount: {args.min_discount}%   "
          f"Min price: £{args.min_price}")
    print(f"{'='*70}")

    scraper = JohnLewisScraper(
        api_key          = api_key,
        min_saving       = args.min_saving,
        min_discount_pct = args.min_discount,
        min_price        = args.min_price,
        only_discounted  = args.discounts_only,
        excl_refurbished = not args.include_refurbished,
        excl_accessories = not args.include_accessories,
        excl_outlet      = not args.include_outlet,
        debug            = args.debug,
        debug_dir        = args.debug_dir,
    )

    products = scraper.run(selected)
    print_summary(products)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    print()
    if args.output:
        if args.output.endswith(".json"):
            save_json(products, args.output)
        else:
            save_csv(products, args.output)
    else:
        save_csv(products,  f"jl_deals_{ts}.csv")
        save_json(products, f"jl_deals_{ts}.json")


if __name__ == "__main__":
    main()