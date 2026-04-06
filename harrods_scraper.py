#!/usr/bin/env python3
"""
Harrods UK Deals Hunter  v1
============================
Scrapes products from Harrods via their proxied Algolia search API:
  POST https://www.harrods.com/api/search/1/indexes/*/queries

KEY DIFFERENCES vs Selfridges scraper:
  * Algolia JSON API — no HTML parsing, no Next.js RSC decoding needed
  * Pagination via offset/length (not page number)
  * Prices stored in PENCE — divided by 100 to get GBP
  * Sale detection: salePrice.GBP populated = on sale; salePrice: {} = full price
  * sortByPrice = current effective selling price (pence)
  * No ScrapFly required (direct POST to harrods.com/api/...) — but optional

FILTERING LOGIC (same philosophy as Selfridges scraper):
  1. Blocked brands       → always removed
  2. Accessory keywords   → always removed (applied to ALL brands)
  3. Brand-specific price floors
  4. on_sale / saving / discount % thresholds from CLI flags

Usage:
    python harrods_scraper.py
    python harrods_scraper.py --category phones audio
    python harrods_scraper.py --discounts-only --min-discount 15
    python harrods_scraper.py --min-price 50
    python harrods_scraper.py --list-categories
    python harrods_scraper.py --debug
    python harrods_scraper.py --use-scrapfly --api-key scp-live-xxxx
"""

import argparse
import csv
import json
import os
import re
import sys
import time
import urllib.parse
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
    sys.exit("ERROR: run:  pip install requests")


# ── Constants ──────────────────────────────────────────────────────────────────

BASE_URL         = "https://www.harrods.com"
ALGOLIA_ENDPOINT = "/api/search/1/indexes/*/queries"
ALGOLIA_AGENT    = "Algolia for JavaScript (4.24.0); Browser (lite)"
ALGOLIA_INDEX    = "prod_harrods.com"
SCRAPFLY_URL     = "https://api.scrapfly.io/scrape"
REQ_DELAY        = 2.0
PER_PAGE         = 60
SCRAPFLY_API_KEY = (os.getenv("SCRAPFLY_KEY") or
                    os.getenv("SCRAPFLY_API_KEY") or
                    "YOUR_SCRAPFLY_API_KEY")
# ── Categories ─────────────────────────────────────────────────────────────────
# Key = short name used in CLI,  Value = Harrods categoryPageIdentifier string
# Discovered via category_finder.py on 2025-02-21 (410 total Technology products)

CATEGORIES = {
    # ── Audio ─────────────────────────────────────────────────────────────
    # Parent includes headphones/speakers/soundbars — avoids child duplication
    "audio":               "Technology>Audio",                                        # 80 products

    # ── Computers & Tablets ───────────────────────────────────────────────
    "tablets":             "Technology>Computer Tablets>Tablets",                     # 116 products
    "laptops":             "Technology>Computer Tablets>Laptops",                     # 16 products
    "computers":           "Technology>Computer Tablets>Computers",                   # 4 products

    # ── Phones ────────────────────────────────────────────────────────────
    "mobile-phones":       "Technology>Phones>Mobile Phones",                         # 71 products

    # ── Smart & Wearable Tech ─────────────────────────────────────────────
    "smart-watches":       "Technology>Smart Tech Wearable Tech>Smart Watches",       # 40 products
    "fitness-tracker":     "Technology>Smart Tech Wearable Tech>Fitness Tracker",     # 19 products

    # ── Kitchen Appliances (high-value electronics only) ──────────────────
    # Excluded: cookware, pans, linens, storage, utensils, kettles, juicers
    "coffee-machines":     "Kitchenware>Kitchen Appliances>Coffee Machines",          # 141 products
    "food-processors":     "Kitchenware>Kitchen Appliances>Food Processors Mixers",   # 70 products
    "blenders":            "Kitchenware>Kitchen Appliances>Blenders",                 # 22 products
    "ovens":               "Kitchenware>Kitchen Appliances>Ovens",                    # 37 products
    "toasters":            "Kitchenware>Kitchen Appliances>Toasters",                 # 35 products
    "fridge-freezers":     "Kitchenware>Kitchen Appliances>Fridge Freezers",          # 18 products
}

# ── Category-specific minimum price floors ────────────────────────────────────
# Kitchen appliances warrant a higher floor than tech accessories.
# Keys match CATEGORIES keys. Missing keys fall back to the global --min-price.

CATEGORY_MIN_PRICE = {
    "coffee-machines":  150.0,   # anything under £150 is likely an accessory/capsule machine
    "food-processors":  100.0,
    "blenders":         100.0,
    "ovens":            200.0,
    "toasters":          60.0,   # Dualit/Smeg toasters start around £60-80
    "fridge-freezers":  300.0,
}

