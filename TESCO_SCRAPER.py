# !/usr/bin/env python3
"""
Tesco Electronics Deals Hunter
================================
Scrapes discounted HIGH-VALUE electronics from tesco.com via their GraphQL API
(xapi.tesco.com). Calls the API directly — no ScrapFly needed.

KEY FIXES (vs original):
  • Clubcard price is parsed from description string — afterDiscount is the
    SHELF price (= current_price), not the Clubcard price, so comparing them
    always returned False. Now we always regex-parse the £ from description.
  • API offer filter is ENABLED — it's the only reliable way to page through
    deals. Without it we'd need 400+ pages of noise.
  • Marketplace exclusion is OFF by default — the majority of real deals are
    sold by marketplace sellers on this endpoint.

Requirements:
  pip install requests

Usage:
  python tesco_deals_hunter.py
  python tesco_deals_hunter.py --min-saving 10
  python tesco_deals_hunter.py --min-discount 15
  python tesco_deals_hunter.py --min-price 50
  python tesco_deals_hunter.py --category tvs audio computers-tablets
  python tesco_deals_hunter.py --excl-marketplace
  python tesco_deals_hunter.py --list-categories
"""

import argparse
import csv
import json
import re
import time
import sys
from datetime import datetime
from typing import Optional

try:
    import requests
except ImportError:
    sys.exit("Please install requests:  pip install requests")


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

TESCO_API_URL = "https://xapi.tesco.com/"
TESCO_API_KEY = "TvOSZJHlEk0pjniDGQFAc9Q59WGAR4dA"

HEADERS = {
    "Content-Type":    "application/json",
    "x-apikey":        TESCO_API_KEY,
    "origin":          "https://www.tesco.com",
    "referer":         "https://www.tesco.com/groceries/en-GB/shop/electronics-and-gaming/all",
    "accept":          "application/json",
    "accept-language": "en-GB",
    "region":          "UK",
    "language":        "en-GB",
    "dnt":             "1",
    "user-agent":      (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/144.0.0.0 Safari/537.36"
    ),
}

PAGE_SIZE     = 48   # max per page
REQUEST_DELAY = 1.2
MAX_PAGES     = 100


# ---------------------------------------------------------------------------
# Category map  (friendly name → Tesco facet ID)
# ---------------------------------------------------------------------------

CATEGORIES: dict[str, str] = {
    "tvs":               "b;RWxlY3Ryb25pY3MlMjAmJTIwR2FtaW5nJTdDVFZzJTIwJiUyMEhvbWUlMjBDaW5lbWE=",
    "audio":             "b;RWxlY3Ryb25pY3MlMjAmJTIwR2FtaW5nJTdDQXVkaW8=",
    "computers-tablets": "b;RWxlY3Ryb25pY3MlMjAmJTIwR2FtaW5nJTdDQ29tcHV0ZXJzJTIwJiUyMFRhYmxldHM=",
    "phones":            "b;RWxlY3Ryb25pY3MlMjAmJTIwR2FtaW5nJTdDTW9iaWxlJTIwUGhvbmVz",
    "gaming":            "b;RWxlY3Ryb25pY3MlMjAmJTIwR2FtaW5nJTdDR2FtaW5n",
    "cameras":           "b;RWxlY3Ryb25pY3MlMjAmJTIwR2FtaW5nJTdDQ2FtZXJhcyUyMCUyNiUyMENhbWNvcmRlcnM=",
    "smart-home":        "b;RWxlY3Ryb25pY3MlMjAmJTIwR2FtaW5nJTdDU21hcnQlMjBIb21l",
    "electronics":       "b;RWxlY3Ryb25pY3MlMjAmJTIwR2FtaW5n",
}


# ---------------------------------------------------------------------------
# Exclusion filters — keywords and departments
# ---------------------------------------------------------------------------

