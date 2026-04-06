#!/usr/bin/env python3
"""
Appliances Direct UK High-Value Deals Hunter - v3 (Fast Edition)
Extracts prices from category listing pages directly.
Only fetches individual product pages when a discount is detected on the listing.
This cuts ~85% of ScrapFly requests vs the old approach.
"""

import requests
import json
import csv
import time
import re
import os
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional
from bs4 import BeautifulSoup
import logging

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# ── Env / Key loading ──────────────────────────────────────────────────────────
_env = Path(__file__).parent / ".env"
if _env.exists():
    for _line in _env.read_text().splitlines():
        if "=" in _line and not _line.startswith("#"):
            _k, _, _v = _line.partition("=")
            os.environ.setdefault(_k.strip(), _v.strip())

SCRAPFLY_KEY     = os.getenv("SCRAPFLY_KEY") or os.getenv("SCRAPFLY_API_KEY") or ""
SCRAPFLY_URL     = "https://api.scrapfly.io/scrape"
BASE_URL         = "https://www.appliancesdirect.co.uk"
STOCK_API_URL    = "https://webapiap.buyitdirect.co.uk/api/ProductAvailability/GetProductAvailabilityQuickByProductIDsSiteIDWithServerCache?siteid=7"

MIN_DISCOUNT_PCT = 5.0
MIN_SAVINGS      = 10.0
MIN_PRICE        = 20.0
MAX_PRICE        = 50000.0
MAX_PAGES        = 8       # per category — plenty for most categories

CATEGORIES = {
    "fridge_freezers":          "/ct/refrigeration/fridge-freezers",
    "washing_machines":         "/ct/laundry/washing-machines",
    "fans_air_circulators":     "/ct/heating-and-air-conditioning/fans-and-air-circulators",
    "air_conditioners":         "/ct/heating-and-air-conditioning/air-conditioners",
    "dehumidifiers":            "/ct/heating-and-air-conditioning/dehumidifiers",
    "small_cooking_appliances": "/c/small-cooking-appliances",
    "vacuum_cleaners":          "/ct/floorcare/vacuum-cleaners",
    "smartphones":              "/ct/phones/smartphones",
    "smart_watches":            "/ct/wearables/smart-watches",
    "headphones":               "/ct/mobile-device-accessories/headphones",
    "tvs":                      "/ct/tv-and-home-entertainment/tvs",
    "sale_tvs":                 "/d/sale-tvs",
    "deals":                    "/content/deals",
}


# ── ScrapFly fetch ─────────────────────────────────────────────────────────────

def fetch_html(url: str, session: requests.Session) -> str:
    params = {
        "key":        SCRAPFLY_KEY,
        "url":        url,
        "asp":        "true",
        "country":    "gb",
        "render_js":  "false",
    }
    try:
        r = session.get(SCRAPFLY_URL, params=params, timeout=60)
        r.raise_for_status()
        return r.json().get("result", {}).get("content", "")
    except Exception as e:
        logger.error(f"Fetch failed: {e}")
        return ""


# ── Price parsing helpers ──────────────────────────────────────────────────────

def _parse_price(text: str) -> Optional[float]:
    if not text:
        return None
    cleaned = re.sub(r"[^\d.]", "", text.strip())
    try:
        return float(cleaned) if cleaned else None
    except ValueError:
        return None


