with open('/home/wdw855846/workspace/ups-web/app.py') as f:
    lines = f.readlines()

# Remove consistent leading whitespace
# Find the minimum indent of non-empty lines
indents = []
for line in lines:
    if line.strip():
        indent = len(line) - len(line.lstrip())
        indents.append(indent)

min_indent = min(indents) if indents else 0
print(f"Minimum indent: {min_indent}")

# Remove this indent from all lines
fixed = []
for line in lines:
    if line.strip():
        fixed.append(line[min_indent:])
    else:
        fixed.append('\n')

with open('/home/wdw855846/workspace/ups-web/app.py', 'w') as f:
    f.writelines(fixed)

print("Done")