EXCLUDE_KEYWORDS = {
    # Batteries & power accessories
    "aa batteries", "aaa batteries", "alkaline batteries",
    "rechargeable batteries", "button cell", "battery pack",
    "battery charger", "power bank", "portable charger",
    "surge protector", "extension lead", "extension cord", "power strip",
    "travel adapter", "travel adaptor", "plug adapter", "plug adaptor",
    "usb charger", "charging cable", "charging pad", "charging dock",
    "usb hub", "cable tidy", "cable management",

    # Cables & leads
    "hdmi cable", "hdmi lead",
    "displayport cable", "vga cable", "dvi cable",
    "usb cable", "usb-c cable", "micro usb cable", "lightning cable",
    "optical audio cable", "phono cable", "phono lead",
    "coaxial cable", "aerial cable", "aerial lead",
    "ethernet cable", "network cable",
    "scart cable", "scart lead", "aux cable", "3.5mm cable","furniture", "humidifier"

    # Phone & tablet accessories
    "phone case", "phone cover", "phone holder", "phone mount", "phone wallet",
    "tablet case", "tablet cover", "tablet holder",
    "screen protector", "tempered glass", "screen film", "screen guard",
    "sim card", "popsocket", "pop socket", "selfie stick",
    "mobile case", "mobile cover", "dehumidifier"

    # TV & monitor accessories
    "tv bracket", "tv wall mount", "tv arm",
    "wall bracket", "ceiling mount",
    "monitor arm", "monitor mount", "monitor riser",
    "universal remote", "replacement remote",
    "tv aerial", "tv antenna", "loft aerial",
    "freeview box", "freesat box", "set top box", "set-top box",
    "satellite receiver", "digital receiver", "digibox",

    # Audio accessories
    "headphone stand", "headphone hanger",
    "replacement stylus", "turntable stylus",
    "earbud tips", "ear tips replacement", "ear cushion replacement",

    # Computer accessories
    "mouse mat", "mouse pad", "desk mat",
    "keyboard cover", "keyboard skin",
    "laptop sleeve", "laptop bag", "laptop skin",
    "screen cleaning kit",
    "memory card", "sd card", "microsd card",
    "usb flash drive", "flash drive", "thumb drive",
    "hard drive enclosure", "hdd enclosure", "ssd enclosure",

    # Gaming accessories
    "controller stand", "controller dock",
    "controller charging dock", "controller charging station",
    "racing wheel", "game cartridge", "amiibo",

    # Beauty & hair tools
    "hair straighteners", "hair straightener",
    "curling tongs", "curling wand", "curling iron",
    "hot air brush",
    "beard trimmer", "hair trimmer", "hair clipper",
    "electric shaver", "electric razor", "epilator",
    "ipl hair removal", "hair removal device",
    "facial cleansing brush",
    "nail drill", "manicure set",
    "massage gun", "scalp massager",
    "electric toothbrush", "sonic toothbrush",
    "toothbrush replacement head", "brush head replacement",
    "shaver foil", "shaver head replacement", "trimmer blade replacement",

    # Beauty consumables
    "hair serum", "hair oil", "hair mask",
    "hair dye", "hair colour", "hair bleach",
    "dry shampoo", "shampoo", "conditioner",
    "body lotion", "body wash", "shower gel",
    "face cream", "eye cream", "moisturiser", "moisturizer",
    "foundation", "concealer", "mascara", "lipstick",
    "nail varnish", "nail polish",
    "perfume", "cologne", "aftershave",
    "deodorant", "antiperspirant",

    # Appliance consumables
    "coffee pods", "coffee capsules", "nespresso pods", "nespresso capsules",
    "tassimo discs", "dolce gusto pods",
    "descaling tablet", "descaling solution",
    "water filter cartridge", "filter replacement cartridge",
    "vacuum bags", "hoover bags", "dust bags",
    "hepa filter replacement",
    "dishwasher tablets", "dishwasher salt",
    "washing tablets", "laundry pods",
    "ironing board cover",
    "replacement bowl", "juicer attachment", "blade replacement kit",
    "air fryer liner",
    "baking tray", "baking sheet", "roasting tin",
    "frying pan", "saucepan set", "casserole dish",
    "chopping board", "cutting board", "window and glass cleaner"

    # Printer consumables
    "ink cartridge", "inkjet cartridge", "toner cartridge",
    "laser toner", "printer ink", "drum unit",
    "photo paper", "printer paper", "label tape", "laminating pouches",
    "remanufactured",   # catches all Tesco own-brand ink refills

    # Lighting consumables
    "light bulbs", "led bulbs", "smart bulbs", "energy saving bulbs",
    "lampshade", "light shade",

    # Security accessories
    "doorbell chime", "doorbell button", "door sensor", "window sensor",

    # Small kitchen appliances
    "steam iron", "steam generator iron", "clothes steamer",
    "toaster", "kettle", "sandwich maker", "waffle maker",
    "bread maker", "slow cooker", "rice cooker", "pressure cooker",
    "air fryer", "microwave", "mini oven", "halogen oven",
    "coffee maker", "coffee machine", "espresso machine",
    "food mixer", "stand mixer", "hand mixer", "food processor",
    "blender", "smoothie maker", "juicer",
    "deep fryer", "electric grill", "george foreman",
    "ice cream maker", "yogurt maker", "soup maker",
    "electric blanket", "heated throw",
    "fan heater", "oil heater", "convector heater",
    "electric radiator", "panel heater",
    "dehumidifier",

    # Misc low-value
    "carry case", "storage case", "travel case",
    "gift card", "voucher", "spare part", "adapter ring",
    "moisture absorber",
    "a4 paper",
}

