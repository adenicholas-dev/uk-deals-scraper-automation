#!/usr/bin/env python3
"""
Amazon.co.uk Deals Scraper  v4  --  ScrapFly Edition
=====================================================
Category-pages only (no Deals page). Calculates discount from RRP vs now price.

Fixes applied:
  - has_next_page() moved before AmazonScraper class (was a forward reference / red squiggly)
  - Duplicate "tumble-dryers" key removed from SOURCES (second silently overwrote first)
  - "tvs-samsung" removed (same node as "tvs", label not in CATEGORY_MAP -> all skipped)
  - "smart-displays" removed (label not in deals_bank CATEGORY_MAP -> all skipped)
  - --mode argument added back (accepted but ignored) for main_runner.py compatibility

Usage:
    python amazon_scraper.py
    python amazon_scraper.py --source tvs laptops smartphones
    python amazon_scraper.py --min-discount 30
    python amazon_scraper.py --list-sources
    python amazon_scraper.py --debug
"""

from __future__ import annotations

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
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3.util.retry import Retry
except ImportError:
    sys.exit("ERROR: pip install requests")

try:
    from bs4 import BeautifulSoup
except ImportError:
    sys.exit("ERROR: pip install beautifulsoup4")

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

SCRAPFLY_URL     = "https://api.scrapfly.io/scrape"
REQ_DELAY        = 2.5
MAX_PAGES        = 10
EARLY_STOP_PAGES = 3
BASE_URL         = "https://www.amazon.co.uk"


# ---------------------------------------------------------------------------
# Sources  (node -> Amazon category node ID, index -> search index)
# Labels must match keys in deals_bank.py CATEGORY_MAP to avoid silent skips
# ---------------------------------------------------------------------------

SOURCES: dict[str, dict] = {
    # ── Electronics ──────────────────────────────────────────────────────────
    "tvs": {
        "node":  "560864",
        "index": "electronics",
        "label": "TVs",
    },
    "home-speakers": {
        "node":  "1338425031",
        "index": "electronics",
        "label": "Home Speakers & Audio",
    },
    "projectors": {
        "node":  "10392531",
        "index": "electronics",
        "label": "Projectors",
    },
    "smartphones": {
        "node":  "203887624031",
        "index": "electronics",
        "label": "Smartphones",
    },
    "action-cameras": {
        "node":  "3077037031",
        "index": "electronics",
        "label": "Action Cameras",
    },
    "digital-cameras": {
        "node":  "560836",
        "index": "electronics",
        "label": "Digital Cameras",
    },
    "smart-home": {
        "node":  "11730849031",
        "index": "electronics",
        "label": "Smart Home",
    },
    "tablets": {
        "node":  "5726578031",
        "index": "electronics",
        "label": "Tablets",
    },
    "smart-speakers": {
        "node":  "11730849031",
        "index": "electronics",
        "label": "Smart Speakers",
    },

    # ── Computing ─────────────────────────────────────────────────────────────
    "laptops": {
        "node":  "429886031",
        "index": "computers",
        "label": "Laptops",
    },
    "gaming-laptops": {
        "node":  "1716576031",
        "index": "computers",
        "label": "Gaming Laptops",
    },
    "monitors": {
        "node":  "428652031",
        "index": "computers",
        "label": "Monitors",
    },
    "gaming-monitors": {
        "node":  "16218990031",
        "index": "computers",
        "label": "Gaming Monitors",
    },
    "desktops": {
        "node":  "21617906031",
        "index": "computers",
        "label": "Desktop Computers",
    },
    "printers": {
        "node":  "428653031",
        "index": "computers",
        "label": "Printers",
    },

    # ── Gaming ────────────────────────────────────────────────────────────────
    "gaming-consoles": {
        "node":  "2961712031",
        "index": "videogames",
        "label": "Gaming Consoles",
    },
    "gaming-headsets": {
        "node":  "2962007031",
        "index": "videogames",
        "label": "Gaming Headsets",
    },

    # ── Appliances ────────────────────────────────────────────────────────────
    "washing-machines": {
        "node":  "11712521",
        "index": "appliances",
        "label": "Washing Machines",
    },
    "tumble-dryers": {
        "node":  "11712531",
        "index": "appliances",
        "label": "Tumble Dryers",
    },
    "washer-dryers": {
        "node":  "11712541",
        "index": "appliances",
        "label": "Washer Dryers",
    },
    "dishwashers": {
        "node":  "11712551",
        "index": "appliances",
        "label": "Dishwashers",
    },
    "fridges": {
        "node":  "13528548031",
        "index": "appliances",
        "label": "Fridges",
    },
    "fridge-freezers": {
        "node":  "10706361",
        "index": "appliances",
        "label": "Fridge Freezers",
    },

    # ── Kitchen ───────────────────────────────────────────────────────────────
    "vacuum-cleaners": {
        "node":  "125698031",
        "index": "kitchen",
        "label": "Vacuum Cleaners",
    },
    "coffee-machines": {
        "node":  "13528598031",
        "index": "kitchen",
        "label": "Coffee Machines",
    },
}


