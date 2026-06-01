import ast, os

os.chdir('/home/wdw855846/workspace/ups-web')
for f in ['app.py', 'backend/excel_manager.py']:
    try:
        with open(f) as fh:
            code = fh.read()
            ast.parse(code)
        print(f'✅ {f} — syntax OK ({len(code)} bytes)')
    except SyntaxError as e:
        print(f'❌ {f} — {e}')
        # Show the offending line
        lines = code.split('\n')
        if e.lineno and e.lineno <= len(lines):
            print(f'   Line {e.lineno}: {repr(lines[e.lineno-1][:100])}')
