#!/usr/bin/env python3
"""Verify FONT_PATHS resolves correctly after the config change."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'backend'))
from config import FONT_PATHS

print('=== FONT_PATHS ===')
all_found = False
for fp in FONT_PATHS:
    exists = os.path.exists(fp)
    norm = os.path.normpath(fp)
    mark = 'OK' if exists else '--'
    print(f'  [{mark}] {norm}')
    if exists:
        all_found = True

print()
if all_found:
    print('SUCCESS: At least one font path exists')
else:
    print('WARNING: No font paths found')

# Check the project-relative font specifically
proj_font = FONT_PATHS[0]
if os.path.exists(proj_font):
    print(f'Project font is available: {os.path.normpath(proj_font)}')
else:
    print(f'Project font NOT found at: {os.path.normpath(proj_font)}')