# ---------------------------------------------------------------------------
# Filters
# ---------------------------------------------------------------------------

REFURB_WORDS = {
    "refurbished", "pre-owned", "preowned", "pre-loved", "preloved",
    "renewed", "open-box", "open box", "secondhand", "second-hand",
    "reconditioned", "remanufactured", "certified used",
    "ex-display", "ex display", "like new used",
    "very good - used", "good - used", "acceptable - used",
    "used -", "- used",
}

# Multi-word phrases only -- single words cause false positives on real products
ACCESSORY_KEYWORDS = {
    "hdmi cable", "hdmi lead", "display cable", "displayport cable",
    "usb cable", "usb-c cable", "thunderbolt cable", "ethernet cable",
    "optical cable", "aux cable", "audio cable", "rca cable",
    "extension cable", "power cable", "charging cable", "lightning cable",
    "coaxial cable", "vga cable", "dvi cable", "speaker cable",
    "speaker wire", "xlr cable", "phono lead",
    "hdmi adapter", "usb adapter", "usb hub", "usb splitter",
    "hdmi splitter", "hdmi switch", "display adapter", "vga adapter",
    "thunderbolt adapter", "usb-c adapter", "usb-c hub",
    "docking station", "kvm switch", "signal booster",
    "wifi adapter", "usb to rj45", "ethernet adapter", "usb ethernet",
    "wall mount", "tv bracket", "tv stand", "tv mount",
    "monitor mount", "monitor arm", "monitor stand",
    "laptop stand", "laptop riser", "phone stand", "phone mount",
    "car mount", "selfie stick", "ring light", "tripod head",
    "phone case", "phone cover", "mobile case", "mobile cover",
    "laptop bag", "laptop case", "laptop sleeve", "laptop backpack",
    "tablet case", "ipad case", "ipad cover", "ipad stand",
    "camera bag", "camera case", "lens cap", "lens filter",
    "screen protector", "tempered glass", "privacy screen",
    "carry case", "storage bag", "travel case", "protective case",
    "wireless charger", "car charger", "wall charger", "fast charger",
    "charging pad", "charging dock", "charging stand", "charging station",
    "power bank", "portable charger", "laptop charger",
    "play and charge", "charge kit",
    "wireless mouse", "wired mouse", "gaming mouse", "trackball",
    "wireless keyboard", "mechanical keyboard", "gaming keyboard",
    "keyboard and mouse", "mouse and keyboard",
    "mouse mat", "mouse pad", "mousepad", "desk mat",
    "external hard drive", "external ssd", "portable hard drive",
    "portable ssd", "usb drive", "flash drive", "memory stick",
    "memory card", "sd card", "microsd card", "micro sd card",
    "headphone stand", "headphone amp", "headphone adapter",
    "ear tips", "ear cushion", "ear pad", "earbud tip",
    "replacement ear pad", "headphone case",
    "microphone stand", "mic stand", "pop filter", "shock mount",
    "boom arm", "phono preamp", "turntable cartridge", "turntable needle",
    "tv aerial", "indoor aerial", "outdoor aerial",
    "set top box", "freeview box", "freesat box",
    "tv remote", "universal remote", "media player",
    "streaming stick", "fire tv stick",
    "gaming controller", "wireless controller", "wired controller",
    "controller charger", "headset stand", "console stand",
    "console skin", "controller skin", "ps5 cover", "vr cable",
    "vr strap", "vr grip", "joy-con controller",
    "lens hood", "uv filter", "camera grip", "battery grip",
    "remote shutter", "camera cleaning", "sensor cleaning",
    "washing machine cleaner", "drum cleaner", "descaler",
    "dryer ball", "dryer pedestal", "washer pedestal",
    "lint filter", "drain hose", "inlet hose", "plumbing kit",
    "laundry bag", "coffee pod", "coffee capsule", "descaling kit",
    "filter cartridge", "water filter",
    "vacuum bag", "vacuum filter", "replacement brush",
    "ink cartridge", "toner cartridge", "inkjet cartridge",
    "printer paper", "photo paper", "label tape", "refill ink",
    "ipad keyboard", "tablet keyboard", "folio case",
    "stylus pen", "drawing pen", "sim card",
    "surge protector", "extension lead", "power strip", "multi-plug",
    "rechargeable battery", "battery pack",
    "wireless earbuds", "bluetooth earbuds", "in ear earbuds",
    "bone conduction", "sleep earbuds", "sport earbuds",
    "earbuds sport", "earphones wireless", "wireless earphones",
    "in-ear headphones", "in ear headphones",
    "de-icer spray", "ice remover", "fridge de-icer",
    "smarttag", "smart tag", "bluetooth tracker", "item tracker",
    "cable tidy", "cable management", "cable clip",
    "cleaning kit", "screen cleaner", "lens cloth", "microfibre cloth",
    "care plan", "support plan", "wall bracket", "mount bracket",
    "ice cube tray", "ice mould", "ice tray",
    "dust bag", "descaling tablet",
}

