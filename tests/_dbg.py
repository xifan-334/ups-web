with open('/home/wdw855846/workspace/ups-web/app.py') as f:
    lines = f.readlines()
    print(f'Total lines: {len(lines)}')
    for ln, line in enumerate(lines, 1):
        # check for fullwidth parens NOT inside a string
        if '(' in line and any(ord(c) == 0xff08 for c in line):
            print(f'Line {ln}: 0xff08 found')
            print(f'  {repr(line[:100])}')
