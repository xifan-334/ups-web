#!/usr/bin/env python3
"""Debug: extract text from test PDFs to see vertical format"""
import fitz
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

pdf_dir = '/home/wdw855846/.hermes/webui/attachments/952c1189a102/'
files = sorted([f for f in os.listdir(pdf_dir) if f.endswith('.pdf')])

for f in files:
    path = os.path.join(pdf_dir, f)
    doc = fitz.open(path)
    text = ''
    for page in doc:
        text += page.get_text()
    doc.close()
    
    # Find the items section - look around the product area
    lines = text.split('\n')
    print(f'\n{"="*60}')
    print(f'=== {f} ===')
    print(f'{"="*60}')
    
    # Find lines around '货物' or '项目名称' or '开票人'
    for marker in ['货物或应税劳务', '货物及应税劳务', '项目名称', '开票人', '*']:
        if marker in text:
            idx = text.find(marker)
            # Show context around the marker (200 chars before, 1500 chars after)
            start = max(0, idx - 50)
            snippet = text[start:start+2000]
            print(f'\n--- Context around "{marker}" (offset {idx}) ---')
            print(snippet)
            break
    
    # Also print all lines to see the structure
    print(f'\n--- ALL LINES ({len(lines)} lines) ---')
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped and ('*' in stripped or '％' in stripped or '%' in stripped or '开票人' in stripped 
                         or '货物' in stripped or '项目' in stripped):
            print(f'  {i:4d}|{stripped}')
    print('...')