DIGITAL_KEYWORDS = {
    "digital code", "digital download", "game pass", "psn card",
    "ps plus", "xbox live", "xbox game pass", "nintendo eshop",
    "gift card", "prepaid card", "v-bucks", "fc points",
    "steam code", "epic games code", "top-up card",
}


def is_refurbished(title: str) -> bool:
    t = title.lower()
    return any(w in t for w in REFURB_WORDS)


def is_accessory(title: str) -> bool:
    t = title.lower()
    return any(kw in t for kw in ACCESSORY_KEYWORDS)


def is_digital(title: str) -> bool:
    t = title.lower()
    return any(kw in t for kw in DIGITAL_KEYWORDS)


# ---------------------------------------------------------------------------
# URL builder
# ---------------------------------------------------------------------------

def build_search_url(node: str, index: str, page: int = 1) -> str:
    return (
        f"{BASE_URL}/s"
        f"?i={index}"
        f"&rh=n%3A{node}"
        f"&page={page}"
        f"&language=en_GB"
        f"&fs=true"
    )


# ---------------------------------------------------------------------------
# Price / page helpers  (defined before AmazonScraper to avoid forward refs)
# ---------------------------------------------------------------------------

def _parse_price(text: str) -> Optional[float]:
    if not text:
        return None
    cleaned = re.sub(r"[^0-9.]", "", text.replace(",", ""))
    try:
        v = float(cleaned)
        return v if v > 0 else None
    except ValueError:
        return None


def _extract_now_price(card) -> Optional[float]:
    el = card.select_one(".a-price .a-offscreen")
    return _parse_price(el.get_text()) if el else None


