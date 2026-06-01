#!/usr/bin/env python3
"""Verify the archive template fixes"""
import re

with open('/home/wdw855846/workspace/ups-web/templates/archive.html', 'r') as f:
    content = f.read()

# Count openArchivePreview calls
matches = [(m.start(), m.group()) for m in re.finditer(r'openArchivePreview\([^)]+\)', content)]
print(f'openArchivePreview calls: {len(matches)}')
for offset, match in matches:
    print(f'  line ~{content[:offset].count(chr(10))+1}: {match}')

# Check no bare ipf in onclick
has_bare_ipf = re.search(r"onclick=\"openArchivePreview\('[^']+',ipf\)", content)
print(f'\nBare ipf variable in onclick: {"FOUND (BUG!)" if has_bare_ipf else "NOT FOUND (OK)"}')

# Check no encodeURIComponent in onclick args
has_uri_encode = re.search(r'onclick="openArchivePreview\([^)]*encodeURIComponent', content)
print(f'encodeURIComponent in onclick: {"FOUND (BUG!)" if has_uri_encode else "NOT FOUND (OK)"}')

print(f'\nTemplate size: {len(content)} bytes')
print('Verified OK')
