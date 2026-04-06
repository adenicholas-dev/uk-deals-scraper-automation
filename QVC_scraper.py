"""
QVC UK High-Value Electronics Deals Scraper - ALL-IN-ONE VERSION
==================================================================
Targets discounted electronics, filters out accessories, focuses on best value items

REQUIREMENTS:
    pip install selenium webdriver-manager

USAGE:
    python qvc_deals_hunter.py

CUSTOMIZATION:
    Edit the CONFIG section below to adjust your preferences
"""

import time
import json
import csv
from datetime import datetime
from typing import List, Dict
import re

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import TimeoutException, NoSuchElementException

# ============================================================================
# ⚙️ CONFIGURATION - EDIT THESE SETTINGS
# ============================================================================

CONFIG = {
    # CATEGORY URLS - Add your target QVC pages here
    'URLS': [
        "https://www.qvcuk.com/electronics/tvs-and-accessories/_/N-lfov/c.html?qq=mh",
        "https://www.qvcuk.com/electronics/laptops-pcs-and-accessories/_/N-lfor/c.html",
        "https://www.qvcuk.com/electronics/ipads-and-tablets/_/N-lfq4/c.html",
        "https://www.qvcuk.com/electronics/phones-and-accessories/_/N-lfou/c.html",
        "https://www.qvcuk.com/electronics/audio-and-music/_/N-lfop/c.html",
        "https://www.qvcuk.com/electronics/smart-tech/_/N-6n52gg/c.html",
        "https://www.qvcuk.com/garden-and-leisure/security/_/N-lfowZ1z13zy6/c.html",
        "https://www.qvcuk.com/electronics/hobbies-and-gaming/_/N-c2keih/c.html?limit=96&ro=lfofZc2keih&navSrc=REFINE&qq=mh#plModule",
        "https://www.qvcuk.com/electronics/connected-home/_/N-1naxo02/c.html?limit=96&ro=lfofZ1naxo02&navSrc=REFINE&qq=mh#plModule",
        "https://www.qvcuk.com/home-and-kitchen/ninja/_/N-lfnuZbywrwg/c.html?qq=mh",
        "https://www.qvcuk.com/home-and-kitchen/kitchen/small-appliances/_/N-lfnzZ1z13xtt/c.html?qq=mh",
        # ADD MORE URLS HERE
    ],


    # DEAL FILTERS
    'MIN_DISCOUNT_PERCENT': 5,  # Minimum 15% discount
    'MIN_SAVINGS': 10,  # Must save at least £20
    'MIN_PRICE': 10,  # Original price must be £50+ (high-value)
    'MAX_PRICE': None,  # Maximum price you'll pay (None = no limit, or e.g., 1000)

    # SCRAPING SETTINGS
    'HEADLESS': True,  # True = no browser window (faster), False = see browser
    'PAGE_DELAY': 3,  # Seconds between pages (be respectful!)
    'PAGE_TIMEOUT': 15,  # Seconds to wait for page load

    # OUTPUT SETTINGS
    'SAVE_JSON': True,  # Save JSON file
    'SAVE_CSV': True,  # Save CSV file
    'PRINT_TOP_N': 5,  # Print top N deals to console
    'SORT_BY': 'discount_percent',  # Options: 'discount_percent', 'savings', 'rating', 'price'

    # ACCESSORIES TO EXCLUDE (these will be filtered out)
    'EXCLUDE_KEYWORDS': [
        'cable', 'charger', 'case', 'cover', 'adapter', 'mount', 'stand',
        'holder', 'stylus', 'pen', 'protector', 'screen protector', 'skin',
        'bag', 'sleeve', 'dock', 'dongle', 'hub', 'keyboard', 'mouse',
        'remote', 'batteries', 'battery', 'strap', 'band', 'cleaning',
        'cloth', 'wire', 'connector', 'extension', 'splitter', 'headphone jack',
        'aux cable', 'usb cable', 'hdmi cable', 'backup device', 'tip',
    ],

    # HIGH-VALUE ELECTRONICS TO INCLUDE (must have at least one)
    'INCLUDE_KEYWORDS': [
        # TVs and Displays (including brands)
        'tv', 'television', 'smart tv', 'monitor', 'display', 'projector',
        'hisense', 'samsung', 'lg', 'sony', 'panasonic', 'toshiba', 'philips',
        'tcl', 'vizio', 'sharp', 'qled', 'oled', 'led tv', '4k tv', '8k tv',
        # Computers
        'laptop', 'macbook', 'imac', 'pc', 'desktop', 'chromebook',
        'dell', 'hp laptop', 'lenovo', 'asus', 'acer', 'microsoft surface',
        # Tablets and Readers
        'tablet', 'ipad', 'kindle', 'e-reader', 'fire tablet',
        # Phones
        'iphone', 'smartphone', 'phone', 'samsung galaxy', 'pixel phone',
        # Audio
        'headphones', 'earbuds', 'airpods', 'speaker', 'soundbar', 'receiver',
        'amplifier', 'turntable', 'bose', 'sony', 'jbl', 'beats', 'sennheiser',
        # Gaming
        'playstation', 'xbox', 'nintendo', 'console', 'gaming', 'ps5', 'ps4',
        # Smart Devices
        'smart watch', 'apple watch', 'fitbit', 'fitness tracker',
        'alexa', 'echo', 'google home', 'nest', 'ring doorbell',
        # Peripherals (high-value only)
        'printer', 'scanner', 'webcam', 'microphone', 'hp printer','all-in-one wireless printer',
        # Cameras
        'camera', 'gopro', 'drone', 'canon', 'nikon', 'fujifilm',
        # kitchen tools
        'air fryer', 'multi-cooker', 'ice cream machine', 'BBQ grill', 'blender', 'juicer', 'toaster', 'maker',
        'blender', 'grater', 'kettle', 'mixer', 'breadmaker'
    ],
}