def _extract_rrp_price(card) -> Optional[float]:
    # Method 1: "RRP: £X" text scan (most reliable on UK search cards)
    full_text = card.get_text(" ", strip=True)
    match = re.search(r"RRP\s*:?\s*£([\d,]+\.?\d*)", full_text)
    if match:
        try:
            return float(match.group(1).replace(",", ""))
        except ValueError:
            pass
    # Method 2: strikethrough price
    strike = card.select_one(".a-text-strike")
    if strike:
        return _parse_price(strike.get_text())
    # Method 3: second .a-offscreen span
    offscreen = card.select(".a-price .a-offscreen")
    if len(offscreen) >= 2:
        return _parse_price(offscreen[1].get_text())
    return None


def _extract_rating(card) -> Optional[float]:
    star_link = card.select_one("a[aria-label*='out of 5 stars']")
    if star_link:
        m = re.search(r"([\d.]+)\s+out of 5", star_link.get("aria-label", ""))
        if m:
            try:
                return float(m.group(1))
            except ValueError:
                pass
    return None


def _extract_review_count(card) -> int:
    link = card.select_one("a[aria-label*='rating']")
    if link:
        m = re.search(r"([\d,]+)\s+rating", link.get("aria-label", ""))
        if m:
            try:
                return int(m.group(1).replace(",", ""))
            except ValueError:
                pass
    span = card.select_one("span.a-size-base.s-underline-text")
    if span:
        try:
            return int(span.get_text(strip=True).replace(",", ""))
        except ValueError:
            pass
    return 0


def _extract_product_url(card, asin: str) -> str:
    link = (
        card.select_one("[data-cy='title-recipe'] a") or
        card.select_one("h2 a") or
        card.select_one("a.a-link-normal[href*='/dp/']")
    )
    if link:
        href = link.get("href", "")
        dp_match = re.search(r"(/(?:[^/]+/)?dp/[A-Z0-9]{10})", href)
        if dp_match:
            return BASE_URL + dp_match.group(1)
        clean = href.split("?")[0]
        if clean:
            return BASE_URL + clean
    return f"{BASE_URL}/dp/{asin}"


def _is_out_of_stock(card) -> bool:
    text = card.get_text(" ", strip=True).lower()
    return any(s in text for s in [
        "currently unavailable", "out of stock",
        "temporarily out of stock", "unavailable",
    ])


def get_total_pages(html: str, max_pages: int) -> int:
    soup = BeautifulSoup(html, "html.parser")
    nums = []
    for a in soup.select("a.s-pagination-item"):
        label = a.get("aria-label", "")
        m = re.search(r"\d+", label)
        if m:
            nums.append(int(m.group()))
        txt = a.get_text(strip=True)
        if txt.isdigit():
            nums.append(int(txt))
    for span in soup.select("span.s-pagination-item"):
        txt = span.get_text(strip=True)
        if txt.isdigit():
            nums.append(int(txt))
    if nums:
        return min(max(nums), max_pages)
    if soup.select_one("a.s-pagination-next"):
        return max_pages
    return 1


def has_next_page(html: str) -> bool:
    soup     = BeautifulSoup(html, "html.parser")
    next_btn = soup.select_one("a.s-pagination-next")
    if next_btn:
        return "s-pagination-disabled" not in next_btn.get("class", [])
    return False


def is_captcha_page(html: str) -> bool:
    return any(s in html.lower() for s in [
        "type the characters you see",
        "enter the characters you see below",
        "sorry, we just need to make sure you",
        "robot check",
    ])


def has_no_results(html: str) -> bool:
    soup = BeautifulSoup(html, "html.parser")
    if soup.select_one("[data-component-type='s-no-results']"):
        return True
    cards = soup.select('[data-component-type="s-search-result"]')
    if not cards:
        text = soup.get_text().lower()
        if "no results for" in text or "did not match any products" in text:
            return True
    return False


# ---------------------------------------------------------------------------
# Page parser
# ---------------------------------------------------------------------------

