"""
Hughes.co.uk Deals Hunter
Uses ScrapFly to bypass bot protection and scrapes discounted products
from Hughes.co.uk (Shopware 6, HTML-rendered listings).
"""

import csv
import json
import math
import re
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Optional

import requests
from bs4 import BeautifulSoup

# ─── Configuration ────────────────────────────────────────────────────────────

SCRAPFLY_API_KEY = "scp-live-12e1076d237b4140905f8fd2a0d62873"
SCRAPFLY_URL     = "https://api.scrapfly.io/scrape"

# Top-level categories — broad, no overlap, covers all high-value electronics.
# Format: "label": ("nav_id", "slot_id")
CATEGORIES = {
    "tv_and_entertainment": ("458a7f78b1d64f919b444d88d065673a", "fbb5117fcbcc41a78e5b6346951eb5d3"),
    "small_appliances":     ("f06702fa7b4b4ab5a0b847c366445c9a", "fbb5117fcbcc41a78e5b6346951eb5d3"),
    "kitchen_appliances":   ("0f4d19c552b94de2965028ad749b2275", "019c1e1ff2747084b03641d38bf071bd"),
    "audio":                ("7c0dadb2abea4f1a979369bc5ee17318", "fbb5117fcbcc41a78e5b6346951eb5d3"),
}

# Products per page on Hughes
PAGE_SIZE = 24

# Minimum discount % to keep a product
MIN_DISCOUNT_PCT = 5

# Price thresholds in GBP (None = no limit)
MIN_PRICE = 50
MAX_PRICE = None

# Cap pages per category (None = all pages)
MAX_PAGES = None

# Output
OUTPUT_CSV  = "hughes_deals.csv"
OUTPUT_JSON = "hughes_deals.json"

# ─── Accessory / Low-Value Keyword Filter ─────────────────────────────────────

ACCESSORY_KEYWORDS = [
    # Cables & leads
    "hdmi cable", "hdmi lead", "aerial cable", "scart", "coaxial",
    "audio lead", "audio cable", "phono cable", "optical cable",
    "usb cable", "charging cable", "power cable",
    # Mounts, stands, brackets
    "wall bracket", "tv bracket", "tv stand", "tv mount", "tv arm",
    "speaker stand", "speaker wall mount", "speaker bracket",
    "monitor stand", "laptop stand", "phone stand", "tablet stand",
    "wall mount", "ceiling mount",
    # Remote controls
    "remote control", "universal remote",
    # Power accessories
    "surge protector", "extension lead", "extension cord",
    "plug adapter", "power strip", "usb hub", "usb charger",
    "power bank", "cable tidy", "cable management",
    # Screen accessories
    "screen protector", "screen cleaning", "lens cleaning",
    # Set top boxes / receivers (low value)
    "freesat box", "freeview box", "digital receiver",
    "dtt receiver", "satellite receiver",
    # Cookware & kitchen consumables
    "cookware", "frying pan", "saucepan", "pot set", "casserole",
    "baking tray", "baking sheet", "roasting tin",
    "kitchen knife", "knife block", "chopping board",
    "mixing bowl", "colander", "strainer", "grater",
    # Coffee consumables
    "coffee pod", "coffee capsule", "nespresso pod", "tassimo disc",
    "coffee filter", "coffee bean", "descaler", "water filter",
    "replacement filter", "filter cartridge",
    # Vacuum / floorcare accessories
    "vacuum bag", "hoover bag", "dust bag", "hepa filter",
    "replacement bag", "mop head", "replacement mop", "steam mop pad",
    # Dishwasher / laundry consumables
    "dishwasher tablet", "dishwasher salt", "dishwasher rinse",
    "laundry detergent", "fabric softener", "washing tablet",
    # Cleaning products
    "cleaning spray", "cleaning wipes", "cleaning cloth",
    "cleaning kit", "accessory kit", "screen wipe", "microfibre cloth",
    # Small appliance accessories
    "spare part", "spare bowl", "replacement bowl",
    "juicer attachment", "food processor bowl",
    "iron board", "ironing board cover", "steamer basket",
    "blade replacement",
    # Printer consumables
    "ink cartridge", "toner", "laser toner", "photo paper",
    # Media
    "dvd disc", "blu-ray disc",
    # Lighting
    "light bulb", "led bulb", "smart bulb",
    # Heating accessories
    "radiator cover", "thermostatic head",
    # Gaming accessories
    "controller", "gamepad", "joystick", "gaming chair",
    "gaming desk", "mouse pad", "memory card",
    # Cases & covers
    "carry case", "protective case", "sleeve", "pouch",
    # Batteries
    "aa batteries", "aaa batteries", "rechargeable battery",
    # Adapters
    "adapter", "adaptor", "converter", "splitter",
    # Doorbell accessories
    "doorbell button", "doorbell chime",
]

