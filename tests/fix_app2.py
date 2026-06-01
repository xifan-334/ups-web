#!/usr/bin/env python3
"""
Fix app.py corruption: remove all read_file line-number prefixes and fix indentation.

Strategy:
1. Read bytes, strip everything matching '    N|' patterns at line start
2. Detect proper indentation by finding the first non-empty line with appropriate indent
"""
import re
import os

os.chdir('/home/wdw855846/workspace/ups-web')

with open('app.py', 'rb') as f:
    raw = f.read()

# Try multiple corruption patterns
text = raw.decode('utf-8', errors='replace')

# Pattern 1: standard read_file prefix: spaces + digits + pipe
# e.g., "     1|", "   500|", "  1000|"
text = re.sub(r'^[ \t]*\d+\|', '', text, flags=re.MULTILINE)

# After removing line-number prefix, the content might still have variable
# leading whitespace. Let's check what we have
lines = text.split('\n')
print(f"Total lines: {len(lines)}")
for i, line in enumerate(lines[:20]):
    print(f"  L{i+1}: indent={len(line)-len(line.lstrip())} | {repr(line[:80])}")

# Save and let me verify
with open('app.py', 'w', encoding='utf-8') as f:
    f.write(text)