# ============================================================================
# 🤖 SCRAPER CLASS
# ============================================================================

class QVCDealsHunter:
    """Scraper focused on finding high-value electronics deals"""

    def __init__(self, config: Dict):
        """Initialize with configuration"""
        self.config = config
        self.driver = None
        self.deals = []
        self.all_products = []  # Store ALL scraped products for debugging

    def setup_driver(self):
        """Setup Chrome WebDriver with anti-detection measures"""
        options = Options()

        if self.config['HEADLESS']:
            options.add_argument('--headless=new')

        # Anti-detection measures
        options.add_argument('--disable-blink-features=AutomationControlled')
        options.add_experimental_option("excludeSwitches", ["enable-automation"])
        options.add_experimental_option('useAutomationExtension', False)
        options.add_argument(
            '--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')
        options.add_argument('--disable-gpu')
        options.add_argument('--no-sandbox')
        options.add_argument('--disable-dev-shm-usage')
        options.add_argument('--window-size=1920,1080')
        options.add_argument('--disable-extensions')
        options.add_argument('--disable-popup-blocking')

        self.driver = webdriver.Chrome(options=options)

        # Hide webdriver detection
        self.driver.execute_cdp_cmd('Network.setUserAgentOverride', {
            "userAgent": 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })
        self.driver.execute_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")

        print("✓ WebDriver initialized")

    def parse_price(self, price_text: str) -> float:
        """Extract numeric price from text like '£74.80'"""
        try:
            return float(re.sub(r'[£,]', '', price_text.strip()))
        except:
            return 0.0

    def calculate_discount_percent(self, original: float, sale: float) -> float:
        """Calculate discount percentage"""
        if original > 0:
            return ((original - sale) / original) * 100
        return 0.0

    def is_accessory(self, product_name: str) -> bool:
        """Check if product is an accessory (to be filtered out)"""
        name_lower = product_name.lower()

        # First check if it's a high-value item - if so, it's NOT an accessory
        if self.is_high_value_electronics(product_name):
            return False

        return any(keyword in name_lower for keyword in self.config['EXCLUDE_KEYWORDS'])

    def is_high_value_electronics(self, product_name: str) -> bool:
        """Check if product is high-value electronics"""
        name_lower = product_name.lower()
        return any(keyword in name_lower for keyword in self.config['INCLUDE_KEYWORDS'])

    def is_good_deal(self, product: Dict) -> bool:
        """Determine if a product is a good deal"""
        # Filter out accessories
        if self.is_accessory(product['name']):
            return False

        # Must be actual electronics
        if not self.is_high_value_electronics(product['name']):
            return False

        # Must have a discount
        if product['original_price'] <= 0 or product['sale_price'] <= 0:
            return False

        # Apply thresholds
        meets_discount = product['discount_percent'] >= self.config['MIN_DISCOUNT_PERCENT']
        meets_savings = product['savings'] >= self.config['MIN_SAVINGS']
        meets_min_price = product['original_price'] >= self.config['MIN_PRICE']

        # Apply max price if set
        if self.config['MAX_PRICE']:
            meets_max_price = product['sale_price'] <= self.config['MAX_PRICE']
        else:
            meets_max_price = True

        return meets_discount and meets_savings and meets_min_price and meets_max_price

    def extract_product_data(self, element) -> Dict:
        """Extract data from a single product element"""
        try:
            # Check stock status FIRST - filter out out of stock items
            try:
                # Look for out of stock indicators
                stock_elem = element.find_element(By.CSS_SELECTOR,
                                                  '.productAvailability, .stock-status, [class*="outOfStock"], [class*="out-of-stock"]')
                stock_text = stock_elem.text.lower()
                if 'out of stock' in stock_text or 'unavailable' in stock_text or 'sold out' in stock_text:
                    return None  # Skip out of stock items
            except:
                # No out of stock indicator found, assume in stock
                pass

            # Check for "In Stock" positive indicator
            in_stock = False
            try:
                stock_elem = element.find_element(By.CSS_SELECTOR, '.productAvailability, .stock-status')
                stock_text = stock_elem.text.lower()
                if 'in stock' in stock_text:
                    in_stock = True
            except:
                # Assume in stock if no indicator found
                in_stock = True

            # If we explicitly found it's out of stock, skip it
            if not in_stock:
                return None

            # Product ID
            product_id = element.get_attribute('data-item-id') or element.get_attribute('data-cnstrc-item-id') or ''

            # Stock status check - skip if out of stock
            stock_status = element.get_attribute('data-item-spc') or ''
            # Note: Need to determine what values indicate out of stock
            # Common values seen: "ASP", "F2" - assuming these are IN STOCK for now

            # Product Name - try multiple selectors with better fallbacks
            product_name = ''
            try:
                # Try visible product description first
                name_elem = element.find_element(By.CSS_SELECTOR, 'p.productDesc[aria-hidden="false"]')
                product_name = name_elem.text.strip()
            except:
                pass

            if not product_name:
                try:
                    # Try any product description
                    name_elem = element.find_element(By.CSS_SELECTOR, 'p.productDesc')
                    product_name = name_elem.text.strip()
                except:
                    pass

            if not product_name:
                try:
                    # Try data attribute
                    product_name = element.get_attribute('data-cnstrc-item-name') or ''
                except:
                    pass

            if not product_name:
                try:
                    # Try finding any link text within the product
                    name_elem = element.find_element(By.CSS_SELECTOR, 'a.productInfo, a[data-prod-id]')
                    product_name = name_elem.get_attribute('title') or name_elem.text.strip()
                except:
                    pass

            # If still no name, skip this product
            if not product_name:
                print(f"      ⚠ Skipping - No product name found")
                return None

            # Product URL
            try:
                link_elem = element.find_element(By.CSS_SELECTOR, 'a[data-prod-id]')
                product_url = link_elem.get_attribute('href')
            except:
                try:
                    link_elem = element.find_element(By.CSS_SELECTOR, 'div.productInfoWrapper a')
                    product_url = link_elem.get_attribute('href')
                except:
                    product_url = ''

            # Make sure URL is absolute
            if product_url and not product_url.startswith('http'):
                product_url = 'https://www.qvcuk.com' + product_url

            # Sale Price - try multiple approaches
            sale_price = 0.0
            try:
                sale_price_elem = element.find_element(By.CLASS_NAME, 'priceSell')
                sale_price = self.parse_price(sale_price_elem.text)
            except:
                try:
                    # Try data attribute
                    sale_price = float(element.get_attribute('data-cnstrc-item-price') or 0)
                except:
                    sale_price = 0.0

            # Original Price - look for priceOld with aria-hidden span
            original_price = sale_price  # Default to sale price
            try:
                # Try to find the aria-hidden span inside priceOld (this is where QVC hides the original price)
                old_price_elem = element.find_element(By.CSS_SELECTOR, '.priceOld span[aria-hidden="true"]')
                original_price_text = old_price_elem.text.strip()
                if original_price_text:
                    original_price = self.parse_price(original_price_text)
                else:
                    raise NoSuchElementException("Empty price")
            except:
                # Fallback: try just .priceOld and extract the price from full text
                try:
                    old_price_elem = element.find_element(By.CSS_SELECTOR, '.priceOld')
                    old_price_text = old_price_elem.text.strip()
                    # The text might be "£399.99, was, £399.99" so we parse it
                    original_price = self.parse_price(old_price_text.split(',')[0])
                except:
                    # No discount found
                    original_price = sale_price

            # Calculate discount
            discount_percent = self.calculate_discount_percent(original_price, sale_price)
            savings = original_price - sale_price

            # Image URL - try multiple approaches
            image_url = ''
            try:
                img_elem = element.find_element(By.CSS_SELECTOR, 'img.lazyloaded[data-src]')
                image_url = img_elem.get_attribute('data-src')
            except:
                try:
                    img_elem = element.find_element(By.CSS_SELECTOR, 'img[data-src]')
                    image_url = img_elem.get_attribute('data-src')
                except:
                    try:
                        img_elem = element.find_element(By.CSS_SELECTOR, 'img')
                        image_url = img_elem.get_attribute('src')
                    except:
                        image_url = ''

            # Make sure image URL is absolute
            if image_url and not image_url.startswith('http'):
                if image_url.startswith('//'):
                    image_url = 'https:' + image_url
                elif image_url.startswith('/'):
                    image_url = 'https://www.qvcuk.com' + image_url

            # Shipping cost
            try:
                shipping_elem = element.find_element(By.CLASS_NAME, 'productShippingHandlingCharge')
                shipping_text = shipping_elem.text
                shipping_cost = self.parse_price(shipping_text.replace('+P&P:', '').strip())
            except:
                shipping_cost = 0.0

            # Rating
            try:
                stars_elem = element.find_element(By.CSS_SELECTOR, '.stars span')
                width_style = stars_elem.get_attribute('style')
                rating_match = re.search(r'(\d+\.?\d*)%', width_style)
                rating = float(rating_match.group(1)) / 20 if rating_match else 0.0
            except:
                rating = 0.0

            # Review count
            try:
                reviews_elem = element.find_element(By.CSS_SELECTOR, '.productNumberOfReviews span[aria-hidden="true"]')
                reviews_text = reviews_elem.text
                review_count = int(re.sub(r'[^0-9]', '', reviews_text))
            except:
                review_count = 0

            # Easy Pay
            try:
                easy_pay_elem = element.find_element(By.CLASS_NAME, 'productEZPay')
                easy_pay = easy_pay_elem.text.strip()
            except:
                easy_pay = ''

            return {
                'product_id': product_id,
                'name': product_name,
                'url': product_url,
                'sale_price': sale_price,
                'original_price': original_price,
                'discount_percent': discount_percent,
                'savings': savings,
                'image_url': image_url,
                'shipping_cost': shipping_cost,
                'total_cost': sale_price + shipping_cost,
                'rating': rating,
                'review_count': review_count,
                'easy_pay': easy_pay,
                'in_stock': in_stock,
                'scraped_at': datetime.now().isoformat()
            }

        except Exception as e:
            return None

    def scrape_page(self, url: str) -> List[Dict]:
        """Scrape products from a single page"""
        print(f"\n{'=' * 80}")
        print(f"Scraping: {url}")
        print(f"{'=' * 80}")

        try:
            self.driver.get(url)
            wait = WebDriverWait(self.driver, self.config['PAGE_TIMEOUT'])
            wait.until(EC.presence_of_element_located((By.CLASS_NAME, "galleryItem")))
            time.sleep(2)

            product_elements = self.driver.find_elements(By.CLASS_NAME, "galleryItem")
            print(f"Found {len(product_elements)} products on page")

            page_products = []

            for idx, product_elem in enumerate(product_elements, 1):
                try:
                    product_data = self.extract_product_data(product_elem)

                    if product_data:
                        page_products.append(product_data)

                        status = "✓ GOOD DEAL" if self.is_good_deal(product_data) else "✗ Filtered"
                        print(f"\n{idx}. {status}")
                        print(f"   Name: {product_data['name'][:80]}{'...' if len(product_data['name']) > 80 else ''}")
                        print(
                            f"   Price: £{product_data['sale_price']:.2f} (was £{product_data['original_price']:.2f})")
                        print(
                            f"   Discount: {product_data['discount_percent']:.1f}% (Save £{product_data['savings']:.2f})")
                        if not self.is_good_deal(product_data):
                            # Show why it was filtered
                            reasons = []
                            if self.is_accessory(product_data['name']):
                                reasons.append("Accessory")
                            if not self.is_high_value_electronics(product_data['name']):
                                reasons.append(f"Not high-value electronics (checked: '{product_data['name'][:50]}')")
                            if product_data['discount_percent'] < self.config['MIN_DISCOUNT_PERCENT']:
                                reasons.append(f"Discount too low (<{self.config['MIN_DISCOUNT_PERCENT']}%)")
                            if product_data['savings'] < self.config['MIN_SAVINGS']:
                                reasons.append(f"Savings too low (<£{self.config['MIN_SAVINGS']})")
                            if product_data['original_price'] < self.config['MIN_PRICE']:
                                reasons.append(f"Price too low (<£{self.config['MIN_PRICE']})")
                            print(f"   Reason: {', '.join(reasons)}")

                except Exception as e:
                    continue

            return page_products

        except TimeoutException:
            print(f"✗ Timeout loading page")
            return []
        except Exception as e:
            print(f"✗ Error: {e}")
            return []

    def run(self):
        """Main scraping execution"""
        print("""
    ╔════════════════════════════════════════════════════════════════╗
    ║                    QVC DEALS HUNTER 🎯                         ║
    ║            High-Value Electronics Deals Scraper                ║
    ╚════════════════════════════════════════════════════════════════╝
        """)

        print(f"""
    ⚙️  Configuration:
    ├─ Categories: {len(self.config['URLS'])}
    ├─ Min discount: {self.config['MIN_DISCOUNT_PERCENT']}%
    ├─ Min savings: £{self.config['MIN_SAVINGS']}
    ├─ Min price: £{self.config['MIN_PRICE']}
    └─ Max price: {'£' + str(self.config['MAX_PRICE']) if self.config['MAX_PRICE'] else 'No limit'}
        """)

        self.setup_driver()

        all_products = []

        try:
            for url in self.config['URLS']:
                products = self.scrape_page(url)
                all_products.extend(products)
                time.sleep(self.config['PAGE_DELAY'])

            # Store all products for debugging
            self.all_products = all_products

            # Filter for good deals
            self.deals = [p for p in all_products if self.is_good_deal(p)]

            # Sort deals
            if self.config['SORT_BY'] == 'discount_percent':
                self.deals.sort(key=lambda x: x['discount_percent'], reverse=True)
            elif self.config['SORT_BY'] == 'savings':
                self.deals.sort(key=lambda x: x['savings'], reverse=True)
            elif self.config['SORT_BY'] == 'rating':
                self.deals.sort(key=lambda x: (x['rating'], x['review_count']), reverse=True)
            elif self.config['SORT_BY'] == 'price':
                self.deals.sort(key=lambda x: x['sale_price'])

            # Save debug file with ALL products
            if all_products:
                debug_file = f"qvc_ALL_PRODUCTS_debug_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"  # Save in current directory
                try:
                    with open(debug_file, 'w', encoding='utf-8') as f:
                        json.dump({
                            'total_scraped': len(all_products),
                            'products': all_products
                        }, f, indent=2, ensure_ascii=False)
                    print(f"\n💾 Debug file saved: {debug_file}")
                    print(f"   (Contains ALL {len(all_products)} scraped products before filtering)")
                except Exception as e:
                    print(f"\n✗ Could not save debug file: {e}")

            print(f"\n{'=' * 80}")
            print(f"✓ Scraping Complete!")
            print(f"{'=' * 80}")
            print(f"Total products: {len(all_products)}")
            print(f"Good deals: {len(self.deals)}")
            print(f"Filtered out: {len(all_products) - len(self.deals)}")

        finally:
            self.driver.quit()

    def print_top_deals(self):
        """Print top deals to console"""
        if not self.deals:
            print("\n❌ No deals found matching your criteria!")
            print("   Try lowering MIN_DISCOUNT_PERCENT or MIN_SAVINGS in CONFIG")
            return

        limit = min(self.config['PRINT_TOP_N'], len(self.deals))
        print(f"\n{'=' * 80}")
        print(f"🏆 TOP {limit} DEALS")
        print(f"{'=' * 80}")

        for idx, deal in enumerate(self.deals[:limit], 1):
            print(f"\n{idx}. {deal['name'][:70]}")
            print(f"   💰 Price: £{deal['sale_price']:.2f} (was £{deal['original_price']:.2f})")
            print(f"   📉 Discount: {deal['discount_percent']:.1f}% off")
            print(f"   💵 You Save: £{deal['savings']:.2f}")
            print(f"   🚚 Shipping: £{deal['shipping_cost']:.2f}")
            print(f"   💳 Total Cost: £{deal['total_cost']:.2f}")
            if deal['rating'] > 0:
                print(f"   ⭐ Rating: {deal['rating']:.1f}/5.0 ({deal['review_count']} reviews)")
            if deal['easy_pay']:
                print(f"   💳 {deal['easy_pay']}")
            print(f"   🔗 {deal['url']}")

    def save_results(self):
        """Save results to files"""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')

        # Save even if no deals to help with debugging
        if not self.deals:
            print("\n⚠️  No deals found to save!")
            print("   This could mean:")
            print("   - All products were filtered out (check filtering reasons above)")
            print("   - No discounted products on the pages")
            print("   - Try lowering MIN_DISCOUNT_PERCENT or MIN_SAVINGS in CONFIG")
            return

        # Save JSON
        if self.config['SAVE_JSON']:
            json_file = f"qvc_deals_{timestamp}.json"  # Save in current directory
            try:
                with open(json_file, 'w', encoding='utf-8') as f:
                    json.dump({
                        'scraped_at': datetime.now().isoformat(),
                        'total_deals': len(self.deals),
                        'config': {
                            'min_discount_percent': self.config['MIN_DISCOUNT_PERCENT'],
                            'min_savings': self.config['MIN_SAVINGS'],
                            'min_price': self.config['MIN_PRICE'],
                            'max_price': self.config['MAX_PRICE']
                        },
                        'deals': self.deals
                    }, f, indent=2, ensure_ascii=False)
                print(f"\n✓ Saved JSON: {json_file}")
            except Exception as e:
                print(f"\n✗ Error saving JSON: {e}")

        # Save CSV
        if self.config['SAVE_CSV']:
            csv_file = f"qvc_deals_{timestamp}.csv"  # Save in current directory
            try:
                fieldnames = ['product_id', 'name', 'sale_price', 'original_price',
                              'discount_percent', 'savings', 'shipping_cost', 'total_cost',
                              'rating', 'review_count', 'easy_pay', 'in_stock', 'url', 'image_url', 'scraped_at']

                with open(csv_file, 'w', newline='', encoding='utf-8') as f:
                    writer = csv.DictWriter(f, fieldnames=fieldnames)
                    writer.writeheader()
                    writer.writerows(self.deals)
                print(f"✓ Saved CSV: {csv_file}")
            except Exception as e:
                print(f"\n✗ Error saving CSV: {e}")

        # Print statistics
        if self.deals:
            avg_discount = sum(d['discount_percent'] for d in self.deals) / len(self.deals)
            avg_savings = sum(d['savings'] for d in self.deals) / len(self.deals)
            total_savings = sum(d['savings'] for d in self.deals)

            print(f"""
    📊 Deal Statistics:
    ├─ Average Discount: {avg_discount:.1f}%
    ├─ Average Savings: £{avg_savings:.2f}
    └─ Total Potential Savings: £{total_savings:.2f}
            """)


# ============================================================================
# 🚀 MAIN EXECUTION
# ============================================================================

if __name__ == "__main__":
    try:
        scraper = QVCDealsHunter(CONFIG)
        scraper.run()
        scraper.print_top_deals()
        scraper.save_results()

        print(f"\n{'=' * 80}")
        print("✅ COMPLETE!")
        print(f"{'=' * 80}\n")

    except KeyboardInterrupt:
        print("\n\n⚠️  Interrupted by user")
    except Exception as e:
        print(f"\n\n❌ Error: {e}")
        import traceback

        traceback.print_exc()