# Refurbished / graded exclusions
REFURB_KEYWORDS = [
    "refurb", "refurbished", "graded", "open box", "open-box",
    "renewed", "pre-owned", "ex-display", "ex display",
    "clearance grade", "grade a", "grade b", "grade c",
]

# ─── Data model ───────────────────────────────────────────────────────────────

@dataclass
class Product:
    name: str
    sku: str
    url: str
    original_price: float
    sale_price: float
    discount_pct: float
    save_amount: float
    currency: str = "GBP"
    category: str = ""
    brand: str = ""
    image_url: str = ""
    scraped_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

# ─── ScrapFly ─────────────────────────────────────────────────────────────────

def scrapfly_get(url: str, retries: int = 3) -> Optional[str]:
    params = {
        "key":                       SCRAPFLY_API_KEY,
        "url":                       url,
        "asp":                       "true",
        "country":                   "gb",
        "render_js":                 "false",
        "retry":                     "true",
        "headers[accept]":           "text/html,application/xhtml+xml",
        "headers[accept-language]":  "en-GB,en;q=0.9",
        "headers[x-requested-with]": "XMLHttpRequest",
    }
    for attempt in range(1, retries + 1):
        try:
            resp = requests.get(SCRAPFLY_URL, params=params, timeout=30)
            resp.raise_for_status()
            data = resp.json()
            status = data.get("result", {}).get("status_code")
            if status == 200:
                return data["result"]["content"]
            print(f"    [!] ScrapFly HTTP {status} on attempt {attempt}")
        except Exception as e:
            print(f"    [!] Request error on attempt {attempt}: {e}")
        time.sleep(2 ** attempt)
    return None

# ─── Pagination via filter endpoint ───────────────────────────────────────────

def get_total_pages(nav_id: str, slot_id: str) -> int:
    """
    Hughes pagination links only show a small window of nearby pages,
    so we cannot reliably read the total from them.
    Instead we always scrape open-endedly: pages are fetched until
    a page returns zero products, at which point the loop stops.
    """
    return 9999



def parse_price(text: str) -> Optional[float]:
    if not text:
        return None
    cleaned = re.sub(r"[^\d.]", "", text.strip())
    try:
        val = float(cleaned)
        return val if val > 0 else None
    except ValueError:
        return None


def is_accessory(name: str) -> bool:
    n = name.lower()
    return any(kw in n for kw in ACCESSORY_KEYWORDS)


def is_refurb(name: str) -> bool:
    n = name.lower()
    return any(kw in n for kw in REFURB_KEYWORDS)


def parse_products(html: str, category: str) -> list[Product]:
    soup = BeautifulSoup(html, "html.parser")
    products = []

    for card in soup.select("div.card.product-box"):
        try:
            # Name + URL
            link_el = card.select_one("a[href*='/product/']")
            if not link_el:
                continue
            name = link_el.get("title", "").strip() or link_el.get_text(strip=True)
            if not name:
                continue
            href = link_el.get("href", "")
            if not href.startswith("http"):
                href = "https://www.hughes.co.uk" + href

            # Filter: accessories / refurb / out of stock
            if is_accessory(name):
                continue
            if is_refurb(name):
                continue
            if not card.select_one(".stock-available, .pa-stock-available"):
                continue

            # SKU
            reevoo = card.select_one("reevoo-badge[sku]")
            sku = reevoo["sku"] if reevoo else ""
            if not sku:
                pid = card.select_one("input[name='product-id']")
                sku = pid.get("value", "") if pid else ""

            # Prices
            price_el = card.select_one("div.product-price")
            if not price_el:
                continue
            price_text = price_el.find(string=True, recursive=False)
            sale_price = parse_price(price_text) if price_text else None
            if sale_price is None:
                continue

            save_el    = card.select_one("span.list-price-percentage")
            save_amount = parse_price(save_el.get_text() if save_el else "")
            if not save_amount or save_amount <= 0:
                continue

            original_price = round(sale_price + save_amount, 2)
            discount_pct   = round(save_amount / original_price * 100, 1)
            if discount_pct <= 0:
                continue

            # Brand (first text node inside <a class="product-name">)
            brand = ""
            name_link = card.select_one("a.product-name")
            if name_link:
                texts = [t.strip() for t in name_link.strings if t.strip()]
                if len(texts) >= 2:
                    brand = texts[0]

            # Image
            img = card.select_one("img.pa-product-image, img.product-image")
            image_url = (img.get("src") or img.get("data-src", "")) if img else ""

            products.append(Product(
                name=name, sku=sku, url=href,
                original_price=original_price, sale_price=sale_price,
                discount_pct=discount_pct, save_amount=save_amount,
                category=category, brand=brand, image_url=image_url,
            ))

        except Exception as e:
            print(f"    [!] Card error: {e}")

    return products