EXCLUDE_DEPARTMENTS = {
    # Power & batteries
    "batteries", "rechargeable batteries", "power accessories",
    # Beauty & grooming
    "beauty & hair tools", "haircare", "hair care",
    "male grooming", "female grooming", "hair colour",
    "skin care", "oral care", "personal care",
    "men's toiletries", "women's toiletries", "toiletries",
    # Phone/tablet/computer accessories
    "mobile phone accessories", "phone accessories",
    "tablet accessories", "computer accessories",
    # AV accessories
    "tv accessories", "gaming accessories",
    "camera accessories", "audio accessories",
    "cables & adapters", "cables & adaptors", "cables",
    # Office consumables
    "printer consumables", "ink & toner",
    "stationery & office supplies",
    # Photography storage
    "photography storage", "photography accessories",
    # Kitchen
    "small kitchen & home appliances", "kitchen & dining",
    # Environmental
    "heaters, coolers & air treatment",
}

MIN_HIGH_VALUE_PRICE = 25.0


def _exclusion_reason(name: str, dept: str, aisle: str, price: float) -> str:
    """Returns non-empty reason string if this product should be excluded."""
    nl = name.lower()
    dl = dept.lower()
    al = aisle.lower()

    for excl in EXCLUDE_DEPARTMENTS:
        if excl in dl:
            return f"dept:{excl}"
    for excl in EXCLUDE_DEPARTMENTS:
        if excl in al:
            return f"aisle:{excl}"
    for kw in EXCLUDE_KEYWORDS:
        if kw in nl:
            return f"kw:{kw}"
    if price < MIN_HIGH_VALUE_PRICE:
        return f"price<{MIN_HIGH_VALUE_PRICE}"
    return ""


def _is_refurb(name: str) -> bool:
    nl = name.lower()
    return any(kw in nl for kw in {
        "refurb", "refurbished", "pre-owned", "pre owned",
        "renewed", "open box", "graded", "grade a", "grade b",
        "ex display", "ex-display",
    })


def _parse_clubcard_price(description: str) -> Optional[float]:
    """
    Extract Clubcard price from description string.

    API structure (confirmed by debug): for CLUBCARD_PRICING promotions,
      - afterDiscount == current shelf price  (NOT the Clubcard price)
      - beforeDiscount == None
      - The actual Clubcard price is ONLY in the description string

    Examples:
      "£19.51 Clubcard Price"              → 19.51
      "£6.00 Save 1/3 Clubcard Price"      → 6.00
      "£10.50 Save 25% Clubcard Price"     → 10.50
      "2 for £7 Clubcard Price"            → None  (multi-buy, skip)
    """
    desc = description or ""
    # Skip multi-buy deals (can't compute per-unit saving)
    if re.search(r"\d+\s+for\s+£", desc, re.IGNORECASE):
        return None
    m = re.search(r"£([\d]+(?:\.[\d]+)?)", desc)
    if m:
        return float(m.group(1))
    return None


# ---------------------------------------------------------------------------
# GraphQL query
# ---------------------------------------------------------------------------

