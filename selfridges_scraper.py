#!/usr/bin/env python3
"""
Selfridges UK Deals Hunter  v5
================================
Scrapes sale items from:
  * /GB/en/cat/home-tech/technology/on_sale/
  * /GB/en/cat/home-tech/home/on_sale/
  * /GB/en/cat/home-tech/home/kitchen/on_sale/

FILTERING LOGIC (in priority order):
  1. Blocked brands       → always removed (fashion/luxury homeware)
  2. Accessory keywords   → always removed, applied to ALL brands incl. major tech
  3. Brand-specific price floors:
       - THE TECH BAR     → £100 floor (mixed gadget/accessory reseller)
       - Whitelisted tech → no floor (Apple, Sony, Samsung etc.)
       - Everyone else    → configurable floor (default £30)
  4. on_sale / saving / discount % thresholds from CLI flags

Usage:
    python main.py
    python main.py --category technology
    python main.py --discounts-only --min-discount 20
    python main.py --min-price 50
    python main.py --list-categories
    python main.py --debug
    python main.py --diagnose selfridges_debug/technology_p1.txt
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
    sys.exit("ERROR: run:  pip install requests")


# ── Constants ──────────────────────────────────────────────────────────────────

BASE_URL         = "https://www.selfridges.com"
SCRAPFLY_URL     = "https://api.scrapfly.io/scrape"
REQ_DELAY        = 3.0
PER_PAGE         = 60
SCRAPFLY_API_KEY = os.getenv("SCRAPFLY_API_KEY", "YOUR_SCRAPFLY_API_KEY")

# ── Categories ─────────────────────────────────────────────────────────────────

CATEGORIES = {
    "technology": "/GB/en/cat/home-tech/technology/on_sale/",
    "home":       "/GB/en/cat/home-tech/home/on_sale/",
    "kitchen":    "/GB/en/cat/home-tech/home/kitchen/on_sale/",
}

# ── Brand lists ────────────────────────────────────────────────────────────────

# Major tech brands — skip price floor & on_sale API requirement.
# Still subject to the accessory keyword filter (so Apple USB cable still blocked).
TECH_BRANDS_WHITELIST = {
    "apple", "samsung", "sony", "lg", "bose", "bang & olufsen", "b&o",
    "dyson", "microsoft", "dell", "hp", "lenovo", "asus", "acer", "msi",
    "google", "amazon", "meta", "oculus", "nvidia", "garmin", "fitbit",
    "beats", "jbl", "marshall", "sennheiser", "audio-technica", "shure",
    "harman kardon", "bowers & wilkins", "b&w", "sonos", "devialet",
    "canon", "nikon", "fujifilm", "leica", "gopro", "dji", "insta360",
    "philips", "panasonic", "sharp", "toshiba", "hitachi", "epson",
    "logitech", "razer", "corsair", "steelseries", "turtle beach",
    "nintendo", "playstation", "xbox",
    "kindle", "kobo", "remarkable",
    "ring", "nest", "arlo", "eero", "tp-link", "netgear",
    "roomba", "irobot", "shark", "miele", "de'longhi", "delonghi",
    "nespresso", "sage", "breville", "kitchenaid", "smeg",
    "anker", "belkin", "otterbox",
    "jabra", "plantronics", "poly",
    "western digital", "wd", "seagate", "sandisk",
    "wacom",
}

# "THE TECH BAR" is Selfridges' own mixed gadget/accessory reseller.
# They stock everything from £34 chargers to £1800 power stations.
# We apply a higher price floor (£100) + accessory keyword filter to their items.
# Change TECH_BAR_MIN_PRICE below if you want to adjust.
TECH_BAR_BRANDS = {"the tech bar"}
TECH_BAR_MIN_PRICE = 100.0

# Always blocked — fashion / luxury homeware brands, not deals we want.
BLOCKED_BRANDS = {
    "wedgwood", "villeroy", "alessi", "arthur price",
    "the little white company", "the white company",
    "soho home", "yves delorme", "ralph lauren home",
    "caran dache", "lancome", "business & pleasure",
    "boss", "lacoste", "slip", "w'air",
    "baccarat", "waterford", "royal doulton", "denby",
}

# ── Accessory keyword filter ───────────────────────────────────────────────────
#
# Applied to ALL products including whitelisted brands.
# Two lists:
#   EXACT_ACCESSORY_WORDS  — matched with word boundaries (won't catch substrings)
#   PHRASE_ACCESSORIES     — matched as substring (phrases are specific enough)

EXACT_ACCESSORY_WORDS = {
    # The single most important missing word from v4:
    "charger",          # catches "3-port Charger", "GaN charger", "Apple watch charger"
    # Device enclosures
    "case", "cases", "cover", "covers", "sleeve", "sleeves",
    "pouch", "pouches", "holster",
    # Screen protection
    "protector",
    # Connectivity accessories
    "adapter", "adaptor", "dongle",
    # Hub (catches "USB-C hub", "Type-C hub", "USB hub")
    "hub",
    # Straps / bands
    "strap", "straps",
    # Stylus
    "stylus",
    # Audio accessories
    "eartip", "eartips", "earhook",
    # Watch accessories
    "winder",
    # Decorative / novelty lighting (was in v3, accidentally dropped in v4)
    "lamp",             # catches "floating wooden lamp", "LED Torch lamp", "moon lamp"
    # Small kitchen non-appliances (was in v3, dropped in v4)
    "blender",
    "thermometer", "thermometers",
    # Small tableware
    "coaster", "coasters", "placemat", "placemats",
    "napkin", "napkins", "chopsticks", "colander", "strainer",
    # Soft furnishings
    "duvet", "flannel",
    # Novelty
    "keyring", "badge", "parasol",
}

PHRASE_ACCESSORIES = {
    # ── CABLES ──
    "usb cable", "usb-c cable", "lightning cable", "charging cable",
    "hdmi cable", "thunderbolt cable", "power cable", "aux cable",
    "extension lead",

    # ── CHARGER VARIANTS (phrase form) ──
    # "charger" as exact word covers most cases; these catch the remainder
    "charge station",       # "iPhone charge station"
    "charge mount",         # "wireless car charge mount"
    "car charger",
    "charging series",      # "Modular charging series ..."
    "modular charging",
    "charging pad", "charging dock", "charging stand", "charging station",

    # ── POWER BANKS & BATTERIES ──
    # All three spellings Selfridges uses:
    "power bank",           # "Q.Mag power 5 magnetic wireless battery pack" — actually...
    "powerbank",            # "Satechi Quatro wireless powerbank"
    "power-bank",           # "WST multi power-bank docking station"
    "battery pack",         # "External Battery Pack", "wireless battery pack"
    "docking station",      # "Powerbank docking station", "USB-C Powerbank docking station"
    "scooter battery",      # "S1 Trident Underwater Scooter battery" — spare battery, not device

    # ── HUBS ──
    # "hub" as exact word catches most; these are extra safety
    "usb hub", "usb-c hub", "type-c hub",

    # ── SCREEN PROTECTION ──
    "screen protector", "tempered glass", "privacy film",

    # ── DEVICE CASES (with device type — phrase is safe) ──
    "phone case", "iphone case", "galaxy case",
    "tablet case", "ipad case", "laptop case",
    "airpods case", "earbud case",
    "wallet case", "folio case", "flip case",

    # ── SMALL KITCHEN / COOKING (non-appliances) ──
    "chopping board", "cutting board",
    "bottle opener", "corkscrew",
    "alarm clock",          # "Retro Bamboo alarm clock radio"
    "bbq",                  # "Portable BBQ Smoker" (cooking gear, not tech)
    "smoker",               # same
    "meat thermometer",

    # ── SOFT FURNISHINGS ──
    "bed sheet", "bedsheet", "face cloth", "bath mat", "dressing gown",

    # ── NOVELTY LIGHTING (phrases for edge cases "lamp" misses) ──
    "fairy light", "string light", "moon lamp", "levitating moon",
    "floating lamp", "floating wooden",

    # ── BEAUTY / WELLNESS / MEDICAL ──
    "perfume", "cologne", "serum", "moisturiser", "cleanser",
    "mascara", "foundation", "blush",
    "therapy mask",         # "LED Light therapy Mask"
    "light therapy",        # same
    "pain relief",          # "Dr.Rock Pain relief patch"
    "relief patch", "cast-iron skillset"
    "led therapy",
    "disinfectant",         # "Clean-Jug Homemade Disinfectant Machine"

    # ── STATIONERY ──
    "ballpoint pen", "fountain pen",

    # ── TRAVEL / WATCH ACCESSORIES ──
    "luggage tag",
    "watch strap", "watch band", "watch winder",
    "camera strap",

    # ── GAMING ACCESSORIES (small) ──
    "controller grip", "thumb grip",

    # ── MISC ──
    "card reader",          # "Intelligent Memory Card Reader"
}


def _word_boundary_match(word: str, text: str) -> bool:
    """Match word as a whole word in text (case-insensitive, no substring match)."""
    pattern = r'(?<![a-z0-9])' + re.escape(word) + r'(?![a-z0-9])'
    return bool(re.search(pattern, text, re.IGNORECASE))


def is_accessory(title: str) -> bool:
    """
    Return True if the product title indicates it's an accessory.
    Applied to ALL brands — Apple, Samsung, Sony etc. are not exempt.
    """
    t = title.lower()

    # Phrase check first (substring — phrases are specific enough)
    for phrase in PHRASE_ACCESSORIES:
        if phrase in t:
            return True

    # Word boundary check (prevents "case" → "suitcase", "band" → "brand" etc.)
    for word in EXACT_ACCESSORY_WORDS:
        if _word_boundary_match(word, t):
            return True

    return False


def brand_type(brand: str) -> str:
    """Return 'whitelisted', 'tech_bar', 'blocked', or 'unknown'."""
    b = brand.lower()
    if any(bb in b for bb in BLOCKED_BRANDS):
        return "blocked"
    if any(wb in b for wb in TECH_BRANDS_WHITELIST):
        return "whitelisted"
    if any(tb in b for tb in TECH_BAR_BRANDS):
        return "tech_bar"
    return "unknown"


def is_unwanted(title: str, brand: str, price: float, min_price: float) -> bool:
    """
    Return True if this product should be filtered out.

    Order of checks:
      1. Blocked brand → always remove
      2. Accessory keywords → always remove (applies to all brands)
      3. Brand-specific price floors
    """
    btype = brand_type(brand)

    # 1. Blocked brand
    if btype == "blocked":
        return True

    # 2. Accessory check — no brand is exempt
    if is_accessory(title):
        return True

    # 3. Price floors
    if btype == "whitelisted":
        pass                                    # no floor
    elif btype == "tech_bar":
        if price < TECH_BAR_MIN_PRICE:
            return True                         # THE TECH BAR: £100 floor
    else:
        if price < min_price:
            return True                         # everyone else: configurable

    return False


# ── Next.js RSC extraction ─────────────────────────────────────────────────────

def decode_nextf_chunks(html: str) -> str:
    """
    Selfridges uses Next.js App Router. All product data lives inside:
        <script>self.__next_f.push([1, "...escaped json..."])</script>
    Collect every chunk, decode JS string escaping, and concatenate.
    """
    pattern = re.compile(
        r'self\.__next_f\.push\(\s*\[.*?,"(.*?)"\s*\]\s*\)',
        re.DOTALL
    )
    chunks = []
    for m in pattern.finditer(html):
        raw = m.group(1)
        try:
            decoded = json.loads('"' + raw + '"')
            chunks.append(decoded)
        except (json.JSONDecodeError, ValueError):
            chunks.append(raw)
    return "\n".join(chunks)


def apply_product_patterns(source: str) -> list:
    """Apply product extraction regex patterns. Return list or []."""
    patterns = [
        r'"products"\s*:\s*(\[.*?\])\s*,\s*"region"',
        r'"products"\s*:\s*(\[.*?\])\s*,\s*"(?:region|searchQuery|sortOptions)"',
        r'"products"\s*:\s*(\[.*?\])\s*,\s*"pagination"',
        r'"products"\s*:\s*(\[.*?\])\s*,\s*"(?:categoryId|categories|facets)"',
        r'"products"\s*:\s*(\[.*?\])\s*,\s*"(?:totalCount|total|count)"',
        r'"products"\s*:\s*(\[\{"(?:__typename|productId|name)".*?\}\])',
    ]
    for pattern in patterns:
        m = re.search(pattern, source, re.DOTALL)
        if not m:
            continue
        raw = m.group(1)
        try:
            result = json.loads(raw)
            if result:
                return result
        except json.JSONDecodeError:
            pass
        # Truncation recovery
        for end in range(len(raw) - 1, max(len(raw) - 5000, 0), -1):
            if raw[end] == "}":
                try:
                    result = json.loads(raw[:end + 1] + "]")
                    if result:
                        return result
                except json.JSONDecodeError:
                    continue
    return []


def find_products_in_obj(obj, depth=0) -> list:
    """Recursively search parsed JSON for a products list."""
    if depth > 10:
        return []
    if isinstance(obj, dict):
        if "products" in obj and isinstance(obj["products"], list) and obj["products"]:
            return obj["products"]
        for v in obj.values():
            r = find_products_in_obj(v, depth + 1)
            if r:
                return r
    elif isinstance(obj, list):
        for item in obj:
            r = find_products_in_obj(item, depth + 1)
            if r:
                return r
    return []


def extract_products(html: str) -> list:
    """
    Three-strategy product extraction:
    A) Direct regex on raw text   (true RSC stream)
    B) Decode __next_f chunks     (Next.js App Router HTML — most common)
    C) __NEXT_DATA__ script tag   (older Next.js fallback)
    """
    result = apply_product_patterns(html)
    if result:
        return result

    if "__next_f" in html:
        rsc = decode_nextf_chunks(html)
        if rsc:
            result = apply_product_patterns(rsc)
            if result:
                return result

    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.DOTALL)
    if m:
        try:
            data = json.loads(m.group(1))
            result = find_products_in_obj(data)
            if result:
                return result
        except (json.JSONDecodeError, ValueError):
            pass

    return []


def extract_pagination(html: str) -> int:
    """Extract total product count."""

    def search(source: str) -> int:
        m = re.search(r'"pagination"\s*:\s*\{[^}]*"total"\s*:\s*(\d+)', source)
        if m:
            return int(m.group(1))
        m = re.search(r'"paginationTotal"\s*:\s*(\d+)', source)
        if m:
            return int(m.group(1))
        m = re.search(r'"totalCount"\s*:\s*(\d+)', source)
        if m:
            return int(m.group(1))
        return 0

    total = search(html)
    if total:
        return total
    if "__next_f" in html:
        total = search(decode_nextf_chunks(html))
    return total


# ── Helpers ────────────────────────────────────────────────────────────────────

def build_image_url(raw: str) -> str:
    if not raw:
        return ""
    return "https:" + raw if raw.startswith("//") else raw


def build_product_url(seo_key: str) -> str:
    return BASE_URL + "/GB/en/cat/" + seo_key + "/"


def parse_product(raw: dict, category_name: str) -> Optional[dict]:
    name    = raw.get("name", "").strip()
    brand   = raw.get("brand", "").strip()
    seo_key = raw.get("seoKey", "")
    prod_id = raw.get("productId", "")

    if not name or not prod_id:
        return None

    lowest = raw.get("lowestPrice", [])
    if not lowest:
        return None

    price_data     = lowest[0]
    current_price  = price_data.get("price")
    markdown_price = price_data.get("markdownPrice")
    prev_price     = price_data.get("prevMarkdownPrice")

    if current_price is None:
        return None

    on_sale      = bool(markdown_price and markdown_price > current_price)
    saving       = round(markdown_price - current_price, 2) if on_sale else None
    discount_pct = round((saving / markdown_price) * 100, 1) if (on_sale and markdown_price) else None

    return {
        "category":        category_name,
        "title":           name,
        "brand":           brand,
        "product_id":      prod_id,
        "seo_key":         seo_key,
        "url":             build_product_url(seo_key),
        "current_price":   current_price,
        "previous_price":  markdown_price,
        "original_price":  prev_price,
        "saving":          saving,
        "discount_pct":    discount_pct,
        "currency":        "GBP",
        "on_sale":         on_sale,
        "in_sale_section": True,
        "display_flag":    raw.get("displayFlag"),
        "image_url":       build_image_url(raw.get("defaultImageUrl", "")),
        "alt_image_url":   build_image_url(raw.get("altImageUrl", "")),
    }


# ── Scraper ────────────────────────────────────────────────────────────────────

class SelfridgesScraper:

    def __init__(self,
                 api_key: str,
                 min_price: float        = 30.0,
                 min_saving: float       = 0.0,
                 min_discount_pct: float = 0.0,
                 only_discounted: bool   = False,
                 debug: bool             = False,
                 debug_dir: str          = "selfridges_debug"):

        self.api_key          = api_key
        self.min_price        = min_price
        self.min_saving       = min_saving
        self.min_discount_pct = min_discount_pct
        self.only_discounted  = only_discounted
        self.debug            = debug
        self.debug_dir        = debug_dir

        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "selfridges-deals-hunter/5.0"})

        if self.debug:
            os.makedirs(self.debug_dir, exist_ok=True)

        # Global product ID set — deduplicates ACROSS categories
        self._seen_globally: set = set()

    def _fetch(self, path: str, page: int) -> Optional[str]:
        sep    = "&" if "?" in path else "?"
        target = BASE_URL + path + sep + "pn=" + str(page)

        if self.debug:
            print("    Fetching -> " + target)

        params = {
            "key":                       self.api_key,
            "url":                       target,
            "asp":                       "true",
            "country":                   "gb",
            "render_js":                 "false",
            "retry":                     "true",
            "headers[accept]":           "text/html,application/xhtml+xml,*/*",
            "headers[accept-language]":  "en-GB,en;q=0.9",
        }

        try:
            r = self.session.get(SCRAPFLY_URL, params=params, timeout=120)
            r.raise_for_status()
            sf     = r.json()
            result = sf.get("result", {})
            status = result.get("status_code", 0)
            body   = result.get("content", "") or result.get("body", "")

            if self.debug:
                chunk_count = body.count("self.__next_f.push")
                is_html     = body.strip().startswith("<!DOCTYPE")
                fmt         = "HTML" if is_html else "RSC stream"
                print("    Status: " + str(status) +
                      " | " + str(len(body)) + " chars | " + fmt +
                      " | chunks: " + str(chunk_count))

            if status not in (200, 0):
                print("    ScrapFly HTTP " + str(status) + " — skipping")
                return None

            return body

        except (requests.exceptions.RequestException, json.JSONDecodeError) as exc:
            print("    ScrapFly error: " + str(exc))
            return None

    def _save_debug(self, content: str, cat_name: str, page: int):
        if not self.debug:
            return
        os.makedirs(self.debug_dir, exist_ok=True)
        path = os.path.join(self.debug_dir, cat_name + "_p" + str(page) + ".txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)

    def _passes_filters(self, p: dict) -> bool:
        btype = brand_type(p["brand"])

        # is_unwanted covers: blocked brand, accessory keywords, price floors
        if is_unwanted(p["title"], p["brand"], p["current_price"], self.min_price):
            return False

        # --discounts-only: skip whitelisted brands (Apple etc. omit markdownPrice)
        if self.only_discounted and btype != "whitelisted" and not p["on_sale"]:
            return False

        if self.min_saving > 0 and (p["saving"] or 0) < self.min_saving:
            return False
        if self.min_discount_pct > 0 and (p["discount_pct"] or 0) < self.min_discount_pct:
            return False

        return True

    def fetch_category(self, cat_name: str, path: str) -> list:
        print("\n[->] " + cat_name + "  (" + BASE_URL + path + ")")

        html = self._fetch(path, 1)
        if not html:
            print("    Fetch failed — skipping " + cat_name)
            return []

        self._save_debug(html, cat_name, 1)

        total       = extract_pagination(html)
        page1_prods = extract_products(html)

        if total == 0 and page1_prods:
            total = len(page1_prods)
            print("    Pagination not found — estimated: " + str(total) + "+ products")
        elif total == 0:
            print("    No products or pagination found on page 1.")
            if self.debug:
                debug_path = os.path.join(self.debug_dir, cat_name + "_p1.txt")
                print("    Saved HTML: " + debug_path)
                if "__next_f" in html:
                    rsc = decode_nextf_chunks(html)
                    print("    RSC snippet: " + rsc[:600].replace("\n", " "))
            return []

        total_pages = max(1, -(-total // PER_PAGE))
        print("    " + str(total) + " products total | " + str(total_pages) + " pages")
        print("    Page 1 — " + str(len(page1_prods)) + " raw products")

        all_raw = list(page1_prods)

        for page in range(2, total_pages + 1):
            time.sleep(REQ_DELAY)
            page_html = self._fetch(path, page)
            if not page_html:
                print("    Page " + str(page) + " failed — stopping")
                break
            self._save_debug(page_html, cat_name, page)
            page_prods = extract_products(page_html)
            all_raw.extend(page_prods)
            print("    Page " + str(page) + "/" + str(total_pages) +
                  " — " + str(len(page_prods)) + " raw products")

        print("    Total raw fetched: " + str(len(all_raw)))

        results = []
        kept = skipped = dupes = 0

        for raw in all_raw:
            pid = raw.get("productId", "")

            # Global cross-category dedup
            if pid and pid in self._seen_globally:
                dupes += 1
                continue
            if pid:
                self._seen_globally.add(pid)

            parsed = parse_product(raw, cat_name)
            if parsed is None:
                skipped += 1
                continue

            if self._passes_filters(parsed):
                results.append(parsed)
                kept += 1
            else:
                skipped += 1

        print("    kept=" + str(kept) +
              "  filtered=" + str(skipped) +
              "  dupes=" + str(dupes) +
              "  (dupes = within-page + cross-category)")

        if self.debug and results:
            print("\n    Sample (first 3 kept):")
            for p in results[:3]:
                if p["on_sale"]:
                    sale = ("  was=£" + str(p["previous_price"]) +
                            "  save=£" + str(p["saving"]) +
                            "  " + str(p["discount_pct"]) + "% off")
                else:
                    sale = "  (in sale section — API omits markdown price)"
                print("      * [" + p["brand"] + "] " + p["title"][:60])
                print("        £" + str(p["current_price"]) + sale)

        return results

    def run(self, selected: Optional[list] = None) -> list:
        # Reset global dedup for each run
        self._seen_globally = set()

        if selected:
            cats = {}
            for key in selected:
                if key in CATEGORIES:
                    cats[key] = CATEGORIES[key]
                else:
                    print("WARNING: unknown category '" + key + "' — skipping")
        else:
            cats = dict(CATEGORIES)

        all_products = []
        for name, path in cats.items():
            all_products.extend(self.fetch_category(name, path))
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
    print("  CSV  -> " + path + "  (" + str(len(products)) + " products)")


def save_json(products: list, path: str):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(products, f, indent=2, ensure_ascii=False)
    print("  JSON -> " + path + "  (" + str(len(products)) + " products)")


def print_summary(products: list):
    if not products:
        print("\nNo matching products found.")
        return

    discounted   = [p for p in products if p["on_sale"]]
    no_markup    = [p for p in products if not p["on_sale"]]
    total_saving = sum((p["saving"] or 0) for p in discounted)
    bar          = "=" * 72

    print("\n" + bar)
    print("  SELFRIDGES UK — RESULTS SUMMARY")
    print(bar)
    print("  Total products found         : " + str(len(products)))
    print("  With confirmed markdown price: " + str(len(discounted)))
    print("  In sale section (no API mark): " + str(len(no_markup)) +
          "  (e.g. Apple — real deals, brand withholds price from API)")
    print("  Combined confirmed saving    : £" + "{:,.2f}".format(total_saving))

    if products:
        print("\n  Products by category:")
        by_cat = {}
        for p in products:
            by_cat[p["category"]] = by_cat.get(p["category"], 0) + 1
        for cat, cnt in sorted(by_cat.items(), key=lambda x: -x[1]):
            print("    " + cat.ljust(22) + "  " + str(cnt) + " products")

    if discounted:
        top = sorted(
            discounted,
            key=lambda x: (x["discount_pct"] or 0, x["saving"] or 0),
            reverse=True
        )[:15]

        print("\n  TOP 15 CONFIRMED DEALS BY DISCOUNT %\n")
        print("  " + "%OFF".rjust(6) + "  " + "NOW".rjust(8) + "  " +
              "WAS".rjust(8) + "  " + "SAVE".rjust(7) + "  " +
              "BRAND".ljust(16) + "  TITLE")
        print("  " + "-"*6 + "  " + "-"*8 + "  " + "-"*8 + "  " +
              "-"*7 + "  " + "-"*16 + "  " + "-"*38)
        for p in top:
            pct   = (str(p["discount_pct"]) + "%") if p["discount_pct"] else "-"
            prev  = ("£" + "{:.2f}".format(p["previous_price"])) if p["previous_price"] else "-"
            sav   = ("£" + "{:.2f}".format(p["saving"]))         if p["saving"]         else "-"
            now   = "£" + "{:.2f}".format(p["current_price"])
            brand = str(p["brand"])[:16].ljust(16)
            title = p["title"][:38]
            print("  " + pct.rjust(6) + "  " + now.rjust(8) + "  " +
                  prev.rjust(8) + "  " + sav.rjust(7) + "  " + brand + "  " + title)

    # High-value items where the API withholds markdown price (Apple etc.)
    high_value = [p for p in no_markup if p["current_price"] >= 100]
    if high_value:
        high_value.sort(key=lambda x: x["current_price"], reverse=True)
        print("\n  HIGH-VALUE SALE SECTION ITEMS  (check site for actual % off — API withholds it)\n")
        print("  " + "PRICE".rjust(8) + "  " + "BRAND".ljust(16) + "  TITLE")
        print("  " + "-"*8 + "  " + "-"*16 + "  " + "-"*44)
        for p in high_value[:20]:
            price = "£" + "{:.2f}".format(p["current_price"])
            brand = str(p["brand"])[:16].ljust(16)
            title = p["title"][:44]
            print("  " + price.rjust(8) + "  " + brand + "  " + title)

    print(bar)


# ── Offline diagnose ───────────────────────────────────────────────────────────

def diagnose_file(filepath: str):
    """
    Test extraction + filtering on a saved HTML file — no API calls.
    Shows a per-product verdict: KEEP / ACCESS (accessory) / PRICE / BLOCKED.
    Usage:  python main.py --diagnose selfridges_debug/technology_p1.txt
    """
    if not os.path.exists(filepath):
        print("File not found: " + filepath)
        sys.exit(1)

    print("Reading: " + filepath)
    with open(filepath, "r", encoding="utf-8") as f:
        html = f.read()

    print("File size           : " + "{:,}".format(len(html)) + " chars")
    print("__next_f.push chunks: " + str(html.count("self.__next_f.push")))
    print("__NEXT_DATA__ present: " + str("__NEXT_DATA__" in html))

    raw_products = extract_products(html)
    total        = extract_pagination(html)

    print("\nRaw products found: " + str(len(raw_products)))
    print("Pagination total  : " + str(total))

    if not raw_products:
        print("\nNo products found.")
        if html.count("self.__next_f.push") > 0:
            rsc = decode_nextf_chunks(html)
            print("Decoded RSC snippet (first 1000 chars):")
            print(rsc[:1000].replace("\n", " "))
        return

    # Brand breakdown
    brands = {}
    for p in raw_products:
        b = p.get("brand", "unknown")
        brands[b] = brands.get(b, 0) + 1
    top_brands = sorted(brands.items(), key=lambda x: -x[1])[:15]
    print("\nTop brands on this page:")
    for b, cnt in top_brands:
        btype = brand_type(b)
        print("  " + b.ljust(32) + str(cnt) + "  [" + btype + "]")

    # Per-product verdict
    DEFAULT_FLOOR = 30.0
    print("\nFilter verdicts (first 30 products):")
    print("  " + "BRAND".ljust(18) + "  " + "PRICE".rjust(7) +
          "  VERDICT   TITLE")
    print("  " + "-"*18 + "  " + "-"*7 + "  " + "-"*9 + "  " + "-"*40)

    for raw in raw_products[:30]:
        parsed = parse_product(raw, "diagnose")
        if parsed is None:
            continue
        title  = parsed["title"]
        br     = parsed["brand"]
        price  = parsed["current_price"]
        btype  = brand_type(br)

        if brand_type(br) == "blocked":
            verdict = "BLOCKED  "
        elif is_accessory(title):
            verdict = "ACCESSORY"
        elif btype == "tech_bar" and price < TECH_BAR_MIN_PRICE:
            verdict = "PRICE(TTB)"
        elif btype == "unknown" and price < DEFAULT_FLOOR:
            verdict = "PRICE    "
        else:
            verdict = "KEEP     "

        brand_col = br[:18].ljust(18)
        price_col = ("£" + "{:.2f}".format(price)).rjust(7)
        title_col = title[:40]
        print("  " + brand_col + "  " + price_col + "  " + verdict + "  " + title_col)


# ── CLI ────────────────────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Selfridges UK Deals Hunter v5",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--api-key", default=None,
                   help="ScrapFly API key (overrides SCRAPFLY_API_KEY env var)")
    p.add_argument("--category", "-c", nargs="+", metavar="NAME",
                   help="Categories: technology, home, kitchen")
    p.add_argument("--discounts-only", action="store_true",
                   help="Only show products with a confirmed markdown price. "
                        "Whitelisted brands (Apple, Samsung etc.) are always included "
                        "since their API deliberately omits markdown data.")
    p.add_argument("--min-saving",   type=float, default=0.0,  metavar="GBP")
    p.add_argument("--min-discount", type=float, default=0.0,  metavar="PCT")
    p.add_argument("--min-price",    type=float, default=30.0, metavar="GBP",
                   help="Min price for unknown brands. "
                        "THE TECH BAR uses £" + str(int(TECH_BAR_MIN_PRICE)) + " floor regardless. "
                        "Whitelisted tech brands have no floor.")
    p.add_argument("--output", "-o", default=None, metavar="FILE",
                   help="Output file (.csv or .json). Default: both with timestamp.")
    p.add_argument("--list-categories", action="store_true")
    p.add_argument("--debug", action="store_true",
                   help="Save raw HTML to debug dir and print extra diagnostics")
    p.add_argument("--debug-dir", default="selfridges_debug", metavar="DIR")
    p.add_argument("--diagnose", default=None, metavar="FILE",
                   help="Run filter diagnosis on a saved HTML file and exit")
    return p


def main():
    args = build_parser().parse_args()

    if args.diagnose:
        diagnose_file(args.diagnose)
        return

    if args.list_categories:
        print("\n  " + "KEY".ljust(14) + "  URL")
        print("  " + "-"*14 + "  " + "-"*60)
        for key, path in CATEGORIES.items():
            print("  " + key.ljust(14) + "  " + BASE_URL + path)
        print()
        return

    api_key = args.api_key or SCRAPFLY_API_KEY
    if api_key == "YOUR_SCRAPFLY_API_KEY":
        sys.exit(
            "ERROR: No ScrapFly API key.\n"
            "  Option 1: .env file ->  SCRAPFLY_API_KEY=scp-live-xxxx\n"
            "  Option 2: flag      ->  --api-key scp-live-xxxx"
        )

    bar = "=" * 72
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print("\n" + bar)
    print("  Selfridges UK Deals Hunter v5  —  " + now)
    print(bar)
    cats_label = ", ".join(args.category) if args.category else "ALL"
    print("  Categories   : " + cats_label)
    print("  Min price    : £" + str(args.min_price) +
          "  |  THE TECH BAR floor: £" + str(int(TECH_BAR_MIN_PRICE)) +
          "  |  Whitelisted brands: no floor")
    print("  Min saving   : £" + str(args.min_saving))
    print("  Min discount : " + str(args.min_discount) + "%")
    mode_label = ("confirmed API markdown + all whitelisted brands"
                  if args.discounts_only else "all sale section products")
    print("  Mode         : " + mode_label)
    print("  Accessories  : filtered for ALL brands incl. Apple, Samsung etc.")
    print("  Duplicates   : deduplicated globally across all categories")
    print(bar)

    scraper = SelfridgesScraper(
        api_key          = api_key,
        min_price        = args.min_price,
        min_saving       = args.min_saving,
        min_discount_pct = args.min_discount,
        only_discounted  = args.discounts_only,
        debug            = args.debug,
        debug_dir        = args.debug_dir,
    )

    products = scraper.run(args.category)

    # Sort: confirmed discounts first by %, then high-value sale items by price
    products.sort(
        key=lambda x: (
            1 if x["on_sale"] else 0,
            x["discount_pct"] or 0,
            x["saving"] or 0,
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
        save_csv(products,  "selfridges_deals_" + ts + ".csv")
        save_json(products, "selfridges_deals_" + ts + ".json")


if __name__ == "__main__":
    main()