def parse_search_page(
    html: str,
    source_label: str,
    scraped_at: str,
    min_discount_pct: float,
    debug: bool = False,
) -> tuple[list[dict], int, int, int]:
    """
    Returns (deals, total_cards, no_rrp_count, filtered_count).
    """
    soup  = BeautifulSoup(html, "html.parser")
    cards = soup.select('[data-component-type="s-search-result"]')

    deals        = []
    no_rrp       = 0
    filtered_out = 0

    for card in cards:
        asin = card.get("data-asin", "").strip()
        if not asin:
            continue

        title_el = card.select_one("h2 span")
        if not title_el:
            continue
        title = title_el.get_text(strip=True)
        if not title:
            continue

        if is_refurbished(title):
            filtered_out += 1
            continue
        if is_digital(title):
            filtered_out += 1
            continue
        if is_accessory(title):
            filtered_out += 1
            continue
        if _is_out_of_stock(card):
            filtered_out += 1
            continue

        now_price = _extract_now_price(card)
        rrp_price = _extract_rrp_price(card)

        if not now_price or now_price <= 0:
            continue

        if not rrp_price or rrp_price <= now_price:
            no_rrp += 1
            if debug:
                price_els  = [p.get_text(" ", strip=True)[:60] for p in card.select(".a-price")]
                pound_spans = [s.get_text(strip=True) for s in card.select("span")
                               if "£" in s.get_text()][:6]
                print(f"\n      [NO-RRP] {title[:55]}")
                print(f"        now_price  : {now_price}")
                print(f"        .a-price   : {price_els}")
                print(f"        £-spans    : {pound_spans}")
            continue

        saving       = round(rrp_price - now_price, 2)
        discount_pct = round((saving / rrp_price) * 100, 1)

        if saving <= 0 or discount_pct < min_discount_pct:
            filtered_out += 1
            continue

        # Sanity: >65% discount almost always means fake/inflated RRP
        if discount_pct > 65:
            filtered_out += 1
            continue

        # Sanity: <£15 is almost certainly an accessory that slipped through
        if now_price < 15:
            filtered_out += 1
            continue

        product_url  = _extract_product_url(card, asin)
        img_el       = card.select_one("img.s-image")
        image_url    = img_el.get("src", "") if img_el else ""
        is_prime     = bool(
            card.select_one(".s-prime") or
            card.select_one("[aria-label='Amazon Prime']") or
            card.select_one("i.a-icon-prime")
        )
        is_sponsored = bool(card.select_one(".s-sponsored-label-info-icon"))

        if debug:
            print(f"\n      [DEAL] {title[:60]}")
            print(f"             now=£{now_price:.2f}  rrp=£{rrp_price:.2f}  ({discount_pct}% off)")

        deals.append({
            "source":       source_label,
            "asin":         asin,
            "title":        title,
            "url":          product_url,
            "image_url":    image_url,
            "now_price":    now_price,
            "rrp_price":    rrp_price,
            "saving":       saving,
            "discount_pct": discount_pct,
            "avg_rating":   _extract_rating(card),
            "review_count": _extract_review_count(card),
            "prime":        is_prime,
            "sponsored":    is_sponsored,
            "currency":     "GBP",
            "scraped_at":   scraped_at,
        })

    return deals, len(cards), no_rrp, filtered_out


# ---------------------------------------------------------------------------
# ScrapFly client
# ---------------------------------------------------------------------------