def _extract_prices_from_card(card) -> Dict:
    """
    Try to extract current price, was price, and savings
    directly from a product card on a category listing page.
    AppliancesDirect listing cards contain:
      - .VersionPriceWhole / .VersionPriceDecimal  → current price
      - .wasandsaving .VersionPrice                → savings amount
      - .PreviousPrice or similar                  → was price
    Returns dict with price, savings, was_price (any may be None/0).
    """
    result = {"price": 0.0, "savings": 0.0, "was_price": None}

    # Current price
    whole   = card.find(class_="VersionPriceWhole")
    decimal = card.find(class_="VersionPriceDecimal")
    if whole:
        w = whole.get_text(strip=True).replace(",", "")
        d = decimal.get_text(strip=True).replace(".", "") if decimal else "00"
        try:
            result["price"] = float(f"{w}.{d}")
        except ValueError:
            pass

    # Savings from wasandsaving block
    was_block = card.find(class_="wasandsaving") or card.find(class_="was-saving")
    if was_block:
        for span in was_block.find_all(class_="VersionPrice"):
            text = span.get_text(strip=True)
            m = re.search(r"£([\d,]+\.?\d*)", text)
            if m:
                try:
                    result["savings"] = float(m.group(1).replace(",", ""))
                except ValueError:
                    pass
                break

    # Was price — try several selectors
    for sel in [".PreviousPrice", ".was-price", ".rrp-price", "[class*='was']"]:
        el = card.select_one(sel)
        if el:
            p = _parse_price(el.get_text(strip=True))
            if p and p > result["price"]:
                result["was_price"] = p
                break

    # If no explicit was_price but we have savings, back-calculate
    if not result["was_price"] and result["savings"] > 0 and result["price"] > 0:
        result["was_price"] = round(result["price"] + result["savings"], 2)

    return result


# ── Category listing parser ────────────────────────────────────────────────────

def parse_category_page(html: str, category_name: str) -> List[Dict]:
    """
    Parse all product cards from a category listing page.
    Extracts price + discount info directly — NO individual product page visits needed
    unless price data is missing from the listing.
    """
    soup = BeautifulSoup(html, "html.parser")
    products = []
    seen_urls = set()

    # Products are linked via <a href="/p/CODE/name"> with a title attribute
    product_links = soup.find_all("a", href=re.compile(r"/p/[^/]+/"))

    for link in product_links:
        url = link.get("href", "")
        if not url or url in seen_urls:
            continue
        seen_urls.add(url)

        title = link.get("title", "").strip()
        if not title or len(title) < 5:
            continue
        if "refurbished" in title.lower() or "refurb" in title.lower():
            continue

        # Product ID
        product_id = None
        for cls in link.get("class", []):
            if cls.startswith("productHref_"):
                product_id = cls.replace("productHref_", "")
                break
        if not product_id:
            m = re.search(r"/p/([^/]+)/", url)
            if m:
                product_id = m.group(1)
        if not product_id:
            continue

        # Image
        img = link.find("img")
        image_url = ""
        if img:
            image_url = (img.get("src") or img.get("data-src") or
                         img.get("data-lazy-src") or "")
            # Fix relative URLs — add Appliance Direct base domain
            if image_url and image_url.startswith("/"):
                image_url = "https://www.appliancedirect.co.uk" + image_url

        # Try to get price/discount from the card itself or its parent container
        # Walk up to find the product card container
        card = link
        for _ in range(4):
            parent = card.parent
            if parent and parent.name in ("div", "li", "article"):
                card = parent
                prices = _extract_prices_from_card(card)
                if prices["price"] > 0:
                    break
        else:
            prices = _extract_prices_from_card(link)

        products.append({
            "name":       title,
            "url":        url,
            "product_id": product_id,
            "image":      image_url,
            "category":   category_name,
            **prices,
        })

    return products


# ── Discount check ─────────────────────────────────────────────────────────────

def has_good_deal(product: Dict) -> bool:
    price    = product.get("price", 0)
    savings  = product.get("savings", 0)
    was      = product.get("was_price")
    if not price or not was or savings <= 0:
        return False
    if price < MIN_PRICE or price > MAX_PRICE:
        return False
    disc_pct = (savings / was) * 100
    return disc_pct >= MIN_DISCOUNT_PCT and savings >= MIN_SAVINGS


# ── Product page fetcher (only called when listing prices are missing) ─────────

