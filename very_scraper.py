#!/usr/bin/env python3
"""
Very.co.uk Deals Hunter  (ScrapFly edition)
============================================
Scrapes discounted, in-stock, non-refurbished electronics from very.co.uk
using ScrapFly to bypass Akamai/403 protection.

Requirements:
  pip install requests

Usage:
  python very_deals_hunter.py                          # all categories
  python very_deals_hunter.py --electronics-only       # tech only
  python very_deals_hunter.py --discounts-only         # on-sale items only
  python very_deals_hunter.py --min-saving 20          # £20+ saving
  python very_deals_hunter.py --min-discount 10        # 10%+ off
  python very_deals_hunter.py --min-price 100          # £100+ items
  python very_deals_hunter.py --category laptops tvs   # specific categories
  python very_deals_hunter.py --output deals.json      # JSON output
  python very_deals_hunter.py --list-categories        # show all IDs
"""

import argparse
import csv
import json
import time
import sys
from datetime import datetime
from typing import Optional
from urllib.parse import urlencode

try:
    import requests
except ImportError:
    sys.exit("❌  Please install requests:  pip install requests")


import os
SCRAPFLY_API_KEY = os.getenv("SCRAPFLY_KEY") or os.getenv("SCRAPFLY_API_KEY") or "YOUR_SCRAPFLY_API_KEY"

SCRAPFLY_URL = "https://api.scrapfly.io/scrape"

SCRAPFLY_PARAMS = {
    "key":              SCRAPFLY_API_KEY,
    "asp":              "true",
    "country":          "gb",
    "render_js":        "false",
    "retry":            "true",
    "format":           "raw",
}


CATEGORIES: dict[str, str] = {
    # ── Confirmed ──────────────────────────────────────────────────────────
    "mobile-phones":        "technology-mobile-phones",       # ✓
    "laptops":              "technology-laptops",             # ✓

    # ── Technology ─────────────────────────────────────────────────────────
    "tablets":              "technology-tablets",
    "tvs":                  "technology-televisions",
    "monitors":             "technology-monitors",
    "desktop-pcs":          "technology-desktop-pcs",
    "gaming-consoles":      "technology-gaming-consoles",
    "gaming-accessories":   "technology-gaming-accessories",
    "headphones":           "technology-headphones",
    "smart-speakers":       "technology-smart-speakers",
    "cameras":              "technology-cameras",
    "smart-watches":        "technology-smart-watches",
    "smart-home":           "technology-smart-home",
    "networking":           "technology-networking",
    "storage":              "technology-storage",
    "printers":             "technology-printers",

    # ── Appliances ─────────────────────────────────────────────────────────
    "washing-machines":     "home-appliances-washing-machines",
    "fridge-freezers":      "home-appliances-fridge-freezers",
    "dishwashers":          "home-appliances-dishwashers",
    "vacuum-cleaners":      "home-appliances-vacuum-cleaners",
    "coffee-machines":      "home-appliances-coffee-machines",
    "air-fryers":           "home-appliances-air-fryers",

    # ── Toys ─────────────────────────────────────────────────────────────────
    # URLs verified from live very.co.uk search results (Feb 2026):
    # very.co.uk/toys
    # very.co.uk/browse/toys-games
    # very.co.uk/browse/toys-collectibles
    "toys":                 "toys",
    "toys-games":           "toys-games",
    "toys-collectibles":    "toys-collectibles",
}

ELECTRONICS_CATEGORIES = [
    "mobile-phones", "laptops", "tablets", "tvs", "monitors",
    "desktop-pcs", "gaming-consoles", "gaming-accessories",
    "headphones", "smart-speakers", "cameras", "smart-watches",
    "smart-home", "networking", "storage", "printers",
]


REFURBISHED_TITLE_KW = {
    "refurbished", "refurb", "pre-owned", "pre owned",
    "pre-loved", "preloved", "reconditioned", "renewed",
    "open box", "open-box", "grade a", "grade b", "like new",
}
REFURBISHED_BRANDS = {"refurbished"}

ACCESSORY_TITLE_KW = {
    "case", "cover", "screen protector", "charger", "cable",
    "adapter", "adaptor", "stylus", "stand", "mount", "skin",
    "pouch", "sleeve", "strap", "band", "replacement",
    "cleaning kit", "tempered glass", "lens cap", "memory card",
    "power bank",
}


def _is_refurbished(title: str, brand: str) -> bool:
    tl = title.lower()
    if brand.lower() in REFURBISHED_BRANDS:
        return True
    return any(kw in tl for kw in REFURBISHED_TITLE_KW)


def _is_accessory(title: str) -> bool:
    tl = title.lower()
    return any(kw in tl for kw in ACCESSORY_TITLE_KW)


def _is_in_stock(item: dict) -> bool:
    price   = item.get("price", {})
    current = price.get("current")
    return current is not None and current > 0


