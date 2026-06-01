#!/usr/bin/env python3
"""Self-test: verify syntax of modified files and basic client ops"""
import sys
import os

os.chdir(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'backend'))

# 1. Syntax check
import py_compile
files = ['backend/config.py', 'backend/excel_manager.py', 'app.py']
for f in files:
    try:
        py_compile.compile(f, doraise=True)
        print(f'✅ {f} — syntax OK')
    except py_compile.PyCompileError as e:
        print(f'❌ {f} — {e}')
        sys.exit(1)

# 2. Config import test
print('--- Config test ---')
from config import CLIENT_COLUMNS, SHEET_CLIENTS
assert SHEET_CLIENTS == '客户信息'
assert '客户名称' in CLIENT_COLUMNS
assert '联系人' in CLIENT_COLUMNS
assert '创建日期' in CLIENT_COLUMNS
print(f'✅ SHEET_CLIENTS = {SHEET_CLIENTS}')
print(f'✅ CLIENT_COLUMNS = {CLIENT_COLUMNS}')

# 3. ExcelManager client CRUD
print('--- Client CRUD test ---')
from excel_manager import ExcelManager
import tempfile
import os

tmp = tempfile.mktemp(suffix='.xlsx')
em = ExcelManager(tmp)
em.init_template()

# add clients
em.add_client({'客户名称': '测试公司A', '联系人': '张三', '电话': '13800138001', '邮箱': 'a@test.com', '地址': '上海'})
em.add_client({'客户名称': '测试公司B', '联系人': '李四', '电话': '13800138002'})
clients = em.get_clients()
assert len(clients) == 2, f'Expected 2 clients, got {len(clients)}'
assert clients[0]['客户名称'] == '测试公司A'
assert clients[0]['联系人'] == '张三'
assert clients[0]['创建日期']  # should be auto-filled
print(f'✅ add_client + get_clients: {len(clients)} clients')

# update client
em.update_client('测试公司A', {'联系人': '张三丰', '电话': '13900139001'})
clients = em.get_clients()
a = next(c for c in clients if c['客户名称'] == '测试公司A')
assert a['联系人'] == '张三丰'
assert a['电话'] == '13900139001'
print(f'✅ update_client: 联系人={a["联系人"]}, 电话={a["电话"]}')

# get_client_by_name
c = em.get_client_by_name('测试公司A')
assert c['客户名称'] == '测试公司A'
assert c['联系人'] == '张三丰'
print(f'✅ get_client_by_name: {c["客户名称"]}')

# add contract auto-creates client
em.add_contract({
    '合同编号': 'HT-TEST-001',
    '对方名称': '自动创建客户',
    '合同金额': 10000,
    '合同日期': '2026-05-30',
    '我方角色': '销售方',
    '方向': '应收',
})
clients = em.get_clients()
assert len(clients) == 3, f'Expected 3 clients (2 + 1 auto), got {len(clients)}'
assert any(c['客户名称'] == '自动创建客户' for c in clients)
print(f'✅ add_contract auto-created client: 现在共有 {len(clients)} 个客户')

# add contract with existing client
em.add_contract({
    '合同编号': 'HT-TEST-002',
    '对方名称': '测试公司A',
    '合同金额': 20000,
    '合同日期': '2026-05-30',
    '我方角色': '销售方',
    '方向': '应收',
})
clients = em.get_clients()
assert len(clients) == 3, f'Should still be 3 (no duplicate), got {len(clients)}'
print(f'✅ add_contract with existing client: 未创建重复客户')

# get_contracts with client field
contracts = em.get_contracts()
for c in contracts:
    assert 'client' in c, f'Contract {c.get("合同编号")} missing client field'
    if c['合同编号'] == 'HT-TEST-001':
        assert c['client']['客户名称'] == '自动创建客户'
    elif c['合同编号'] == 'HT-TEST-002':
        assert c['client']['客户名称'] == '测试公司A'
print(f'✅ get_contracts 附带 client 字段: {len(contracts)} 条合同')

# delete client
em.delete_client('测试公司B')
clients = em.get_clients()
assert len(clients) == 2
print(f'✅ delete_client: 剩余 {len(clients)} 个客户')

# cleanup
os.unlink(tmp)
print(f'\n🎉 All tests passed!')
