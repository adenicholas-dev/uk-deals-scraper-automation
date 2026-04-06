#!/usr/bin/env python3
"""
Richer Sounds Deals Hunter
===========================
Scrapes discounted, in-stock products from richersounds.com via their
Klevu search API (open CORS — no ScrapFly or auth needed).

Pricing fields:
  price     = RRP / full retail price
  ob_price  = "Our Best Price" — what Richer Sounds actually sell it for
  es_price  = "Extra Savings" price (clearance/further reduced)
  saving    = price - ob_price  (calculated)

Stock fields:
  inStock                 : yes / no
  purchase_online_status  : WS=web stock, SO=sold out, PO=pre-order, SC=store clearance

Requirements:
  pip install requests

Usage:
  python richersounds_deals_hunter.py                          # all categories
  python richersounds_deals_hunter.py --discounts-only         # on sale only
  python richersounds_deals_hunter.py --min-saving 50          # £50+ saving
  python richersounds_deals_hunter.py --min-discount 10        # 10%+ off RRP
  python richersounds_deals_hunter.py --min-price 100          # £100+ products
  python richersounds_deals_hunter.py --in-stock-only          # exclude OOS
  python richersounds_deals_hunter.py --category tvs headphones
  python richersounds_deals_hunter.py --output deals.json
  python richersounds_deals_hunter.py --list-categories
"""

import argparse
import csv
import json
import time
import sys
from datetime import datetime
from typing import Optional

try:
    import requests
except ImportError:
    sys.exit("❌  Please install requests:  pip install requests")


# ---------------------------------------------------------------------------
# Klevu API config
# ---------------------------------------------------------------------------

KLEVU_URL     = "https://eucs32v2.ksearchnet.com/cs/v2/search"
KLEVU_API_KEY = "klevu-168544176936116421"   # public key embedded in site JS

HEADERS = {
    "Content-Type":               "application/json; charset=UTF-8",
    "Accept":                     "*/*",
    "Origin":                     "https://www.richersounds.com",
    "Referer":                    "https://www.richersounds.com/",
    "x-klevu-api-key":            KLEVU_API_KEY,
    "x-klevu-integration-type":   "jsv2",
    "x-klevu-integration-version":"2.13.1",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/144.0.0.0 Safari/537.36"
    ),
}

PAGE_SIZE     = 100    # max per request (Klevu supports up to 100+)
REQUEST_DELAY = 0.8    # seconds between requests
MAX_PAGES     = 50     # safety cap


# ---------------------------------------------------------------------------
# Category map  (friendly name → Klevu categoryPath)
# ---------------------------------------------------------------------------

CATEGORIES: dict[str, str] = {
    # ── TVs & Home Cinema ──────────────────────────────────────────────────
    "tvs":                  "Home Cinema;TVs",
    "projectors":           "Home Cinema;Projectors",
    "soundbars":            "Home Cinema;Speakers & Soundbars;Soundbars",
    "home-cinema-speakers": "Home Cinema;Speakers & Soundbars",
    "blu-ray":              "Home Cinema;Blu-ray & DVD Players",

    # ── Hi-Fi ──────────────────────────────────────────────────────────────
    "hi-fi-speakers":       "Hi-Fi;Hi-Fi Speakers",
    "amplifiers":           "Hi-Fi;Amplifiers & Receivers",
    "cd-players":           "Hi-Fi;CD Players & Streamers",
    "turntables":           "Hi-Fi;Turntables",
    "hi-fi-systems":        "Hi-Fi;Systems & Mini Hi-Fi",

    # ── Wireless Streaming ─────────────────────────────────────────────────
    "wireless-speakers":    "Wireless Streaming;Wireless Speakers & Separates;Bluetooth / Wireless Speakers",
    "multiroom":            "Wireless Streaming;Wireless Speakers & Separates;Wireless Streaming / Multiroom",
    "portable-speakers":    "Wireless Streaming;Wireless Speakers & Separates;Portable Speakers",
    "smart-speakers":       "Wireless Streaming;Wireless Speakers & Separates;Voice-Activated Speakers",
    "dab-radios":           "Wireless Streaming;Wireless Speakers & Separates;Internet / DAB Radios",
    "sonos":                "Wireless Streaming;Wireless Speakers & Separates;Sonos",

    # ── Headphones ─────────────────────────────────────────────────────────
    "headphones":           "Headphones & Portable Audio;Headphones",
    "earphones":            "Headphones & Portable Audio;In-Ear Headphones",
    "headphone-amps":       "Headphones & Portable Audio;Headphone Amplifiers & DACs",

    # ── Clearance ──────────────────────────────────────────────────────────
    "clearance":            "Clearance Bargains",
}