TECH_BRANDS_WHITELIST = {
    "apple", "samsung", "sony", "lg", "bose", "bang & olufsen", "b&o",
    "dyson", "microsoft", "dell", "hp", "lenovo", "asus", "acer",
    "google", "amazon", "meta", "oculus", "nvidia", "garmin", "fitbit",
    "beats", "jbl", "marshall", "sennheiser", "audio-technica", "shure",
    "harman kardon", "bowers & wilkins", "b&w", "sonos", "devialet",
    "canon", "nikon", "fujifilm", "leica", "gopro", "dji", "insta360",
    "philips", "panasonic", "sharp", "toshiba", "epson",
    "logitech", "razer", "corsair",
    "nintendo", "playstation", "xbox",
    "kindle", "kobo",
    "ring", "nest", "arlo",
    "roomba", "irobot", "shark", "miele", "de'longhi", "delonghi",
    "nespresso", "sage", "breville", "kitchenaid", "smeg",
    "anker", "belkin",
    "jabra",
    "western digital", "wd", "seagate", "sandisk",
    "wacom",
    "b&o play",

    # ── Kitchen appliance brands ───────────────────────────────────────────
    "vitamix",          # premium blenders
    "thermomix",        # high-end food processors
    "kenwood",          # food processors/mixers
    "magimix",          # food processors
    "cuisinart",        # food processors, coffee machines
    "jura",             # premium coffee machines
    "la marzocco",      # professional espresso machines
    "gaggia",           # espresso machines
    "siemens",          # kitchen appliances
    "bosch",            # kitchen appliances
    "smeg",             # already in list — retro-style appliances
    "dualit",           # premium toasters/kettles
    "aga",              # premium ovens
    "lacanche",         # luxury range cookers
    "bertazzoni",       # luxury ovens
    "falcon",           # range cookers
    "rangemaster",      # range cookers
    "wolf",             # luxury ovens
    "sub-zero",         # luxury fridge-freezers
    "liebherr",         # premium fridge-freezers
    "miele",            # already in list — premium appliances
    "electrolux",       # premium kitchen appliances
    "neff",             # built-in ovens
    "whirlpool",        # kitchen appliances
    "hotpoint",         # kitchen appliances
}

BLOCKED_BRANDS = {
    # Luxury fashion / homeware brands that appear in Harrods' tech sections
    "aspinal of london",    # leather phone cases — filtered by accessory keywords too
    "mulberry",
    "smythson",
    "montblanc",
    "grafton",
    "ettinger",
    "ralph lauren",
    "burberry",
    "gucci",
    "prada",
    "louis vuitton",
    "bottega veneta",
    "mc2 saint barth",  # Kids fashion brand — earmuffs etc., not real tech
}

# ── Accessory keyword filter ───────────────────────────────────────────────────

EXACT_ACCESSORY_WORDS = {
    "case", "cases", "cover", "covers", "sleeve", "sleeves",
    "pouch", "pouches",
    "protector",
    "adapter", "adaptor", "dongle",
    "hub",
    "strap", "straps", "band", "bands",
    "stylus",
    "eartip", "eartips", "earhook",
    "winder",
    "charger",
    "bumper",           # "iPhone Air Bumper" — Harrods-specific
    "lamp",
    "thermometer",
    "coaster", "coasters", "placemat",
    "napkin", "napkins",
    "keyring",
    "wallet",           # "MagSafe wallet" etc.
    "remote",           # "DEVIALET Remote" — standalone remote/clicker
    "earmuffs",         # "Faux-Suede Wireless Headphone Earmuffs" — fashion not tech
    "earmuff",

    # Kitchen single-word accessories
    "capsule", "capsules",  # coffee capsules
    "pods",                 # coffee pods
    "tamper",               # espresso tamper
    "grinder",              # standalone coffee/spice grinder
    "apron",
    "trivet",
    "colander",
    "sieve",
    "whisk",
    "spatula",
    "tongs",
    "ladle",
    "peeler",
    "grater",
    "mandoline",
    "chopper",
    "ramekin", "ramekins",
    "mould", "moulds",
}

# ── Refurbished / pre-owned keyword filter ────────────────────────────────────
REFURBISHED_WORDS = {
    "refurbished",
    "pre-owned",
    "preowned",
    "pre-loved",
    "preloved",
    "renewed",
    "open-box",
    "open box",
    "used",
    "secondhand",
    "second-hand",
    "second hand",
    "reconditioned",
    "remanufactured",
    "certified used",
}


def is_refurbished(title: str) -> bool:
    t = title.lower()
    for word in REFURBISHED_WORDS:
        if word in t:
            return True
    return False

PHRASE_ACCESSORIES = {
    # Cables
    "usb cable", "usb-c cable", "lightning cable", "charging cable",
    "hdmi cable", "thunderbolt cable", "power cable", "aux cable",
    "extension lead",
    # Charger variants
    "charge station", "charging pad", "charging dock",
    "charging stand", "charging station", "car charger",
    "wireless charger",
    # Power banks
    "power bank", "powerbank", "power-bank", "battery pack",
    "docking station",
    # Screen protection
    "screen protector", "tempered glass", "privacy film",
    # Device cases (phrase form — brand-agnostic)
    "phone case", "iphone case", "galaxy case",
    "tablet case", "ipad case", "laptop case",
    "airpods case", "earbud case",
    "magsafe case",
    "magsafe wallet",
    "folio case", "flip case",
    # Watch accessories
    "watch strap", "watch band", "watch winder",
    # Camera accessories
    "camera strap", "camera bag",
    # Soft furnishings
    "bed sheet", "face cloth", "bath mat", "dressing gown",
    # Beauty / wellness
    "perfume", "cologne", "serum", "moisturiser",
    "therapy mask", "light therapy",
    # Misc
    "card reader", "luggage tag",
    "ballpoint pen", "fountain pen",
    "controller grip",
    # Furniture / stands
    "speaker stand",
    "monitor stand",
    "tv stand",
    "laptop stand",
    "tablet stand",
    "phone stand",
    "treepod",
    # Wellness non-tech
    "sleep aid",

    # ── Kitchen accessory noise ────────────────────────────────────────────
    # Small/consumable items that bleed into coffee-machines, blenders, ovens etc.
    "coffee pod", "coffee pods",
    "coffee capsule", "coffee capsules",
    "descaler", "descaling",
    "cleaning tablet", "cleaning tablets",
    "milk frother",         # standalone frother, not a machine
    "replacement filter",
    "water filter",
    "filter cartridge",
    "spare part", "spare parts",
    "drip tray",
    "portafilter",
    "knock box",
    "coffee grinder",       # standalone grinder — not a full machine
    "burr grinder",
    "bean canister",
    "bread bin",            # storage, not appliance
    "recipe book", "recipe card", "cookbook", "cook book",
    "spice rack", "dish rack", "cooling rack",
    "splatter guard", "splatter screen",
    "pan rack", "pot rack",
    "trivet",
    "oven mitt", "oven glove",
    "tea towel",
    "tablecloth",
    "napkin ring",
}


