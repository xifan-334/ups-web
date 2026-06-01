#!/usr/bin/env python3
"""Integration test using the real parsers.py"""
import sys, os

# Add backend dir to path so money_utils can be found
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'backend'))
os.chdir(os.path.dirname(__file__) or '.')

from parsers import _extract_invoice_items
import fitz

pdf_dir = '/home/wdw855846/.hermes/webui/attachments/952c1189a102/'
files = sorted([f for f in os.listdir(pdf_dir) if f.endswith('.pdf')])

total_items = 0
total_errors = 0

for f in files:
    path = os.path.join(pdf_dir, f)
    doc = fitz.open(path)
    text = ''.join(page.get_text() for page in doc)
    doc.close()

    items = _extract_invoice_items(text)
    total_items += len(items)
    
    file_errors = 0
    for item in items:
        amount = item.get('金额', 0)
        price = item.get('单价', 0)
        qty = item.get('数量', 0)
        expected = round(price * qty, 2) if qty else 0
        if amount > 0 and abs(amount - expected) > 0.06:
            print(f'  ERROR: amount={amount} != price({price})*qty({qty})={expected}')
            file_errors += 1
    
    status = 'OK' if not file_errors else f'{file_errors} ERRORS'
    print(f'{os.path.basename(f)[:55]:55s} {len(items):2d} items  {status}')
    
    for item in items:
        spec = (item.get('规格型号', '') or '-')[:14]
        unit = (item.get('单位', '') or '-')
        rate = item.get('税率', '') or '-'
        print(f'    [{item["品名"][:40]:40s}] 规格={spec:14s}  税率={rate:4s}  单位={unit:3s}  '
              f'qty={item["数量"]:2d}  price={item["单价"]:8.2f}  amt={item["金额"]:10.2f}')

print(f'\n--- Total: {total_items} items across {len(files)} files, {total_errors} errors ---')