class ScrapFlyClient:

    def __init__(self, api_key: str, debug: bool = False):
        self.api_key = api_key
        self.debug   = debug
        self.session = requests.Session()
        retry = Retry(
            total            = 3,
            backoff_factor   = 2.5,
            status_forcelist = {500, 502, 503, 504},
            allowed_methods  = {"GET"},
        )
        self.session.mount("https://", HTTPAdapter(max_retries=retry))

    def get_html(self, target_url: str) -> Optional[str]:
        from urllib.parse import quote, urlencode as _ue

        if self.debug:
            print(f"\n      [ScrapFly] GET {target_url}")

        sf_params = _ue({
            "key":       self.api_key,
            "asp":       "true",
            "render_js": "true",
            "country":   "gb",
        })
        sf_url = f"{SCRAPFLY_URL}?{sf_params}&url={quote(target_url, safe='')}"

        try:
            r = self.session.get(sf_url, timeout=90)

            if r.status_code == 429:
                wait = int(r.headers.get("Retry-After", 30))
                print(f"    [429] Rate limited -- waiting {wait}s ...")
                time.sleep(wait)
                return self.get_html(target_url)

            if not r.ok:
                print(f"    [ScrapFly] HTTP {r.status_code}: {r.text[:300]}")
                return None

            result       = r.json().get("result", {})
            inner_status = result.get("status_code", 0)

            if inner_status == 503:
                print("    [ScrapFly] Amazon 503 (block/CAPTCHA) -- skipping page.")
                return None
            if inner_status == 404:
                return None
            if inner_status != 200:
                print(f"    [ScrapFly] Inner HTTP {inner_status} -- skipping.")
                return None

            content = result.get("content", "")
            if not content:
                print("    [ScrapFly] Empty response.")
                return None

            return content

        except (requests.exceptions.RequestException, KeyError) as e:
            print(f"    [ScrapFly] Error: {e}")
            return None


# ---------------------------------------------------------------------------
# Main scraper class
# ---------------------------------------------------------------------------

class AmazonScraper:

    def __init__(
        self,
        scrapfly_key:     str,
        min_price:        float = 0.0,
        min_saving:       float = 0.0,
        min_discount_pct: float = 20.0,
        max_pages:        int   = MAX_PAGES,
        skip_sponsored:   bool  = False,
        debug:            bool  = False,
    ):
        self.min_price        = min_price
        self.min_saving       = min_saving
        self.min_discount_pct = min_discount_pct
        self.max_pages        = max_pages
        self.skip_sponsored   = skip_sponsored
        self.debug            = debug
        self._seen: set[str]  = set()
        self.client           = ScrapFlyClient(api_key=scrapfly_key, debug=debug)

    def _passes_filters(self, p: dict) -> bool:
        if p["now_price"] < self.min_price:
            return False
        if self.min_saving > 0 and p["saving"] < self.min_saving:
            return False
        if self.skip_sponsored and p.get("sponsored"):
            return False
        return True

    def fetch_source(self, key: str, source: dict) -> list[dict]:
        node  = source["node"]
        index = source["index"]
        label = source["label"]

        print(f"\n[->] {label}  (node={node})")

        results                               = []
        kept = dupes = no_rrp_total = filtered_total = 0
        consecutive_empty                     = 0
        total_pages                           = self.max_pages
        scraped_at                            = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        for page_num in range(1, self.max_pages + 1):

            url  = build_search_url(node, index, page_num)
            html = self.client.get_html(url)

            if html is None:
                print(f"    Page {page_num} -- no response, stopping.")
                break
            if is_captcha_page(html):
                print(f"    Page {page_num} -- CAPTCHA detected, stopping.")
                break
            if has_no_results(html):
                print(f"    Page {page_num} -- no results, stopping.")
                break

            if page_num == 1:
                total_pages = get_total_pages(html, self.max_pages)
                print(f"    Pages detected: {total_pages}")

            deals, total_cards, no_rrp, filtered = parse_search_page(
                html, label, scraped_at, self.min_discount_pct, self.debug
            )
            no_rrp_total   += no_rrp
            filtered_total += filtered

            print(
                f"    Page {page_num}/{total_pages} -- "
                f"{total_cards} cards | "
                f"{len(deals)} with discount | "
                f"{no_rrp} no-RRP | "
                f"{filtered} filtered",
                end="",
            )

            page_kept = 0
            for p in deals:
                asin = p["asin"]
                if asin in self._seen:
                    dupes += 1
                    continue
                self._seen.add(asin)

                if self._passes_filters(p):
                    results.append(p)
                    kept      += 1
                    page_kept += 1

            print(f"  ->  {page_kept} kept")

            if page_kept == 0:
                consecutive_empty += 1
                if consecutive_empty >= EARLY_STOP_PAGES:
                    print(f"    [stop] {EARLY_STOP_PAGES} empty pages -- stopping early.")
                    break
            else:
                consecutive_empty = 0

            if not has_next_page(html) or page_num >= total_pages:
                break

            time.sleep(REQ_DELAY)

        print(
            f"    TOTAL: kept={kept}  no-RRP={no_rrp_total}  "
            f"filtered={filtered_total}  dupes={dupes}"
        )
        return results

    def run(self, selected: Optional[list[str]] = None) -> list[dict]:
        self._seen = set()
        sources    = {}
        if selected:
            for k in selected:
                if k in SOURCES:
                    sources[k] = SOURCES[k]
                else:
                    print(f"WARNING: unknown source '{k}'. Run --list-sources to see all.")
        else:
            sources = dict(SOURCES)

        all_products: list[dict] = []
        for key, src in sources.items():
            all_products.extend(self.fetch_source(key, src))
            time.sleep(REQ_DELAY)
        return all_products


