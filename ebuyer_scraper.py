#!/usr/bin/env python3
"""
Ebuyer UK High-Value Electronics Deals Hunter
Scrapes Ebuyer.com for high-value electronics deals using their REST API
Filters out accessories, refurbished items, and out-of-stock products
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


class EbuyerDealsHunter:
    """Scraper for finding high-value electronics deals on Ebuyer UK"""

    def __init__(self):
        self.config = {
            # API Configuration
            'API_URL': 'https://www.ebuyer.com/product/getforcategory',
            'BASE_URL': 'https://www.ebuyer.com',

            # Deal Criteria
            'MIN_DISCOUNT_PERCENT': 5.0,  # Minimum 5% discount
            'MIN_SAVINGS_AMOUNT': 10.0,  # Minimum £10 savings
            'MIN_PRICE': 15.0,  # Minimum £15 price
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

            # Accessories to EXCLUDE (these will be filtered out)
            'EXCLUDE_KEYWORDS': [
                # Bags (ALL TYPES - EXPANDED)
                'bag', 'laptop bag', 'computer bag', 'tablet bag', 'phone bag',
                'messenger bag', 'shoulder bag', 'briefcase', 'satchel', 'tote',
                'document bag', 'business bag', 'travel bag', 'gym bag',
                'backpack', 'rucksack', 'knapsack', 'daypack',

                # Cases & Protection (EXPANDED)
                'case', 'phone case', 'tablet case', 'laptop case', 'hard case',
                'protective case', 'cover', 'screen protector', 'glass protector',
                'tempered glass', 'protector', 'skin', 'decal', 'sticker', 'wrap',
                'sleeve', 'pouch', 'carrying case', 'travel case',
                'flip case', 'wallet case', 'folio case', 'book case', 'clear case',
                'silicone case', 'rubber case', 'tpu case', 'bumper case',
                'film', 'screen film', 'protective film', 'privacy film',
                'back cover', 'rear cover', 'front cover', 'housing',
                'computer case', 'ray computer case', 'document case',

                # Cables & Connectors
                'cable', 'usb cable', 'hdmi cable', 'charging cable', 'data cable',
                'aux cable', 'audio cable', 'video cable', 'power cable', 'lead',
                'extension cable', 'adapter cable', 'lightning cable', 'usb-c cable',
                'micro usb cable', 'thunderbolt cable', 'ethernet cable', 'coaxial cable',
                'connector', 'dongle', 'converter', 'splitter', 'cord', 'wire',

                # Chargers & Power
                'charger', 'charging adapter', 'power adapter', 'wall charger',
                'car charger', 'wireless charger', 'charging pad', 'charging dock',
                'power bank', 'portable charger', 'battery pack', 'charging station',
                'batteries', 'battery', 'aa battery', 'aaa battery', 'rechargeable battery',
                'charging cable', 'charging kit', 'power supply', 'ac adapter',

                # Phone Screens & Display Parts
                'screen', 'display screen', 'lcd screen', 'oled screen',
                'replacement screen', 'digitizer', 'touch screen', 'screen assembly',
                'screen replacement', 'display replacement',

                # Mounts & Stands
                'mount', 'mounting bracket', 'wall mount', 'desk mount', 'car mount',
                'stand', 'phone stand', 'tablet stand', 'laptop stand', 'desktop stand',
                'holder', 'grip', 'cradle', 'dock', 'docking station', 'charging dock',
                'tripod mount', 'bike mount', 'dashboard mount', 'magnetic mount',

                # Input Devices (Low-Value)
                'keyboard', 'wireless keyboard', 'mechanical keyboard',
                'mouse', 'wireless mouse', 'trackpad', 'mousepad',
                'stylus', 'pen', 'apple pencil', 's pen', 'digital pen',

                # Small Accessories
                'remote', 'remote control', 'strap', 'wrist strap', 'lanyard',
                'band', 'watch band', 'replacement band', 'armband',
                'cleaning kit', 'cleaning cloth', 'microfiber cloth', 'wipes',
                'lens cap', 'lens cover', 'lens hood', 'lens cloth',
                'filter', 'lens filter', 'nd filter', 'uv filter', 'polarizer',
                'memory card', 'sd card', 'microsd', 'flash drive', 'usb stick',
                'sim card', 'sim tray', 'sim tool', 'ejector pin',

                # Hubs & Splitters
                'hub', 'usb hub', 'port hub', 'hdmi splitter', 'multi-port hub',
                'audio splitter', 'y-splitter', 'switch', 'selector',

                # Earbuds/Headphone Accessories
                'ear tips', 'ear cushions', 'replacement pads', 'foam tips',
                'ear hooks', 'ear wings', 'silicone tips',

                # Storage Accessories
                'card reader', 'usb adapter', 'otg adapter',

                # Gaming Accessories
                'controller case', 'controller skin', 'thumbstick', 'grip',
                'cooling fan', 'console stand',

                # Generic Low-Value Terms
                'accessory', 'accessories', 'attachment', 'spare part', 'replacement part',
                'tip', 'nib', 'refill', 'cartridge', 'ink cartridge',
                'wiring', 'clip', 'clamp', 'bracket', 'adapter',
                'repair kit', 'tool kit', 'screwdriver', 'opening tool',
                'organizer', 'storage box', 'cable organizer',

                # Furniture accessories
                'desk pad', 'mouse pad', 'wrist rest', 'monitor arm',
                'cable management', 'cable tray',
            ],

            # Categories to scrape
            'CATEGORIES': {
                'computing': 'EBUY_COMPUTER',
                'smartphones_tablets': 'EBUY_SMARTPHONES',
                'monitors': 'EBUY_MONITORS',
                'consoles': 'EBUY_CONSOLES',
                'gaming_pcs': 'EBUY_GAMINGPCS',
                'games': 'EBUY_GAMES',
                'collectibles': 'EBUY_COLLECTIBLES',
                'retro_gaming': 'EBUY_RETRO GAMING',
                'vr': 'EBUY_VR',
                'lego': 'EBUY_BRALEGO',
                'televisions': 'EBUY_TELEVISIONS',
                'tv_audio': 'EBUY_VISUAL',
                'headphones': 'EBUY_HEADPHONES',
                'smart_watches': 'EBUY_WEARABLETECHNOLOGY',
                'smart_tech': 'EBUY_SMARTTECH',
            },

            # Pagination settings
            'PRODUCTS_PER_PAGE': 60,
            'MAX_PAGES': 10,  # Maximum pages to scrape per category
        }

        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/144.0.0.0 Safari/537.36',
            'Accept': 'application/json, text/javascript, */*; q=0.01',
            'Accept-Language': 'en-US,en;q=0.9',
            'X-Requested-With': 'XMLHttpRequest',
        }

        self.deals = []

    def is_high_value_electronics(self, product_name: str) -> bool:
        """Check if product is a high-value electronics item"""
        name_lower = product_name.lower()
        return any(keyword in name_lower for keyword in self.config['INCLUDE_KEYWORDS'])

    def is_accessory(self, product_name: str) -> bool:
        """
        Check if product is an accessory (to be filtered out)
        Uses compound keyword detection to catch accessories that contain electronics terms
        """
        name_lower = product_name.lower()

        # CRITICAL: Check for compound accessory patterns FIRST
        # These are accessories that contain electronics keywords (e.g., "laptop bag")
        compound_accessory_patterns = [
            'laptop bag', 'laptop case', 'laptop sleeve', 'laptop backpack',
            'laptop pouch', 'laptop carrier', 'laptop holder',
            'computer bag', 'computer case', 'computer sleeve', 'computer backpack',
            'tablet bag', 'tablet case', 'tablet sleeve', 'tablet pouch',
            'phone bag', 'phone case', 'phone sleeve', 'phone pouch',
            'monitor bag', 'monitor case',
            'camera bag', 'camera case', 'camera sleeve', 'camera pouch',
            'headphone case', 'headphone bag', 'headphone pouch',
            'speaker bag', 'speaker case',
            'drone bag', 'drone case',
            'gaming bag', 'gaming case',
            'document bag', 'document case', 'document laptop',
            'carrying bag', 'carrying case', 'travel bag', 'travel case',
            'protective bag', 'protective case', 'protection bag',
            'storage bag', 'storage case',
        ]

        # If any compound pattern matches, it's definitely an accessory
        if any(pattern in name_lower for pattern in compound_accessory_patterns):
            return True

        # Check for standalone accessory keywords
        if any(keyword in name_lower for keyword in self.config['EXCLUDE_KEYWORDS']):
            # But make sure it's not a high-value item that happens to have an accessory word
            # (e.g., "Surface Laptop" contains "laptop" but also "face" from "surface")
            if self.is_high_value_electronics(product_name):
                return False
            return True

        return False

    def is_refurbished(self, product_name: str, product_url: str) -> bool:
        """Check if product is refurbished"""
        name_lower = product_name.lower()
        url_lower = product_url.lower()

        return 'refurbished' in name_lower or '/refurbished-' in url_lower

    def is_in_stock(self, product: Dict) -> bool:
        """Check if product is in stock"""
        # If hidePrice is True, product is likely out of stock
        if product.get('hidePrice', False):
            return False

        # If nonBuyableProductText has value, product cannot be bought
        if product.get('nonBuyableProductText'):
            return False

        return True

    def calculate_discount_info(self, product: Dict) -> Optional[Dict]:
        """Extract discount information from product"""
        current_price = product.get('priceUnFormatted', 0)
        original_price = None

        # Check for ticketPrice (original price before discount)
        if product.get('showTicketPrice', False) and product.get('ticketPrice'):
            # ticketPrice comes as string like "£99.99", need to parse it
            ticket_price_str = product.get('ticketPrice', '£0')
            try:
                original_price = float(ticket_price_str.replace('£', '').replace(',', ''))
            except:
                original_price = None

        # Also check sizeVariants for pricing info
        if not original_price:
            variants = product.get('sizeVariants', [])
            if variants and len(variants) > 0:
                variant = variants[0]
                ticket_price = variant.get('ticketPrice', 0)
                selling_price = variant.get('sellingPrice', 0)
                if ticket_price and ticket_price > selling_price:
                    original_price = ticket_price
                    current_price = selling_price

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
        """
        Determine if a product is a good deal based on criteria
        Returns (is_deal, reason)
        """
        product_name = product.get('name', '')
        product_url = product.get('url', '')

        # Filter out refurbished items
        if self.is_refurbished(product_name, product_url):
            return False, "Refurbished (Filtered)"

        # Filter out out-of-stock items
        if not self.is_in_stock(product):
            return False, "Out of Stock (Filtered)"

        # Filter out accessories
        if self.is_accessory(product_name):
            return False, "Accessory (Filtered)"

        # Must be high-value electronics
        if not self.is_high_value_electronics(product_name):
            return False, "Not High-Value Electronics"

        # Calculate discount info
        discount_info = self.calculate_discount_info(product)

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

    def fetch_category_products(self, category_name: str, category_id: str) -> List[Dict]:
        """Fetch products from a category with pagination"""
        all_products = []
        page = 1

        params = {
            'categoryId': category_id,
            'page': page,
            'productsPerPage': self.config['PRODUCTS_PER_PAGE'],
            'sortOption': 'rank',
            'selectedFilters': '',
            'isSearch': 'false',
            'searchText': '',
            'columns': '4',
            'mobileColumns': '2',
            'clearFilters': 'false',
            'pathName': '',
            'searchTermCategory': '',
            'selectedCurrency': 'GBP',
            'portalSiteId': '442',
            'searchCategory': '',
        }

        try:
            # Get first page to determine total pages
            response = requests.get(
                self.config['API_URL'],
                headers=self.headers,
                params=params,
                timeout=30
            )
            response.raise_for_status()
            data = response.json()

            products = data.get('products', [])
            all_products.extend(products)

            total_pages = data.get('numberOfPages', 1)
            total_products = data.get('numberOfProducts', 0)

            logger.info(f"  Category has {total_products} products across {total_pages} pages")
            logger.info(f"  Page 1: Fetched {len(products)} products")

            # Fetch remaining pages
            max_pages_to_fetch = min(total_pages, self.config['MAX_PAGES'])

            for page in range(2, max_pages_to_fetch + 1):
                params['page'] = page

                response = requests.get(
                    self.config['API_URL'],
                    headers=self.headers,
                    params=params,
                    timeout=30
                )
                response.raise_for_status()
                data = response.json()

                products = data.get('products', [])
                all_products.extend(products)

                logger.info(f"  Page {page}: Fetched {len(products)} products")

                # Rate limiting
                time.sleep(0.5)

        except requests.exceptions.RequestException as e:
            logger.error(f"Error fetching category {category_name}: {e}")

        logger.info(f"✓ Total fetched from '{category_name}': {len(all_products)} products")
        return all_products

    def process_product(self, product: Dict, category_name: str) -> None:
        """Process a single product and check for deals"""
        product_name = product.get('name', 'Unknown')
        product_url = product.get('url', '')
        brand = product.get('brand', '')

        # Get current price
        current_price = product.get('priceUnFormatted', 0)

        # Calculate discount info
        discount_info = self.calculate_discount_info(product)

        # Get original price
        original_price = discount_info['original_price'] if discount_info else current_price
        savings = discount_info['savings'] if discount_info else 0
        discount_percent = discount_info['discount_percent'] if discount_info else 0

        # Check if it's a good deal
        is_deal, reason = self.is_good_deal(product)

        # Full product URL
        full_url = f"{self.config['BASE_URL']}{product_url}"

        # Store deal information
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
            'image_url': product.get('image', ''),
            'in_stock': self.is_in_stock(product),
        }

        self.deals.append(deal_data)

        # LOG DEAL IN REAL-TIME if found
        if is_deal:
            logger.info(f"  🔥 DEAL FOUND: {product_name}")
            logger.info(f"     £{current_price:.2f} (was £{original_price:.2f}) - Save {discount_percent:.1f}%")

    def scrape_all_categories(self) -> None:
        """Scrape all configured categories"""
        logger.info(f"Starting Ebuyer UK Deals Hunt - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        logger.info(f"Targeting {len(self.config['CATEGORIES'])} categories")
        logger.info(f"Pagination: Up to {self.config['MAX_PAGES']} pages per category")
        logger.info(f"Filtering: Accessories + Refurbished + Out-of-Stock removal")
        logger.info("=" * 80)

        for category_name, category_id in self.config['CATEGORIES'].items():
            deals_before = len(self.get_good_deals())

            logger.info(f"\n📦 Scraping category: {category_name} ({category_id})")
            products = self.fetch_category_products(category_name, category_id)

            for product in products:
                self.process_product(product, category_name)

            # Show deals found in this category
            deals_after = len(self.get_good_deals())
            deals_in_category = deals_after - deals_before
            logger.info(f"  ✅ Deals found in this category: {deals_in_category}")
            logger.info(f"  📊 Total deals found so far: {deals_after}")

            # Rate limiting - be respectful
            time.sleep(1)

        logger.info("\n" + "=" * 80)
        logger.info(f"✓ Scraping complete! Processed {len(self.deals)} total products")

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

        if good_deals:
            logger.info("\n" + "=" * 80)
            logger.info("🔥 EXCELLENT DEALS FOUND (IN STOCK):")
            logger.info("=" * 80)

            # Sort by discount percentage
            good_deals_sorted = sorted(good_deals, key=lambda x: x['discount_percent'], reverse=True)

            for i, deal in enumerate(good_deals_sorted, 1):
                logger.info(f"\n{i}. {deal['name']}")
                logger.info(f"   Brand: {deal['brand']}")
                logger.info(f"   Category: {deal['category']}")
                logger.info(f"   Price: £{deal['current_price']:.2f} (was £{deal['original_price']:.2f})")
                logger.info(f"   Discount: {deal['discount_percent']:.1f}% (Save £{deal['savings']:.2f})")
                logger.info(f"   URL: {deal['url']}")
        else:
            logger.info("\n❌ No deals found matching criteria")
            logger.info("   Try lowering discount thresholds or checking more categories")

    def save_to_json(self, filename: str = 'ebuyer_deals.json') -> str:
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

        filepath = os.path.join(os.getcwd(), filename)
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(output_data, f, indent=2, ensure_ascii=False)

        logger.info(f"\n💾 Results saved to: {filepath}")
        return filepath

    def save_to_csv(self, filename: str = 'ebuyer_deals.csv') -> str:
        """Save good deals to CSV file"""
        good_deals = self.get_good_deals()

        if not good_deals:
            logger.warning("No deals to export to CSV")
            return None

        filepath = os.path.join(os.getcwd(), filename)

        fieldnames = [
            'name',
            'brand',
            'category',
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
                    'brand': deal['brand'],
                    'category': deal['category'],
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
    scraper = EbuyerDealsHunter()

    # Scrape all categories
    scraper.scrape_all_categories()

    # Print summary
    scraper.print_deals_summary()

    # Save results to JSON
    json_file = scraper.save_to_json('ebuyer_deals.json')

    # Save results to CSV
    csv_file = scraper.save_to_csv('ebuyer_deals.csv')

    # Copy to outputs directory if it exists (for Claude environment)
    import shutil
    outputs_dir = '/mnt/user-data/outputs'

    if os.path.exists(outputs_dir):
        if json_file:
            output_json = os.path.join(outputs_dir, 'ebuyer_deals.json')
            shutil.copy(json_file, output_json)
            logger.info(f"📁 JSON copy saved to outputs: {output_json}")

        if csv_file:
            output_csv = os.path.join(outputs_dir, 'ebuyer_deals.csv')
            shutil.copy(csv_file, output_csv)
            logger.info(f"📁 CSV copy saved to outputs: {output_csv}")
    else:
        logger.info(f"📁 Files saved to current directory: {os.getcwd()}")


if __name__ == "__main__":
    main()