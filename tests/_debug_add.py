#!/usr/bin/env python3
"""Debug: test basic ExcelManager add+get contracts"""
import sys, os, tempfile, shutil
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'backend'))
sys.path.insert(0, os.path.dirname(__file__))

from excel_manager import ExcelManager

tmp = tempfile.mkdtemp()
path = os.path.join(tmp, 'test.xlsx')
print(f"Excel path: {path}")

em = ExcelManager(path)
em.init_template()
print("init_template done")

em.add_contract({"合同编号": "HT-001", "对方名称": "Test", "合同金额": 1000, "方向": "应收"})
print("add_contract done")

cs = em.get_contracts()
print(f"Contracts after add: {len(cs)}")
for c in cs:
    print(f"  {c.get('合同编号')}: {c.get('合同金额')} type={type(c.get('合同金额'))}")

shutil.rmtree(tmp)
print("Cleanup done")
