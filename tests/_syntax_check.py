#!/usr/bin/env python3
"""Syntax check the modified files"""
import ast
import sys

files = [
    '/home/wdw855846/workspace/ups-web/backend/ocr_engine.py',
    '/home/wdw855846/workspace/ups-web/backend/parsers.py',
    '/home/wdw855846/workspace/ups-web/app.py',
]
all_ok = True
for f in files:
    try:
        with open(f, 'r', encoding='utf-8') as fh:
            ast.parse(fh.read())
        print(f'OK: {f.split("/")[-1]}')
    except SyntaxError as e:
        print(f'SYNTAX ERROR: {f}: {e}')
        all_ok = False

sys.exit(0 if all_ok else 1)