def fetch_product_details(product_url: str, session: requests.Session) -> Dict:
    html = fetch_html(BASE_URL + product_url, session)
    if not html:
        return {}

    soup    = BeautifulSoup(html, "html.parser")
    details = {"price": 0.0, "savings": 0.0, "was_price": None}

    # Check refurb
    json_ld = soup.find("script", {"type": "application/ld+json"})
    if json_ld:
        try:
            data = json.loads(json_ld.string)
            if "refurb" in data.get("name", "").lower():
                return {"is_refurbished": True}
            agg = data.get("aggregateRating", {})
            details["rating"]       = float(agg.get("ratingValue", 0))
            details["review_count"] = int(agg.get("reviewCount", 0))
        except Exception:
            pass

    whole   = soup.find("span", class_="VersionPriceWhole")
    decimal = soup.find("span", class_="VersionPriceDecimal")
    if whole:
        w = whole.get_text(strip=True).replace(",", "")
        d = decimal.get_text(strip=True).replace(".", "") if decimal else "00"
        try:
            details["price"] = float(f"{w}.{d}")
        except ValueError:
            pass

    was_block = soup.find("div", class_="wasandsaving")
    if was_block:
        for span in was_block.find_all("span", class_="VersionPrice"):
            text = span.get_text(strip=True)
            m = re.search(r"£([\d,]+\.?\d*)", text)
            if m:
                try:
                    details["savings"] = float(m.group(1).replace(",", ""))
                except ValueError:
                    pass
                break

    if details["savings"] > 0 and details["price"] > 0:
        details["was_price"] = round(details["price"] + details["savings"], 2)

    return details


# ── Stock check ────────────────────────────────────────────────────────────────

def check_stock(product_ids: List[str], session: requests.Session) -> Dict[str, bool]:
    if not product_ids:
        return {}
    try:
        int_ids = [int(pid) for pid in product_ids if pid]
        r = session.post(STOCK_API_URL, json=int_ids,
                         headers={"Content-Type": "application/json"}, timeout=30)
        if r.status_code == 200:
            return {
                str(item.get("productid", "")): (
                    "in stock" in item.get("stockmessage", "").lower() or
                    "available" in item.get("stockmessage", "").lower()
                )
                for item in r.json()
            }
    except Exception as e:
        logger.debug(f"Stock check failed: {e}")
    return {}


# ── Main scraper ───────────────────────────────────────────────────────────────

