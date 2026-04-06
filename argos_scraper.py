#!/usr/bin/env python3
"""
Argos UK Deals Hunter  v5  —  ScrapFly Edition
===============================================
Same logic as v4 but uses ScrapFly for bot bypass instead of raw requests.
ScrapFly handles CAPTCHAs, fingerprinting, and proxy rotation automatically.

Usage:
    python argos_scraper.py
    python argos_scraper.py --source televisions laptops
    python argos_scraper.py --min-discount 10
    python argos_scraper.py --confirmed-only
    python argos_scraper.py --list-sources
    python argos_scraper.py --debug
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
from pathlib import Path
from typing import Optional

# ── Load .env ──────────────────────────────────────────────────────────────────
_env_path = Path(__file__).parent / ".env"
if _env_path.exists():
    with open(_env_path) as _f:
        for _line in _f:
            _line = _line.strip()
            if _line and not _line.startswith("#") and "=" in _line:
                _k, _, _v = _line.partition("=")
                os.environ.setdefault(_k.strip(), _v.strip())

# ── Dependency checks ──────────────────────────────────────────────────────────
try:
    import requests
except ImportError:
    sys.exit("ERROR: pip install requests")

try:
    from bs4 import BeautifulSoup
except ImportError:
    sys.exit("ERROR: pip install beautifulsoup4")

# ── ScrapFly ───────────────────────────────────────────────────────────────────
SCRAPFLY_KEY = os.environ.get("SCRAPFLY_KEY", "")
SCRAPFLY_URL = "https://api.scrapfly.io/scrape"

if not SCRAPFLY_KEY:
    sys.exit(
        "ERROR: ScrapFly API key required.\n"
        "  Set SCRAPFLY_KEY in your .env file."
    )

# ── Constants ──────────────────────────────────────────────────────────────────
BASE_URL         = "https://www.argos.co.uk"
REQ_DELAY        = 1.5    # delay between pages (ScrapFly handles rate limiting)
MAX_PAGES        = 15
EARLY_STOP_PAGES = 3

# ── Sources ────────────────────────────────────────────────────────────────────
SOURCES: dict[str, dict] = {
    "top-100-deals": {
        "url_template": BASE_URL + "/list/shop-top-100-deals/opt/page:{page}/",
        "label":        "Top 100 Deals",
    },
    "televisions": {
        "url_template": BASE_URL + "/browse/technology/televisions-and-accessories/televisions/c:30106/opt/page:{page}/",
        "label": "Televisions",
    },
    "laptops": {
        "url_template": BASE_URL + "/browse/technology/laptops-and-pcs/laptops/c:30049/opt/page:{page}/",
        "label": "Laptops",
    },
    "tablets": {
        "url_template": BASE_URL + "/browse/technology/tablets-and-ipad/c:29960/opt/page:{page}/",
        "label": "Tablets",
    },
    "mobile-phones": {
        "url_template": BASE_URL + "/browse/technology/mobile-phones-and-accessories/sim-free-phones/c:30147/opt/page:{page}/",
        "label": "Mobile Phones (SIM-Free)",
    },
    "fridges-freezers": {
        "url_template": BASE_URL + "/list/shop-all-fridges-and-freezers/opt/page:{page}/",
        "label": "Fridges & Freezers",
    },
    "laundry": {
        "url_template": BASE_URL + "/list/shop-all-laundry/opt/page:{page}/",
        "label": "Laundry Appliances",
    },
    "gaming-consoles": {
        "url_template": BASE_URL + "/browse/technology/gaming/games-consoles/c:30162/opt/page:{page}/",
        "label": "Gaming Consoles",
    },
    "headphones": {
        "url_template": BASE_URL + "/browse/technology/audio/headphones/c:29659/opt/page:{page}/",
        "label": "Headphones",
    },
    "smart-home": {
        "url_template": BASE_URL + "/browse/technology/smart-home/c:30200/opt/page:{page}/",
        "label": "Smart Home",
    },
    "vacuums": {
        "url_template": BASE_URL + "/browse/appliances/vacuum-cleaners/c:10052/opt/page:{page}/",
        "label": "Vacuum Cleaners",
    },
    "gaming-monitors": {
        "url_template": BASE_URL + "/browse/technology/gaming/gaming-monitors/c:30323/opt/page:{page}/",
        "label": "Gaming Monitors",
    },
    "desktop-computers": {
        "url_template": BASE_URL + "/browse/technology/laptops-and-pcs/desktop-pcs/c:30053/opt/page:{page}/",
        "label": "Desktop Computers",
    },

    # ── Toys ─────────────────────────────────────────────────────────────────
    # URLs verified from live argos.co.uk search results (Feb 2026)
    "toys": {
        "url_template": BASE_URL + "/browse/toys/c:30299/opt/page:{page}/",
        "label": "Toys",
    },
    "lego": {
        "url_template": BASE_URL + "/browse/toys/lego/c:30379/opt/page:{page}/",
        "label": "Toys",
    },
    "board-games": {
        "url_template": BASE_URL + "/browse/toys/family-games/board-games/c:30423/opt/page:{page}/",
        "label": "Games & Puzzles",
    },
}

# ── Refurb filter ──────────────────────────────────────────────────────────────
REFURB_WORDS = {
    "refurbished", "pre-owned", "preowned", "pre-loved", "preloved",
    "renewed", "open-box", "open box", "secondhand", "second-hand",
    "reconditioned", "remanufactured", "certified used",
}

def is_refurbished(title: str) -> bool:
    t = title.lower()
    return any(w in t for w in REFURB_WORDS)


# ── Price / badge parsers ──────────────────────────────────────────────────────
def parse_price(text: str) -> Optional[float]:
    if not text:
        return None
    cleaned = re.sub(r'(?i)\b(now|was|save|only|from)\b', "",
                     text.replace(",", "").replace("£", ""))
    m = re.search(r'\d+\.?\d*', cleaned)
    if m:
        try:
            return float(m.group())
        except ValueError:
            pass
    return None


def _pct_from_text(text: str) -> Optional[int]:
    if not text:
        return None
    m = re.search(r'(\d{1,2})pcred', text, re.IGNORECASE)
    if m:
        pct = int(m.group(1))
        if 1 <= pct <= 90:
            return pct
    m = re.search(r'(\d{1,2})\s*%\s*off', text, re.IGNORECASE)
    if m:
        pct = int(m.group(1))
        if 1 <= pct <= 90:
            return pct
    m = re.search(r'\b(\d{1,2})\s*%', text, re.IGNORECASE)
    if m:
        pct = int(m.group(1))
        if 1 <= pct <= 75:
            return pct
    return None


def _extract_badge_pct(card: BeautifulSoup) -> Optional[int]:
    for img in card.find_all("img"):
        combined = " ".join(filter(None, [img.get("alt", ""), img.get("src", "")]))
        pct = _pct_from_text(combined)
        if pct:
            return pct
    for source in card.find_all("source"):
        pct = _pct_from_text(source.get("srcset", "") or "")
        if pct:
            return pct
    title_link = card.find(attrs={"data-test": "component-product-card-title-link"})
    if title_link:
        pct = _pct_from_text(title_link.get("aria-label", "") or "")
        if pct:
            return pct
    return None


def _extract_saving_from_text(special_offer: str, current_price: float):
    if not special_offer:
        return None, None, None
    txt          = special_offer
    was_price    = None
    saving       = None
    discount_pct = None

    m = re.search(r'\bwas\s+£([\d,]+\.?\d*)', txt, re.IGNORECASE)
    if m:
        try:
            was_price = float(m.group(1).replace(",", ""))
        except ValueError:
            pass

    m = re.search(r'save\s+£([\d,]+\.?\d*)', txt, re.IGNORECASE)
    if not m:
        m = re.search(r'£([\d,]+\.?\d*)\s+off', txt, re.IGNORECASE)
    if m:
        try:
            saving = float(m.group(1).replace(",", ""))
        except ValueError:
            pass

    if saving and was_price is None:
        was_price = round(current_price + saving, 2)
    if was_price and saving is None and was_price > current_price:
        saving = round(was_price - current_price, 2)
    if was_price and was_price <= current_price:
        was_price = None
        saving    = None
    if was_price and saving:
        discount_pct = round((saving / was_price) * 100, 1)
    else:
        pct = _pct_from_text(txt)
        if pct:
            discount_pct = pct
            if was_price is None:
                was_price = round(current_price / (1 - pct / 100), 2)
            if saving is None and was_price:
                saving = round(was_price - current_price, 2)
    return was_price, saving, discount_pct


def _detect_free_delivery(card: BeautifulSoup) -> bool:
    if card.find(attrs={"data-test": "component-product-card-freeDelivery"}):
        return True
    title_link = card.find(attrs={"data-test": "component-product-card-title-link"})
    if title_link:
        if re.search(r'free\s+delivery', title_link.get("aria-label", ""), re.IGNORECASE):
            return True
    for img in card.find_all("img"):
        combined = " ".join(filter(None, [img.get("alt", ""), img.get("src", "")]))
        if re.search(r'free.?del', combined, re.IGNORECASE):
            return True
    if card.find(string=re.compile(r'free\s+delivery', re.IGNORECASE)):
        return True
    return False


def _find_text(card: BeautifulSoup, selectors: list[dict]) -> str:
    for sel in selectors:
        el = card.find(**sel)
        if el:
            return el.get_text(strip=True)
    return ""


def _product_id(card: BeautifulSoup) -> str:
    pid = card.get("data-product-id", "").strip()
    if pid:
        return pid
    for a in card.find_all("a", href=re.compile(r'/product/(\d+)/')):
        m = re.search(r'/product/(\d+)/', a["href"])
        if m:
            return m.group(1)
    return ""


def get_total_pages(soup: BeautifulSoup, max_pages: int = MAX_PAGES) -> int:
    pag = soup.find(attrs={"data-test": "pagination"})
    if pag:
        nums = re.findall(r'\b(\d+)\b', pag.get_text())
        if nums:
            return min(int(max(nums, key=int)), max_pages)
    m = re.search(r'[Pp]age\s+\d+\s+of\s+(\d+)', soup.get_text())
    if m:
        return min(int(m.group(1)), max_pages)
    highest = 1
    for a in soup.find_all("a", href=re.compile(r'page:(\d+)')):
        for n in re.findall(r'page:(\d+)', a["href"]):
            highest = max(highest, int(n))
    return min(highest, max_pages)


# ── ScrapFly fetch ─────────────────────────────────────────────────────────────
def scrapfly_get(url: str, debug: bool = False) -> Optional[BeautifulSoup]:
    """Fetch a URL via ScrapFly with bot bypass enabled."""
    params = {
        "key":        SCRAPFLY_KEY,
        "url":        url,
        "asp":        "true",          # anti-scraping protection bypass
        "render_js":  "false",         # Argos is server-side rendered — no JS needed
        "country":    "gb",            # UK proxy
        "retry":      "true",
    }
    try:
        r = requests.get(SCRAPFLY_URL, params=params, timeout=60)
        if not r.ok:
            if debug:
                print(f"    [ScrapFly] HTTP {r.status_code}: {r.text[:200]}")
            return None

        data    = r.json()
        result  = data.get("result", {})
        status  = result.get("status_code", 0)
        content = result.get("content", "")

        if status == 200 and content:
            return BeautifulSoup(content, "html.parser")

        if debug:
            reason = result.get("status", "unknown")
            print(f"    [ScrapFly] Page status {status} — {reason}")
        return None

    except Exception as e:
        if debug:
            print(f"    [ScrapFly] Error: {e}")
        return None


# ── Card parser ────────────────────────────────────────────────────────────────
def parse_card(card: BeautifulSoup, source_label: str, debug: bool = False) -> Optional[dict]:
    product_id = _product_id(card)
    if not product_id:
        return None

    url = f"{BASE_URL}/product/{product_id}/"

    title = _find_text(card, [
        {"attrs": {"data-test": "component-product-card-title"}},
        {"attrs": {"data-test": "product-title"}},
        {"name": "h2"},
        {"name": "h3"},
    ])
    if not title or is_refurbished(title):
        return None

    price_text    = _find_text(card, [
        {"attrs": {"data-test": "component-product-card-price"}},
        {"attrs": {"data-test": "product-price"}},
    ])
    current_price = parse_price(price_text)
    if current_price is None:
        return None

    # Was price
    was_price = None
    prev_el   = card.find(attrs={"data-test": "component-product-card-wasPrice"})
    if prev_el:
        was_price = parse_price(prev_el.get_text(strip=True))

    if was_price is None:
        pc_el = card.find(attrs={"data-test": "component-product-card-priceContainer"})
        if pc_el:
            m = re.search(r'[Ww]as\s*£?([\d,]+\.?\d*)', pc_el.get_text(strip=True))
            if m:
                try:
                    c = float(m.group(1).replace(",", ""))
                    if c > current_price:
                        was_price = c
                except ValueError:
                    pass

    if was_price is None:
        for tag in card.find_all(["s", "del", "strike"]):
            p = parse_price(tag.get_text(strip=True))
            if p and p > current_price:
                was_price = p
                break

    # Confirmed saving
    confirmed_saving = None
    saving_el = card.find(attrs={"data-test": "component-product-card-savingTextContainer"})
    if saving_el:
        m = re.search(r'[Ss]ave\s+£([\d,]+\.?\d*)', saving_el.get_text(strip=True))
        if m:
            try:
                sv = float(m.group(1).replace(",", ""))
                if sv > 0:
                    confirmed_saving = sv
                    if was_price is None:
                        was_price = round(current_price + sv, 2)
            except ValueError:
                pass

    # Badge
    badge_pct = _extract_badge_pct(card)

    # Special offer text
    special_offer = _find_text(card, [
        {"attrs": {"data-test": "special-offer"}},
        {"attrs": {"data-test": "component-product-card-offer"}},
        {"attrs": {"class": re.compile(r'special.?offer', re.I)}},
    ])

    # Skip full price items
    if was_price is None and badge_pct is None and not special_offer and confirmed_saving is None:
        return None

    # Resolve discount
    saving       = None
    discount_pct = None
    checkout_price = None
    promo_code   = None
    deal_confidence = "unverified"
    deal_type    = "unknown"

    if was_price and was_price > current_price:
        saving          = confirmed_saving if confirmed_saving else round(was_price - current_price, 2)
        discount_pct    = round((saving / was_price) * 100, 1)
        checkout_price  = current_price
        deal_confidence = "confirmed"
        deal_type       = "markdown"

    elif confirmed_saving:
        saving          = confirmed_saving
        was_price       = round(current_price + confirmed_saving, 2)
        discount_pct    = round((saving / was_price) * 100, 1)
        checkout_price  = current_price
        deal_confidence = "confirmed"
        deal_type       = "markdown"

    elif badge_pct:
        checkout_price  = round(current_price * (1 - badge_pct / 100), 2)
        saving          = round(current_price - checkout_price, 2)
        discount_pct    = float(badge_pct)
        was_price       = current_price
        promo_code      = f"RED{badge_pct}"
        deal_confidence = "estimated"
        deal_type       = "promo-code"

    if deal_confidence == "unverified":
        wp, sv, dp = _extract_saving_from_text(special_offer, current_price)
        if wp or sv or dp:
            was_price       = wp
            saving          = sv
            discount_pct    = dp
            checkout_price  = current_price
            deal_confidence = "estimated"
            deal_type       = "markdown"

    # Image — try wrapper first, fall back to any img in card
    image_url  = None
    skip_words = ("VALUE_", "free_del", "badge", "pcred", "icon", "logo", "svg")

    def _get_best_src(img_tag):
        """Extract best src from an img tag, checking all src attributes."""
        for attr in ("src", "data-src", "data-lazy-src", "data-srcset"):
            val = img_tag.get(attr, "") or ""
            # srcset may contain multiple URLs — take the first one
            val = val.split(",")[0].split(" ")[0].strip()
            if val and not any(w.lower() in val.lower() for w in skip_words):
                return val
        return ""

    search_areas = []
    wrapper = card.find(attrs={"data-test": "component-product-card-imageWrapper"})
    if wrapper:
        search_areas.append(wrapper)
    search_areas.append(card)  # fallback: whole card

    for area in search_areas:
        for img in area.find_all("img"):
            src = _get_best_src(img)
            if src:
                # Fix relative URLs
                if src.startswith("/"):
                    src = "https://www.argos.co.uk" + src
                image_url = src
                break
        if image_url:
            break

    # Free delivery
    free_delivery = _detect_free_delivery(card)

    return {
        "source":          source_label,
        "title":           title,
        "url":             url,
        "image_url":       image_url,
        "now_price":       current_price,
        "was_price":       was_price,
        "saving":          saving,
        "discount_pct":    discount_pct,
        "checkout_price":  checkout_price,
        "promo_code":      promo_code,
        "deal_type":       deal_type,
        "deal_confidence": deal_confidence,
        "special_offer":   special_offer,
        "free_delivery":   free_delivery,
        "currency":        "GBP",
        "scraped_at":      datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


# ── Scraper ────────────────────────────────────────────────────────────────────
class ArgosScraper:

    def __init__(self, min_price=0.0, min_saving=0.0, min_discount_pct=0.0,
                 max_pages=MAX_PAGES, confirmed_only=False, debug=False):
        self.min_price        = min_price
        self.min_saving       = min_saving
        self.min_discount_pct = min_discount_pct
        self.max_pages        = max_pages
        self.confirmed_only   = confirmed_only
        self.debug            = debug
        self._seen: set[str]  = set()

    def _passes_filters(self, p: dict) -> bool:
        if p.get("deal_type") == "promo-code":
            return False
        if p["now_price"] < self.min_price:
            return False
        if self.min_saving > 0 and (p["saving"] or 0) < self.min_saving:
            return False
        if self.min_discount_pct > 0 and (p["discount_pct"] or 0) < self.min_discount_pct:
            return False
        if self.confirmed_only and p["deal_confidence"] == "unverified":
            return False
        return True

    def fetch_source(self, key: str, source: dict) -> list[dict]:
        label  = source["label"]
        print(f"\n[->] {label}")

        results           = []
        kept = full_price = filtered = dupes = 0
        total_pages       = None
        consecutive_empty = 0

        for page in range(1, self.max_pages + 1):
            url  = source["url_template"].format(page=page)
            soup = scrapfly_get(url, self.debug)

            if soup is None:
                print(f"    Page {page} — fetch failed, stopping.")
                break

            if total_pages is None:
                total_pages = get_total_pages(soup, self.max_pages)
                print(f"    Total pages detected: ≤{total_pages}")

            cards = soup.find_all(attrs={"data-test": "component-product-card"})
            if not cards:
                cards = soup.find_all(attrs={"data-product-id": True})

            if not cards:
                print(f"    Page {page} — 0 cards found, stopping.")
                if self.debug:
                    print(f"    HTML snippet: {soup.get_text()[:400].replace(chr(10),' ')}")
                break

            print(f"    Page {page}/{total_pages} — {len(cards)} cards", end="")

            page_new = 0
            for card in cards:
                pid = _product_id(card)
                if pid in self._seen:
                    dupes += 1
                    continue
                if pid:
                    self._seen.add(pid)

                parsed = parse_card(card, label, self.debug)
                if parsed is None:
                    full_price += 1
                    continue

                if self._passes_filters(parsed):
                    results.append(parsed)
                    kept     += 1
                    page_new += 1
                else:
                    filtered += 1

            print(f"  →  {page_new} deal(s)")

            if page_new == 0:
                consecutive_empty += 1
                if consecutive_empty >= EARLY_STOP_PAGES:
                    print(f"    {EARLY_STOP_PAGES} empty pages — stopping early.")
                    break
            else:
                consecutive_empty = 0

            if page >= (total_pages or 1):
                break

            time.sleep(REQ_DELAY)

        print(f"    TOTAL: kept={kept}  full-price={full_price}  filtered={filtered}  dupes={dupes}")
        return results

    def run(self, selected=None) -> list[dict]:
        self._seen = set()
        sources    = {}
        if selected:
            for k in selected:
                if k in SOURCES:
                    sources[k] = SOURCES[k]
                else:
                    print(f"WARNING: unknown source '{k}'. Available: {', '.join(SOURCES)}")
        else:
            sources = dict(SOURCES)

        all_products = []
        for key, src in sources.items():
            all_products.extend(self.fetch_source(key, src))
            time.sleep(REQ_DELAY)
        return all_products


# ── Output ─────────────────────────────────────────────────────────────────────
def save_csv(products, path):
    if not products:
        print("  No products to save.")
        return
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(products[0].keys()))
        writer.writeheader()
        writer.writerows(products)
    print(f"  CSV  → {path}  ({len(products)} products)")


def save_json(products, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(products, f, indent=2, ensure_ascii=False)
    print(f"  JSON → {path}  ({len(products)} products)")


def print_summary(products):
    if not products:
        print("\nNo deals found.")
        return
    confirmed = [p for p in products if p["deal_confidence"] == "confirmed"]
    estimated = [p for p in products if p["deal_confidence"] == "estimated"]
    bar = "=" * 68
    print(f"\n{bar}")
    print("  ARGOS UK — DEALS SUMMARY")
    print(bar)
    print(f"  Total deals        : {len(products)}")
    print(f"  ✅ Confirmed        : {len(confirmed)}")
    print(f"  🔶 Estimated        : {len(estimated)}")
    total_saved = sum(p["saving"] for p in products if p.get("saving"))
    print(f"  💰 Combined saving  : £{total_saved:,.2f}")

    by_source: dict[str, int] = {}
    for p in products:
        by_source[p["source"]] = by_source.get(p["source"], 0) + 1
    print("\n  By source:")
    for src, cnt in sorted(by_source.items(), key=lambda x: -x[1]):
        print(f"    {src:<38}  {cnt:>4}")

    top = sorted([p for p in products if p["discount_pct"]],
                 key=lambda x: (x["discount_pct"], x["saving"] or 0), reverse=True)[:15]
    if top:
        print(f"\n  TOP {len(top)} DEALS\n")
        print(f"  {'%OFF':>5}  {'NOW':>8}  {'WAS':>8}  {'SAVE':>7}  TITLE")
        print(f"  {'-'*5}  {'-'*8}  {'-'*8}  {'-'*7}  {'-'*36}")
        for p in top:
            print(f"  {p['discount_pct']:>4}%  "
                  f"£{p['now_price']:>7.2f}  "
                  f"£{(p['was_price'] or 0):>7.2f}  "
                  f"£{(p['saving'] or 0):>6.2f}  "
                  f"{p['title'][:40]}")
    print(bar)


# ── CLI ────────────────────────────────────────────────────────────────────────
def main():
    ap = argparse.ArgumentParser(description="Argos UK Deals Scraper v5 (ScrapFly)")
    ap.add_argument("--source",        "-s", nargs="+", metavar="KEY")
    ap.add_argument("--min-price",           type=float, default=0.0)
    ap.add_argument("--min-saving",          type=float, default=0.0)
    ap.add_argument("--min-discount",        type=float, default=0.0)
    ap.add_argument("--confirmed-only",      action="store_true")
    ap.add_argument("--enrich-unverified",   action="store_true",
                    help="(Legacy flag — no-op in v5, kept for compatibility)")
    ap.add_argument("--max-pages",           type=int,   default=MAX_PAGES)
    ap.add_argument("--format",        "-f", choices=["csv", "json", "both"], default="both")
    ap.add_argument("--output",        "-o", default=None)
    ap.add_argument("--list-sources",        action="store_true")
    ap.add_argument("--debug",               action="store_true")
    args = ap.parse_args()

    if args.list_sources:
        print(f"\n  {'KEY':<28}  LABEL")
        for k, s in SOURCES.items():
            print(f"  {k:<28}  {s['label']}")
        print()
        return

    bar = "=" * 68
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"\n{bar}")
    print(f"  Argos UK Deals Scraper v5 (ScrapFly)  —  {now}")
    print(bar)
    print(f"  Sources       : {', '.join(args.source) if args.source else 'ALL'}")
    print(f"  Min discount  : {args.min_discount:.1f}%")
    print(f"  ScrapFly key  : {SCRAPFLY_KEY[:12]}...")
    print(bar)

    scraper  = ArgosScraper(
        min_price        = args.min_price,
        min_saving       = args.min_saving,
        min_discount_pct = args.min_discount,
        max_pages        = args.max_pages,
        confirmed_only   = args.confirmed_only,
        debug            = args.debug,
    )

    products = scraper.run(args.source)
    products.sort(key=lambda x: (x["discount_pct"] or 0, x["saving"] or 0), reverse=True)
    print_summary(products)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    print()
    if args.output:
        if args.output.endswith(".json"):
            save_json(products, args.output)
        else:
            save_csv(products, args.output)
    else:
        if args.format in ("csv", "both"):
            save_csv(products,  f"argos_deals_{ts}.csv")
        if args.format in ("json", "both"):
            save_json(products, f"argos_deals_{ts}.json")

    print(f"\n  Done. {len(products)} deal(s) saved.\n")


if __name__ == "__main__":
    main()