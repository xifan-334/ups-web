#!/usr/bin/env python3
"""Debug: extract items from all test PDFs"""
import fitz, os, re, sys
sys.path.insert(0, '/home/wdw855846/workspace/ups-web')

pdf_dir = '/home/wdw855846/.hermes/webui/attachments/952c1189a102/'
files = sorted([f for f in os.listdir(pdf_dir) if f.endswith('.pdf')])

for f in files:
    path = os.path.join(pdf_dir, f)
    doc = fitz.open(path)
    text = ''
    for page in doc:
        text += page.get_text()
    doc.close()
    
    # Find 开票人 line and show everything after it  
    idx = text.find('开票人')
    if idx < 0:
        idx = text.find('开票')
    if idx >= 0:
        after = text[idx+3:]
        lines = [l.strip() for l in after.split('\n') if l.strip()]
        print(f'\n=== {f} ({len(lines)} data lines) ===')
        for i, l in enumerate(lines):
            # Mark lines starting with *
            marker = ' *' if l.startswith('*') else '  '
            print(f'{marker} [{l}]')
        print('---')
