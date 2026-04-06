#!/usr/bin/env python3
"""
Euronics UK High-Value Deals Hunter
Server-side rendered HTML (SAP Hybris backend)
Pagination: ?page=0, ?page=1, ?page=2...
Postcode: W1A 1AA (London) for consistent national pricing
"""

import requests
import json
import csv
import time
import re
from datetime import datetime
from typing import List, Dict, Optional, Tuple
from bs4 import BeautifulSoup
import logging

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class EuronicsDealsHunter:
    """Scraper for finding high-value deals on Euronics UK"""

    def __init__(self, scrapfly_api_key: str):
        self.scrapfly_api_key = scrapfly_api_key

        self.config = {
            'SCRAPFLY_BASE_URL': 'https://api.scrapfly.io/scrape',
            'BASE_URL': 'https://www.euronics.co.uk',

            # Deal Criteria
            'MIN_DISCOUNT_PERCENT': 5.0,
            'MIN_SAVINGS_AMOUNT': 10.0,
            'MIN_PRICE': 20.0,
            'MAX_PRICE': 50000.0,

            # Categories: path -> display name
            'CATEGORIES': {
                'tvs': '/catalogue/tv-and-entertainment/tvs/c/tvs',
                'tv_and_entertainment': '/catalogue/tv-and-entertainment/c/tv-and-entertainment',
                'washing_machines': '/catalogue/washing-machines/c/washing-machines',
                'fridge_freezers': '/catalogue/refrigeration/fridge-freezers/c/fridge-freezers',
                'cookers_ovens': '/catalogue/cooking/c/cooking',
                'laptops': '/catalogue/computing/laptops/c/laptops',
                'smartphones': '/catalogue/phones/smartphones/c/smartphones',
                'headphones': '/catalogue/audio/headphones/c/headphones',
                'smart_speakers': '/catalogue/audio/smart-speakers/c/smart-speakers',
                'vacuum_cleaners': '/catalogue/floorcare/vacuum-cleaners/c/vacuum-cleaners',
                'gaming': '/catalogue/gaming/c/gaming',
                'cameras': '/catalogue/cameras/c/cameras',
                'tablets': '/catalogue/computing/tablets/c/tablets',
                'soundbars': '/catalogue/tv-and-entertainment/soundbars/c/soundbars',
            },

            'MAX_PAGES': 50,

            # Postcode cookie for consistent pricing
            'POSTCODE': 'W1A+1AA',
        }

        self.session = requests.Session()
        self.deals = []

        logger.info("✓ Euronics UK Deals Hunter initialized")
        logger.info(f"  Scrapfly API Key: {scrapfly_api_key[:20]}...")
        logger.info(f"  Using postcode: W1A 1AA (London) for pricing")

    def _make_scrapfly_request(self, url: str) -> str:
        """Make a request through Scrapfly with Euronics cookies"""
        scrapfly_params = {
            'key': self.scrapfly_api_key,
            'url': url,
            'asp': 'true',
            'country': 'gb',
            'render_js': 'false',
            'headers[Cookie]': f'user-postcode={self.config["POSTCODE"]}; euronics-profile.consent.given=false',
        }

        try:
            response = self.session.get(
                self.config['SCRAPFLY_BASE_URL'],
                params=scrapfly_params,
                timeout=60
            )
            response.raise_for_status()

            scrapfly_data = response.json()
            return scrapfly_data.get('result', {}).get('content', '')

        except Exception as e:
            logger.error(f"Scrapfly request failed for {url}: {e}")
            return ""

    def parse_products_from_category_html(self, html: str) -> List[Dict]:
        """
        Parse products from Euronics category listing HTML.
        """
        soup = BeautifulSoup(html, 'html.parser')
        products = []

        product_divs = soup.find_all('div', attrs={'data-test-id': re.compile(r'^product-item:')})

        for div in product_divs:
            try:
                test_id = div.get('data-test-id', '')
                sku = test_id.replace('product-item:', '').strip()

                if not sku:
                    continue

                name_link = div.find('a', class_='whitespace-link')
                if not name_link:
                    continue

                product_url = name_link.get('href', '')
                product_name = name_link.get('title', '') or name_link.get_text(strip=True)

                if not product_name or not product_url:
                    continue

                if 'refurbished' in product_name.lower() or 'refurb' in product_name.lower():
                    continue

                price_input = div.find('input', {'name': 'productPostPrice'})
                current_price = 0.0
                if price_input:
                    try:
                        current_price = float(price_input.get('value', 0))
                    except (ValueError, TypeError):
                        pass

                was_price = None
                save_amount = None

                was_save_li = div.find('li', class_='prd-price__was-save')
                if was_save_li:
                    was_div = was_save_li.find('div', class_='prd-price__was')
                    if was_div:
                        del_tag = was_div.find('del')
                        target = del_tag if del_tag else was_div
                        unit = target.find('span', class_='prd-price__unit')
                        subunit = target.find('span', class_='prd-price__subunit')
                        if unit:
                            price_str = (unit.get_text(strip=True) + (subunit.get_text(strip=True) if subunit else '00'))
                            price_str = price_str.replace(',', '').replace('£', '').strip('.')
                            try:
                                was_price = float(price_str)
                            except (ValueError, TypeError):
                                pass

                    save_div = was_save_li.find('div', class_='prd-price__save')
                    if save_div:
                        unit = save_div.find('span', class_='prd-price__unit')
                        subunit = save_div.find('span', class_='prd-price__subunit')
                        if unit:
                            save_str = (unit.get_text(strip=True) + (subunit.get_text(strip=True) if subunit else '00'))
                            save_str = save_str.replace(',', '').replace('£', '').strip('.')
                            try:
                                save_amount = float(save_str)
                            except (ValueError, TypeError):
                                pass

                if was_price and not save_amount and current_price:
                    save_amount = round(was_price - current_price, 2)
                if save_amount and not was_price and current_price:
                    was_price = round(current_price + save_amount, 2)

                stock_div = div.find('div', class_=re.compile('stock-status__message'))
                in_stock = True
                if stock_div:
                    stock_text = stock_div.get_text(strip=True).lower()
                    in_stock = 'available' in stock_text or 'in stock' in stock_text

                # ── Image extraction (fixed) ──────────────────────────────────
                # Check src, data-src and data-lazy-src — Euronics lazy-loads images
                image_url = ""
                img = div.find('img', class_='product-item__thumb-img')
                if not img:
                    img = div.find('img')  # fallback: any img in card
                if img:
                    image_url = (
                        img.get('src') or
                        img.get('data-src') or
                        img.get('data-lazy-src') or
                        img.get('data-original') or
                        ""
                    )
                    # Fix relative URLs — add Euronics base domain
                    if image_url and image_url.startswith('/'):
                        image_url = 'https://www.euronics.co.uk' + image_url
                    # Drop data URIs and placeholder blobs
                    if image_url and (image_url.startswith('data:') or 'placeholder' in image_url.lower()):
                        image_url = ""
                # ─────────────────────────────────────────────────────────────

                roundel_img = div.find('img', class_='roundel')
                badge_alt = roundel_img.get('alt', '') if roundel_img else ''

                products.append({
                    'sku': sku,
                    'name': product_name,
                    'url': product_url,
                    'current_price': current_price,
                    'was_price': was_price,
                    'save_amount': save_amount,
                    'in_stock': in_stock,
                    'image_url': image_url,
                    'badge': badge_alt,
                    'is_refurbished': False,
                })

            except Exception as e:
                logger.debug(f"Error parsing product: {e}")
                continue

        return products

    def has_next_page(self, html: str) -> bool:
        """Check if there's a next page link"""
        soup = BeautifulSoup(html, 'html.parser')
        next_link = soup.find('a', rel='next')
        return next_link is not None

    def fetch_category_products(self, category_name: str, category_path: str) -> List[Dict]:
        """Fetch all products from a category with smart pagination"""
        all_products = []
        seen_skus = set()

        base_url = f"{self.config['BASE_URL']}{category_path}"
        page = 0

        while page < self.config['MAX_PAGES']:
            url = f"{base_url}?q=%3Arelevance&page={page}&sort=relevance"

            logger.info(f"  Fetching page {page}...")
            html = self._make_scrapfly_request(url)

            if not html:
                logger.warning(f"  No HTML for page {page}, stopping")
                break

            products = self.parse_products_from_category_html(html)

            if not products:
                logger.info(f"  No products on page {page}, stopping pagination")
                break

            new_products = []
            dupe_count = 0
            for p in products:
                if p['sku'] in seen_skus:
                    dupe_count += 1
                else:
                    seen_skus.add(p['sku'])
                    new_products.append(p)

            if dupe_count == len(products):
                logger.info(f"  All {len(products)} products are duplicates - reached end")
                break

            if dupe_count > len(products) / 2:
                logger.info(f"  {dupe_count}/{len(products)} duplicates - reached end")
                break

            all_products.extend(new_products)
            logger.info(f"  Page {page}: Found {len(new_products)} products ({dupe_count} duplicates)")

            if not self.has_next_page(html):
                logger.info(f"  No next page link found - end of category")
                break

            page += 1
            time.sleep(0.5)

        logger.info(f"✓ Total found in '{category_name}': {len(all_products)} products")
        return all_products

    def is_good_deal(self, product: Dict) -> Tuple[bool, str]:
        """Determine if a product qualifies as a good deal"""
        if product.get('is_refurbished'):
            return False, "Refurbished (Filtered)"

        if not product.get('in_stock', True):
            return False, "Out of Stock (Filtered)"

        price = product.get('current_price', 0)

        if price < self.config['MIN_PRICE']:
            return False, f"Price too low (£{price:.2f})"

        if price > self.config['MAX_PRICE']:
            return False, f"Price too high (£{price:.2f})"

        was_price = product.get('was_price')
        save_amount = product.get('save_amount', 0)

        if not was_price or not save_amount or save_amount <= 0:
            return False, "No Discount"

        discount_pct = (save_amount / was_price) * 100

        if discount_pct < self.config['MIN_DISCOUNT_PERCENT']:
            return False, f"Discount too low ({discount_pct:.1f}%)"

        if save_amount < self.config['MIN_SAVINGS_AMOUNT']:
            return False, f"Savings too low (£{save_amount:.2f})"

        return True, "Good Deal! ✓"

    def scrape_all_categories(self):
        """Main scrape loop"""
        logger.info(f"\nStarting Euronics UK Deals Hunt - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        logger.info(f"Targeting {len(self.config['CATEGORIES'])} categories")
        logger.info("=" * 80)

        for category_name, category_path in self.config['CATEGORIES'].items():
            logger.info(f"\n📦 Scraping: {category_name} ({category_path})")

            products = self.fetch_category_products(category_name, category_path)

            if not products:
                logger.warning(f"  No products found in {category_name}")
                continue

            deals_before = sum(1 for d in self.deals if d['is_deal'])

            for product in products:
                is_deal, reason = self.is_good_deal(product)

                price = product.get('current_price', 0)
                was = product.get('was_price', price)
                save = product.get('save_amount', 0)
                pct = (save / was * 100) if was and save else 0

                full_url = f"{self.config['BASE_URL']}{product['url']}" if product['url'].startswith('/') else product['url']

                deal_data = {
                    'sku': product['sku'],
                    'name': product['name'],
                    'category': category_name,
                    'current_price': price,
                    'original_price': was,
                    'savings': save,
                    'discount_percent': pct,
                    'url': full_url,
                    'image_url': product.get('image_url', ''),
                    'badge': product.get('badge', ''),
                    'in_stock': product.get('in_stock', True),
                    'is_deal': is_deal,
                    'reason': reason,
                }

                self.deals.append(deal_data)

                if is_deal:
                    logger.info(f"  🔥 DEAL: {product['name'][:60]}... £{price:.2f} (was £{was:.2f}) - {pct:.1f}% off")

            deals_after = sum(1 for d in self.deals if d['is_deal'])
            logger.info(f"  ✅ Deals in this category: {deals_after - deals_before}")
            logger.info(f"  📊 Total deals so far: {deals_after}")

            time.sleep(1)

        logger.info("\n" + "=" * 80)
        logger.info(f"✓ Complete! Checked {len(self.deals)} products total")

    def print_summary(self):
        """Print final summary"""
        good_deals = [d for d in self.deals if d['is_deal']]
        filtered = [d for d in self.deals if not d['is_deal']]

        logger.info("\n" + "=" * 80)
        logger.info("📊 EURONICS UK DEALS SUMMARY")
        logger.info("=" * 80)
        logger.info(f"✓ Good Deals Found: {len(good_deals)}")
        logger.info(f"📦 Total Products Checked: {len(self.deals)}")

        if filtered:
            from collections import Counter
            reasons = Counter(d['reason'] for d in filtered)
            logger.info(f"\n🔍 Filter Breakdown:")
            for reason, count in reasons.most_common(10):
                logger.info(f"   {reason}: {count}")

        if good_deals:
            sorted_deals = sorted(good_deals, key=lambda x: x['discount_percent'], reverse=True)
            logger.info(f"\n🔥 TOP 10 DEALS:")
            for i, deal in enumerate(sorted_deals[:10], 1):
                logger.info(f"\n{i}. {deal['name'][:70]}...")
                logger.info(f"   £{deal['current_price']:.2f} (was £{deal['original_price']:.2f}) - {deal['discount_percent']:.1f}% off | Save £{deal['savings']:.2f}")
                logger.info(f"   Category: {deal['category']} | SKU: {deal['sku']}")
                if deal.get('badge'):
                    logger.info(f"   Badge: {deal['badge']}")
        else:
            logger.info("\n⚠️  No deals found!")

    def save_to_json(self, filename: str = 'euronics_deals.json') -> str:
        good_deals = [d for d in self.deals if d['is_deal']]
        output = {
            'scraped_at': datetime.now().isoformat(),
            'postcode_used': 'W1A 1AA (London)',
            'total_products': len(self.deals),
            'good_deals_count': len(good_deals),
            'good_deals': sorted(good_deals, key=lambda x: x['discount_percent'], reverse=True),
        }
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(output, f, indent=2, ensure_ascii=False)
        logger.info(f"💾 JSON saved: {filename}")
        return filename

    def save_to_csv(self, filename: str = 'euronics_deals.csv') -> str:
        good_deals = [d for d in self.deals if d['is_deal']]
        if not good_deals:
            logger.warning("No deals to export")
            return None

        sorted_deals = sorted(good_deals, key=lambda x: x['discount_percent'], reverse=True)
        with open(filename, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=[
                'sku', 'name', 'category', 'current_price', 'original_price',
                'savings', 'discount_percent', 'badge', 'url'
            ])
            writer.writeheader()
            for deal in sorted_deals:
                writer.writerow({
                    'sku': deal['sku'],
                    'name': deal['name'],
                    'category': deal['category'],
                    'current_price': f"£{deal['current_price']:.2f}",
                    'original_price': f"£{deal['original_price']:.2f}",
                    'savings': f"£{deal['savings']:.2f}",
                    'discount_percent': f"{deal['discount_percent']:.1f}%",
                    'badge': deal.get('badge', ''),
                    'url': deal['url'],
                })
        logger.info(f"💾 CSV saved: {filename}")
        return filename


def main():
    import os
    SCRAPFLY_API_KEY = os.getenv("SCRAPFLY_KEY") or os.getenv("SCRAPFLY_API_KEY") or "scp-live-12e1076d237b4140905f8fd2a0d62873"

    scraper = EuronicsDealsHunter(SCRAPFLY_API_KEY)
    scraper.scrape_all_categories()
    scraper.print_summary()
    scraper.save_to_json('euronics_deals.json')
    scraper.save_to_csv('euronics_deals.csv')


if __name__ == "__main__":
    main()