# Shortcut flags
ALL_CATEGORIES      = list(CATEGORIES.keys())
HIFI_CATEGORIES     = ["hi-fi-speakers", "amplifiers", "cd-players", "turntables", "hi-fi-systems"]
STREAMING_CATEGORIES= ["wireless-speakers", "multiroom", "portable-speakers", "smart-speakers",
                        "dab-radios", "sonos"]


# ---------------------------------------------------------------------------
# Exclusion filters (same pattern as Very scraper)
# ---------------------------------------------------------------------------

REFURBISHED_KW = {
    "refurbished", "refurb", "pre-owned", "pre owned", "pre-loved",
    "reconditioned", "renewed", "open box", "grade a", "grade b",
}

ACCESSORY_KW = {
    "cable", "cables", "adapter", "adaptor", "mount", "stand",
    "cleaning kit", "replacement", "stylus", "cartridge tip",
    "phono stage",   # keep these — they're real hi-fi products
}

# Richer Sounds-specific: exclude commercial/B2B products
B2B_KW = {
    "conferencing", "conference", "meeting room", "huddle room",
    "PoE", "DSP", "multicast", "custom install",
}


def _is_refurbished(name: str) -> bool:
    nl = name.lower()
    return any(kw in nl for kw in REFURBISHED_KW)


def _is_accessory(name: str) -> bool:
    nl = name.lower()
    # Only filter pure cable/accessory items, not audio gear
    return any(kw in nl for kw in ACCESSORY_KW) and not any(
        keep in nl for keep in ["speaker", "amplifier", "player", "streamer", "system"]
    )


def _is_b2b(name: str, category: str) -> bool:
    nl = name.lower()
    cl = category.lower()
    return any(kw in nl or kw in cl for kw in B2B_KW)


# ---------------------------------------------------------------------------
# Price parsing
# ---------------------------------------------------------------------------

def _parse_price(val: str) -> Optional[float]:
    """Parse 'GBP39.00' or '39.00' → 39.0"""
    if not val:
        return None
    val = val.strip().replace("GBP", "").replace("£", "").replace(",", "")
    try:
        f = float(val)
        return f if f > 0 else None
    except (ValueError, TypeError):
        return None


# ---------------------------------------------------------------------------
# Klevu API request builder
# ---------------------------------------------------------------------------

def _build_payload(category_path: str, offset: int) -> dict:
    return {
        "context": {
            "apiKeys": [KLEVU_API_KEY]
        },
        "recordQueries": [
            {
                "id": "productList",
                "typeOfRequest": "CATNAV",
                "settings": {
                    "query": {
                        "term": "*",
                        "categoryPath": category_path,
                    },
                    "typeOfRecords": ["KLEVU_PRODUCT"],
                    "limit": PAGE_SIZE,
                    "offset": offset,
                    "sort": "ADVANCED_SORT",
                    "advancedSorting": [
                        {"type": "FIELD", "key": "sellingPriceSortable", "order": "ASC"}
                    ],
                    # Mirror site's own exclusions — finished/discontinued, store clearance, B2B
                    "groupCondition": {
                        "groupOperator": "ANY_OF",
                        "conditions": [
                            {"key": "product_status",       "valueOperator": "EXCLUDE", "values": ["Finished", "Fully Finished"]},
                            {"key": "purchase_online_status","valueOperator": "EXCLUDE", "values": ["SC"]},
                            {"key": "akeneo_family",         "valueOperator": "EXCLUDE", "values": ["clearance"]},
                            {"key": "manufacturer_id",       "valueOperator": "EXCLUDE", "values": ["YESS"]},
                        ]
                    }
                },
                "filters": {
                    "filtersToReturn": {
                        "enabled": True,
                        "options": {"limit": 1},   # we don't need filter facets
                    }
                }
            }
        ]
    }


# ---------------------------------------------------------------------------
# Scraper class
# ---------------------------------------------------------------------------

