#!/usr/bin/env python3
"""
Maplin UK High-Value Electronics Deals Hunter
Scrapes Maplin.co.uk for high-value electronics deals using Shopify GraphQL API
Filters out accessories and focuses only on main electronics products
"""

import requests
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


class MaplinDealsHunter:
    """Scraper for finding high-value electronics deals on Maplin UK"""

    def __init__(self):
        self.config = {
            # Shopify Storefront API Configuration
            'API_URL': 'https://maplin-uk.myshopify.com/api/2023-04/graphql.json',
            'ACCESS_TOKEN': 'a6b09b093a28b39bdd2a30a3f8c2be58',
            'SHOP_DOMAIN': 'www.maplin.co.uk',

            # Deal Criteria
            'MIN_DISCOUNT_PERCENT': 5.0,  # Minimum 5% discount
            'MIN_SAVINGS_AMOUNT': 10.0,  # Minimum £10 savings (lowered from £30)
            'MIN_PRICE': 15.0,  # Minimum £15 price (lowered from £50 for gaming accessories)
            'MAX_PRICE': 50000.0,  # Maximum £5000 price

            # High-Value Electronics Keywords (INCLUDE)
            'INCLUDE_KEYWORDS': [
                # Computers & Laptops
                'laptop', 'notebook', 'macbook', 'chromebook', 'ultrabook',
                'desktop', 'pc', 'computer', 'workstation', 'gaming pc',
                'imac', 'mac mini', 'gaming rig',

                # Tablets
                'tablet', 'ipad', 'surface', 'kindle', 'e-reader',

                # Smartphones
                'smartphone', 'iphone', 'samsung galaxy', 'pixel phone',
                'mobile phone', 'android phone', 'cell phone',

                # TVs & Monitors
                'television', 'smart tv', '4k tv', 'oled tv', 'qled tv',
                'monitor', 'gaming monitor', 'display', 'screen',
                '8k tv', 'curved tv',

                # Gaming Consoles
                'playstation', 'ps5', 'ps4', 'xbox', 'nintendo switch',
                'gaming console', 'console', 'steam deck',

                # Smartwatches
                'smartwatch', 'apple watch', 'galaxy watch', 'fitness tracker',
                'smart watch', 'garmin watch', 'fitbit',

                # Cameras
                'camera', 'dslr', 'mirrorless camera', 'digital camera',
                'camcorder', 'video camera', 'action camera', 'gopro',
                'webcam', 'bodycam', 'body cam', 'dashcam', 'dash cam',
                'security camera', 'trail camera',

                # Binoculars & Optics
                'binoculars', 'telescope', 'night vision',

                # Audio Equipment (High-Value)
                'headphones', 'earbuds', 'airpods', 'wireless headphones',
                'noise cancelling headphones', 'over-ear headphones',
                'studio headphones', 'bluetooth headphones',
                'headset', 'gaming headset', 'wireless headset', 'usb headset',
                'speaker', 'bluetooth speaker', 'smart speaker',
                'soundbar', 'home theater', 'subwoofer', 'amplifier',
                'receiver', 'turntable', 'record player',

                # Microphones (High-Value)
                'microphone', 'studio mic', 'usb microphone', 'condenser mic',
                'podcasting mic', 'streaming mic', 'xlr microphone',
                'wireless microphone', 'shotgun mic',

                # Projectors
                'projector', '4k projector', 'home cinema projector',
                'smart projector', 'portable projector',

                # Printers (High-Value)
                'printer', 'all-in-one printer', 'laser printer',
                'inkjet printer', '3d printer', 'photo printer',

                # Smart Home Devices (High-Value)
                'smart home hub', 'smart display', 'echo show',
                'google nest hub', 'smart thermostat', 'video doorbell',
                'smart lock', 'security system', 'ring doorbell',
                'smart lighting', 'smart bulb', 'smart light', 'philips hue',
                'smart plug', 'smart switch',

                # Networking Equipment
                'router', 'wifi router', 'mesh wifi', 'mesh network', 'mesh system',
                'wifi 6', 'wifi 6e', 'access point', 'range extender',
                'network switch', 'modem', 'gateway', 'powerline adapter',
                'powerline wifi', 'ethernet adapter',

                # Tech Kits (High-Value - Specific)
                'tech kit', 'tech essentials kit', 'emergency tech kit',
                'study tech kit', 'lighting starter kit', 'smart lighting kit',

                # Solar Products
                'solar panel', 'solar charger', 'solar power station',
                'portable power station', 'solar generator',

                # Drones
                'drone', 'quadcopter', 'fpv drone',

                # VR/AR
                'vr headset', 'virtual reality', 'oculus', 'meta quest',
                'ar glasses',

                # E-bikes & Scooters
                'electric bike', 'e-bike', 'electric scooter', 'e-scooter',

                # Storage
                'nas', 'network storage', 'hard drive', 'ssd',
                'external drive', 'storage drive',
            ],

            # Accessories to EXCLUDE (these will be filtered out) - STRICT FILTERING
            'EXCLUDE_KEYWORDS': [
                # Cables & Connectors (EXPANDED)
                'cable', 'usb cable', 'hdmi cable', 'charging cable', 'data cable',
                'aux cable', 'audio cable', 'video cable', 'power cable', 'lead',
                'extension cable', 'adapter cable', 'lightning cable', 'usb-c cable',
                'micro usb cable', 'thunderbolt cable', 'ethernet cable', 'coaxial cable',
                'connector', 'dongle', 'converter', 'splitter', 'cord', 'wire',

                # Chargers & Power (EXPANDED)
                'charger', 'charging adapter', 'power adapter', 'wall charger',
                'car charger', 'wireless charger', 'charging pad', 'charging dock',
                'power bank', 'portable charger', 'battery pack', 'charging station',
                'batteries', 'battery', 'aa battery', 'aaa battery', 'rechargeable battery',
                'charging cable', 'charging kit', 'power supply', 'ac adapter',

                # Cases & Protection (EXPANDED - VERY STRICT)
                'case', 'phone case', 'tablet case', 'laptop case', 'hard case',
                'protective case', 'cover', 'screen protector', 'glass protector',
                'tempered glass', 'protector', 'skin', 'decal', 'sticker', 'wrap',
                'sleeve', 'pouch', 'bag', 'carrying case', 'travel case',
                'flip case', 'wallet case', 'folio case', 'book case', 'clear case',
                'silicone case', 'rubber case', 'tpu case', 'bumper case',
                'film', 'screen film', 'protective film', 'privacy film',
                'back cover', 'rear cover', 'front cover', 'housing',

                # Phone Screens & Display Parts
                'screen', 'display screen', 'lcd screen', 'oled screen',
                'replacement screen', 'digitizer', 'touch screen', 'screen assembly',
                'screen replacement', 'display replacement',

                # Mounts & Stands (EXPANDED)
                'mount', 'mounting bracket', 'wall mount', 'desk mount', 'car mount',
                'stand', 'phone stand', 'tablet stand', 'laptop stand', 'desktop stand',
                'holder', 'grip', 'cradle', 'dock', 'docking station', 'charging dock',
                'tripod mount', 'bike mount', 'dashboard mount', 'magnetic mount',

                # Input Devices (Low-Value)
                # NOTE: Gaming keyboards/mice are in INCLUDE_KEYWORDS as high-value items
                'keyboard', 'wireless keyboard', 'mechanical keyboard',
                'mouse', 'wireless mouse', 'trackpad', 'mousepad',
                'stylus', 'pen', 'apple pencil', 's pen', 'digital pen',

                # Small Accessories (EXPANDED)
                'remote', 'remote control', 'strap', 'wrist strap', 'lanyard',
                'band', 'watch band', 'replacement band', 'armband',
                'cleaning kit', 'cleaning cloth', 'microfiber cloth', 'wipes',
                'lens cap', 'lens cover', 'lens hood', 'lens cloth',
                'filter', 'lens filter', 'nd filter', 'uv filter', 'polarizer',
                'memory card', 'sd card', 'microsd', 'flash drive', 'usb stick',
                'sim card', 'sim tray', 'sim tool', 'ejector pin',

                # Hubs & Splitters (EXPANDED)
                'hub', 'usb hub', 'port hub', 'hdmi splitter', 'multi-port hub',
                'audio splitter', 'y-splitter', 'switch', 'selector',

                # Earbuds/Headphone Accessories (NOT the headphones themselves)
                'ear tips', 'ear cushions', 'replacement pads', 'foam tips',
                'ear hooks', 'ear wings', 'silicone tips',

                # Storage Accessories
                'card reader', 'usb adapter', 'otg adapter', 'dongle',

                # Gaming Accessories (NOT consoles)
                'controller case', 'controller skin', 'thumbstick', 'grip',
                'cooling fan', 'console stand',

                # Generic Low-Value Terms (EXPANDED)
                'accessory', 'accessories', 'attachment', 'spare part', 'replacement part',
                'tip', 'nib', 'refill', 'cartridge', 'ink cartridge',
                'wiring', 'clip', 'clamp', 'bracket', 'adapter',
                'repair kit', 'tool kit', 'screwdriver', 'opening tool',
                'organizer', 'storage box', 'cable organizer',

                # Furniture accessories
                'desk pad', 'mouse pad', 'wrist rest', 'monitor arm',
                'cable management', 'cable tray',
            ],

            # Collection handles to scrape (Shopify collection URLs)
            'COLLECTIONS': [
                'all-computing-mobile-accessories',
                'pc-laptop-accessories',
                'phone-tablet-accessories',
                'networking',
                'item-trackers',
                'desks-chairs',
                'tech-kits',
                'all-tv-audio-stage-tech',
                'photo-video',
            ],

            # Pagination settings
            'PRODUCTS_PER_PAGE': 50,
            'MAX_PAGES': 10,  # Maximum pages to scrape per collection
        }

        self.headers = {
            'Content-Type': 'application/json',
            'X-Shopify-Storefront-Access-Token': self.config['ACCESS_TOKEN'],
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }

        self.deals = []

    def is_high_value_electronics(self, product_name: str) -> bool:
        """Check if product is a high-value electronics item"""
        name_lower = product_name.lower()
        return any(keyword in name_lower for keyword in self.config['INCLUDE_KEYWORDS'])

    def is_accessory(self, product_name: str) -> bool:
        """
        Check if product is an accessory (to be filtered out)
        IMPORTANT: Check if it's a high-value item FIRST before marking as accessory
        """
        name_lower = product_name.lower()

        # First check if it's a high-value item - if so, it's NOT an accessory
        if self.is_high_value_electronics(product_name):
            return False

        # Now check if it matches any exclusion keywords
        return any(keyword in name_lower for keyword in self.config['EXCLUDE_KEYWORDS'])

    def calculate_discount_info(self, current_price: float, compare_price: float) -> Optional[Dict]:
        """Calculate discount percentage and savings amount"""
        if not compare_price or compare_price <= current_price:
            return None

        savings = compare_price - current_price
        discount_percent = (savings / compare_price) * 100

        return {
            'current_price': current_price,
            'original_price': compare_price,
            'savings': savings,
            'discount_percent': discount_percent
        }

    def is_good_deal(self, product_name: str, discount_info: Optional[Dict]) -> tuple[bool, str]:
        """
        Determine if a product is a good deal based on criteria
        Returns (is_deal, reason)
        """
        # Filter out accessories first
        if self.is_accessory(product_name):
            return False, "Accessory (Filtered)"

        # Must be high-value electronics
        if not self.is_high_value_electronics(product_name):
            return False, "Not High-Value Electronics"

        # Must have a discount
        if not discount_info:
            return False, "No Discount"

        current_price = discount_info['current_price']
        savings = discount_info['savings']
        discount_percent = discount_info['discount_percent']

        # Check price range
        if current_price < self.config['MIN_PRICE']:
            return False, f"Price too low (£{current_price:.2f} < £{self.config['MIN_PRICE']})"

        if current_price > self.config['MAX_PRICE']:
            return False, f"Price too high (£{current_price:.2f} > £{self.config['MAX_PRICE']})"

        # Check discount criteria
        if discount_percent < self.config['MIN_DISCOUNT_PERCENT']:
            return False, f"Discount too low ({discount_percent:.1f}% < {self.config['MIN_DISCOUNT_PERCENT']}%)"

        if savings < self.config['MIN_SAVINGS_AMOUNT']:
            return False, f"Savings too low (£{savings:.2f} < £{self.config['MIN_SAVINGS_AMOUNT']})"

        return True, "Good Deal! ✓"

    def fetch_collection_products(self, collection_handle: str) -> List[Dict]:
        """Fetch products from a collection using GraphQL with pagination"""
        all_products = []
        has_next_page = True
        cursor = None
        page = 0

        query = """
        query getCollectionProducts($handle: String!, $numProducts: Int!, $cursor: String) {
          collectionByHandle(handle: $handle) {
            title
            products(first: $numProducts, after: $cursor) {
              pageInfo {
                hasNextPage
                endCursor
              }
              edges {
                node {
                  id
                  title
                  handle
                  vendor
                  productType
                  tags
                  variants(first: 50) {
                    edges {
                      node {
                        id
                        title
                        price {
                          amount
                          currencyCode
                        }
                        compareAtPrice {
                          amount
                          currencyCode
                        }
                        availableForSale
                      }
                    }
                  }
                  featuredImage {
                    url
                  }
                }
              }
            }
          }
        }
        """

        while has_next_page and page < self.config['MAX_PAGES']:
            page += 1

            variables = {
                'handle': collection_handle,
                'numProducts': self.config['PRODUCTS_PER_PAGE'],
                'cursor': cursor
            }

            payload = {
                'query': query,
                'variables': variables
            }

            try:
                response = requests.post(
                    self.config['API_URL'],
                    headers=self.headers,
                    json=payload,
                    timeout=30
                )
                response.raise_for_status()
                data = response.json()

                if 'errors' in data:
                    logger.error(f"GraphQL errors for {collection_handle}: {data['errors']}")
                    break

                collection_data = data.get('data', {}).get('collectionByHandle')
                if not collection_data:
                    logger.warning(f"Collection not found: {collection_handle}")
                    break

                products_data = collection_data.get('products', {})
                page_info = products_data.get('pageInfo', {})
                edges = products_data.get('edges', [])

                for edge in edges:
                    product = edge.get('node', {})
                    all_products.append(product)

                # Check if there are more pages
                has_next_page = page_info.get('hasNextPage', False)
                cursor = page_info.get('endCursor')

                logger.info(f"  Page {page}: Fetched {len(edges)} products")

                if has_next_page and page < self.config['MAX_PAGES']:
                    time.sleep(0.5)  # Small delay between pages

            except requests.exceptions.RequestException as e:
                logger.error(f"Error fetching collection {collection_handle} page {page}: {e}")
                break

        logger.info(f"✓ Total fetched from '{collection_handle}': {len(all_products)} products across {page} page(s)")
        return all_products

    def process_product(self, product: Dict, collection_name: str) -> None:
        """Process a single product and check for deals"""
        product_title = product.get('title', 'Unknown')
        product_handle = product.get('handle', '')
        vendor = product.get('vendor', '')

        variants = product.get('variants', {}).get('edges', [])

        for variant_edge in variants:
            variant = variant_edge.get('node', {})

            # FILTER OUT OF STOCK / SOLD OUT PRODUCTS
            # We only have access to availableForSale, not quantityAvailable
            if not variant.get('availableForSale', False):
                continue

            # Get pricing
            price_obj = variant.get('price', {})
            compare_price_obj = variant.get('compareAtPrice')

            if not price_obj:
                continue

            current_price = float(price_obj.get('amount', 0))
            compare_price = float(compare_price_obj.get('amount', 0)) if compare_price_obj else None

            # Create full product name (include variant if not default)
            variant_title = variant.get('title', '')
            full_name = product_title
            if variant_title and variant_title.lower() != 'default title':
                full_name = f"{product_title} - {variant_title}"

            # Calculate discount info
            discount_info = self.calculate_discount_info(current_price, compare_price) if compare_price else None

            # Check if it's a good deal
            is_deal, reason = self.is_good_deal(full_name, discount_info)

            # Store deal information
            deal_data = {
                'name': full_name,
                'vendor': vendor,
                'collection': collection_name,
                'current_price': current_price,
                'original_price': compare_price if compare_price else current_price,
                'savings': discount_info['savings'] if discount_info else 0,
                'discount_percent': discount_info['discount_percent'] if discount_info else 0,
                'url': f"https://{self.config['SHOP_DOMAIN']}/products/{product_handle}",
                'is_deal': is_deal,
                'reason': reason,
                'image_url': product.get('featuredImage', {}).get('url', ''),
                'in_stock': True,  # Only in-stock items reach this point
            }

            self.deals.append(deal_data)

            # LOG DEAL IN REAL-TIME if found
            if is_deal:
                logger.info(f"  🔥 DEAL FOUND: {full_name}")
                logger.info(
                    f"     £{current_price:.2f} (was £{compare_price:.2f}) - Save {discount_info['discount_percent']:.1f}%")

    def scrape_all_collections(self) -> None:
        """Scrape all configured collections with pagination support"""
        logger.info(f"Starting Maplin UK Deals Hunt - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        logger.info(f"Targeting {len(self.config['COLLECTIONS'])} collections")
        logger.info(f"Pagination: Up to {self.config['MAX_PAGES']} pages per collection")
        logger.info(f"Filtering: Strict accessory exclusion + out-of-stock removal")
        logger.info("=" * 80)

        for collection_handle in self.config['COLLECTIONS']:
            deals_before = len(self.get_good_deals())

            logger.info(f"\n📦 Scraping collection: {collection_handle}")
            products = self.fetch_collection_products(collection_handle)

            for product in products:
                self.process_product(product, collection_handle)

            # Show deals found in this collection
            deals_after = len(self.get_good_deals())
            deals_in_collection = deals_after - deals_before
            logger.info(f"  ✅ Deals found in this collection: {deals_in_collection}")
            logger.info(f"  📊 Total deals found so far: {deals_after}")

            # Rate limiting - be respectful
            time.sleep(1)

        logger.info("\n" + "=" * 80)
        logger.info(f"✓ Scraping complete! Processed {len(self.deals)} total product variants")
        logger.info(f"   (Out-of-stock products were automatically excluded)")

    def get_good_deals(self) -> List[Dict]:
        """Return only the deals that passed all criteria"""
        return [deal for deal in self.deals if deal['is_deal']]

    def get_filtered_deals(self) -> List[Dict]:
        """Return deals that were filtered out"""
        return [deal for deal in self.deals if not deal['is_deal']]

    def print_deals_summary(self) -> None:
        """Print a summary of found deals"""
        good_deals = self.get_good_deals()
        filtered = self.get_filtered_deals()

        logger.info("\n" + "=" * 80)
        logger.info("📊 DEALS SUMMARY")
        logger.info("=" * 80)
        logger.info(f"✓ Good Deals Found: {len(good_deals)} (ALL IN STOCK)")
        logger.info(f"✗ Filtered Out: {len(filtered)}")
        logger.info(f"📦 Total Products Checked: {len(self.deals)}")
        logger.info(f"🔍 Note: Out-of-stock products are automatically excluded")

        if good_deals:
            logger.info("\n" + "=" * 80)
            logger.info("🔥 EXCELLENT DEALS FOUND (IN STOCK):")
            logger.info("=" * 80)

            # Sort by discount percentage
            good_deals_sorted = sorted(good_deals, key=lambda x: x['discount_percent'], reverse=True)

            for i, deal in enumerate(good_deals_sorted, 1):
                logger.info(f"\n{i}. {deal['name']}")
                logger.info(f"   Brand: {deal['vendor']}")
                logger.info(f"   Collection: {deal['collection']}")
                logger.info(f"   Price: £{deal['current_price']:.2f} (was £{deal['original_price']:.2f})")
                logger.info(f"   Discount: {deal['discount_percent']:.1f}% (Save £{deal['savings']:.2f})")
                logger.info(f"   URL: {deal['url']}")
        else:
            logger.info("\n❌ No deals found matching criteria")
            logger.info("   Try lowering discount thresholds or checking more collections")

    def save_to_json(self, filename: str = 'maplin_deals.json') -> str:
        """Save deals to JSON file"""
        output_data = {
            'scraped_at': datetime.now().isoformat(),
            'total_products': len(self.deals),
            'good_deals_count': len(self.get_good_deals()),
            'filtered_count': len(self.get_filtered_deals()),
            'criteria': {
                'min_discount_percent': self.config['MIN_DISCOUNT_PERCENT'],
                'min_savings_amount': self.config['MIN_SAVINGS_AMOUNT'],
                'min_price': self.config['MIN_PRICE'],
                'max_price': self.config['MAX_PRICE'],
            },
            'good_deals': self.get_good_deals(),
            'filtered_deals': self.get_filtered_deals(),
        }

        # Use current directory to be cross-platform compatible
        filepath = os.path.join(os.getcwd(), filename)
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(output_data, f, indent=2, ensure_ascii=False)

        logger.info(f"\n💾 Results saved to: {filepath}")
        return filepath

    def save_to_csv(self, filename: str = 'maplin_deals.csv') -> str:
        """Save good deals to CSV file"""
        good_deals = self.get_good_deals()

        if not good_deals:
            logger.warning("No deals to export to CSV")
            return None

        # Use current directory to be cross-platform compatible
        filepath = os.path.join(os.getcwd(), filename)

        # Define CSV columns (removed quantity_available since we don't have access)
        fieldnames = [
            'name',
            'vendor',
            'collection',
            'current_price',
            'original_price',
            'savings',
            'discount_percent',
            'url',
            'image_url',
        ]

        with open(filepath, 'w', newline='', encoding='utf-8') as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            writer.writeheader()

            for deal in good_deals:
                row = {
                    'name': deal['name'],
                    'vendor': deal['vendor'],
                    'collection': deal['collection'],
                    'current_price': f"£{deal['current_price']:.2f}",
                    'original_price': f"£{deal['original_price']:.2f}",
                    'savings': f"£{deal['savings']:.2f}",
                    'discount_percent': f"{deal['discount_percent']:.1f}%",
                    'url': deal['url'],
                    'image_url': deal.get('image_url', ''),
                }
                writer.writerow(row)

        logger.info(f"💾 CSV saved to: {filepath}")
        return filepath


def main():
    """Main execution function"""
    scraper = MaplinDealsHunter()

    # Scrape all collections
    scraper.scrape_all_collections()

    # Print summary
    scraper.print_deals_summary()

    # Save results to JSON
    json_file = scraper.save_to_json('maplin_deals.json')

    # Save results to CSV
    csv_file = scraper.save_to_csv('maplin_deals.csv')

    # Copy to outputs directory if it exists (for Claude environment)
    import shutil
    outputs_dir = '/mnt/user-data/outputs'

    if os.path.exists(outputs_dir):
        if json_file:
            output_json = os.path.join(outputs_dir, 'maplin_deals.json')
            shutil.copy(json_file, output_json)
            logger.info(f"📁 JSON copy saved to outputs: {output_json}")

        if csv_file:
            output_csv = os.path.join(outputs_dir, 'maplin_deals.csv')
            shutil.copy(csv_file, output_csv)
            logger.info(f"📁 CSV copy saved to outputs: {output_csv}")
    else:
        logger.info(f"📁 Files saved to current directory: {os.getcwd()}")


if __name__ == "__main__":
    main()