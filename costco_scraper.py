#!/usr/bin/env python3
"""
FINAL COSTCO UK DEAL HUNTER - ALL DEALS
→ Checkout banners + Was → Now sales
→ MAX_PAGES=12 + smart early-stop on true last page
→ Hot Buys included
→ Minimum savings £50
"""

import requests
import json
import csv
import time
import re
import os
import sys
import random
from datetime import datetime
from bs4 import BeautifulSoup
import logging

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class CostcoDealsHunter:
    def __init__(self, scrapfly_api_key: str):
        self.scrapfly_api_key = scrapfly_api_key
        self.output_dir = os.path.dirname(os.path.abspath(__file__))
        self.seen = set()

        self.config = {
            'SCRAPFLY_BASE_URL': 'https://api.scrapfly.io/scrape',
            'BASE_URL': 'https://www.costco.co.uk',
            'MIN_SAVINGS': 50.0,
            'MIN_PRICE': 150.0,
            'INCLUDE_KEYWORDS': [
                'laptop', 'macbook', 'desktop', 'monitor', 'tv', 'television', 'oled', 'qled', 'gaming',
                'projector', 'headphone', 'soundbar', 'camera', 'drone', 'console', 'ps5', 'xbox',
                'iphone', 'galaxy', 'smartwatch', 'legion', 'vivobook', 'gram', 'tuf', 'nitro'
            ],
            'EXCLUDE_KEYWORDS': [
                'case', 'cover', 'bag', 'cable', 'charger', 'mount', 'stand', 'keyboard', 'mouse',
                'screen protector', 'usb hub', 'memory card'
            ],
            'CATEGORIES': {
                'computers_laptops': '/Computers/Laptops-MacBooks/c/cos_16.1',
                'computers_desktops': '/Computers/Desktops-All-in-Ones/c/cos_16.2',
                'computers_monitors': '/Computers/Monitors/c/cos_16.3',
                'tvs': '/TVs-Electronics-Security/Televisions-Projectors/Televisions/c/cos_1.1.1',
                'projectors': '/TVs-Electronics-Security/Televisions-Projectors/Projectors/c/cos_1.1.2',
                'audio': '/TVs-Electronics-Security/Audio-Video/Headphones/c/cos_1.3',
                'cameras_drones': '/TVs-Electronics-Security/Cameras-Drones/c/cos_1.4',
                'gaming': '/Gaming/c/cos_23',
                'phones_wearables': '/TVs-Electronics-Security/Phones-Wearables/c/cos_1.7',
                'Hot_Buys': '/Hot-Buys/c/cos_10001',
            },
            'MAX_PAGES': 12,  # safe upper limit
            'MIN_CARDS_FOR_CONTINUE': 10,  # if fewer cards → assume last page
        }

        self.session = requests.Session()
        self.deals = []

    def _print_spinner(self, msg="Waiting for Scrapfly"):
        spinner = ['|', '/', '-', '\\']
        for _ in range(25):
            for char in spinner:
                sys.stdout.write(f"\r{msg} {char}   ")
                sys.stdout.flush()
                time.sleep(0.12)
        sys.stdout.write("\r" + " " * 50 + "\r")
        sys.stdout.flush()

    def _scrapfly(self, url: str) -> str:
        logger.info(f"Fetching → {url}")
        self._print_spinner("Waiting for Scrapfly")
        params = {'key': self.scrapfly_api_key, 'url': url, 'asp': 'true', 'country': 'gb', 'render_js': 'true'}
        try:
            r = self.session.get(self.config['SCRAPFLY_BASE_URL'], params=params, timeout=90)
            r.raise_for_status()
            logger.info("  → Page received")
            return r.json()['result']['content']
        except Exception as e:
            logger.error(f"  → Failed: {e}")
            return ""

    def parse_price(self, text: str) -> float:
        match = re.search(r'£\s*([\d,]+(?:\.\d+)?)', text or "")
        return float(match.group(1).replace(',', '')) if match else 0.0

    def scrape_category(self, cat_name: str, cat_path: str):
        logger.info(f"\n📦 {cat_name} (max {self.config['MAX_PAGES']} pages)")

        for page in range(self.config['MAX_PAGES']):
            url = f"{self.config['BASE_URL']}{cat_path}?currentPage={page}"
            logger.info(f"  Page {page+1}/{self.config['MAX_PAGES']}")

            html = self._scrapfly(url)
            if not html:
                break

            soup = BeautifulSoup(html, 'html.parser')
            cards = soup.find_all(['div', 'article'], class_=re.compile(r'product|tile|card|cx', re.I))

            logger.info(f"     → Found {len(cards)} product cards")

            # Smart early-stop: if very few cards, this is likely the true end
            if len(cards) < self.config['MIN_CARDS_FOR_CONTINUE']:
                logger.info(f"     → Reached true last page (only {len(cards)} cards) → stopping category")
                break

            for card in cards:
                link = card.find('a', href=re.compile(r'/p/\d+'))
                if not link: continue
                name = link.get_text(strip=True)
                if not name: continue

                url = link['href']
                if not url.startswith('http'):
                    url = self.config['BASE_URL'] + url

                pid = url.split('/p/')[-1].split('?')[0] if '/p/' in url else ''
                if pid in self.seen: continue
                self.seen.add(pid)

                # Checkout banner
                banner = card.find(string=re.compile(r'further £[\d,]+.*checkout', re.I))
                checkout_disc = self.parse_price(banner) if banner else 0.0

                # Was → Now
                was_text = card.find(string=re.compile(r'Was £', re.I))
                now_text = card.find(string=re.compile(r'Now £|£[\d,]+\.?\d*', re.I))
                was_price = self.parse_price(was_text) if was_text else 0.0
                now_price = self.parse_price(now_text) if now_text else 0.0

                shelf_price = was_price if was_price > 0 else now_price
                current_price = now_price if now_price > 0 else shelf_price
                final_price = max(0, current_price - checkout_disc)

                name_lower = name.lower()
                savings = shelf_price - final_price

                if (final_price < self.config['MIN_PRICE'] or
                    savings < self.config['MIN_SAVINGS'] or
                    not any(kw in name_lower for kw in self.config['INCLUDE_KEYWORDS']) or
                    any(kw in name_lower for kw in self.config['EXCLUDE_KEYWORDS']) or
                    'refurbished' in name_lower):
                    continue

                self.deals.append({
                    'name': name,
                    'category': cat_name,
                    'shelf_price': shelf_price,
                    'current_price': current_price,
                    'final_price': final_price,
                    'savings': savings,
                    'discount_percent': round((savings / shelf_price) * 100, 1) if shelf_price > 0 else 0,
                    'checkout_discount': checkout_disc,
                    'url': url,
                    'product_id': pid,
                })

                logger.info(f"       🔥 {name[:68]} → £{final_price:.2f} (shelf £{shelf_price:.2f}) [saved £{savings:.0f}]")

            time.sleep(random.uniform(0.6, 1.1))

    def print_summary(self):
        logger.info(f"\n{'='*95}")
        logger.info(f"✅ Total unique deals found: {len(self.deals)}")
        if self.deals:
            top = sorted(self.deals, key=lambda x: x['savings'], reverse=True)[:20]
            logger.info("\nTOP 20 DEALS (by savings):")
            for i, d in enumerate(top, 1):
                logger.info(f"{i:2}. £{d['final_price']:.2f} (shelf £{d['shelf_price']:.2f}) → saved £{d['savings']:.0f} | {d['name'][:70]}")

    def save_results(self):
        ts = datetime.now().strftime("%Y%m%d_%H%M")
        with open(f'costco_all_deals_{ts}.json', 'w', encoding='utf-8') as f:
            json.dump({'scraped_at': datetime.now().isoformat(), 'total_deals': len(self.deals), 'deals': self.deals}, f, indent=2)
        with open(f'costco_all_deals_{ts}.csv', 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=['name','category','shelf_price','current_price','final_price','savings','discount_percent','checkout_discount','url'])
            writer.writeheader()
            for d in sorted(self.deals, key=lambda x: x['savings'], reverse=True):
                writer.writerow({
                    'name': d['name'],
                    'category': d['category'],
                    'shelf_price': f"£{d['shelf_price']:.2f}",
                    'current_price': f"£{d['current_price']:.2f}",
                    'final_price': f"£{d['final_price']:.2f}",
                    'savings': f"£{d['savings']:.2f}",
                    'discount_percent': f"{d['discount_percent']}%",
                    'checkout_discount': f"£{d['checkout_discount']:.2f}",
                    'url': d['url'],
                })
        logger.info("💾 Saved JSON + CSV files")

    def run(self):
        for name, path in self.config['CATEGORIES'].items():
            self.scrape_category(name, path)
        self.print_summary()
        self.save_results()


if __name__ == "__main__":
    KEY = 'scp-live-12e1076d237b4140905f8fd2a0d62873'
    hunter = CostcoDealsHunter(KEY)
    hunter.run()