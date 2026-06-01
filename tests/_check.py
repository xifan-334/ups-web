with open('/home/wdw855846/workspace/ups-web/app.py') as f:
    lines = f.readlines()
# Check first 5 lines
for ln in range(min(5, len(lines))):
    print(f'L{ln+1}: {repr(lines[ln][:120])}')
print('...')
# Check lines around the corruption
for ln in range(240, min(260, len(lines))):
    print(f'L{ln+1}: {repr(lines[ln][:120])}')