VERY_BROWSE_URL = "https://www.very.co.uk/api/search-domain/browse/group_id/{category}"
PAGE_SIZE       = 30
REQUEST_DELAY   = 1.5
MAX_PAGES       = 50

VERY_HEADERS = {
    "accept":           "application/json, text/plain, */*",
    "accept-language":  "en-GB,en;q=0.9",
    "referer":          "https://www.very.co.uk/",
    "x-brand":          "very",
}


class VeryScraper:

    def __init__(
        self,
        api_key: str,
        min_saving: float       = 0.0,
        min_discount_pct: float = 0.0,
        min_price: float        = 0.0,
        only_discounted: bool   = False,
        excl_refurbished: bool  = True,
        excl_accessories: bool  = True,
    ):
        self.api_key          = api_key
        self.min_saving       = min_saving
        self.min_discount_pct = min_discount_pct
        self.min_price        = min_price
        self.only_discounted  = only_discounted
        self.excl_refurbished = excl_refurbished
        self.excl_accessories = excl_accessories
        self.session          = requests.Session()
        self.session.headers.update({"User-Agent": "very-deals-hunter/2.0"})

    def _get_page(self, category_id: str, page: int) -> Optional[dict]:
        target_url = (
            VERY_BROWSE_URL.format(category=category_id)
            + f"?num_results_per_page={PAGE_SIZE}&page={page}"
        )

        header_params = {f"headers[{k}]": v for k, v in VERY_HEADERS.items()}

        params = {
            **SCRAPFLY_PARAMS,
            "key": self.api_key,
            "url": target_url,
            **header_params,
        }

        try:
            r = self.session.get(SCRAPFLY_URL, params=params, timeout=30)
            r.raise_for_status()

            sf_response = r.json()
            result = sf_response.get("result", {})
            status = result.get("status_code", 0)

            if status == 403:
                print(f"\n    ⚠️  Target returned 403 even via ScrapFly")
                return None
            if status == 404:
                print(f"\n    ⚠️  404 – group_id may be wrong, skipping category")
                return None
            if status not in (200, 0):
                print(f"\n    ⚠️  Target HTTP {status}, skipping page {page}")
                return None

            body = result.get("content", "")
            if not body:
                print(f"\n    ⚠️  Empty response body on page {page}")
                return None

            return json.loads(body)

        except requests.exceptions.HTTPError as e:
            print(f"\n    ⚠️  ScrapFly HTTP {e.response.status_code}: {e.response.text[:200]}")
            return None
        except (requests.exceptions.RequestException, json.JSONDecodeError) as e:
            print(f"\n    ⚠️  Error: {e}")
            return None

    @staticmethod
    def _parse(item: dict, cat_name: str) -> Optional[dict]:
        price    = item.get("price", {})
        current  = price.get("current")
        previous = price.get("previous")
        saving   = price.get("saving")
        on_sale  = bool(price.get("displaySavePriceInd"))

        if current is None:
            return None

        if saving is None and previous and previous > current:
            saving = round(previous - current, 2)

        discount_pct = None
        if saving and previous and previous > 0:
            discount_pct = round((saving / previous) * 100, 1)

        reviews = item.get("productReviews") or {}
        promo   = item.get("promotionIdentifier") or {}

        return {
            "category":       cat_name,
            "title":          item.get("title", ""),
            "brand":          item.get("brand", ""),
            "product_id":     item.get("product_id", ""),
            "catalogue_no":   item.get("catalogueNumber", ""),
            "url":            "https://www.very.co.uk" + item.get("url", ""),
            "current_price":  current,
            "previous_price": previous,
            "saving":         saving,
            "discount_pct":   discount_pct,
            "currency":       price.get("currencyCode", "GBP"),
            "on_sale":        on_sale,
            "avg_rating":     reviews.get("averageStars"),
            "review_count":   reviews.get("reviewsCount", 0),
            "promotion":      promo.get("displayName", ""),
            "image_url":      item.get("image_url", ""),
        }

    def _keep(self, product: dict, raw_item: dict) -> bool:
        if not _is_in_stock(raw_item):
            return False
        if self.excl_refurbished and _is_refurbished(product["title"], product["brand"]):
            return False
        if self.excl_accessories and _is_accessory(product["title"]):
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

    def fetch_category(self, cat_name: str, cat_id: str) -> list[dict]:
        print(f"\n[→] {cat_name}  ({cat_id})")
        results = []
        page    = 1

        while page <= MAX_PAGES:
            print(f"    page {page}…", end=" ", flush=True)
            data = self._get_page(cat_id, page)
            if not data:
                break

            resp         = data.get("response", {})
            product_list = resp.get("product_list", [])
            meta         = resp.get("meta", {})
            total        = meta.get("num_results", 0)

            if page == 1:
                sel = meta.get("selected_category", {})
                print(
                    f"[resolved: \"{sel.get('display_name', '?')}\", "
                    f"{total} total]",
                    end=" ",
                )

            if not product_list:
                print("empty – done.")
                break

            kept = 0
            for item in product_list:
                parsed = self._parse(item, cat_name)
                if parsed and self._keep(parsed, item):
                    results.append(parsed)
                    kept += 1

            total_pages = -(-total // PAGE_SIZE)
            print(f"→ {len(product_list)} fetched, {kept} kept")

            if page >= total_pages or len(product_list) < PAGE_SIZE:
                break

            page += 1
            time.sleep(REQUEST_DELAY)

        return results

    def run(self, selected: Optional[list[str]] = None) -> list[dict]:
        cats: dict[str, str] = {}
        if selected:
            for k in selected:
                if k in CATEGORIES:
                    cats[k] = CATEGORIES[k]
                else:
                    print(f"⚠️  Unknown category '{k}'. Run --list-categories.")
        else:
            cats = dict(CATEGORIES)

        all_products: list[dict] = []
        for name, gid in cats.items():
            all_products.extend(self.fetch_category(name, gid))
            time.sleep(REQUEST_DELAY)

        return all_products


def save_json(products: list[dict], path: str):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(products, f, indent=2, ensure_ascii=False)
    print(f"\n✓  JSON → {path}  ({len(products)} products)")


def save_csv(products: list[dict], path: str):
    if not products:
        print("\n  Nothing to save.")
        return
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(products[0].keys()))
        w.writeheader()
        w.writerows(products)
    print(f"\n✓  CSV  → {path}  ({len(products)} products)")


