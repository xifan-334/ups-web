#!/usr/bin/env python3
"""Debug table detection"""
import sys, re
sys.path.insert(0, '/home/wdw855846/workspace/ups-web/backend')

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

table_header_markers = [
    '产品名称', '规格型号', '品名', '货物', '物料', '商品', '项目',
    'NO.', '序', '序号', '编号',
    '数量', '单价', '金额', '品牌',
    '货物或应税劳务',
]

lines = text.split('\n')
for i, line in enumerate(lines):
    stripped = line.strip()
    if not stripped:
        continue
    match_score = sum(1 for mk in table_header_markers if mk in stripped)
    has_name_kw = any(kw in stripped for kw in ('品名', '产品名称', '规格型号', '货物'))
    has_qty_or_price = any(kw in stripped for kw in ('数量', '单价', '金额'))

    # Multi-line scan
    has_name_kw_ml = False
    has_qty_kw_ml = False
    has_price_kw_ml = False
    j = i
    while j < len(lines) and j < i + 6:
        ls = lines[j].strip()
        if '品名' in ls or '产品名称' in ls or '规格型号' in ls or '货物' in ls or '产品' in ls:
            has_name_kw_ml = True
        if '数量' in ls:
            has_qty_kw_ml = True
        if '单价' in ls or '金额' in ls or '品牌' in ls or '单位' in ls:
            has_price_kw_ml = True
        if has_name_kw_ml and has_qty_kw_ml and has_price_kw_ml:
            break
        j += 1

    print(f"i={i:2d} '{stripped[:30]:30s}' score={match_score} 1-name={has_name_kw} 1-qty_price={has_qty_or_price} | ml-name={has_name_kw_ml} ml-qty={has_qty_kw_ml} ml-price={has_price_kw_ml}")
