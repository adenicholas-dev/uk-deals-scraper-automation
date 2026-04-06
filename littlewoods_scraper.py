#!/usr/bin/env python3
"""
Littlewoods.com High-Value Electronics & Appliances Deals Hunter
Uses Scrapfly API to bypass bot protection - FAST & RELIABLE
"""

import requests
import json
import csv
import os
import time
from datetime import datetime
from typing import List, Dict, Optional
from urllib.parse import quote
import logging

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# ── Load .env ──────────────────────────────────────────────────────────────────
from pathlib import Path
_env = Path(__file__).parent / ".env"
if _env.exists():
    with open(_env) as _f:
        for _line in _f:
            _line = _line.strip()
            if _line and not _line.startswith("#") and "=" in _line:
                _k, _, _v = _line.partition("=")
                os.environ.setdefault(_k.strip(), _v.strip())

SCRAPFLY_API_KEY = os.getenv("SCRAPFLY_KEY") or os.getenv("SCRAPFLY_API_KEY") or ""


class LittlewoodsDealsHunter:
    """Scraper for finding high-value electronics, appliances and toys deals on Littlewoods.com"""

    def __init__(self, scrapfly_api_key: str):
        self.scrapfly_api_key = scrapfly_api_key

        self.config = {
            'SCRAPFLY_BASE_URL': 'https://api.scrapfly.io/scrape',
            'API_URL': 'https://www.littlewoods.com/api/search-domain/browse/group_id',
            'BASE_URL': 'https://www.littlewoods.com',

            'MIN_DISCOUNT_PERCENT': 1.0,
            'MIN_SAVINGS_AMOUNT': 1.0,
            'MIN_PRICE': 15.0,
            'MAX_PRICE': 50000.0,

            'INCLUDE_KEYWORDS': [
                # Mobile & Tablets
                'iphone', 'samsung galaxy', 'google pixel', 'smartphone', 'mobile phone',
                'ipad', 'tablet', 'galaxy tab', 'kindle fire',
                # Laptops & Computers
                'laptop', 'notebook', 'macbook', 'chromebook', 'ultrabook',
                'desktop', 'pc', 'computer', 'workstation', 'gaming pc',
                'all-in-one pc', 'mini pc',
                # Gaming
                'playstation', 'ps5', 'ps4', 'xbox', 'xbox series',
                'nintendo switch', 'console', 'gaming console',
                'steam deck', 'handheld gaming', 'gaming handheld',
                # Monitors & Displays
                'monitor', 'gaming monitor', 'display', 'ultrawide monitor',
                # TVs
                'television', 'smart tv', '4k tv', 'oled tv', 'qled tv',
                'led tv', '8k tv', 'hdr tv',
                # Cameras
                'camera', 'dslr', 'mirrorless camera', 'action camera',
                'gopro', 'camcorder', 'video camera', 'instant camera',
                'webcam', 'security camera', 'trail camera',
                # Audio
                'headphones', 'earbuds', 'airpods', 'headset', 'gaming headset',
                'speaker', 'soundbar', 'home theater', 'bluetooth speaker',
                'smart speaker', 'alexa', 'google home',
                # Watches & Wearables
                'smartwatch', 'apple watch', 'galaxy watch', 'fitbit',
                'fitness tracker', 'smart band',
                # Home Appliances
                'washing machine', 'washer', 'washer dryer',
                'tumble dryer', 'dryer',
                'fridge', 'refrigerator', 'fridge freezer', 'freezer',
                'coffee machine', 'coffee maker', 'espresso machine',
                'dishwasher', 'cooker', 'oven', 'microwave',
                'vacuum cleaner', 'hoover', 'carpet cleaner',
                'air fryer', 'food processor', 'blender', 'mixer',
                'toaster', 'kettle',
                'heater', 'fan', 'air conditioner', 'dehumidifier',
                'iron', 'steam iron',
                # Other Electronics
                'projector', '4k projector',
                'printer', 'laser printer', '3d printer',
                'router', 'wifi router', 'mesh wifi',
                'drone', 'quadcopter',
                'vr headset', 'virtual reality', 'oculus', 'meta quest',
                'e-reader', 'kindle',
                'sat nav', 'gps', 'dash cam',
                'binoculars', 'telescope',
                # Toys
                'lego', 'barbie', 'playmobil', 'nerf', 'hot wheels',
                'action figure', 'board game', 'puzzle', 'remote control car',
                'scooter', 'trampoline', 'toy', 'doll', 'construction set',
                'train set', 'rc car', 'drone toy',
            ],

            'EXCLUDE_KEYWORDS': [
                'case', 'phone case', 'tablet case', 'laptop case',
                'sleeve', 'pouch', 'cover', 'protector', 'screen protector',
                'skin', 'vinyl wrap',
                'bag', 'laptop bag', 'computer bag', 'backpack', 'rucksack',
                'carrying case', 'travel bag', 'messenger bag',
                'cable', 'usb cable', 'hdmi cable', 'charging cable',
                'charger', 'power adapter', 'wall charger', 'car charger',
                'power bank', 'battery pack',
                'mount', 'stand', 'holder', 'dock', 'docking station',
                'bracket', 'arm', 'tripod',
                'keyboard', 'mouse', 'mousepad', 'mouse mat',
                'stylus', 'pen',
                'band', 'strap', 'watch band', 'watch strap',
                'cleaning kit', 'cleaner', 'cloth',
                'memory card', 'sd card', 'micro sd', 'flash drive', 'usb stick',
                'hub', 'usb hub', 'splitter', 'adapter',
                'lens cap', 'lens hood', 'filter',
                'earbuds tips', 'ear tips', 'replacement tips',
                'controller', 'gamepad', 'joystick',
                'steering wheel', 'racing wheel',
                'headset stand', 'controller charger',
                'accessory', 'accessories', 'attachment',
                'extension', 'lead',
            ],

            'CATEGORIES': {
                # ── Technology ─────────────────────────────────────────────
                'mobile_phones':    'technology-mobile-phones',
                'tablets':          'technology-tablets',
                'laptops':          'technology-laptops',
                'gaming_pcs':       'gaming-pcs',
                'gaming_consoles':  'gaming-consoles',
                'handheld_gaming':  'gaming-handheld-gaming',
                'pc_monitors':      'technology-pc-monitors',
                'cameras':          'technology-cameras',
                'action_cams':      'technology-action-cams-and-accessories',
                'sat_navs_dash_cams': 'technology-sat-navs-and-dash-cams',

                # ── Appliances ─────────────────────────────────────────────
                'washing_machines': 'appliances-washing-machines',
                'tumble_dryers':    'appliances-tumble-dryers',
                'fridge_freezers':  'appliances-fridge-freezers',
                'fridges':          'appliances-fridges',
                'carpet_cleaners':  'appliances-carpet-cleaners',
                'heaters':          'appliances-heaters',
                'coffee_machines':  'appliances-coffee-machines',

                # ── Toys ───────────────────────────────────────────────────
                # URLs verified from live littlewoods.com search results (Feb 2026):
                # littlewoods.com/browse/toys-games
                # littlewoods.com/browse/toys-construction-toys
                # littlewoods.com/browse/toys-interactive-toys
                'toys_games':             'toys-games',
                'toys_construction':      'toys-construction-toys',
                'toys_interactive':       'toys-interactive-toys',
            },

            'PRODUCTS_PER_PAGE': 30,
            'MAX_PAGES': 100,
        }

        self.session = requests.Session()
        self.deals = []
        logger.info(f"✓ Scrapfly API initialized  key={scrapfly_api_key[:12]}...")

    def _make_scrapfly_request(self, url: str, params: dict = None) -> dict:
        if params:
            query_string = '&'.join([f"{k}={v}" for k, v in params.items()])
            full_url = f"{url}?{query_string}"
        else:
            full_url = url

        scrapfly_params = {
            'key':     self.scrapfly_api_key,
            'url':     full_url,
            'format':  'json',
            'asp':     'true',
            'country': 'gb',
        }

        try:
            response = self.session.get(
                self.config['SCRAPFLY_BASE_URL'],
                params=scrapfly_params,
                timeout=60
            )
            response.raise_for_status()
            content = response.json().get('result', {}).get('content', '')
            return json.loads(content)
        except Exception as e:
            logger.error(f"Scrapfly request failed: {e}")
            return {}

    def is_high_value_item(self, product_name: str) -> bool:
        name_lower = product_name.lower()
        return any(keyword in name_lower for keyword in self.config['INCLUDE_KEYWORDS'])

    def is_accessory(self, product_name: str) -> bool:
        name_lower = product_name.lower()
        compound_patterns = [
            'laptop bag', 'laptop case', 'computer bag', 'tablet bag',
            'phone case', 'tablet case', 'carrying case',
            'screen protector', 'glass protector',
            'charging cable', 'usb cable', 'hdmi cable',
            'watch band', 'watch strap',
            'controller skin', 'console skin',
            'memory card', 'sd card',
        ]
        if any(pattern in name_lower for pattern in compound_patterns):
            return True
        if any(keyword in name_lower for keyword in self.config['EXCLUDE_KEYWORDS']):
            if not self.is_high_value_item(product_name):
                return True
        return False

    def is_refurbished(self, product: Dict) -> bool:
        product_name = product.get('title', '').lower()
        brand = product.get('brand', '').lower()
        return 'refurbished' in product_name or 'refurb' in product_name or brand == 'refurbished'

    def is_in_stock(self, product: Dict) -> bool:
        return True

    def calculate_discount_info(self, product: Dict) -> Optional[Dict]:
        price_data = product.get('price', {})
        current_price  = price_data.get('current', 0) / 100.0
        original_price = price_data.get('previous', None)
        if original_price:
            original_price = original_price / 100.0
        if not original_price or original_price <= current_price:
            return None
        savings = original_price - current_price
        discount_percent = (savings / original_price) * 100
        return {
            'current_price':    current_price,
            'original_price':   original_price,
            'savings':          savings,
            'discount_percent': discount_percent,
        }

    def is_good_deal(self, product: Dict) -> tuple:
        product_name = product.get('title', '')
        if self.is_refurbished(product):
            return False, "Refurbished"
        if self.is_accessory(product_name):
            return False, "Accessory"
        if not self.is_high_value_item(product_name):
            return False, "Not High-Value Item"
        di = self.calculate_discount_info(product)
        if not di:
            return False, "No Discount"
        if di['current_price'] < self.config['MIN_PRICE']:
            return False, "Price too low"
        if di['discount_percent'] < self.config['MIN_DISCOUNT_PERCENT']:
            return False, "Discount too low"
        if di['savings'] < self.config['MIN_SAVINGS_AMOUNT']:
            return False, "Savings too low"
        return True, "Good Deal"

    def fetch_category_products(self, category_name: str, category_id: str) -> List[Dict]:
        all_products = []
        page = 1
        url  = f"{self.config['API_URL']}/{category_id}"

        data = self._make_scrapfly_request(url, {
            'num_results_per_page': self.config['PRODUCTS_PER_PAGE'],
            'page': page
        })
        if not data:
            return []

        products = data.get('response', {}).get('product_list', [])
        all_products.extend(products)
        total       = data.get('response', {}).get('meta', {}).get('num_results', 0)
        total_pages = min((total + 29) // 30, self.config['MAX_PAGES'])
        logger.info(f"  {total} products, {total_pages} pages")

        for page in range(2, total_pages + 1):
            data = self._make_scrapfly_request(url, {
                'num_results_per_page': 30,
                'page': page
            })
            if not data:
                break
            products = data.get('response', {}).get('product_list', [])
            all_products.extend(products)
            logger.info(f"  Page {page}: {len(products)} products")
            time.sleep(0.5)

        logger.info(f"✓ Total fetched from '{category_name}': {len(all_products)}")
        return all_products

    def process_product(self, product: Dict, category_name: str) -> None:
        product_name   = product.get('title', 'Unknown')
        url_path       = product.get('url', '')
        brand          = product.get('brand', '')
        price_data     = product.get('price', {})
        current_price  = price_data.get('current', 0) / 100.0
        original_price = price_data.get('previous', None)
        if original_price:
            original_price = original_price / 100.0

        di               = self.calculate_discount_info(product)
        savings          = di['savings'] if di else 0
        discount_percent = di['discount_percent'] if di else 0
        is_deal, reason  = self.is_good_deal(product)
        reviews          = product.get('productReviews', {})

        self.deals.append({
            'name':             product_name,
            'brand':            brand,
            'category':         category_name,
            'current_price':    current_price,
            'original_price':   original_price if original_price else current_price,
            'savings':          savings,
            'discount_percent': discount_percent,
            'url':              f"{self.config['BASE_URL']}{url_path}",
            'is_deal':          is_deal,
            'reason':           reason,
            'image_url':        product.get('image', {}).get('url', ''),
            'in_stock':         True,
            'avg_rating':       reviews.get('averageStars', 0),
            'review_count':     reviews.get('reviewsCount', 0),
            'product_id':       product.get('product_id', ''),
        })

        if is_deal:
            logger.info(f"  🔥 {product_name[:60]}  £{current_price:.2f} (was £{original_price:.2f})")

    def scrape_all_categories(self) -> None:
        logger.info(f"Starting Littlewoods Deals Hunt — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        for cat_name, cat_id in self.config['CATEGORIES'].items():
            logger.info(f"\n📦 {cat_name} ({cat_id})")
            products = self.fetch_category_products(cat_name, cat_id)
            for product in products:
                self.process_product(product, cat_name)
            deals = len([d for d in self.deals if d['is_deal']])
            logger.info(f"  Total deals so far: {deals}")
            time.sleep(1)

    def save_to_csv(self, filename: str = None) -> str:
        good_deals = sorted([d for d in self.deals if d['is_deal']],
                            key=lambda x: x['discount_percent'], reverse=True)
        if not good_deals:
            logger.warning("No deals to export")
            return None

        filename = filename or f"littlewoods_deals_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        fields   = ['name', 'brand', 'category', 'current_price', 'original_price',
                    'savings', 'discount_percent', 'image_url', 'avg_rating', 'review_count', 'url']

        with open(filename, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            for d in good_deals:
                writer.writerow({k: d.get(k, '') for k in fields})

        logger.info(f"💾 CSV → {filename}  ({len(good_deals)} deals)")
        return filename

    def print_summary(self) -> None:
        good_deals = [d for d in self.deals if d['is_deal']]
        logger.info(f"\n{'='*60}")
        logger.info(f"✓ Good Deals Found: {len(good_deals)}")
        logger.info(f"📦 Total Products: {len(self.deals)}")
        if good_deals:
            top = sorted(good_deals, key=lambda x: x['discount_percent'], reverse=True)[:10]
            for i, d in enumerate(top, 1):
                logger.info(f"\n{i}. {d['name'][:60]}")
                logger.info(f"   £{d['current_price']:.2f} (was £{d['original_price']:.2f}) — {d['discount_percent']:.1f}% off")


def main():
    api_key = SCRAPFLY_API_KEY
    if not api_key:
        import sys
        sys.exit("ERROR: Set SCRAPFLY_KEY in your .env file")

    scraper = LittlewoodsDealsHunter(api_key)
    scraper.scrape_all_categories()
    scraper.print_summary()
    scraper.save_to_csv()


if __name__ == "__main__":
    main()