# ---------------------------------------------------------------------------
# Output helpers
# ---------------------------------------------------------------------------

def save_csv(products: list[dict], path: str) -> None:
    if not products:
        print("  No products to save.")
        return
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(products[0].keys()))
        writer.writeheader()
        writer.writerows(products)
    print(f"  CSV  -> {path}  ({len(products)} products)")


def save_json(products: list[dict], path: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(products, f, indent=2, ensure_ascii=False)
    print(f"  JSON -> {path}  ({len(products)} products)")


def print_summary(products: list[dict]) -> None:
    if not products:
        print("\nNo deals found.")
        return

    total_saved = sum(p["saving"] for p in products)
    avg_disc    = sum(p["discount_pct"] for p in products) / len(products)
    prime_count = sum(1 for p in products if p.get("prime"))

    bar = "=" * 78
    print(f"\n{bar}")
    print(f"  AMAZON.CO.UK -- DEALS SUMMARY  ({avg_disc:.1f}% avg discount)")
    print(bar)
    print(f"  Total confirmed deals       : {len(products)}")
    print(f"  Prime-eligible              : {prime_count}")
    print(f"  Average discount            : {avg_disc:.1f}%")
    print(f"  Combined saving vs RRP      : £{total_saved:,.2f}")

    by_source: dict[str, int] = {}
    for p in products:
        by_source[p["source"]] = by_source.get(p["source"], 0) + 1
    print("\n  By category:")
    for src, cnt in sorted(by_source.items(), key=lambda x: -x[1]):
        print(f"    {src:<42}  {cnt:>4}")

    pcts = [p["discount_pct"] for p in products]
    print("\n  Discount breakdown:")
    for lo, hi in [(20, 30), (30, 40), (40, 50), (50, 65)]:
        cnt = sum(1 for p in pcts if lo <= p < hi)
        if cnt:
            print(f"    {lo}-{hi}%: {cnt}")

    top = sorted(products, key=lambda x: (x["discount_pct"], x["saving"]), reverse=True)[:20]
    if top:
        print(f"\n  TOP {len(top)} DEALS\n")
        print(f"  {'%OFF':>5}  {'RRP':>8}  {'NOW':>8}  {'SAVE':>7}  {'PRIME':<5}  TITLE")
        print(f"  {'-'*5}  {'-'*8}  {'-'*8}  {'-'*7}  {'-'*5}  {'-'*40}")
        for p in top:
            print(
                f"  {str(p['discount_pct']) + '%':>5}  "
                f"£{p['rrp_price']:>6.2f}  "
                f"£{p['now_price']:>6.2f}  "
                f"£{p['saving']:>5.2f}  "
                f"{'✓' if p.get('prime') else ' ':<5}  "
                f"{p['title'][:40]}"
            )
    print(bar)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser(description="Amazon.co.uk Deals Scraper v4 (ScrapFly)")
    ap.add_argument("--scrapfly-key",   "-k", default=os.environ.get("SCRAPFLY_KEY", ""))
    ap.add_argument("--source",         "-s", nargs="+", metavar="KEY")
    ap.add_argument("--min-price",            type=float, default=0.0)
    ap.add_argument("--min-saving",           type=float, default=0.0)
    ap.add_argument("--min-discount",         type=float, default=20.0,
                    help="Min discount %% vs RRP (default: 20)")
    ap.add_argument("--max-pages",            type=int,   default=MAX_PAGES)
    ap.add_argument("--skip-sponsored",       action="store_true")
    ap.add_argument("--output",         "-o", default=None)
    ap.add_argument("--format",         "-f", choices=["csv", "json", "both"], default="both")
    ap.add_argument("--list-sources",         action="store_true")
    ap.add_argument("--debug",                action="store_true")
    # --mode is accepted for main_runner.py compatibility but ignored --
    # this scraper always uses category pages only (no deals page)
    ap.add_argument("--mode", choices=["deals", "categories", "both"],
                    default="categories",
                    help="Accepted for compatibility only -- always runs category pages")
    args = ap.parse_args()

    if args.list_sources:
        print(f"\n  {'KEY':<25}  {'NODE':<16}  {'INDEX':<12}  LABEL")
        print(f"  {'-'*25}  {'-'*16}  {'-'*12}  {'-'*30}")
        for k, s in SOURCES.items():
            print(f"  {k:<25}  {s['node']:<16}  {s['index']:<12}  {s['label']}")
        print()
        return

    if not args.scrapfly_key:
        sys.exit(
            "ERROR: ScrapFly API key required.\n"
            "  Set SCRAPFLY_KEY env var or pass --scrapfly-key"
        )

    bar = "=" * 78
    print(f"\n{bar}")
    print(f"  Amazon.co.uk Deals Scraper  v4 (ScrapFly)")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(bar)
    print(f"  Sources        : {', '.join(args.source) if args.source else 'ALL (' + str(len(SOURCES)) + ' categories)'}")
    print(f"  Min price      : £{args.min_price:.2f}")
    print(f"  Min saving     : £{args.min_saving:.2f}")
    print(f"  Min discount   : {args.min_discount:.1f}%  (vs RRP)")
    print(f"  Max pages      : {args.max_pages}")
    print(f"  Skip sponsored : {args.skip_sponsored}")
    print(f"  Filters        : refurbished [on]  accessories [on]  digital [on]  OOS [on]")
    print(f"  ScrapFly key   : {args.scrapfly_key[:16]}...")
    print(bar)

    scraper = AmazonScraper(
        scrapfly_key     = args.scrapfly_key,
        min_price        = args.min_price,
        min_saving       = args.min_saving,
        min_discount_pct = args.min_discount,
        max_pages        = args.max_pages,
        skip_sponsored   = args.skip_sponsored,
        debug            = args.debug,
    )

    products = scraper.run(args.source)
    products.sort(key=lambda x: (x["discount_pct"], x["saving"]), reverse=True)

    print_summary(products)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    print()
    if args.output:
        if args.output.endswith(".json"):
            save_json(products, args.output)
        else:
            save_csv(products, args.output)
    else:
        fmt = args.format
        if fmt in ("csv",  "both"):
            save_csv(products,  f"amazon_deals_{ts}.csv")
        if fmt in ("json", "both"):
            save_json(products, f"amazon_deals_{ts}.json")

    print(f"\n  Done. {len(products)} confirmed deal(s) saved.\n")


if __name__ == "__main__":
    main()