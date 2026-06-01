import ast
import sys
import os

os.chdir('/home/wdw855846/workspace/ups-web')

# 1. Syntax check
for f in ['app.py', 'backend/excel_manager.py', 'backend/config.py']:
    with open(f) as fh:
        ast.parse(fh.read())
    print(f'OK: {f}')

# 2. Test my report methods standalone
sys.path.insert(0, 'backend')
from config import EXCEL_PATH, CONTRACT_COLUMNS
from excel_manager import ExcelManager

# Patch get_contracts to not call get_client_by_name (which needs the CLIENT sheet)
original_get_contracts = ExcelManager.get_contracts
def patched_get_contracts(self):
    import openpyxl
    wb = openpyxl.load_workbook(self.path)
    ws = wb['合同台账']
    contracts = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        if row[0] is not None:
            contracts.append(dict(zip(CONTRACT_COLUMNS, row)))
    return contracts
ExcelManager.get_contracts = patched_get_contracts

# Test _extract_brand
assert ExcelManager._extract_brand("UPS-500A ×3") == "UPS-500A", "extract_brand failed"
assert ExcelManager._extract_brand("电池组 ×10") == "电池组", "extract_brand failed"
assert ExcelManager._extract_brand("") == "未知", "extract_brand empty failed"
print('OK: _extract_brand tests passed')

# Test get_report_data with the existing Excel
em = ExcelManager(EXCEL_PATH)
# If Excel doesn't exist, create a minimal one
if not os.path.exists(EXCEL_PATH):
    em.init_template()
data = em.get_report_data()
print(f'OK: get_report_data() returned {len(data["summary"])} rows, total={data["total"]}')
print(f'OK: Response keys: {sorted(data.keys())}')

print('\nAll tests passed!')