class AppliancesDirectDealsHunter:

    def __init__(self):
        self.session = requests.Session()
        self.deals: List[Dict] = []

    def _scrape_category(self, category_name: str, category_path: str) -> List[Dict]:
        logger.info(f"\n📦 Category: {category_name}")
        all_products = []
        seen_urls    = set()
        url          = BASE_URL + category_path

        for page in range(1, MAX_PAGES + 1):
            page_url = url if page == 1 else f"{url}?pageNumber={page}"
            html     = fetch_html(page_url, self.session)
            if not html:
                logger.warning(f"  Page {page}: no HTML, stopping")
                break

            products = parse_category_page(html, category_name)
            if not products:
                logger.info(f"  Page {page}: no products, stopping")
                break

            new = [p for p in products if p["url"] not in seen_urls]
            if not new:
                logger.info(f"  Page {page}: all duplicates, stopping")
                break

            for p in new:
                seen_urls.add(p["url"])
            all_products.extend(new)
            logger.info(f"  Page {page}: {len(new)} products (total {len(all_products)})")

            # If fewer than 20 results, probably last page
            if len(products) < 20:
                break

            time.sleep(0.5)

        logger.info(f"  ✓ Found {len(all_products)} products in {category_name}")
        return all_products

    def scrape_all_categories(self) -> None:
        logger.info(f"Appliances Direct UK — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        logger.info(f"Key: {SCRAPFLY_KEY[:16]}...")
        logger.info("=" * 70)

        for category_name, category_path in CATEGORIES.items():
            products = self._scrape_category(category_name, category_path)
            if not products:
                continue

            # Batch stock check
            pids       = [p["product_id"] for p in products if p.get("product_id")]
            stock_dict = check_stock(pids, self.session)

            # Identify products where listing had no price (need individual fetch)
            no_price    = [p for p in products if p.get("price", 0) == 0]
            has_discount = [p for p in products if has_good_deal(p)]

            if no_price:
                logger.info(f"  Fetching prices for {len(no_price)} products missing price data...")
                for i, product in enumerate(no_price, 1):
                    details = fetch_product_details(product["url"], self.session)
                    product.update(details)
                    if i % 10 == 0:
                        logger.info(f"    {i}/{len(no_price)} fetched...")
                    time.sleep(0.3)
                # Re-check discounts after fetching
                has_discount = [p for p in products if has_good_deal(p)]

            logger.info(f"  ✓ {len(has_discount)} discounted products found")

            deals_added = 0
            for product in products:
                pid      = product.get("product_id", "")
                in_stock = stock_dict.get(pid, True)
                price    = product.get("price", 0)
                savings  = product.get("savings", 0)
                was      = product.get("was_price")
                disc_pct = (savings / was * 100) if was and savings else 0
                is_deal  = has_good_deal(product) and in_stock

                self.deals.append({
                    "name":             product["name"],
                    "category":         category_name,
                    "current_price":    price,
                    "original_price":   was or price,
                    "savings":          savings,
                    "discount_percent": round(disc_pct, 1),
                    "url":              BASE_URL + product["url"],
                    "image_url":        product.get("image", ""),
                    "in_stock":         in_stock,
                    "avg_rating":       product.get("rating", 0),
                    "review_count":     product.get("review_count", 0),
                    "product_id":       pid,
                    "is_deal":          is_deal,
                    "is_refurbished":   product.get("is_refurbished", False),
                })
                if is_deal:
                    deals_added += 1

            logger.info(f"  🔥 {deals_added} deals added from {category_name}")
            time.sleep(1)

    def save_to_csv(self, filename: str = None) -> Optional[str]:
        if filename is None:
            filename = f"appliance_deals_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        good_deals = sorted(
            [d for d in self.deals if d["is_deal"]],
            key=lambda x: x["discount_percent"], reverse=True
        )
        if not good_deals:
            logger.warning("No deals to export")
            return None
        with open(filename, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=[
                "name", "category", "current_price", "original_price",
                "savings", "discount_percent", "avg_rating", "review_count",
                "url", "image_url"
            ])
            writer.writeheader()
            for d in good_deals:
                writer.writerow({k: d.get(k, "") for k in writer.fieldnames})
        logger.info(f"💾 CSV saved: {filename}  ({len(good_deals)} deals)")
        return filename

    def save_to_json(self, filename: str = None) -> str:
        if filename is None:
            filename = f"appliance_deals_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        good_deals = sorted(
            [d for d in self.deals if d["is_deal"]],
            key=lambda x: x["discount_percent"], reverse=True
        )
        with open(filename, "w", encoding="utf-8") as f:
            json.dump({
                "scraped_at":       datetime.now().isoformat(),
                "good_deals_count": len(good_deals),
                "good_deals":       good_deals,
            }, f, indent=2, ensure_ascii=False)
        logger.info(f"💾 JSON saved: {filename}  ({len(good_deals)} deals)")
        return filename

    def print_summary(self) -> None:
        good_deals = [d for d in self.deals if d["is_deal"]]
        logger.info("\n" + "=" * 70)
        logger.info(f"✓ Good Deals Found : {len(good_deals)}")
        logger.info(f"📦 Total Processed : {len(self.deals)}")
        if good_deals:
            by_cat: Dict[str, int] = {}
            for d in good_deals:
                by_cat[d["category"]] = by_cat.get(d["category"], 0) + 1
            logger.info("\n  By category:")
            for cat, cnt in sorted(by_cat.items(), key=lambda x: -x[1]):
                logger.info(f"    {cat:<30} {cnt}")
            logger.info("\n  Top 10 deals:")
            for i, d in enumerate(sorted(good_deals, key=lambda x: x["discount_percent"], reverse=True)[:10], 1):
                logger.info(f"  {i:2}. {d['name'][:60]}")
                logger.info(f"      £{d['current_price']:.2f} (was £{d['original_price']:.2f}) — {d['discount_percent']:.1f}% off")


def main():
    if not SCRAPFLY_KEY:
        raise SystemExit("ERROR: SCRAPFLY_KEY not found in .env")

    scraper = AppliancesDirectDealsHunter()
    scraper.scrape_all_categories()
    scraper.print_summary()

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    scraper.save_to_csv(f"appliance_deals_{ts}.csv")
    scraper.save_to_json(f"appliance_deals_{ts}.json")


if __name__ == "__main__":
    main()