GQL_QUERY = """query GetCategoryProducts($facet: ID, $page: Int = 1, $count: Int, $sortBy: String, $configs: [ConfigArgType], $filterCriteria: [filterCriteria], $appliedFacetArgs: [AppliedFacetArgs]) {
  category(
    page: $page
    count: $count
    configs: $configs
    sortBy: $sortBy
    facet: $facet
    filterCriteria: $filterCriteria
    appliedFacetArgs: $appliedFacetArgs
  ) {
    pageInformation: info {
      totalCount: total
      pageNo: page
      pageSize
      count
      __typename
    }
    results {
      node {
        ... on MPProduct { ...ProductItem __typename }
        ... on FNFProduct { ...ProductItem __typename }
        ... on ProductType { ...ProductItem __typename }
        __typename
      }
      __typename
    }
    __typename
  }
}

fragment ProductItem on ProductInterface {
  typename: __typename
  sellers(type: TOP, limit: 1, offset: 0) { ...Sellers __typename }
  id tpnb tpnc title brandName defaultImageUrl
  superDepartmentName departmentName aisleName shelfName isNew
  reviews { stats { noOfReviews overallRating __typename } __typename }
}

fragment Sellers on ProductSellers {
  __typename
  results {
    id __typename isForSale status
    seller { id name __typename }
    price { price: actual actual __typename }
    promotions {
      id promotionType startDate endDate description
      price { beforeDiscount afterDiscount __typename }
      attributes __typename
    }
  }
}
"""


def _build_payload(facet: str, page: int) -> str:
    """
    Offer filter ENABLED — the reliable way to surface Tesco deals.
    Pagination works correctly with this filter active.
    """
    return json.dumps([{
        "operationName": "GetCategoryProducts",
        "variables": {
            "page":             page,
            "count":            PAGE_SIZE,
            "facet":            facet,
            "configs": [{"featureKey": "dynamic_filter", "params": [{"name": "enable", "value": "true"}]}],
            "filterCriteria":   [{"name": "offer", "values": ["true"]}],
            "appliedFacetArgs": [],
            "sortBy":           "relevance",
        },
        "extensions": {"mfeName": "mfe-plp"},
        "query": GQL_QUERY,
    }])


# ---------------------------------------------------------------------------
# API call
# ---------------------------------------------------------------------------

def _call_api(body: str, retries: int = 3) -> Optional[dict]:
    for attempt in range(1, retries + 1):
        try:
            r = requests.post(TESCO_API_URL, data=body, headers=HEADERS, timeout=30)
            r.raise_for_status()
            data = r.json()
            if isinstance(data, list):
                data = data[0]
            return data
        except requests.exceptions.HTTPError as e:
            print(f"\n    ⚠️  HTTP {e.response.status_code} (attempt {attempt}): {e.response.text[:200]}")
        except Exception as e:
            print(f"\n    ⚠️  Error (attempt {attempt}): {e}")
        time.sleep(2 ** attempt)
    return None


# ---------------------------------------------------------------------------
# Parse one product node
# ---------------------------------------------------------------------------

def _parse(node: dict, cat_name: str) -> Optional[dict]:
    title  = (node.get("title") or "").strip()
    brand  = (node.get("brandName") or "").strip()
    tpnb   = node.get("tpnb", "")
    tpnc   = node.get("tpnc", "")
    dept   = (node.get("departmentName") or "").strip()
    aisle  = (node.get("aisleName") or "").strip()
    shelf  = (node.get("shelfName") or "").strip()
    image  = (node.get("defaultImageUrl") or "").strip()
    is_new = node.get("isNew", False)

    reviews      = node.get("reviews", {}) or {}
    stats        = reviews.get("stats", {}) or {}
    rating       = stats.get("overallRating")
    review_count = stats.get("noOfReviews")

    sellers_data = node.get("sellers", {}) or {}
    results      = sellers_data.get("results", []) or []
    if not results:
        return None

    s             = results[0]
    is_for_sale   = s.get("isForSale", False)
    status        = s.get("status", "")
    seller_info   = s.get("seller") or {}
    seller_name   = seller_info.get("name", "Tesco") if seller_info else "Tesco"
    is_marketplace = bool(seller_info and seller_info.get("name"))

    price_data    = s.get("price") or {}
    current_price = price_data.get("actual")
    if current_price is None:
        return None

    promotions     = s.get("promotions") or []
    original_price = None
    saving         = None
    discount_pct   = None
    on_sale        = False
    is_clubcard    = False
    promo_desc     = ""
    promo_end      = ""

    for promo in promotions:
        attrs       = promo.get("attributes") or []
        promo_price = promo.get("price") or {}
        before      = promo_price.get("beforeDiscount")
        # NOTE: afterDiscount for CLUBCARD_PRICING = shelf price, NOT the CC price
        desc        = promo.get("description", "") or ""
        end         = promo.get("endDate", "") or ""

        if "CLUBCARD_PRICING" in attrs:
            # ── CLUBCARD DEAL ────────────────────────────────────────────
            # afterDiscount == current_price — comparing them is always False.
            # The real Clubcard price lives only in the description string.
            is_clubcard = True
            promo_desc  = desc
            promo_end   = end
            cc_price    = _parse_clubcard_price(desc)
            if cc_price is not None and cc_price < current_price:
                original_price = current_price
                saving         = round(current_price - cc_price, 2)
                discount_pct   = round((saving / current_price) * 100, 1)
                on_sale        = True

        elif before and before > current_price:
            # ── REGULAR PRICE-CUT DEAL ───────────────────────────────────
            original_price = before
            saving         = round(before - current_price, 2)
            discount_pct   = round((saving / before) * 100, 1)
            on_sale        = True
            promo_desc     = desc
            promo_end      = end

    return {
        "category":       cat_name,
        "department":     dept,
        "aisle":          aisle,
        "shelf":          shelf,
        "title":          title,
        "brand":          brand,
        "tpnb":           tpnb,
        "tpnc":           tpnc,
        "url":            f"https://www.tesco.com/groceries/en-GB/products/{tpnb}",
        "current_price":  current_price,
        "original_price": original_price,
        "saving":         saving,
        "discount_pct":   discount_pct,
        "on_sale":        on_sale,
        "is_clubcard":    is_clubcard,
        "promo_desc":     promo_desc,
        "promo_end":      promo_end,
        "in_stock":       is_for_sale and status == "AvailableForSale",
        "status":         status,
        "seller":         seller_name,
        "is_marketplace": is_marketplace,
        "rating":         rating,
        "review_count":   review_count,
        "is_new":         is_new,
        "image_url":      image,
    }


