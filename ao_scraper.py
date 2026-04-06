#!/usr/bin/env python3
"""
AO.com UK Deals Scraper  v3  --  ScrapFly Edition
==================================================
Uses ScrapFly to bypass Cloudflare protection on ao.com.

Set your ScrapFly API key via:
    export SCRAPFLY_KEY=scp-live-xxxxxxxxxxxx
  OR pass it on the CLI:
    python ao_scraper.py --scrapfly-key scp-live-xxxxxxxxxxxx

Usage:
    python ao_scraper.py
    python ao_scraper.py --source televisions laptops
    python ao_scraper.py --min-discount 10
    python ao_scraper.py --list-sources
    python ao_scraper.py --debug
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
import time
from datetime import datetime
from typing import Optional
from urllib.parse import urlparse, urlunparse, parse_qs

try:
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3.util.retry import Retry
except ImportError:
    sys.exit("ERROR: pip install requests")

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # dotenv optional - can also set env vars manually


# -- Constants -----------------------------------------------------------------

API_URL          = "https://ao.com/api/lister"
SCRAPFLY_URL     = "https://api.scrapfly.io/scrape"
PAGE_SIZE        = 60
REQ_DELAY        = 1.5   # ScrapFly handles rate limiting on their end,
                          # but a small delay avoids hammering your quota
MAX_PAGES        = 20
EARLY_STOP_PAGES = 3


# -- Sources -------------------------------------------------------------------

SOURCES: dict[str, dict] = {
    "televisions": {
        "furl":  "/l/tvs/1/107-108/",
        "label": "Televisions",
    },
    "headphones": {
        "furl":  "/l/headphones/1/107-164-178/",
        "label": "Headphones",
    },
    "audio": {
        "furl":  "/l/audio/1/107-164/",
        "label": "Audio",
    },
    "laptops": {
        "furl":  "/l/laptops/1/250-251/",
        "label": "Laptops",
    },
    "desktops": {
        "furl":  "/l/desktops/1/250-253/",
        "label": "Desktops",
    },
    "gaming-laptops": {
        "furl":  "/l/laptops-gaming/1-150/250-251/",
        "label": "Gaming Laptops",
    },
    "gaming-desktops": {
        "furl":  "/l/desktops-gaming_pc/1-166/250-253/",
        "label": "Gaming Desktops",
    },
    "gaming-monitors": {
        "furl":  "/l/gaming_monitors/1/250-257-766/",
        "label": "Gaming Monitors",
    },
    "gaming-headsets": {
        "furl":  "/l/gaming_accessories-gaming_headset/1-222/107-290-292/",
        "label": "Gaming Headsets",
    },
    "tablets": {
        "furl":  "/l/tablets/1/250-252/",
        "label": "Tablets",
    },
    "computer-monitors": {
        "furl":  "/l/computer_monitors/1/250-257/",
        "label": "Computer Monitors",
    },
    "projectors": {
        "furl":  "/l/projectors/1/107-109-343/",
        "label": "Projectors",
    },
    "mobile-phones": {
        "furl":  "/l/mobile_phones/1/304-305/",
        "label": "Mobile Phones",
    },
    "security-cameras": {
        "furl":  "/l/smart_home_security_cameras/1/295-300-327/",
        "label": "Security Cameras",
    },
    "gaming": {
        "furl":  "/l/gaming/1/107-290/",
        "label": "Gaming",
    },
    "tumble-dryers": {
        "furl":  "/l/tumble_dryers/1/17/",
        "label": "Tumble Dryers",
    },
    "integrated-washer-dryers": {
        "furl":  "/l/washer_dryers-built_in/1-9/2/",
        "label": "Integrated Washer Dryers",
    },
    "integrated-washing-machines": {
        "furl":  "/l/washing_machines-built_in/1-9/1/",
        "label": "Integrated Washing Machines",
    },
}


# -- Refurbished filter --------------------------------------------------------

REFURB_WORDS = {
    "refurbished", "pre-owned", "preowned", "pre-loved", "preloved",
    "renewed", "open-box", "open box", "secondhand", "second-hand",
    "reconditioned", "remanufactured", "certified used",
    "ex-display", "ex display", "graded", "grade a", "grade b",
    "like new", "very good condition", "good condition",
}

def is_refurbished(title: str) -> bool:
    t = title.lower()
    return any(w in t for w in REFURB_WORDS)


# -- Accessories filter --------------------------------------------------------

ACCESSORY_KEYWORDS = {
    "hdmi cable", "hdmi lead", "display cable", "displayport cable",
    "usb cable", "usb-c cable", "thunderbolt cable", "ethernet cable",
    "optical cable", "aux cable", "audio cable", "rca cable",
    "extension cable", "power cable", "charging cable", "lightning cable",
    "coaxial cable", "scart cable", "vga cable", "dvi cable",
    "speaker cable", "speaker wire", "xlr cable", "phono lead",
    "hdmi adapter", "usb adapter", "usb hub", "usb splitter",
    "hdmi splitter", "hdmi switch", "display adapter", "vga adapter",
    "thunderbolt adapter", "usb-c adapter", "usb-c hub",
    "docking station", "port replicator", "kvm switch",
    "signal booster", "signal amplifier", "aerial booster",
    "wall mount", "tv bracket", "tv stand", "tv mount",
    "monitor mount", "monitor arm", "monitor stand",
    "tv screen protector", "tv aerial", "indoor aerial", "outdoor aerial",
    "set top box", "freeview box", "freesat box", "satellite box",
    "tv remote", "universal remote", "remote control",
    "media player", "streaming stick", "streaming device",
    "chromecast", "fire stick", "fire tv stick", "roku",
    "tv feet", "tv leg", "tv plinth",
    "laptop bag", "laptop case", "laptop sleeve", "laptop backpack",
    "laptop stand", "laptop riser", "laptop cooling", "cooling pad",
    "cooling fan", "laptop skin", "laptop cover",
    "wireless mouse", "wired mouse", "gaming mouse", "trackball",
    "wireless keyboard", "mechanical keyboard", "gaming keyboard",
    "keyboard and mouse", "mouse and keyboard",
    "mouse mat", "mouse pad", "mousepad", "desk mat",
    "webcam", "web cam", "capture card",
    "external hard drive", "external ssd", "portable hard drive",
    "portable ssd", "usb drive", "flash drive", "memory stick",
    "memory card", "sd card", "microsd", "micro sd",
    "power bank", "portable charger", "laptop charger",
    "power supply unit", "ups battery", "uninterruptible",
    "ram upgrade", "memory upgrade", "ssd upgrade",
    "phone case", "phone cover", "mobile case", "mobile cover",
    "phone stand", "phone holder", "phone mount", "car mount",
    "phone wallet", "flip case", "back cover", "bumper case",
    "tempered glass", "glass protector", "screen protector",
    "wireless charger", "car charger", "wall charger", "fast charger",
    "charging pad", "charging dock", "charging stand",
    "selfie stick", "ring light", "sim card", "sim tray",
    "controller", "gamepad", "joystick", "steering wheel",
    "flight stick", "arcade stick", "fight stick",
    "controller charger", "headset stand", "controller stand",
    "console stand", "console skin", "console cover",
    "ps5 cover", "ps4 cover", "xbox skin", "nintendo skin",
    "vr cable", "vr strap", "vr grip",
    "banana plug", "phono plug", "jack adapter",
    "headphone adapter", "headphone splitter",
    "replacement ear pad", "ear pad", "ear cushion", "earbud tip",
    "headphone case", "headphone stand",
    "headphone amp", "phono preamp",
    "turntable cartridge", "turntable needle",
    "microphone stand", "mic stand", "pop filter",
    "shock mount", "boom arm",
    "tablet case", "tablet cover", "tablet stand", "tablet holder",
    "ipad case", "ipad cover", "ipad stand",
    "tablet keyboard", "ipad keyboard", "folio case",
    "apple pencil", "stylus pen", "drawing pen",
    "washing machine cleaner", "drum cleaner", "descaler",
    "tumble dryer ball", "dryer ball",
    "dryer pedestal", "washer pedestal",
    "lint filter", "drain hose", "inlet hose",
    "installation kit", "fitting kit", "plumbing kit",
    "laundry bag",
    "surge protector", "extension lead", "power strip", "multi-plug",
    "rechargeable battery",
    "cleaning kit", "screen cleaner", "lens cloth", "microfibre cloth",
    "cable tidy", "cable management", "cable clip",
    "wall bracket", "mount bracket",
    "carry case", "storage bag", "travel case", "protective case",
    "care plan", "support plan",
    # Gaming accessories slipping through
    "gaming stand", "disc drive", "gaming case", "portal case",
    "charging station", "charging dock", "play and charge",
    "vr2 sense", "dualsense edge", "ps portal",
    "wheel pack", "joy-con 2", "joy-con2",
}

# Categories AO assigns to games/software -- filtered out entirely
GAME_CATEGORIES = {"games", "game"}

# Digital code / subscription keywords -- not physical products
DIGITAL_KEYWORDS = {
    "- digital code", "digital code -", "digital code",
    "- digital", "points -", "fc points", "v-bucks",
    "membership – digital", "membership - digital",
    "game pass", "psn card", "ps plus", "xbox live",
    "gift card", "prepaid card", "top-up",
}

def is_digital(title: str) -> bool:
    """Filter out digital codes, subscriptions, in-game currency."""
    t = title.lower()
    return any(kw in t for kw in DIGITAL_KEYWORDS)

def is_game(product: dict) -> bool:
    """Filter out video games -- AO categorises them as 'Games'."""
    cat = (product.get("Category") or "").strip().lower()
    if cat in GAME_CATEGORIES:
        return True
    # Belt-and-braces: catch by title suffix patterns like "for PS5"
    title = (product.get("Title") or "").lower()
    game_suffixes = (
        " for ps5", " for ps4", " for xbox series", " for xbox one",
        " for nintendo switch", " for switch 2", " for pc",
    )
    return any(title.endswith(s) or f"{s} " in title for s in game_suffixes)

def is_accessory(title: str) -> bool:
    t = title.lower()
    return any(kw in t for kw in ACCESSORY_KEYWORDS)


# -- Out-of-stock check --------------------------------------------------------

def is_in_stock(product: dict) -> bool:
    """
    Only exclude genuinely unavailable products.
    We deliberately do NOT check CanBeAddedToBasket -- AO sets this to False
    for delivery-booking items, click & collect, and other in-stock products
    with alternate purchase flows, causing massive false-positive OOS filtering.
    """
    buy = product.get("BuyButtonModel") or {}
    if buy.get("IsDiscontinued") is True:
        return False
    if product.get("State") != "LiveProduct":
        return False
    return True


# -- Deal detection ------------------------------------------------------------

def _detect_clearance(product: dict) -> bool:
    promotions = product.get("Promotions", {}) or {}
    for promo in promotions.get("AdvertisablePromotions", []) or []:
        if (promo.get("AltText") or "").strip() == "CostReduction":
            return True
    return False

def _detect_free_delivery(product: dict) -> bool:
    pod = product.get("PricePodViewModel", {}) or {}
    return (pod.get("IndicativeDeliveryPrice") or 0) == 0


# -- Product parser ------------------------------------------------------------

def parse_product(product: dict, source_label: str) -> Optional[dict]:
    title = (product.get("Title") or "").strip()
    if not title:
        return None
    if not is_in_stock(product):
        return None
    if is_refurbished(title):
        return None
    if is_game(product):
        return None
    if is_digital(title):
        return None
    if is_accessory(title):
        return None

    code      = product.get("Code", "")
    brand     = product.get("Brand", "")
    colour    = product.get("Colour", "")
    category  = product.get("Category", source_label)
    full_url  = product.get("FullProductUrl") or ("https://ao.com" + product.get("ProductUrl", ""))
    img       = product.get("Image", "")
    image_url = ("https:" + img) if img.startswith("//") else img

    avg_rating   = product.get("RatingValue")
    review_count = product.get("ReviewCount", 0)

    pod          = product.get("PricePodViewModel", {}) or {}
    now_price    = float(pod.get("NowPrice") or product.get("Price") or 0)
    was_price    = float(pod.get("WasPrice") or 0)
    rrp          = float(pod.get("RetailPriceIncVat") or 0)
    was_now_save = float(pod.get("WasNowPriceSavings") or 0)
    rrp_saving   = float(pod.get("RetailPriceSavings") or 0)
    member_price = float(pod.get("MemberPrice") or 0)

    deal_type    = None
    saving       = None
    discount_pct = None

    if was_price > 0 and was_price > now_price and saving is None:
        # Priority 1: explicit was/now markdown
        saving       = round(was_price - now_price, 2)
        discount_pct = round((saving / was_price) * 100, 1)
        if saving >= 1.0:
            deal_type = "markdown"

    if deal_type is None and _detect_clearance(product):
        # Priority 2: clearance badge
        deal_type = "clearance"
        if was_price > 0 and was_price > now_price:
            saving       = round(was_price - now_price, 2)
            discount_pct = round((saving / was_price) * 100, 1)
        elif rrp > now_price and rrp_saving > 0:
            was_price    = rrp
            saving       = round(rrp_saving, 2)
            discount_pct = round((saving / was_price) * 100, 1)

    if deal_type is None and rrp > 0 and rrp > now_price and rrp_saving > 0:
        # Priority 3: "Save £X  RRP £Y" -- very common on AO.
        # e.g. iPhone 16 at £639, Save £60, RRP £699.
        # WasPrice is empty; discount is purely against manufacturers RRP.
        deal_type    = "rrp_discount"
        was_price    = rrp
        saving       = round(rrp_saving, 2)
        discount_pct = round((saving / rrp) * 100, 1)

    if deal_type is None and member_price > 0 and member_price < now_price:
        # Priority 4: AO member exclusive price -- the ONLY deal on this product.
        # Common in Gaming where full-price items have no public discount but
        # AO members get a reduced price. We report the member saving vs now_price.
        deal_type    = "member_deal"
        was_price    = now_price          # public price is the "was" reference
        now_price    = member_price       # member price is the effective price
        saving       = round(was_price - member_price, 2)
        discount_pct = round((saving / was_price) * 100, 1)

    if deal_type is None or not saving or saving <= 0:
        return None

    return {
        "source":          source_label,
        "title":           title,
        "brand":           brand,
        "colour":          colour,
        "product_code":    code,
        "category":        category,
        "url":             full_url,
        "image_url":       image_url,
        "now_price":       now_price,
        "was_price":       was_price,
        "saving":          saving,
        "discount_pct":    discount_pct,
        "member_price":    member_price if member_price else None,
        "deal_type":       deal_type,
        "deal_confidence": "confirmed",
        "free_delivery":   _detect_free_delivery(product),
        "avg_rating":      avg_rating,
        "review_count":    review_count,
        "currency":        "GBP",
        "scraped_at":      datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


# -- Pagination ----------------------------------------------------------------

def _build_ao_target_url(base_furl: str, page_offset: int) -> str:
    """
    Build the full AO lister URL with furl+pagesize+page correctly encoded.

    AO only respects pagesize/page when they are INSIDE the furl value, not as
    separate top-level params. So we need:
      ao.com/api/lister?furl=%2Fl%2Ftvs%2F1%2F107-108%2F%3Fpagesize%3D60%26page%3D60

    The furl value (including its own query string) is URL-encoded so that the
    outer URL stays valid -- no nested bare "?" that would cause a ScrapFly 422.
    """
    from urllib.parse import quote, urlencode as _ue

    # Strip any stale pagesize/page already in the furl path
    parsed = urlparse(base_furl)
    qs = parse_qs(parsed.query, keep_blank_values=True)
    qs.pop("pagesize", None)
    qs.pop("page", None)

    # Rebuild furl path with pagesize (and page if paginating)
    furl_qs = {"pagesize": PAGE_SIZE}
    if page_offset > 0:
        furl_qs["page"] = page_offset
    furl_with_params = parsed.path + "?" + _ue(furl_qs)

    # URL-encode the entire furl value so the outer URL has no nested "?"
    return f"{API_URL}?furl={quote(furl_with_params, safe='')}"


# -- ScrapFly client -----------------------------------------------------------

class ScrapFlyClient:
    """
    Thin wrapper around ScrapFly's /scrape endpoint.

    ScrapFly docs: https://scrapfly.io/docs/scrape-api/getting-started

    Key params used:
      asp=true          -- Anti-Scraping Protection bypass (handles Cloudflare)
      render_js=false   -- We're hitting a JSON API, no JS rendering needed
      country=GB        -- Use a UK proxy so ao.com serves GBP prices
    """

    def __init__(self, api_key: str, debug: bool = False):
        self.api_key = api_key
        self.debug   = debug
        self.session = requests.Session()
        retry = Retry(
            total            = 3,
            backoff_factor   = 2.0,
            status_forcelist = {500, 502, 503, 504},
            allowed_methods  = {"GET"},
        )
        self.session.mount("https://", HTTPAdapter(max_retries=retry))

    def get_json(self, target_url: str) -> Optional[dict]:
        """
        Fetch a pre-built target URL via ScrapFly, return parsed JSON.

        IMPORTANT: target_url must be fully assembled with all params already
        encoded (use _build_ao_target_url). We manually construct the ScrapFly
        request URL as a string to avoid requests double-encoding the target URL,
        which would corrupt the furl value that AO parses internally.

        Wrong: requests.get(scrapfly, params={"url": ao_url})
               -> requests encodes ao_url AGAIN -> AO gets garbled furl
        Right: manually build "...&url=<encoded_ao_url>" as a string
               -> ScrapFly decodes once -> AO sees correct furl + pagesize
        """
        from urllib.parse import quote, urlencode as _ue

        if self.debug:
            print(f"\n      [ScrapFly] GET {target_url}")

        # Build ScrapFly call URL manually so target_url is encoded exactly once
        sf_fixed = _ue({"key": self.api_key, "asp": "true", "render_js": "false", "country": "gb"})
        sf_url   = f"{SCRAPFLY_URL}?{sf_fixed}&url={quote(target_url, safe='')}"

        try:
            r = self.session.get(sf_url, timeout=60)

            if r.status_code == 429:
                wait = int(r.headers.get("Retry-After", 30))
                print(f"    [ScrapFly 429] Rate limited - waiting {wait}s ...")
                time.sleep(wait)
                return self.get_json(target_url)

            if not r.ok:
                print(f"    [ScrapFly error] HTTP {r.status_code}: {r.text[:200]}")
                return None

            envelope = r.json()

            # ScrapFly wraps the response in an envelope:
            # { "result": { "content": "<the actual response body>", "status_code": 200, ... } }
            result = envelope.get("result", {})
            inner_status = result.get("status_code", 0)

            if inner_status == 403:
                print(f"    [ScrapFly] Target returned 403 even with ASP - skipping page.")
                return None
            if inner_status == 404:
                return None
            if inner_status != 200:
                print(f"    [ScrapFly] Target returned HTTP {inner_status} - skipping.")
                return None

            content = result.get("content", "")
            if not content:
                print("    [ScrapFly] Empty response body.")
                return None

            return json.loads(content)

        except (requests.exceptions.RequestException, json.JSONDecodeError, KeyError) as e:
            print(f"    [ScrapFly] Error: {e}")
            return None


# -- Scraper -------------------------------------------------------------------

class AOScraper:

    def __init__(
        self,
        scrapfly_key:     str,
        min_price:        float = 0.0,
        min_saving:       float = 0.0,
        min_discount_pct: float = 0.0,
        max_pages:        int   = MAX_PAGES,
        debug:            bool  = False,
    ):
        self.min_price        = min_price
        self.min_saving       = min_saving
        self.min_discount_pct = min_discount_pct
        self.max_pages        = max_pages
        self.debug            = debug
        self._seen: set[str]  = set()
        self.client           = ScrapFlyClient(api_key=scrapfly_key, debug=debug)

    def _passes_filters(self, p: dict) -> bool:
        if p["now_price"] < self.min_price:
            return False
        if self.min_saving > 0 and (p["saving"] or 0) < self.min_saving:
            return False
        if self.min_discount_pct > 0 and (p["discount_pct"] or 0) < self.min_discount_pct:
            return False
        return True

    def fetch_source(self, key: str, source: dict) -> list[dict]:
        label     = source["label"]
        base_furl = source["furl"]

        print(f"\n[->] {label}")

        results:           list[dict] = []
        kept = no_deal = oos = refurb = accessory = dupes = filtered = games = 0
        total_items:       Optional[int] = None
        total_pages:       Optional[int] = None
        consecutive_empty: int           = 0
        page_offset = 0

        for page_num in range(1, self.max_pages + 1):

            target_url = _build_ao_target_url(base_furl, page_offset)
            data = self.client.get_json(target_url)

            if data is None:
                print(f"    Page {page_num} - no response, stopping.")
                break

            products   = data.get("Products") or []
            pages_info = data.get("Pages") or {}

            if total_items is None:
                total_items      = pages_info.get("TotalItemCount", 0)
                actual_page_size = pages_info.get("PageSize", PAGE_SIZE)
                total_pages      = min(
                    math.ceil(total_items / actual_page_size) if actual_page_size else 1,
                    self.max_pages,
                )
                print(f"    Total items: {total_items}  |  Pages to scrape: {total_pages}")

            if not products:
                print(f"    Page {page_num} - 0 products, stopping.")
                break

            print(f"    Page {page_num}/{total_pages} - {len(products)} products", end="")

            page_new_deals = 0
            for product in products:
                code  = (product.get("Code") or "").strip()
                title = (product.get("Title") or "").strip()

                if code and code in self._seen:
                    dupes += 1
                    continue
                if code:
                    self._seen.add(code)

                if not is_in_stock(product):
                    oos += 1
                    continue

                if is_refurbished(title):
                    refurb += 1
                    continue

                if is_game(product):
                    games += 1
                    continue

                if is_digital(title):
                    games += 1  # counted under games (digital = not a physical product)
                    continue

                if is_accessory(title):
                    accessory += 1
                    if self.debug:
                        print(f"\n      [SKIP accessory] {title[:65]}")
                    continue

                parsed = parse_product(product, label)
                if parsed is None:
                    no_deal += 1
                    if self.debug:
                        pod   = product.get("PricePodViewModel", {}) or {}
                        now   = pod.get("NowPrice")
                        was   = pod.get("WasPrice")
                        rrp   = pod.get("RetailPriceIncVat")
                        rsave = pod.get("RetailPriceSavings")
                        mem   = pod.get("MemberPrice")
                        wns   = pod.get("WasNowPriceSavings")
                        print(f"\n      [NO DEAL] {title[:55]}")
                        print(f"        pod keys  : {list(pod.keys())}")
                        print(f"        Now={now}  Was={was}  RRP={rrp}")
                        print(f"        RRPSave={rsave}  Member={mem}  WasNowSave={wns}")
                    continue

                if self._passes_filters(parsed):
                    results.append(parsed)
                    kept           += 1
                    page_new_deals += 1
                else:
                    filtered += 1

            print(f"  ->  {page_new_deals} deal(s)")

            if self.debug and results:
                last = results[-1]
                print(
                    f"      latest: [{last['brand']}] {last['title'][:52]}\n"
                    f"              now=GBP{last['now_price']}  "
                    f"was=GBP{last['was_price']}  "
                    f"save=GBP{last['saving']}  ({last['discount_pct']}% off)"
                )

            next_url = pages_info.get("NextPageUrl") or ""

            if page_new_deals == 0:
                consecutive_empty += 1
                if consecutive_empty >= EARLY_STOP_PAGES:
                    print(f"    [stop] {EARLY_STOP_PAGES} consecutive empty pages - stopping early.")
                    break
            else:
                consecutive_empty = 0

            if not next_url or page_num >= (total_pages or 1):
                break

            page_offset += PAGE_SIZE
            time.sleep(REQ_DELAY)

        print(
            f"    TOTAL: kept={kept}  no-deal={no_deal}  out-of-stock={oos}  "
            f"games={games}  accessory={accessory}  refurb={refurb}  "
            f"filtered={filtered}  dupes={dupes}"
        )
        return results

    def run(self, selected: Optional[list[str]] = None) -> list[dict]:
        self._seen = set()
        sources = {}
        if selected:
            for k in selected:
                if k in SOURCES:
                    sources[k] = SOURCES[k]
                else:
                    print(f"WARNING: unknown source '{k}'. Available: {', '.join(SOURCES)}")
        else:
            sources = dict(SOURCES)

        all_products: list[dict] = []
        for key, src in sources.items():
            all_products.extend(self.fetch_source(key, src))
            time.sleep(REQ_DELAY)
        return all_products


# -- Output --------------------------------------------------------------------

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

    markdown_items  = [p for p in products if p.get("deal_type") == "markdown"]
    clearance_items = [p for p in products if p.get("deal_type") == "clearance"]
    rrp_disc_items  = [p for p in products if p.get("deal_type") == "rrp_discount"]
    member_items    = [p for p in products if p.get("deal_type") == "member_deal"]
    free_del_items  = [p for p in products if p.get("free_delivery")]
    total_saved     = sum(p["saving"] for p in products if p.get("saving"))

    bar = "=" * 74
    print(f"\n{bar}")
    print("  AO.COM UK -- DEALS SUMMARY  (confirmed, in-stock, main products only)")
    print(bar)
    print(f"  Total confirmed deals       : {len(products)}")
    print(f"  Markdown  (was/now price)   : {len(markdown_items)}")
    print(f"  Clearance (clearance badge) : {len(clearance_items)}")
    print(f"  RRP discount (Save X RRP Y) : {len(rrp_disc_items)}")
    print(f"  AO member exclusive price   : {len(member_items)}")
    print(f"  Free delivery               : {len(free_del_items)}")
    print(f"  Combined saving             : GBP{total_saved:,.2f}")

    by_source: dict[str, int] = {}
    for p in products:
        by_source[p["source"]] = by_source.get(p["source"], 0) + 1
    print("\n  By category:")
    for src, cnt in sorted(by_source.items(), key=lambda x: -x[1]):
        print(f"    {src:<38}  {cnt:>4}")

    top = sorted(
        [p for p in products if p["discount_pct"] is not None],
        key=lambda x: (x["discount_pct"], x["saving"] or 0),
        reverse=True,
    )[:20]

    if top:
        print(f"\n  TOP {len(top)} DEALS\n")
        print(f"  {'TYPE':<10}  {'%OFF':>5}  {'WAS':>8}  {'NOW':>8}  {'SAVE':>7}  TITLE")
        print(f"  {'-'*10}  {'-'*5}  {'-'*8}  {'-'*8}  {'-'*7}  {'-'*38}")
        for p in top:
            print(
                f"  {p.get('deal_type','').upper()[:10]:<10}  "
                f"{str(p['discount_pct'])+'%':>5}  "
                f"GBP{p['was_price']:>5.2f}  "
                f"GBP{p['now_price']:>5.2f}  "
                f"GBP{p['saving']:>4.2f}  "
                f"{p['title'][:38]}"
            )
    print(bar)


# -- CLI -----------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser(description="AO.com UK Electronics Deals Scraper v3 (ScrapFly)")
    ap.add_argument("--scrapfly-key",  "-k", default=os.environ.get("SCRAPFLY_KEY", ""),
                    help="ScrapFly API key (or set SCRAPFLY_KEY env var)")
    ap.add_argument("--source",        "-s", nargs="+", metavar="KEY")
    ap.add_argument("--min-price",           type=float, default=0.0)
    ap.add_argument("--min-saving",          type=float, default=0.0)
    ap.add_argument("--min-discount",        type=float, default=10.0)
    ap.add_argument("--max-pages",           type=int,   default=MAX_PAGES)
    ap.add_argument("--output",        "-o", default=None)
    ap.add_argument("--format",        "-f", choices=["csv", "json", "both"], default="both")
    ap.add_argument("--list-sources",        action="store_true")
    ap.add_argument("--debug",               action="store_true")
    args = ap.parse_args()

    if args.list_sources:
        print(f"\n  {'KEY':<32}  LABEL")
        print(f"  {'-'*32}  {'-'*35}")
        for k, s in SOURCES.items():
            print(f"  {k:<32}  {s['label']}")
        print()
        return

    if not args.scrapfly_key:
        sys.exit(
            "ERROR: ScrapFly API key required.\n"
            "  Set SCRAPFLY_KEY env var, or pass --scrapfly-key scp-live-xxxx"
        )

    bar = "=" * 74
    print(f"\n{bar}")
    print(f"  AO.com UK Deals Scraper v3 (ScrapFly)  --  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(bar)
    print(f"  Sources      : {', '.join(args.source) if args.source else 'ALL'}")
    print(f"  Min price    : GBP{args.min_price:.2f}")
    print(f"  Min saving   : GBP{args.min_saving:.2f}")
    print(f"  Min discount : {args.min_discount:.1f}%")
    print(f"  Max pages    : {args.max_pages}")
    print(f"  Filters      : out-of-stock [on]  refurbished [on]  games [on]  accessories [on]")
    print(f"  ScrapFly key : {args.scrapfly_key[:12]}...")
    print(bar)

    scraper = AOScraper(
        scrapfly_key     = args.scrapfly_key,
        min_price        = args.min_price,
        min_saving       = args.min_saving,
        min_discount_pct = args.min_discount,
        max_pages        = args.max_pages,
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
        fmt = args.format
        if fmt in ("csv",  "both"):
            save_csv(products,  f"ao_deals_{ts}.csv")
        if fmt in ("json", "both"):
            save_json(products, f"ao_deals_{ts}.json")

    print(f"\n  Done. {len(products)} confirmed deal(s) saved.\n")


if __name__ == "__main__":
    main()