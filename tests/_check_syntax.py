import ast
for f in ['_test_decimal_dedup.py', 'backend/excel_manager.py', 'app.py', 'backend/parsers.py', 'backend/report_generator.py']:
    try:
        ast.parse(open(f).read())
        print(f'✅ {f}')
    except SyntaxError as e:
        print(f'❌ {f}: {e}')