def print_summary(products: list[dict]):
    if not products:
        print("\n  No matching products found.")
        return

    discounted   = [p for p in products if p["on_sale"]]
    total_saving = sum((p["saving"] or 0) for p in discounted)
    bar = "═" * 68

    print(f"\n{bar}")
    print(f"  VERY.CO.UK DEALS — RESULTS")
    print(bar)
    print(f"  Total products            : {len(products)}")
    print(f"  Currently on sale         : {len(discounted)}")
    print(f"  Combined potential saving : £{total_saving:,.2f}")

    if discounted:
        top = sorted(discounted, key=lambda x: x["discount_pct"] or 0, reverse=True)[:15]
        print(f"\n  TOP 15 DEALS BY DISCOUNT %\n")
        print(f"  {'%OFF':>6}  {'NOW':>8}  {'WAS':>8}  {'SAVE':>6}  {'BRAND':<13}  TITLE")
        for p in top:
            pct  = f"{p['discount_pct']}%" if p["discount_pct"] else "—"
            prev = f"£{p['previous_price']:.0f}" if p["previous_price"] else "—"
            sav  = f"£{p['saving']:.0f}" if p["saving"] else "—"
            now  = f"£{p['current_price']:.2f}"
            print(f"  {pct:>6}  {now:>8}  {prev:>8}  {sav:>6}  "
                  f"{p['brand'][:13]:<13}  {p['title'][:50]}")
    print(bar)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Very.co.uk Deals Hunter (ScrapFly edition)",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--api-key", default=None)
    p.add_argument("--category", "-c", nargs="+", metavar="NAME")
    p.add_argument("--electronics-only", action="store_true")
    p.add_argument("--discounts-only", action="store_true")
    p.add_argument("--min-saving", type=float, default=10.0, metavar="£")
    p.add_argument("--min-discount", type=float, default=20.0, metavar="PCT")
    p.add_argument("--min-price", type=float, default=50.0, metavar="£")
    p.add_argument("--include-refurbished", action="store_true")
    p.add_argument("--include-accessories", action="store_true")
    p.add_argument("--output", "-o", default=None, metavar="FILE")
    p.add_argument("--list-categories", action="store_true")
    return p


def main():
    args = build_parser().parse_args()

    if args.list_categories:
        print(f"\n  {'NAME':<28}  GROUP_ID")
        for name, gid in CATEGORIES.items():
            tag = " ✓" if name in ("mobile-phones", "laptops") else "  "
            print(f"{tag} {name:<28}  {gid}")
        return

    api_key = args.api_key or SCRAPFLY_API_KEY
    if api_key == "YOUR_SCRAPFLY_API_KEY":
        sys.exit("❌  No ScrapFly API key set.")

    selected = args.category
    if args.electronics_only:
        selected = ELECTRONICS_CATEGORIES

    scraper = VeryScraper(
        api_key          = api_key,
        min_saving       = args.min_saving,
        min_discount_pct = args.min_discount,
        min_price        = args.min_price,
        only_discounted  = args.discounts_only,
        excl_refurbished = not args.include_refurbished,
        excl_accessories = not args.include_accessories,
    )

    products = scraper.run(selected)
    print_summary(products)

    out = args.output or f"very_deals_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    if out.endswith(".json"):
        save_json(products, out)
    else:
        save_csv(products, out)


if __name__ == "__main__":
    main()