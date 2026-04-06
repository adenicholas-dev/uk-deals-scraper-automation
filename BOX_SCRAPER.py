#!/usr/bin/env python3
"""
Box.co.uk High-Value Electronics Deals Hunter (Cloudflare Bypass Version)
Uses cloudscraper to bypass Cloudflare protection
"""

import cloudscraper
import json
import csv
import time
import os
from datetime import datetime
from typing import List, Dict, Optional
import logging

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class BoxDealsHunter:
    """Scraper for finding high-value electronics deals on Box.co.uk"""

    def __init__(self):
        self.config = {
            # API Configuration
            'API_URL': 'https://box.co.uk/api-buster/products',
            'BASE_URL': 'https://box.co.uk',

            # Deal Criteria
            'MIN_DISCOUNT_PERCENT': 5.0,
            'MIN_SAVINGS_AMOUNT': 10.0,
            'MIN_PRICE': 15.0,
            'MAX_PRICE': 50000.0,

            # High-Value Electronics Keywords (INCLUDE)
            'INCLUDE_KEYWORDS': [
                'laptop', 'notebook', 'macbook', 'chromebook', 'ultrabook',
                'desktop', 'pc', 'computer', 'workstation', 'gaming pc',
                'tablet', 'ipad', 'surface', 'kindle',
                'monitor', 'gaming monitor', 'display',
                'smartphone', 'iphone', 'samsung galaxy',
                'television', 'smart tv', '4k tv', 'oled tv',
                'playstation', 'ps5', 'xbox', 'nintendo switch', 'console',
                'smartwatch', 'apple watch', 'galaxy watch', 'fitbit',
                'camera', 'dslr', 'mirrorless camera', 'gopro',
                'headphones', 'earbuds', 'airpods', 'headset',
                'speaker', 'soundbar', 'home theater',
                'microphone', 'studio mic',
                'projector', '4k projector',
                'printer', 'laser printer', '3d printer',
                'graphics card', 'gpu', 'processor', 'cpu', 'motherboard',
                'router', 'wifi router', 'mesh wifi',
                'drone', 'quadcopter',
                'vr headset', 'virtual reality', 'oculus',
                'hard drive', 'ssd', 'nas',
            ],

            # Accessories to EXCLUDE
            'EXCLUDE_KEYWORDS': [
                'bag', 'laptop bag', 'computer bag', 'backpack',
                'case', 'phone case', 'tablet case', 'laptop case',
                'sleeve', 'pouch', 'cover', 'protector',
                'cable', 'usb cable', 'hdmi cable', 'charging cable',
                'charger', 'power adapter', 'wall charger',
                'mount', 'stand', 'holder', 'dock',
                'keyboard', 'mouse', 'mousepad',
                'stylus', 'pen', 'remote control',
                'band', 'strap', 'cleaning kit',
                'memory card', 'sd card', 'flash drive',
                'hub', 'usb hub', 'splitter',
                'accessory', 'accessories',
            ],

            # Categories to scrape
            'CATEGORIES': {
                'laptops': '53476',
                'desktop_computers': '53293',
                'monitors': '53431',
                'processors': '53389',
                'gaming': '54384',
                'all_deals': '60557',
            },

            'PRODUCTS_PER_PAGE': 24,
            'MAX_PAGES': 50,
        }

        # Create cloudscraper session (handles Cloudflare automatically)
        self.scraper = cloudscraper.create_scraper(
            browser={
                'browser': 'chrome',
                'platform': 'windows',
                'desktop': True
            }
        )

        self.deals = []

    def is_high_value_electronics(self, product_name: str) -> bool:
        """Check if product is a high-value electronics item"""
        name_lower = product_name.lower()
        return any(keyword in name_lower for keyword in self.config['INCLUDE_KEYWORDS'])

    def is_accessory(self, product_name: str) -> bool:
        """Check if product is an accessory"""
        name_lower = product_name.lower()

        # Check compound patterns first
        compound_patterns = [
            'laptop bag', 'laptop case', 'computer bag', 'tablet bag',
            'phone case', 'phone bag', 'carrying case', 'document bag',
        ]

        if any(pattern in name_lower for pattern in compound_patterns):
            return True

        if any(keyword in name_lower for keyword in self.config['EXCLUDE_KEYWORDS']):
            if self.is_high_value_electronics(product_name):
                return False
            return True

        return False

    def is_refurbished(self, product_name: str) -> bool:
        """Check if product is refurbished"""
        name_lower = product_name.lower()
        return 'refurbished' in name_lower or 'refurb' in name_lower

    def is_in_stock(self, product: Dict) -> bool:
        """Check if product is in stock"""
        qty = product.get('qty', 0)
        attributes = product.get('attributes', {})
        is_delisted = attributes.get('is_delisted', 0)

        if is_delisted == 1 or qty <= 0:
            return False

        return True

    def calculate_discount_info(self, product: Dict) -> Optional[Dict]:
        """Extract discount information"""
        price_data = product.get('price', {})
        current_price = price_data.get('final_price', 0)
        original_price = price_data.get('price', 0)

        if not original_price or original_price <= current_price:
            return None

        savings = original_price - current_price
        discount_percent = (savings / original_price) * 100

        return {
            'current_price': current_price,
            'original_price': original_price,
            'savings': savings,
            'discount_percent': discount_percent
        }

    def is_good_deal(self, product: Dict) -> tuple[bool, str]:
        """Determine if a product is a good deal"""
        attributes = product.get('attributes', {})
        product_name = attributes.get('name', '')

        if self.is_refurbished(product_name):
            return False, "Refurbished (Filtered)"

        if not self.is_in_stock(product):
            return False, "Out of Stock (Filtered)"

        if self.is_accessory(product_name):
            return False, "Accessory (Filtered)"

        if not self.is_high_value_electronics(product_name):
            return False, "Not High-Value Electronics"

        discount_info = self.calculate_discount_info(product)
        if not discount_info:
            return False, "No Discount"

        current_price = discount_info['current_price']
        savings = discount_info['savings']
        discount_percent = discount_info['discount_percent']

        if current_price < self.config['MIN_PRICE']:
            return False, f"Price too low"

        if current_price > self.config['MAX_PRICE']:
            return False, f"Price too high"

        if discount_percent < self.config['MIN_DISCOUNT_PERCENT']:
            return False, f"Discount too low"

        if savings < self.config['MIN_SAVINGS_AMOUNT']:
            return False, f"Savings too low"

        return True, "Good Deal! ✓"

    def fetch_category_products(self, category_name: str, category_id: str) -> List[Dict]:
        """Fetch products from a category with pagination"""
        all_products = []
        page = 1

        params = {
            'category_id': category_id,
            'page': page,
            'limit': self.config['PRODUCTS_PER_PAGE'],
            'showBy': 'position',
            'sort_by': 'asc',
        }

        try:
            # Get first page
            logger.info(f"  Fetching page 1...")
            response = self.scraper.get(
                self.config['API_URL'],
                params=params,
                timeout=30
            )
            response.raise_for_status()
            data = response.json()

            products = data.get('products', [])
            all_products.extend(products)

            total = data.get('total', 0)
            page_size = data.get('pageSize', self.config['PRODUCTS_PER_PAGE'])
            total_pages = (total + page_size - 1) // page_size

            logger.info(f"  Category has {total} products across {total_pages} pages")
            logger.info(f"  Page 1: Fetched {len(products)} products")

            # Fetch remaining pages
            max_pages_to_fetch = min(total_pages, self.config['MAX_PAGES'])

            for page in range(2, max_pages_to_fetch + 1):
                params['page'] = page

                response = self.scraper.get(
                    self.config['API_URL'],
                    params=params,
                    timeout=30
                )
                response.raise_for_status()
                data = response.json()

                products = data.get('products', [])
                all_products.extend(products)

                logger.info(f"  Page {page}: Fetched {len(products)} products")
                time.sleep(0.5)

        except Exception as e:
            logger.error(f"Error fetching category {category_name}: {e}")

        logger.info(f"✓ Total fetched from '{category_name}': {len(all_products)} products")
        return all_products

    def process_product(self, product: Dict, category_name: str) -> None:
        """Process a single product"""
        attributes = product.get('attributes', {})
        product_name = attributes.get('name', 'Unknown')
        url_key = attributes.get('url_key', '')
        brand = attributes.get('brand', '')

        price_data = product.get('price', {})
        current_price = price_data.get('final_price', 0)
        original_price = price_data.get('price', 0)

        discount_info = self.calculate_discount_info(product)

        if discount_info:
            savings = discount_info['savings']
            discount_percent = discount_info['discount_percent']
        else:
            savings = 0
            discount_percent = 0

        is_deal, reason = self.is_good_deal(product)
        full_url = f"{self.config['BASE_URL']}/{url_key}"
        qty = product.get('qty', 0)

        deal_data = {
            'name': product_name,
            'brand': brand,
            'category': category_name,
            'current_price': current_price,
            'original_price': original_price,
            'savings': savings,
            'discount_percent': discount_percent,
            'url': full_url,
            'is_deal': is_deal,
            'reason': reason,
            'image_url': attributes.get('image', ''),
            'in_stock': self.is_in_stock(product),
            'stock_qty': qty,
        }

        self.deals.append(deal_data)

        if is_deal:
            logger.info(f"  🔥 DEAL: {product_name[:60]}... £{current_price:.2f} (was £{original_price:.2f})")

    def scrape_all_categories(self) -> None:
        """Scrape all configured categories"""
        logger.info(f"Starting Box.co.uk Deals Hunt - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        logger.info(f"Using cloudscraper to bypass Cloudflare protection")
        logger.info(f"Targeting {len(self.config['CATEGORIES'])} categories")
        logger.info("=" * 80)

        for category_name, category_id in self.config['CATEGORIES'].items():
            deals_before = len([d for d in self.deals if d['is_deal']])

            logger.info(f"\n📦 Scraping category: {category_name} ({category_id})")
            products = self.fetch_category_products(category_name, category_id)

            for product in products:
                self.process_product(product, category_name)

            deals_after = len([d for d in self.deals if d['is_deal']])
            deals_in_category = deals_after - deals_before
            logger.info(f"  ✅ Deals found in this category: {deals_in_category}")
            logger.info(f"  📊 Total deals found so far: {deals_after}")

            time.sleep(1)

        logger.info("\n" + "=" * 80)
        logger.info(f"✓ Scraping complete! Processed {len(self.deals)} total products")

    def save_to_json(self, filename: str = 'box_deals.json') -> str:
        """Save deals to JSON"""
        good_deals = [d for d in self.deals if d['is_deal']]
        filtered = [d for d in self.deals if not d['is_deal']]

        output_data = {
            'scraped_at': datetime.now().isoformat(),
            'total_products': len(self.deals),
            'good_deals_count': len(good_deals),
            'filtered_count': len(filtered),
            'good_deals': good_deals,
        }

        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(output_data, f, indent=2, ensure_ascii=False)

        logger.info(f"💾 JSON saved to: {filename}")
        return filename

    def save_to_csv(self, filename: str = 'box_deals.csv') -> str:
        """Save good deals to CSV"""
        good_deals = [d for d in self.deals if d['is_deal']]

        if not good_deals:
            logger.warning("No deals to export to CSV")
            return None

        with open(filename, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=[
                'name', 'brand', 'category', 'current_price', 'original_price',
                'savings', 'discount_percent', 'stock_qty', 'url'
            ])
            writer.writeheader()

            for deal in good_deals:
                writer.writerow({
                    'name': deal['name'],
                    'brand': deal['brand'],
                    'category': deal['category'],
                    'current_price': f"£{deal['current_price']:.2f}",
                    'original_price': f"£{deal['original_price']:.2f}",
                    'savings': f"£{deal['savings']:.2f}",
                    'discount_percent': f"{deal['discount_percent']:.1f}%",
                    'stock_qty': deal['stock_qty'],
                    'url': deal['url'],
                })

        logger.info(f"💾 CSV saved to: {filename}")
        return filename

    def print_summary(self) -> None:
        """Print deals summary"""
        good_deals = [d for d in self.deals if d['is_deal']]

        logger.info("\n" + "=" * 80)
        logger.info("📊 DEALS SUMMARY")
        logger.info("=" * 80)
        logger.info(f"✓ Good Deals Found: {len(good_deals)}")
        logger.info(f"📦 Total Products Checked: {len(self.deals)}")

        if good_deals:
            logger.info("\n🔥 TOP 10 DEALS:")
            good_deals_sorted = sorted(good_deals, key=lambda x: x['discount_percent'], reverse=True)

            for i, deal in enumerate(good_deals_sorted[:10], 1):
                logger.info(f"\n{i}. {deal['name'][:70]}...")
                logger.info(
                    f"   £{deal['current_price']:.2f} (was £{deal['original_price']:.2f}) - {deal['discount_percent']:.1f}% off")


def main():
    """Main execution"""
    scraper = BoxDealsHunter()
    scraper.scrape_all_categories()
    scraper.print_summary()
    scraper.save_to_json('box_deals.json')
    scraper.save_to_csv('box_deals.csv')


if __name__ == "__main__":
    main()