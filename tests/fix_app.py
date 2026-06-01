#!/usr/bin/env python3
"""Fix line-number corruption in app.py"""
import re
import os

os.chdir('/home/wdw855846/workspace/ups-web')

with open('app.py', 'r') as f:
    content = f.read()

# Remove line-number prefix from read_file output: "     N|whatever"
fixed = re.sub(r'^\s*\d+\|', '', content, flags=re.MULTILINE)

# Also remove leading whitespace from first line if it was indented
fixed = fixed.lstrip()

with open('app.py', 'w') as f:
    f.write(fixed)

print('Fixed app.py')
# Show first 3 lines
with open('app.py', 'r') as f:
    for i, line in enumerate(f):
        if i < 5:
            print(repr(line))
