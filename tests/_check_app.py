#!/usr/bin/env python3
"""Check Flask app upload routes"""
import sys, os
APP_DIR = '/home/wdw855846/workspace/ups-web'
sys.path.insert(0, os.path.join(APP_DIR, 'backend'))
sys.path.insert(0, APP_DIR)
os.chdir(APP_DIR)
from app import app
print('APP loaded successfully')
print()
print('Checking key routes:')
for rule in sorted(app.url_map.iter_rules(), key=lambda r: r.rule):
    rule_str = str(rule)
    if any(x in rule_str for x in ['upload', 'pdf', 'temp', 'preview', 'confirm', 'process']):
        print(f'  {rule}')
print()
UPLOAD_DIR = os.path.join(APP_DIR, 'uploads')
print(f'UPLOAD_DIR exists: {os.path.isdir(UPLOAD_DIR)}')
if os.path.isdir(UPLOAD_DIR):
    files = os.listdir(UPLOAD_DIR)
    print(f'Files in uploads: {files[:10]}')