# ---------------------------------------------------------------------------
# Scraper
# ---------------------------------------------------------------------------

class TescoScraper:

    def __init__(
        self,
        min_saving: float       = 0.0,
        min_discount_pct: float = 0.0,
        min_price: float        = MIN_HIGH_VALUE_PRICE,
        only_discounted: bool   = True,
        include_clubcard: bool  = True,
        in_stock_only: bool     = True,
        excl_marketplace: bool  = False,  # most deals are marketplace sellers
    ):
        self.min_saving       = min_saving
        self.min_discount_pct = min_discount_pct
        self.min_price        = min_price
        self.only_discounted  = only_discounted
        self.include_clubcard = include_clubcard
        self.in_stock_only    = in_stock_only
        self.excl_marketplace = excl_marketplace

    def _keep(self, p: dict) -> bool:
        if self.in_stock_only and not p["in_stock"]:
            return False
        if self.excl_marketplace and p["is_marketplace"]:
            return False
        if _exclusion_reason(p["title"], p["department"], p["aisle"], p["current_price"]):
            return False
        if _is_refurb(p["title"]):
            return False
        if (p["current_price"] or 0) < self.min_price:
            return False
        if self.only_discounted:
            if not p["on_sale"] and not (self.include_clubcard and p["is_clubcard"]):
                return False
        if self.min_saving > 0 and (p["saving"] or 0) < self.min_saving:
            return False
        if self.min_discount_pct > 0 and (p["discount_pct"] or 0) < self.min_discount_pct:
            return False
        return True

    def fetch_category(self, cat_name: str, facet: str) -> list[dict]:
        print(f"\n[→] {cat_name}")
        results = []
        page    = 1
        total   = None

        while page <= MAX_PAGES:
            print(f"    page {page}…", end=" ", flush=True)
            body     = _build_payload(facet, page)
            response = _call_api(body)

            if not response:
                print("FAILED — stopping.")
                break

            cat_data  = (response.get("data", {}) or {}).get("category", {}) or {}
            page_info = cat_data.get("pageInformation", {}) or {}

            if total is None:
                total = page_info.get("totalCount", 0)
                print(f"[{total} offer products]", end=" ")

            nodes = cat_data.get("results", []) or []
            if not nodes:
                print("empty — done.")
                break

            kept = 0
            for item in nodes:
                node = item.get("node")
                if not node:
                    continue
                parsed = _parse(node, cat_name)
                if parsed and self._keep(parsed):
                    results.append(parsed)
                    kept += 1

            print(f"→ {len(nodes)} fetched, {kept} kept")

            if len(nodes) < PAGE_SIZE:
                break

            page += 1
            time.sleep(REQUEST_DELAY)

        return results

    def run(self, selected: Optional[list[str]] = None) -> list[dict]:
        if selected:
            cats = {}
            for k in selected:
                if k in CATEGORIES:
                    cats[k] = CATEGORIES[k]
                else:
                    print(f"⚠️  Unknown category '{k}'. Run --list-categories.")
        else:
            cats = CATEGORIES   # all subcategories

        all_products: list[dict] = []
        seen = set()
        for name, facet in cats.items():
            for p in self.fetch_category(name, facet):
                key = p["tpnc"] or p["url"]
                if key not in seen:
                    seen.add(key)
                    all_products.append(p)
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
        print("  Nothing to save.")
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

    on_sale  = [p for p in products if p["on_sale"] and p["discount_pct"]]
    clubcard = [p for p in products if p["is_clubcard"] and not p["on_sale"]]

    bar = "═" * 72
    print(f"\n{bar}")
    print(f"  TESCO DEALS HUNTER — RESULTS")
    print(bar)
    print(f"  Total products   : {len(products)}")
    print(f"  With savings     : {len(on_sale)}")
    print(f"  Clubcard (no £ savings parsed): {len(clubcard)}")

    if on_sale:
        top = sorted(on_sale, key=lambda x: x["discount_pct"] or 0, reverse=True)[:20]
        print(f"\n  TOP 20 DEALS BY DISCOUNT %\n")
        print(f"  {'%OFF':>6}  {'NOW':>8}  {'WAS':>8}  {'SAVE':>6}  {'TYPE':<9}  {'BRAND':<12}  NAME")
        print(f"  {'─'*6}  {'─'*8}  {'─'*8}  {'─'*6}  {'─'*9}  {'─'*12}  {'─'*40}")
        for p in top:
            pct  = f"{p['discount_pct']}%" if p["discount_pct"] else "—"
            was  = f"£{p['original_price']:.2f}" if p["original_price"] else "—"
            now  = f"£{p['current_price']:.2f}"
            sav  = f"£{p['saving']:.2f}" if p["saving"] else "—"
            kind = "Clubcard" if p["is_clubcard"] else "Sale"
            print(
                f"  {pct:>6}  {now:>8}  {was:>8}  {sav:>6}  {kind:<9}  "
                f"{(p['brand'] or '')[:12]:<12}  {p['title'][:40]}"
            )
    print(bar)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    p = argparse.ArgumentParser(
        description="Tesco High-Value Electronics Deals Hunter",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--category", "-c",  nargs="+",  metavar="NAME")
    p.add_argument("--min-saving",      type=float, default=0.0,                  metavar="£")
    p.add_argument("--min-discount",    type=float, default=0.0,                  metavar="PCT")
    p.add_argument("--min-price",       type=float, default=MIN_HIGH_VALUE_PRICE,  metavar="£")
    p.add_argument("--no-clubcard",     action="store_true",
                   help="Exclude Clubcard-only deals")
    p.add_argument("--include-oos",     action="store_true",
                   help="Include out-of-stock products")
    p.add_argument("--excl-marketplace", action="store_true",
                   help="Exclude marketplace seller products (many deals ARE marketplace)")
    p.add_argument("--output", "-o",    default=None,  metavar="FILE")
    p.add_argument("--list-categories", action="store_true")
    args = p.parse_args()

    if args.list_categories:
        print(f"\n  {'NAME':<24}  FACET ID")
        print(f"  {'─'*24}  {'─'*60}")
        for name, facet in CATEGORIES.items():
            print(f"  {name:<24}  {facet}")
        print()
        return

    print(f"\n{'═'*72}")
    print(f"  Tesco Deals Hunter — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'═'*72}")

    scraper = TescoScraper(
        min_saving       = args.min_saving,
        min_discount_pct = args.min_discount,
        min_price        = args.min_price,
        only_discounted  = True,
        include_clubcard = not args.no_clubcard,
        in_stock_only    = not args.include_oos,
        excl_marketplace = args.excl_marketplace,
    )

    products = scraper.run(args.category)
    print_summary(products)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    if args.output:
        if args.output.endswith(".json"):
            save_json(products, args.output)
        else:
            save_csv(products, args.output)
    else:
        save_csv(products,  f"tesco_deals_{ts}.csv")
        save_json(products, f"tesco_deals_{ts}.json")


if __name__ == "__main__":
    main()