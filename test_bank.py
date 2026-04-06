from deals_bank import DealsBank

bank = DealsBank()
bank.stats()
print()
bank.deduplicate()
print()
for cat in ['electrics', 'toys', 'home_appliances', 'home_kitchen']:
    print(f'\n=== TOP 5 {cat.upper()} ===')
    deals = bank.get_best_deals(cat, limit=5)
    if not deals:
        print('  No deals found')
        continue
    for i, d in enumerate(deals, 1):
        print(f'  {i}. {d["title"][:55]}')
        print(f'     £{d["now_price"]:.2f} (was £{d["was_price"]:.2f}) | save £{d["saving"]:.2f} | {d["discount_pct"]:.0f}% off | {d["source"]}')
