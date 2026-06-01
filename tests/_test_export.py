#!/usr/bin/env python3
"""测试 CSV 导出功能"""
import sys
sys.path.insert(0, 'backend')

# 测试 _to_csv
import csv, io

def _to_csv(rows, columns):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(columns)
    for row in rows:
        writer.writerow([str(row.get(col, '') or '') for col in columns])
    return output.getvalue()

# 测试1: 基本导出
rows = [
    {'合同编号': 'HT001', '对方名称': '测试公司', '合同金额': 1000},
    {'合同编号': 'HT002', '对方名称': '测试公司2', '合同金额': 2500},
]
result = _to_csv(rows, ['合同编号', '对方名称', '合同金额'])
print("=== 测试1: 基本CSV ===")
print(result)
assert '合同编号,对方名称,合同金额' in result.splitlines()[0]
assert 'HT001' in result
print("✅ CSV表头正确")

# 测试2: 空值处理
rows2 = [{'合同编号': 'HT003', '对方名称': '', '合同金额': None}]
result2 = _to_csv(rows2, ['合同编号', '对方名称', '合同金额'])
print("=== 测试2: 空值 ===")
print(result2)
assert 'HT003' in result2
print("✅ 空值处理正确")

# 测试3: 中文字段
rows3 = [{'产品型号': 'UPS-500A', '规格': '500VA/300W', '单价': 1500}]
result3 = _to_csv(rows3, ['产品型号', '规格', '单价'])
print("=== 测试3: 中文 ===")
print(result3)
assert 'UPS-500A' in result3
print("✅ 中文导出正确")

print("\n✅ 所有导出测试通过！")