def _word_boundary_match(word: str, text: str) -> bool:
    pattern = r'(?<![a-z0-9])' + re.escape(word) + r'(?![a-z0-9])'
    return bool(re.search(pattern, text, re.IGNORECASE))


def is_accessory(title: str) -> bool:
    t = title.lower()
    for phrase in PHRASE_ACCESSORIES:
        if phrase in t:
            return True
    for word in EXACT_ACCESSORY_WORDS:
        if _word_boundary_match(word, t):
            return True
    return False


def brand_type(brand: str) -> str:
    b = brand.lower()
    if any(bb in b for bb in BLOCKED_BRANDS):
        return "blocked"
    if any(wb in b for wb in TECH_BRANDS_WHITELIST):
        return "whitelisted"
    return "unknown"


def is_unwanted(title: str, brand: str, price_gbp: float, min_price: float) -> bool:
    btype = brand_type(brand)
    if btype == "blocked":
        return True
    if is_accessory(title):
        return True
    if is_refurbished(title):
        return True
    if btype == "whitelisted":
        pass
    else:
        if price_gbp < min_price:
            return True
    return False


# ── Price helpers ──────────────────────────────────────────────────────────────

def normalise_url(raw_url: str) -> str:
    if raw_url.startswith("https://harrods.com"):
        return raw_url.replace("https://harrods.com", "https://www.harrods.com", 1)
    return raw_url


def pence_to_gbp(pence) -> Optional[float]:
    if pence is None:
        return None
    try:
        return round(int(pence) / 100, 2)
    except (ValueError, TypeError):
        return None


# ── Product parsing ────────────────────────────────────────────────────────────

def parse_product(raw: dict, category_name: str) -> Optional[dict]:
    name    = raw.get("name", "").strip()
    brand   = raw.get("brand", "").strip()
    obj_id  = raw.get("objectID", "")
    url     = normalise_url(raw.get("url", ""))

    if not name or not obj_id:
        return None

    price_map      = raw.get("price", {})
    sale_price_map = raw.get("salePrice", {})
    sort_by_price  = raw.get("sortByPrice")

    full_price_gbp = pence_to_gbp(price_map.get("GBP"))
    sale_price_gbp = pence_to_gbp(sale_price_map.get("GBP"))
    current_price  = pence_to_gbp(sort_by_price)

    if current_price is None:
        current_price = sale_price_gbp or full_price_gbp
    if full_price_gbp is None:
        return None

    on_sale = bool(
        sale_price_map and
        sale_price_gbp is not None and
        sale_price_gbp < full_price_gbp
    )

    saving       = round(full_price_gbp - sale_price_gbp, 2) if on_sale else None
    discount_pct = round((saving / full_price_gbp) * 100, 1) if (on_sale and full_price_gbp) else None

    cat_ids      = raw.get("categoryPageIdentifier", [])
    in_sale_page = "Sale" in cat_ids

    images    = raw.get("images", {})
    image_url = images.get("product", "")

    specs  = raw.get("specs", {})
    colour = specs.get("harrodsColour", "")

    return {
        "category":        category_name,
        "title":           name,
        "brand":           brand,
        "colour":          colour,
        "object_id":       obj_id,
        "url":             url,
        "current_price":   current_price,
        "full_price":      full_price_gbp,
        "sale_price":      sale_price_gbp,
        "saving":          saving,
        "discount_pct":    discount_pct,
        "currency":        "GBP",
        "on_sale":         on_sale,
        "in_sale_section": in_sale_page,
        "image_url":       image_url,
    }


# ── Algolia request builder ────────────────────────────────────────────────────

def build_algolia_body(category_filter: str, offset: int, length: int,
                       sale_only: bool = True) -> str:
    facet_filters = [[f"categoryPageIdentifier:{category_filter}"]]
    if sale_only:
        facet_filters.append(["categoryPageIdentifier:Sale"])

    inner_params = urllib.parse.urlencode({
        "facets":               '["*"]',
        "clickAnalytics":       "true",
        "ruleContexts":         '["GBP"]',
        "maxValuesPerFacet":    "1000",
        "facetFilters":         json.dumps(facet_filters),
        "offset":               str(offset),
        "length":               str(length),
        "enablePersonalization": "true",
    }, quote_via=urllib.parse.quote)

    return json.dumps({"requests": [{
        "indexName": ALGOLIA_INDEX,
        "query":     "",
        "params":    inner_params,
    }]})


# ── Scraper ────────────────────────────────────────────────────────────────────

