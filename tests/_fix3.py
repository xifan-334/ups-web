import re

with open('/home/wdw855846/workspace/ups-web/fix_app.py') as f:
    # The fix_app.py is the helper script — which is NOT corrupted.
    # Let me re-read app.py and fix it properly
    pass

with open('/home/wdw855846/workspace/ups-web/app.py') as f:
    content = f.read()

# The line-number prefix from read_file is: optional spaces + digits + "|"
# Pattern: ^\s*\d+\| 
# After removing it, we should get clean content
fixed = re.sub(r'^\s*\d+\|', '', content, flags=re.MULTILINE)

# But lines 1-9 have prefix like "     1|" (5 spaces + 1 digit + |)
# Lines 10-99 like "    10|" (4 spaces + 2 digits + |)
# After removing prefix, some lines might still have leading spaces
# The original content had no leading spaces for most lines,
# but some lines (inside functions) have intentional indentation.
# We need to be careful not to destroy intentional indentation.

with open('/home/wdw855846/workspace/ups-web/app.py', 'w') as f:
    f.write(fixed)

# Verify
with open('/home/wdw855846/workspace/ups-web/app.py') as f:
    first = [next(f) for _ in range(5)]
for i, line in enumerate(first):
    print(f"L{i+1}: {repr(line[:80])}")
