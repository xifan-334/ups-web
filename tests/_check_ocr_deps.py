#!/usr/bin/env python3
"""Quick check OCR dependencies"""
import sys
sys.path.insert(0, '/home/wdw855846/workspace/ups-web/backend')

modules = ['paddle', 'paddleocr', 'pdf2image', 'PIL']
for mod in modules:
    try:
        exec(f"import {mod}")
        print(f"{mod}: OK")
    except ImportError as e:
        print(f"{mod}: MISSING ({e})")