class RicherSoundsScraper:

    def __init__(
        self,
        min_saving: float       = 0.0,
        min_discount_pct: float = 0.0,
        min_price: float        = 0.0,
        only_discounted: bool   = False,
        in_stock_only: bool     = True,
        excl_refurbished: bool  = True,
        excl_accessories: bool  = True,
        excl_b2b: bool          = True,
    ):
        self.min_saving       = min_saving
        self.min_discount_pct = min_discount_pct
        self.min_price        = min_price
        self.only_discounted  = only_discounted
        self.in_stock_only    = in_stock_only
        self.excl_refurbished = excl_refurbished
        self.excl_accessories = excl_accessories
        self.excl_b2b         = excl_b2b
        self.session          = requests.Session()
        self.session.headers.update(HEADERS)

    # ── HTTP ──────────────────────────────────────────────────────────────

    def _post(self, category_path: str, offset: int) -> Optional[dict]:
        payload = _build_payload(category_path, offset)
        try:
            r = self.session.post(KLEVU_URL, json=payload, timeout=20)
            r.raise_for_status()
            return r.json()
        except requests.exceptions.HTTPError as e:
            print(f"\n    ⚠️  HTTP {e.response.status_code}: {e.response.text[:150]}")
            return None
        except requests.exceptions.RequestException as e:
            print(f"\n    ⚠️  Request error: {e}")
            return None

    # ── Parse one product ─────────────────────────────────────────────────

    @staticmethod
    def _parse(item: dict, cat_name: str) -> Optional[dict]:
        name      = item.get("name", "")
        brand     = item.get("brand", "")
        sku       = item.get("sku", "")
        product_id= item.get("id", "")
        url       = item.get("url", "")
        image     = item.get("imageUrl") or item.get("image", "")
        colour    = item.get("normalised_colour", "")
        category  = item.get("category", "")
        in_stock  = item.get("inStock", "no").lower() == "yes"
        status    = item.get("purchase_online_status", "")
        warranty  = item.get("manufacturers_warranty", "")
        description = item.get("description", "")

        # Prices
        rrp      = _parse_price(item.get("price"))         # full RRP
        ob       = _parse_price(item.get("ob_price"))      # Our Best Price
        es       = _parse_price(item.get("es_price"))      # Extra Savings price

        if rrp is None and ob is None:
            return None

        # Use ob_price as the selling price; fall back to rrp if same
        selling_price = ob or rrp

        # Calculate saving vs RRP
        saving       = None
        discount_pct = None
        on_sale      = False

        if rrp and ob and ob < rrp:
            saving       = round(rrp - ob, 2)
            discount_pct = round((saving / rrp) * 100, 1)
            on_sale      = True
        elif item.get("discount"):
            on_sale = True

        return {
            "category":       cat_name,
            "name":           name,
            "brand":          brand,
            "description":    description,
            "colour":         colour,
            "sku":            sku,
            "product_id":     product_id,
            "url":            url,
            "rrp":            rrp,
            "our_price":      ob,
            "es_price":       es,
            "saving":         saving,
            "discount_pct":   discount_pct,
            "on_sale":        on_sale,
            "in_stock":       in_stock,
            "status":         status,       # WS/SO/PO/SC
            "warranty":       warranty,
            "category_raw":   category,
            "image_url":      image,
        }

    # ── Filters ───────────────────────────────────────────────────────────

    def _keep(self, product: dict) -> bool:
        name     = product["name"]
        cat_raw  = product["category_raw"]

        # Stock filter
        if self.in_stock_only and not product["in_stock"]:
            return False

        # Exclude sold-out / pre-order statuses
        if self.in_stock_only and product["status"] in ("SO", "PO"):
            return False

        # Refurbished
        if self.excl_refurbished and _is_refurbished(name):
            return False

        # Accessories
        if self.excl_accessories and _is_accessory(name):
            return False

        # B2B / commercial
        if self.excl_b2b and _is_b2b(name, cat_raw):
            return False

        # Min price (use our_price, fall back to rrp)
        price = product["our_price"] or product["rrp"] or 0
        if price < self.min_price:
            return False

        # Discounts only
        if self.only_discounted and not product["on_sale"]:
            return False

        # Min saving
        if self.min_saving > 0 and (product["saving"] or 0) < self.min_saving:
            return False

        # Min discount %
        if self.min_discount_pct > 0 and (product["discount_pct"] or 0) < self.min_discount_pct:
            return False

        return True

    # ── Fetch one category ────────────────────────────────────────────────

    def fetch_category(self, cat_name: str, cat_path: str) -> list[dict]:
        print(f"\n[→] {cat_name}")
        print(f"    path: {cat_path}")
        results = []
        offset  = 0
        total   = None
        page    = 1

        while page <= MAX_PAGES:
            print(f"    page {page} (offset {offset})…", end=" ", flush=True)
            data = self._post(cat_path, offset)
            if not data:
                break

            # Pull productList result
            query_results = data.get("queryResults", [])
            product_result = next(
                (r for r in query_results if r.get("id") == "productList"), None
            )
            if not product_result:
                print("no productList in response – done.")
                break

            meta    = product_result.get("meta", {})
            records = product_result.get("records", [])

            if total is None:
                total = meta.get("totalResultsFound", 0)
                print(f"[{total} total]", end=" ")

            if not records:
                print("empty – done.")
                break

            kept = 0
            for item in records:
                parsed = self._parse(item, cat_name)
                if parsed and self._keep(parsed):
                    results.append(parsed)
                    kept += 1

            print(f"→ {len(records)} fetched, {kept} kept")

            offset += PAGE_SIZE
            if offset >= total or len(records) < PAGE_SIZE:
                break

            page += 1
            time.sleep(REQUEST_DELAY)

        return results

    # ── Run ───────────────────────────────────────────────────────────────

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
        for name, path in cats.items():
            all_products.extend(self.fetch_category(name, path))
            time.sleep(REQUEST_DELAY)

        return all_products


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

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
    print(f"  RICHER SOUNDS DEALS HUNTER — RESULTS")
    print(bar)
    print(f"  Total products            : {len(products)}")
    print(f"  Currently on sale         : {len(discounted)}")
    print(f"  Combined potential saving : £{total_saving:,.2f}")

    if discounted:
        print(f"\n  Deals by category:")
        by_cat: dict[str, int] = {}
        for p in discounted:
            by_cat[p["category"]] = by_cat.get(p["category"], 0) + 1
        for cat, cnt in sorted(by_cat.items(), key=lambda x: -x[1]):
            print(f"    {cat:<30}  {cnt}")

    if discounted:
        top = sorted(discounted, key=lambda x: x["discount_pct"] or 0, reverse=True)[:15]
        print(f"\n  TOP 15 DEALS BY DISCOUNT %\n")
        print(f"  {'%OFF':>6}  {'NOW':>8}  {'RRP':>8}  {'SAVE':>6}  {'BRAND':<14}  NAME")
        print(f"  {'─'*6}  {'─'*8}  {'─'*8}  {'─'*6}  {'─'*14}  {'─'*40}")
        for p in top:
            pct  = f"{p['discount_pct']}%" if p["discount_pct"] else "—"
            rrp  = f"£{p['rrp']:.0f}"      if p["rrp"]         else "—"
            sav  = f"£{p['saving']:.0f}"   if p["saving"]      else "—"
            now  = f"£{p['our_price']:.2f}" if p["our_price"]  else "—"
            print(
                f"  {pct:>6}  {now:>8}  {rrp:>8}  {sav:>6}  "
                f"{p['brand'][:14]:<14}  {p['name'][:50]}"
            )
    print(bar)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Richer Sounds Deals Hunter (Klevu API)",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--category", "-c", nargs="+", metavar="NAME",
                   help="Categories to scrape. Default: all.")
    p.add_argument("--discounts-only", action="store_true",
                   help="Only include products currently discounted vs RRP")
    p.add_argument("--in-stock-only", action="store_true", default=True,
                   help="Only include in-stock products (default: True)")
    p.add_argument("--include-oos", action="store_true",
                   help="Include out-of-stock / pre-order products")
    p.add_argument("--min-saving", type=float, default=20.0, metavar="£",
                   help="Minimum saving vs RRP in £")
    p.add_argument("--min-discount", type=float, default=20.0, metavar="PCT",
                   help="Minimum discount percentage vs RRP")
    p.add_argument("--min-price", type=float, default=50.0, metavar="£",
                   help="Minimum product price")
    p.add_argument("--include-b2b", action="store_true",
                   help="Include B2B/commercial products (excluded by default)")
    p.add_argument("--include-accessories", action="store_true",
                   help="Include cable/accessory items (excluded by default)")
    p.add_argument("--output", "-o", default=None, metavar="FILE",
                   help="Output file (.csv or .json). Default: saves both.")
    p.add_argument("--list-categories", action="store_true",
                   help="Print available category names and exit")
    return p


