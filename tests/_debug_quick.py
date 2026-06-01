#!/usr/bin/env python3
"""Quick debug: reproduce the add_contract sequence"""
import sys, os, tempfile, shutil
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'backend'))
sys.path.insert(0, os.path.dirname(__file__))

from excel_manager import ExcelManager

tmp = tempfile.mkdtemp()
path = os.path.join(tmp, 'test.xlsx')
print(f"Excel: {path}")

em = ExcelManager(path)
em.init_template()
print("init done")

em.add_contract({
    "合同编号": "HT-TEST-001",
    "对方名称": "测试科技公司",
    "合同金额": 48000.50,
    "合同日期": "2026-05-01",
    "商品内容": "UPS-500A ×3",
    "我方角色": "销售方",
    "方向": "应收",
})
print("add 1 done")

em.add_contract({
    "合同编号": "HT-TEST-002",
    "对方名称": "另一测试公司",
    "合同金额": 25000.00,
    "合同日期": "2026-05-10",
    "商品内容": "电池组 ×10",
    "我方角色": "购买方",
    "方向": "应付",
})
print("add 2 done")

cs = em.get_contracts()
print(f"Contracts: {len(cs)}")
for c in cs:
    print(f"  #{c['合同编号']}: ¥{c['合同金额']} - {c['对方名称']}")

shutil.rmtree(tmp)
