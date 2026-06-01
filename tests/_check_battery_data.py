#!/usr/bin/env python3
import sys
sys.path.insert(0, '/home/wdw855846/workspace/ups-web/backend')
from excel_manager import ExcelManager
from config import EXCEL_PATH
em = ExcelManager(EXCEL_PATH)
products = em.get_products()
batts = [p for p in products if p.get('类别') == '蓄电池' or p.get('类别') == '']
for b in batts:
    print(f"型号={b.get('产品型号')}, 规格={b.get('规格')}, 单价={b.get('单价')}, 类别={b.get('类别')}")
print(f'Total: {len(batts)}')