def main():
    args = build_parser().parse_args()

    if args.list_categories:
        print(f"\n  {'NAME':<28}  CATEGORY PATH")
        print(f"  {'─'*28}  {'─'*50}")
        for name, path in CATEGORIES.items():
            print(f"  {name:<28}  {path}")
        print()
        return

    selected = args.category

    print(f"\n{'═'*68}")
    print(f"  Richer Sounds Deals Hunter  —  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'═'*68}")
    print(f"  Categories       : {', '.join(selected) if selected else 'ALL'}")
    print(f"  Discounts only   : {args.discounts_only}")
    print(f"  In stock only    : {not args.include_oos}")
    print(f"  Min saving       : £{args.min_saving}")
    print(f"  Min discount     : {args.min_discount}%")
    print(f"  Min price        : £{args.min_price}")
    print(f"{'═'*68}")

    scraper = RicherSoundsScraper(
        min_saving       = args.min_saving,
        min_discount_pct = args.min_discount,
        min_price        = args.min_price,
        only_discounted  = args.discounts_only,
        in_stock_only    = not args.include_oos,
        excl_accessories = not args.include_accessories,
        excl_b2b         = not args.include_b2b,
    )

    products = scraper.run(selected)
    print_summary(products)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    if args.output:
        if args.output.endswith(".json"):
            save_json(products, args.output)
        else:
            save_csv(products, args.output)
    else:
        save_csv(products,  f"richersounds_deals_{ts}.csv")
        save_json(products, f"richersounds_deals_{ts}.json")


if __name__ == "__main__":
    main()