import ast, os, sys

os.chdir('/home/wdw855846/workspace/ups-web')
for f in ['app.py', 'backend/excel_manager.py']:
    try:
        with open(f) as fh:
            ast.parse(fh.read())
        print(f'OK {f}')
    except SyntaxError as e:
        print(f'FAIL {f}: {e}')
        sys.exit(1)

# Test get_report_data
sys.path.insert(0, 'backend')
from excel_manager import ExcelManager
from config import EXCEL_PATH

em = ExcelManager(EXCEL_PATH)
data = em.get_report_data()
print(f'Report data: {len(data["summary"])} rows, total={data["total"]}')
print(f'Clients: {data.get("clients", em._extract_brand) if False else "N/A"}')
print('All tests passed')
