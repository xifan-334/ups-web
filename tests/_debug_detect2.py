#!/usr/bin/env python3
"""Debug the actual module"""
import sys, os
sys.path.insert(0, '/home/wdw855846/workspace/ups-web/backend')

# Import directly
from parsers import _detect_table_regions

text = """二、购销内容
NO.
产品名称规格
品牌
单位
数量
单价
金额(人民币/元)
1
C3KRS(G7)
山特
台
6
2824.00
16944.00
2
B7081(G7)
山特
台
4
2150.00
8600.00
合计人民币: 25544.00"""

print("Calling _detect_table_regions...")
regions = _detect_table_regions(text)
print(f"Found {len(regions)} regions")
for s, e, h in regions:
    print(f"  Region: lines {s}-{e}, hint='{h}'")
    region = '\n'.join(text.split('\n')[s:e+1])
    print(f"  Region text:\n{region[:200]}")