class HarrodsScraper:

    def __init__(self,
                 min_price:        float = 30.0,
                 min_saving:       float = 0.0,
                 min_discount_pct: float = 0.0,
                 only_discounted:  bool  = False,
                 sale_only:        bool  = True,
                 dedup_variants:   bool  = True,
                 use_scrapfly:     bool  = False,
                 scrapfly_key:     str   = "",
                 debug:            bool  = False,
                 debug_dir:        str   = "harrods_debug"):

        self.min_price        = min_price
        self.min_saving       = min_saving
        self.min_discount_pct = min_discount_pct
        self.only_discounted  = only_discounted
        self.sale_only        = sale_only
        self.dedup_variants   = dedup_variants
        self.use_scrapfly     = use_scrapfly
        self.scrapfly_key     = scrapfly_key
        self.debug            = debug
        self.debug_dir        = debug_dir

        self._seen_globally: set = set()

        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent":      "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                               "AppleWebKit/537.36 (KHTML, like Gecko) "
                               "Chrome/125.0.0.0 Safari/537.36",
            "Accept":          "*/*",
            "Accept-Language": "en-GB,en;q=0.9",
            "Cache-Control":   "no-cache",
            "Origin":          BASE_URL,
            "Referer":         BASE_URL + "/en-gb/technology/",
            "Content-Type":    "application/json",
        })

        if self.debug:
            os.makedirs(self.debug_dir, exist_ok=True)

    def _fetch_direct(self, body: str) -> Optional[dict]:
        url = (BASE_URL + ALGOLIA_ENDPOINT +
               "?" + urllib.parse.urlencode({"x-algolia-agent": ALGOLIA_AGENT}))
        try:
            r = self.session.post(url, data=body, timeout=30)
            r.raise_for_status()
            return r.json()
        except (requests.exceptions.RequestException, json.JSONDecodeError) as exc:
            print("    Direct fetch error: " + str(exc))
            return None

    def _fetch_via_scrapfly(self, body: str) -> Optional[dict]:
        target = (BASE_URL + ALGOLIA_ENDPOINT +
                  "?" + urllib.parse.urlencode({"x-algolia-agent": ALGOLIA_AGENT}))
        params = {
            "key":                       self.scrapfly_key,
            "url":                       target,
            "method":                    "POST",
            "body":                      body,
            "asp":                       "true",
            "country":                   "gb",
            "render_js":                 "false",
            "headers[content-type]":     "application/json",
            "headers[accept]":           "*/*",
            "headers[origin]":           BASE_URL,
            "headers[referer]":          BASE_URL + "/en-gb/technology/",
        }
        try:
            r = self.session.get(SCRAPFLY_URL, params=params, timeout=60)
            r.raise_for_status()
            sf     = r.json()
            result = sf.get("result", {})
            body_r = result.get("content", "") or result.get("body", "")
            return json.loads(body_r)
        except (requests.exceptions.RequestException, json.JSONDecodeError) as exc:
            print("    ScrapFly error: " + str(exc))
            return None

    def _fetch(self, category_filter: str, offset: int) -> Optional[dict]:
        body = build_algolia_body(category_filter, offset, PER_PAGE,
                                  sale_only=self.sale_only)
        if self.debug:
            mode = "Sale+Category" if self.sale_only else "Category only"
            print(f"    POST offset={offset}  [{mode}]  filter={category_filter}")
        if self.use_scrapfly:
            data = self._fetch_via_scrapfly(body)
        else:
            data = self._fetch_direct(body)
        return data

    def _save_debug(self, data: dict, cat_name: str, offset: int):
        if not self.debug:
            return
        path = os.path.join(self.debug_dir, f"{cat_name}_offset{offset}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    def _passes_filters(self, p: dict) -> bool:
        btype = brand_type(p["brand"])

        # Use category-specific price floor if defined, else global floor
        effective_min = CATEGORY_MIN_PRICE.get(p["category"], self.min_price)

        if is_unwanted(p["title"], p["brand"], p["current_price"], effective_min):
            return False
        if self.only_discounted and btype != "whitelisted" and not p["on_sale"]:
            return False
        if self.min_saving > 0 and (p["saving"] or 0) < self.min_saving:
            return False
        if self.min_discount_pct > 0 and (p["discount_pct"] or 0) < self.min_discount_pct:
            return False
        return True

    @staticmethod
    def _base_title(title: str) -> str:
        """
        Strip trailing colour/finish suffix so variants group correctly.

        Harrods naming patterns:
          "iPhone Air 256GB - Sky Blue"        → "iphone air 256gb"
          "iPhone Air 256GB – Sky Blue"        → "iphone air 256gb"  (en-dash)
          "Mac Studio M1 Max (2022) 512GB - Space Grey" → "mac studio m1 max (2022) 512gb"
          "Beoplay H95 Headphones - Gold Tone" → "beoplay h95 headphones"
          "Distinta 4-Slice Toaster"           → "distinta 4-slice toaster"  (no suffix)

        Strategy: if the last ' - ' or ' – ' segment is ≤4 words and doesn't
        look like a spec (no digits), treat it as a colour and strip it.
        """
        import re
        # Normalise both dash styles to ' - '
        t = title.strip().replace(' – ', ' - ').replace('\u2013', ' - ')
        parts = t.rsplit(' - ', 1)
        if len(parts) == 2:
            suffix = parts[1].strip()
            words  = suffix.split()
            # Strip if: ≤4 words AND no digits (colours don't have digits)
            if len(words) <= 4 and not re.search(r'\d', suffix):
                return parts[0].strip().lower()
        return t.lower()

    @staticmethod
    def _dedup_variants(products: list) -> list:
        from collections import defaultdict
        groups: dict = defaultdict(list)
        for p in products:
            key = (p["brand"].lower(), HarrodsScraper._base_title(p["title"]))
            groups[key].append(p)

        result = []
        for key, variants in groups.items():
            if len(variants) == 1:
                result.append(variants[0])
                continue
            # Keep the variant with the best deal (highest discount, then lowest price)
            best = sorted(
                variants,
                key=lambda x: (-(x["discount_pct"] or 0), x["current_price"])
            )[0]
            best = dict(best)
            colours = [v["colour"] for v in variants if v["colour"]]
            best["colour"] = (", ".join(colours[:3]) +
                              (f" +{len(colours)-3} more" if len(colours) > 3 else ""))
            result.append(best)
        return result

    def fetch_category(self, cat_name: str, cat_filter: str) -> list:
        print(f"\n[->] {cat_name}  (filter: {cat_filter})")

        data = self._fetch(cat_filter, offset=0)
        if not data:
            print("    Fetch failed — skipping")
            return []

        results_list = data.get("results", [])
        if not results_list:
            print("    No results in response")
            return []

        result0    = results_list[0]
        total      = result0.get("nbHits", 0)
        hits_page1 = result0.get("hits", [])

        self._save_debug(data, cat_name, 0)

        if total == 0:
            print("    0 hits returned — check category filter string")
            return []

        total_pages = max(1, -(-total // PER_PAGE))
        print(f"    {total} products total | {total_pages} pages")
        print(f"    Offset 0 — {len(hits_page1)} raw hits")

        all_hits = list(hits_page1)

        for page in range(1, total_pages):
            offset = page * PER_PAGE
            time.sleep(REQ_DELAY)
            page_data = self._fetch(cat_filter, offset=offset)
            if not page_data:
                print(f"    Offset {offset} failed — stopping")
                break
            self._save_debug(page_data, cat_name, offset)
            page_hits = page_data.get("results", [{}])[0].get("hits", [])
            all_hits.extend(page_hits)
            print(f"    Offset {offset}/{(total_pages-1)*PER_PAGE} — {len(page_hits)} hits")

        print(f"    Total raw hits: {len(all_hits)}")

        results = []
        kept = skipped = dupes = 0

        for raw in all_hits:
            oid = raw.get("objectID", "")
            if oid and oid in self._seen_globally:
                dupes += 1
                continue
            if oid:
                self._seen_globally.add(oid)

            parsed = parse_product(raw, cat_name)
            if parsed is None:
                skipped += 1
                continue

            if self._passes_filters(parsed):
                results.append(parsed)
                kept += 1
            else:
                skipped += 1

        print(f"    kept={kept}  filtered={skipped}  dupes={dupes}")

        if self.dedup_variants and results:
            before = len(results)
            results = self._dedup_variants(results)
            collapsed = before - len(results)
            if collapsed:
                print(f"    variant-dedup: collapsed {collapsed} colour variants → {len(results)} unique models")

        if self.debug and results:
            print("\n    Sample (first 3 kept):")
            for p in results[:3]:
                sale = ""
                if p["on_sale"]:
                    sale = (f"  was=£{p['full_price']}"
                            f"  save=£{p['saving']}"
                            f"  {p['discount_pct']}% off")
                elif p["in_sale_section"]:
                    sale = "  (in Sale section)"
                print(f"      * [{p['brand']}] {p['title'][:60]}")
                print(f"        £{p['current_price']}{sale}")

        return results

    def run(self, selected: Optional[list] = None) -> list:
        self._seen_globally = set()

        if selected:
            cats = {}
            for key in selected:
                if key in CATEGORIES:
                    cats[key] = CATEGORIES[key]
                else:
                    print(f"WARNING: unknown category '{key}' — skipping")
        else:
            cats = dict(CATEGORIES)

        all_products = []
        for name, cat_filter in cats.items():
            all_products.extend(self.fetch_category(name, cat_filter))
            time.sleep(REQ_DELAY)

        return all_products


# ── Output ─────────────────────────────────────────────────────────────────────

def save_csv(products: list, path: str):
    if not products:
        print("  No products to write.")
        return
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(products[0].keys()))
        writer.writeheader()
        writer.writerows(products)
    print(f"  CSV  -> {path}  ({len(products)} products)")


def save_json(products: list, path: str):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(products, f, indent=2, ensure_ascii=False)
    print(f"  JSON -> {path}  ({len(products)} products)")


def print_summary(products: list):
    if not products:
        print("\nNo matching products found.")
        return

    discounted  = [p for p in products if p["on_sale"]]
    in_sale_sec = [p for p in products if p["in_sale_section"] and not p["on_sale"]]
    total_saved = sum((p["saving"] or 0) for p in discounted)
    bar = "=" * 72

    print(f"\n{bar}")
    print("  HARRODS UK — RESULTS SUMMARY")
    print(bar)
    print(f"  Total products found          : {len(products)}")
    print(f"  With confirmed discount price : {len(discounted)}")
    print(f"  In Sale section (no API mark) : {len(in_sale_sec)}")
    print(f"  Combined confirmed saving     : £{total_saved:,.2f}")

    if products:
        print("\n  Products by category:")
        by_cat: dict = {}
        for p in products:
            by_cat[p["category"]] = by_cat.get(p["category"], 0) + 1
        for cat, cnt in sorted(by_cat.items(), key=lambda x: -x[1]):
            print(f"    {cat:<22}  {cnt} products")

    if discounted:
        top = sorted(
            discounted,
            key=lambda x: (x["discount_pct"] or 0, x["saving"] or 0),
            reverse=True
        )[:15]

        print("\n  TOP 15 CONFIRMED DEALS BY DISCOUNT %\n")
        print("  " + "%OFF".rjust(6) + "  " + "NOW".rjust(8) +
              "  " + "WAS".rjust(8) + "  " + "SAVE".rjust(7) +
              "  " + "BRAND".ljust(18) + "  TITLE")
        print("  " + "-"*6 + "  " + "-"*8 + "  " + "-"*8 +
              "  " + "-"*7 + "  " + "-"*18 + "  " + "-"*38)
        for p in top:
            pct   = f"{p['discount_pct']}%" if p["discount_pct"] else "-"
            prev  = f"£{p['full_price']:.2f}"
            sav   = f"£{p['saving']:.2f}"    if p["saving"]      else "-"
            now   = f"£{p['current_price']:.2f}"
            brand = str(p["brand"])[:18].ljust(18)
            title = p["title"][:38]
            print(f"  {pct:>6}  {now:>8}  {prev:>8}  {sav:>7}  {brand}  {title}")

    high_value = [p for p in in_sale_sec if p["current_price"] >= 100]
    if high_value:
        high_value.sort(key=lambda x: x["current_price"], reverse=True)
        print("\n  HIGH-VALUE SALE SECTION ITEMS  (check site for % off — no API markup)\n")
        print("  " + "PRICE".rjust(8) + "  " + "BRAND".ljust(18) + "  TITLE")
        print("  " + "-"*8 + "  " + "-"*18 + "  " + "-"*44)
        for p in high_value[:20]:
            price = f"£{p['current_price']:.2f}"
            brand = str(p["brand"])[:18].ljust(18)
            title = p["title"][:44]
            print(f"  {price:>8}  {brand}  {title}")

    print(bar)


# ── Category discovery ─────────────────────────────────────────────────────────

def discover_categories(prefix: str = "Technology") -> None:
    inner = urllib.parse.urlencode({
        "facets":            '["categoryPageIdentifier"]',
        "maxValuesPerFacet": "2000",
        "facetFilters":      json.dumps([["categoryPageIdentifier:Technology"]]),
        "offset":            "0",
        "length":            "1",
    }, quote_via=urllib.parse.quote)

    body = json.dumps({"requests": [{
        "indexName": ALGOLIA_INDEX,
        "query":     "",
        "params":    inner,
    }]})

    url = (BASE_URL + ALGOLIA_ENDPOINT + "?" +
           urllib.parse.urlencode({"x-algolia-agent": ALGOLIA_AGENT}))

    headers = {
        "User-Agent":   "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
        "Accept":       "*/*",
        "Content-Type": "application/json",
        "Origin":       BASE_URL,
        "Referer":      BASE_URL + "/en-gb/technology/",
    }

    try:
        r = requests.post(url, data=body, headers=headers, timeout=30)
        r.raise_for_status()
        data = r.json()
    except Exception as exc:
        print("Discovery fetch failed: " + str(exc))
        return

    facets = (data.get("results", [{}])[0]
                  .get("facets", {})
                  .get("categoryPageIdentifier", {}))

    matches = sorted(
        [(cat, count) for cat, count in facets.items() if cat.startswith(prefix)],
        key=lambda x: x[0]
    )

    if not matches:
        print("No categories found with prefix: " + prefix)
        tops = sorted(set(c.split(">")[0] for c in facets))
        for t in tops:
            print("  " + t)
        return

    bar = "=" * 72
    print("\n" + bar)
    print("  HARRODS ALGOLIA CATEGORIES  (prefix: " + prefix + ")")
    print(bar)
    print("  " + "PRODUCTS".rjust(8) + "  CATEGORY FILTER STRING")
    print("  " + "-"*8 + "  " + "-"*55)
    for cat, count in matches:
        print("  " + str(count).rjust(8) + "  " + cat)
    print(bar)
    print("\n  Paste the strings you want into CATEGORIES at the top of main.py:")
    print('  CATEGORIES = {')
    for cat, _ in matches:
        key = cat.split(">")[-1].lower().replace(" ", "-").replace("&", "and")
        print('    "' + key + '":  "' + cat + '",')
    print("  }")


# ── Debug commands ─────────────────────────────────────────────────────────────

def _debug_fetch_raw(hits: list):
    skip = {"_highlightResult", "categoryPageIdentifier", "navigationCategories",
            "hierarchicalCategories", "trackingCategories"}
    for i, h in enumerate(hits):
        print(f"\n{'─'*65}")
        print(f"  HIT {i+1}: [{h.get('brand')}] {h.get('name')}")
        print(f"{'─'*65}")
        for k, v in h.items():
            if k in skip:
                continue
            print(f"  {k:<26} {json.dumps(v, ensure_ascii=False)[:100]}")
        fp   = pence_to_gbp(h.get("price", {}).get("GBP"))
        sp   = pence_to_gbp(h.get("salePrice", {}).get("GBP"))
        sort = pence_to_gbp(h.get("sortByPrice"))
        cats = h.get("categoryPageIdentifier", [])
        print(f"  {'[price.GBP]':<26} £{fp}")
        print(f"  {'[salePrice.GBP]':<26} £{sp}  ← None means salePrice: {{}} (not on sale)")
        print(f"  {'[sortByPrice GBP]':<26} £{sort}  ← effective selling price")
        print(f"  {'[in Sale section]':<26} {'YES ✓' if 'Sale' in cats else 'no'}")


def _debug_filter_audit(hits: list):
    print(f"  {'BRAND':<22} {'PRICE':>7}  {'VERDICT':<38}  TITLE")
    print(f"  {'-'*22} {'-'*7}  {'-'*38}  {'-'*44}")
    kept = filtered = 0
    for h in hits:
        brand  = h.get("brand", "")
        title  = h.get("name", "")
        price  = pence_to_gbp(h.get("sortByPrice")) or \
                 pence_to_gbp(h.get("price", {}).get("GBP")) or 0.0

        btype = brand_type(brand)
        if btype == "blocked":
            v = "✗ BLOCKED-BRAND"
        elif is_refurbished(title):
            v = "✗ REFURBISHED"
        else:
            matched_phrase = next((ph for ph in PHRASE_ACCESSORIES
                                   if ph in title.lower()), None)
            if matched_phrase:
                v = f"✗ ACCESSORY ({matched_phrase})"
            else:
                matched_word = next((w for w in EXACT_ACCESSORY_WORDS
                                     if _word_boundary_match(w, title)), None)
                if matched_word:
                    v = f"✗ ACCESSORY ({matched_word})"
                elif btype == "unknown" and price < 30.0:
                    v = f"✗ PRICE FLOOR £{price}<£30"
                else:
                    v = "✓ KEEP"

        p_str = f"£{price:.0f}"
        print(f"  {brand[:22]:<22} {p_str:>7}  {v[:38]:<38}  {title[:44]}")
        if v.startswith("✓"): kept += 1
        else: filtered += 1

    print(f"\n  → {kept} KEEP  |  {filtered} FILTERED  |  {kept+filtered} total")


def _debug_sale_stats(hits: list):
    from collections import defaultdict
    stats: dict = defaultdict(lambda: {"total": 0, "on_sale": 0, "in_sale_sec": 0})
    for h in hits:
        brand = h.get("brand", "Unknown")
        fp    = h.get("price", {}).get("GBP")
        sp    = h.get("salePrice", {}).get("GBP")
        cats  = h.get("categoryPageIdentifier", [])
        on_s  = bool(sp and fp and sp < fp)
        in_s  = "Sale" in cats
        stats[brand]["total"] += 1
        if on_s: stats[brand]["on_sale"] += 1
        if in_s: stats[brand]["in_sale_sec"] += 1

    print(f"  {'BRAND':<25} {'TOTAL':>5}  {'W/PRICE':>7}  {'IN_SALE_SEC':>12}  {'DISC%':>6}")
    print(f"  {'-'*25} {'-'*5}  {'-'*7}  {'-'*12}  {'-'*6}")
    for brand, s in sorted(stats.items(), key=lambda x: -x[1]["total"]):
        pct = f"{100*s['on_sale']//s['total']}%" if s["total"] else "-"
        print(f"  {brand:<25} {s['total']:>5}  {s['on_sale']:>7}  {s['in_sale_sec']:>12}  {pct:>6}")

    total   = sum(s["total"]   for s in stats.values())
    on_sale = sum(s["on_sale"] for s in stats.values())
    print(f"\n  TOTAL {total} products  |  {on_sale} have confirmed discount "
          f"({100*on_sale//total if total else 0}%)")


def _debug_duplicates(hits: list):
    from collections import defaultdict
    groups: dict = defaultdict(list)
    for h in hits:
        groups[(h.get("brand", ""), h.get("name", ""))].append(h)
    dupes = {k: v for k, v in groups.items() if len(v) > 1}
    if not dupes:
        print("  No duplicate titles found in this batch.")
        return
    for (brand, title), variants in sorted(dupes.items(), key=lambda x: -len(x[1])):
        print(f"\n  x{len(variants)}  [{brand}] {title}")
        for v in variants:
            col  = v.get("specs", {}).get("harrodsColour", "?")
            fp   = pence_to_gbp(v.get("price", {}).get("GBP"))
            sp   = pence_to_gbp(v.get("salePrice", {}).get("GBP"))
            sale = f"  → ON SALE £{sp}" if sp else ""
            print(f"         {col:<20} £{fp}{sale}")


def _debug_field_explorer(hits: list):
    all_keys: set = set()
    for h in hits:
        all_keys.update(h.keys())
    print("  All top-level fields returned by Algolia:\n")
    for k in sorted(all_keys):
        sample = next((h[k] for h in hits if k in h), None)
        sample_s = json.dumps(sample, ensure_ascii=False)[:90] if sample is not None else "null"
        print(f"    {k:<30}  {sample_s}")


DEBUG_COMMANDS = {
    "fetch-raw":      _debug_fetch_raw,
    "filter-audit":   _debug_filter_audit,
    "sale-stats":     _debug_sale_stats,
    "duplicates":     _debug_duplicates,
    "field-explorer": _debug_field_explorer,
}


def _run_debug(cmd: str, category: str, all_products: bool, limit: int):
    cat_filter = CATEGORIES.get(category)
    if not cat_filter:
        sys.exit(f"Unknown category '{category}'. Available: {list(CATEGORIES)}")

    sale_only = not all_products
    facet_filters = [[f"categoryPageIdentifier:{cat_filter}"]]
    if sale_only:
        facet_filters.append(["categoryPageIdentifier:Sale"])

    inner = urllib.parse.urlencode({
        "facets":               '["*"]',
        "ruleContexts":         '["GBP"]',
        "maxValuesPerFacet":    "1000",
        "facetFilters":         json.dumps(facet_filters),
        "offset":               "0",
        "length":               str(limit),
        "enablePersonalization": "true",
    }, quote_via=urllib.parse.quote)

    body = json.dumps({"requests": [{
        "indexName": ALGOLIA_INDEX,
        "query":     "",
        "params":    inner,
    }]})

    url = (BASE_URL + ALGOLIA_ENDPOINT + "?" +
           urllib.parse.urlencode({"x-algolia-agent": ALGOLIA_AGENT}))

    bar = "=" * 65
    print(f"\n{bar}")
    print(f"  DEBUG: {cmd}")
    print(f"  Category : {category}  ({cat_filter})")
    print(f"  Mode     : {'Sale section only' if sale_only else 'All products'}")
    print(f"  Limit    : {limit} hits")
    print(f"{bar}\n")

    sess = requests.Session()
    sess.headers.update({
        "User-Agent":   "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
        "Accept":       "*/*",
        "Content-Type": "application/json",
        "Origin":       BASE_URL,
        "Referer":      BASE_URL + "/en-gb/technology/",
    })

    try:
        r = sess.post(url, data=body, timeout=30)
        r.raise_for_status()
        result = r.json().get("results", [{}])[0]
    except Exception as exc:
        sys.exit(f"Fetch failed: {exc}")

    total = result.get("nbHits", 0)
    hits  = result.get("hits", [])
    print(f"  Algolia total: {total}  |  fetched: {len(hits)}\n")

    if not hits:
        print("  No hits returned — check category filter or try --all")
        return

    DEBUG_COMMANDS[cmd](hits)
    print()


# ── CLI ────────────────────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description=(
            "Harrods UK Scraper v2  — powered by Algolia\n\n"
            "SCRAPE (default):\n"
            "  python main.py\n"
            "  python main.py --category mobile-phones tablets --discounts-only\n\n"
            "DEBUG (inspect raw data before scraping):\n"
            "  python main.py debug fetch-raw\n"
            "  python main.py debug filter-audit --category audio\n"
            "  python main.py debug sale-stats --all --limit 120\n"
            "  python main.py debug duplicates\n"
            "  python main.py debug field-explorer\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    sub = p.add_subparsers(dest="mode")

    # ── debug subcommand ──
    dbg = sub.add_parser("debug", help="Inspect raw Algolia data")
    dbg.add_argument("command", choices=list(DEBUG_COMMANDS),
                     help="fetch-raw | filter-audit | sale-stats | duplicates | field-explorer")
    dbg.add_argument("--category", "-c", default="mobile-phones",
                     choices=list(CATEGORIES),
                     help="Category to fetch (default: mobile-phones)")
    dbg.add_argument("--all", dest="all_products", action="store_true",
                     help="Fetch ALL products, not just Sale section")
    dbg.add_argument("--limit", "-n", type=int, default=60,
                     help="Max hits to fetch (default: 60)")

    # ── scrape flags ──
    p.add_argument("--category", "-c", nargs="+", metavar="NAME",
                   help="Categories to scrape. Default: all. "
                        f"Available: {', '.join(CATEGORIES)}")
    p.add_argument("--all-products", action="store_true",
                   help="Fetch ALL products, not just Sale section")
    p.add_argument("--discounts-only", action="store_true",
                   help="Only keep products with a confirmed salePrice")
    p.add_argument("--no-dedup-variants", action="store_true",
                   help="Keep all colour variants as separate rows")
    p.add_argument("--min-saving",   type=float, default=0.0,  metavar="GBP")
    p.add_argument("--min-discount", type=float, default=0.0,  metavar="PCT")
    p.add_argument("--min-price",    type=float, default=30.0, metavar="GBP")
    p.add_argument("--output", "-o", default=None, metavar="FILE",
                   help="Output file (.csv or .json). Default: both with timestamp")
    p.add_argument("--discover", action="store_true",
                   help="Re-run category discovery and print results")
    p.add_argument("--discover-prefix", default="Technology", metavar="PREFIX")
    p.add_argument("--list-categories", action="store_true",
                   help="Print configured categories and exit")
    p.add_argument("--use-scrapfly", action="store_true")
    p.add_argument("--api-key", default=None)
    p.add_argument("--save-raw", action="store_true",
                   help="Save raw Algolia JSON to harrods_raw/ for inspection")
    p.add_argument("--raw-dir", default="harrods_raw", metavar="DIR")
    return p


def main():
    args = build_parser().parse_args()

    if args.mode == "debug":
        _run_debug(
            cmd         = args.command,
            category    = args.category,
            all_products= args.all_products,
            limit       = args.limit,
        )
        return

    if args.discover:
        discover_categories(getattr(args, "discover_prefix", "Technology"))
        return

    if args.list_categories:
        print("\n  " + "KEY".ljust(24) + "  HARRODS ALGOLIA FILTER")
        print("  " + "-"*24 + "  " + "-"*50)
        for key, filt in CATEGORIES.items():
            print(f"  {key:<24}  {filt}")
        print()
        return

    scrapfly_key = args.api_key or SCRAPFLY_API_KEY
    if args.use_scrapfly and scrapfly_key == "YOUR_SCRAPFLY_API_KEY":
        sys.exit(
            "ERROR: --use-scrapfly requires a ScrapFly API key.\n"
            "  Option 1: .env file ->  SCRAPFLY_API_KEY=scp-live-xxxx\n"
            "  Option 2: flag      ->  --api-key scp-live-xxxx"
        )

    sale_only      = not args.all_products
    dedup_variants = not args.no_dedup_variants

    bar = "=" * 72
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"\n{bar}")
    print(f"  Harrods UK Scraper v2  —  {now}")
    print(bar)
    cats_label = ", ".join(args.category) if args.category else "ALL"
    print(f"  Categories   : {cats_label}")
    print(f"  Algolia mode : {'Sale section only' if sale_only else 'All products in category'}")
    print(f"  Variant dedup: {'ON — 1 row per model' if dedup_variants else 'OFF — all variants'}")
    print(f"  Min price    : £{args.min_price}  (whitelisted tech: no floor)")
    print(f"  Min saving   : £{args.min_saving}")
    print(f"  Min discount : {args.min_discount}%")
    print(f"  Transport    : {'ScrapFly' if args.use_scrapfly else 'Direct'}")
    print(bar)

    scraper = HarrodsScraper(
        min_price        = args.min_price,
        min_saving       = args.min_saving,
        min_discount_pct = args.min_discount,
        only_discounted  = args.discounts_only,
        sale_only        = sale_only,
        dedup_variants   = dedup_variants,
        use_scrapfly     = args.use_scrapfly,
        scrapfly_key     = scrapfly_key,
        debug            = args.save_raw,
        debug_dir        = args.raw_dir,
    )

    products = scraper.run(args.category)

    products.sort(
        key=lambda x: (
            1 if x["on_sale"]         else 0,
            1 if x["in_sale_section"] else 0,
            x["discount_pct"] or 0,
            x["saving"]       or 0,
            x["current_price"],
        ),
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
        save_csv(products,  f"harrods_deals_{ts}.csv")
        save_json(products, f"harrods_deals_{ts}.json")


if __name__ == "__main__":
    main()