# ─── Filtering ────────────────────────────────────────────────────────────────

def apply_filters(products: list[Product]) -> list[Product]:
    return [
        p for p in products
        if p.discount_pct >= MIN_DISCOUNT_PCT
        and (MIN_PRICE is None or p.sale_price >= MIN_PRICE)
        and (MAX_PRICE is None or p.sale_price <= MAX_PRICE)
    ]

# ─── Output ───────────────────────────────────────────────────────────────────

def save_csv(products: list[Product], path: str):
    if not products:
        print("No products to save.")
        return
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=asdict(products[0]).keys())
        writer.writeheader()
        writer.writerows(asdict(p) for p in products)
    print(f"Saved {len(products)} rows → {path}")

def save_json(products: list[Product], path: str):
    with open(path, "w", encoding="utf-8") as f:
        json.dump([asdict(p) for p in products], f, indent=2, ensure_ascii=False)
    print(f"Saved {len(products)} items → {path}")

# ─── Main ─────────────────────────────────────────────────────────────────────

def scrape_category(name: str, nav_id: str, slot_id: str) -> list[Product]:
    print(f"\n{'='*60}")
    print(f"Category: {name}")
    print(f"{'='*60}")

    total_pages = get_total_pages(nav_id, slot_id)
    if MAX_PAGES:
        total_pages = min(total_pages, MAX_PAGES)

    all_products = []
    page = 1
    while True:
        url = (
            f"https://www.hughes.co.uk/widgets/cms/navigation/{nav_id}"
            f"?b2bListingView=listing&no-aggregations=1&order=topseller"
            f"&p={page}&slots={slot_id}"
        )
        print(f"  Page {page} ...", end=" ", flush=True)
        html = scrapfly_get(url)
        if not html:
            print("FAILED — stopping.")
            break
        prods = parse_products(html, name)
        print(f"{len(prods)} products")
        if not prods:
            print("  Empty page — all pages scraped.")
            break
        all_products.extend(prods)
        page += 1
        time.sleep(1.2)

    print(f"  Subtotal: {len(all_products)} products from {name}")
    return all_products


def main():
    all_deals = []

    for cat_name, (nav_id, slot_id) in CATEGORIES.items():
        raw      = scrape_category(cat_name, nav_id, slot_id)
        filtered = apply_filters(raw)
        print(f"  Deals after discount filter: {len(filtered)}")
        all_deals.extend(filtered)

    # Deduplicate by SKU/URL in case of category overlap
    seen, unique = set(), []
    for p in all_deals:
        key = p.sku or p.url
        if key not in seen:
            seen.add(key)
            unique.append(p)

    unique.sort(key=lambda p: p.discount_pct, reverse=True)

    print(f"\n{'='*60}")
    print(f"Total unique deals: {len(unique)}")
    print(f"{'='*60}")

    save_csv(unique, OUTPUT_CSV)
    save_json(unique, OUTPUT_JSON)

    print("\nTop 15 deals:")
    for p in unique[:15]:
        print(
            f"  {p.discount_pct:5.1f}% off | "
            f"£{p.sale_price:.2f} (was £{p.original_price:.2f}, save £{p.save_amount:.0f}) | "
            f"{p.name[:55]}"
        )


if __name__ == "__main__":
    main()