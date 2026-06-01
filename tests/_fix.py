import re

with open('/home/wdw855846/workspace/ups-web/app.py') as f:
    raw = f.read()

# The corruption: every line has format "      N|content" or "    N|content"
# We need to remove the "      N|" prefix pattern
lines = raw.split('\n')
fixed = []
skipped = 0
for i, line in enumerate(lines):
    # Match pattern: optional spaces + digits + "|" + rest
    m = re.match(r'^[ ]+\d+\|', line)
    if m:
        fixed.append(line[m.end():])
    else:
        # Maybe it's just spaces?
        m2 = re.match(r'^ +', line)
        if m2 and line.strip():
            # Check if the matched part could contain a line number
            rest = line[m2.end():]
            m3 = re.match(r'^\d+\|', rest)
            if m3:
                fixed.append(rest[m3.end():])
            else:
                fixed.append(line)
        else:
            fixed.append(line)

with open('/home/wdw855846/workspace/ups-web/app.py', 'w') as f:
    f.write('\n'.join(fixed))

print(f"Processed {len(lines)} lines, reconstructed app.py")
