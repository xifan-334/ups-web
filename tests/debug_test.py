#!/usr/bin/env python3
"""Debug test for client auto-creation on add_contract"""
import sys, os
os.chdir(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'backend'))

import tempfile
from excel_manager import ExcelManager
from config import *

tmp = tempfile.mktemp(suffix='.xlsx')
print(f"Test file: {tmp}")
em = ExcelManager(tmp)
em.init_template()

em.add_client({'客户名称': '测试公司A', '联系人': '张三'})
em.add_client({'客户名称': '测试公司B', '联系人': '李四'})

# Verify 2 clients
assert len(em.get_clients()) == 2, "Should have 2 clients before add_contract"

# Step through add_contract manually
party = "自动创建客户"
clients = em.get_clients()
print(f"Clients before: {[c['客户名称'] for c in clients]}")
print(f"Party exists: {any(c.get('客户名称') == party for c in clients)}")

if not any(c.get("客户名称") == party for c in clients):
    print(f"Calling add_client for {party}...")
    em.add_client({"客户名称": party})
    print(f"Clients after add_client: {[c['客户名称'] for c in em.get_clients()]}")

# Now add contract
em.add_contract({
    '合同编号': 'HT-TEST-001',
    '对方名称': '自动创建客户',
    '合同金额': 10000,
    '合同日期': '2026-05-30',
    '我方角色': '销售方',
    '方向': '应收',
})

clients = em.get_clients()
print(f"Clients after add_contract: {[c['客户名称'] for c in clients]}")
print(f"Total: {len(clients)}")

os.unlink(tmp)
print("Done")
