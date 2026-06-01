#!/usr/bin/env python3
"""测试合同PDF产品明细表渲染"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ['UPS_ENV'] = 'test'

from report_generator import ContractGenerator

gen = ContractGenerator()
os.makedirs('/tmp/test_contracts', exist_ok=True)

# Test 1: full data with spec and remark
contract_data = {
    '合同编号': 'HT-TEST-001',
    '对方名称': '测试科技有限公司',
    '我方角色': '销售方',
    '方向': '应收',
    '合同金额': 15000,
    '合同日期': '2026-05-31',
    '商品内容': 'UPS不间断电源设备',
    '产品列表': [
        {'型号': 'UPS-500A', '规格': '500VA/300W', '数量': 2, '单价': 1500, '金额': 3000, '备注': '后备式'},
        {'型号': 'UPS-1000A', '规格': '1000VA/600W', '数量': 1, '单价': 2800, '金额': 2800},
        {'型号': '电池-12V100AH', '规格': '12V 100Ah', '数量': 4, '单价': 800, '金额': 3200},
    ],
    '运费': 500,
    '安装费': 300,
    '备注': '含安装调试',
}
p1 = gen.generate(contract_data, '/tmp/test_contracts/contract_product_table.pdf')
print(f'Test 1 ✅ {os.path.getsize(p1)} bytes - full: spec/remark/freight/install')

# Test 2: backward compat - no spec, no remark
contract_data2 = {
    '合同编号': 'HT-TEST-002',
    '对方名称': '老客户公司',
    '我方角色': '购买方',
    '方向': '应付',
    '合同金额': 8000,
    '合同日期': '2026-05-31',
    '商品内容': '采购维修配件',
    '产品列表': [
        {'型号': '配件A', '数量': 10, '单价': 500, '金额': 5000},
        {'型号': '配件B', '数量': 3, '单价': 1000, '金额': 3000},
    ],
}
p2 = gen.generate(contract_data2, '/tmp/test_contracts/contract_product_table2.pdf')
print(f'Test 2 ✅ {os.path.getsize(p2)} bytes - backward compat (no spec/remark)')

# Test 3: 24 products - multi-page
contract_data3 = contract_data.copy()
contract_data3['合同编号'] = 'HT-TEST-003'
contract_data3['产品列表'] = [
    {'型号': f'产品-{i}', '规格': f'规格{i}', '数量': 1, '单价': 100*i, '金额': 100*i,
     '备注': '标准款' if i % 2 == 0 else ''}
    for i in range(1, 25)
]
contract_data3['合同金额'] = sum(i['金额'] for i in contract_data3['产品列表'])
p3 = gen.generate(contract_data3, '/tmp/test_contracts/contract_product_table3.pdf')
print(f'Test 3 ✅ {os.path.getsize(p3)} bytes - multi-page (24 products)')

# Test 4: only one product, no extras
contract_data4 = {
    '合同编号': 'HT-TEST-004',
    '对方名称': '单品客户',
    '我方角色': '销售方',
    '方向': '应收',
    '合同金额': 1500,
    '合同日期': '2026-05-31',
    '商品内容': '单品销售',
    '产品列表': [
        {'型号': 'UPS-500A', '数量': 1, '单价': 1500, '金额': 1500},
    ],
}
p4 = gen.generate(contract_data4, '/tmp/test_contracts/contract_product_table4.pdf')
print(f'Test 4 ✅ {os.path.getsize(p4)} bytes - single product, no extra fees')

print('\nAll tests passed!')
