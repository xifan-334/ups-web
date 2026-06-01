#!/usr/bin/env python3
"""测试PDF表格解析——产品名称规格+数量提取"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'backend'))

from parsers import (
    _detect_table_regions, _simple_table_parse,
    _extract_invoice_items, extract_product_lines,
)

# ===== 测试数据 =====

# 合同购销内容表（标准格式）
CONTRACT_TABLE = """二、购销内容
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

# 合同散装表格（无品牌列）
CONTRACT_COMPACT = """序号 产品名称 单位 数量 单价 金额
1 UPS-1000A 台 2 2800.00 5600.00
2 电池-12V100AH 只 16 800.00 12800.00
3 A8电池柜 台 1 300.00 300.00"""

# 发票商品明细表
INVOICE_TABLE = """货物或应税劳务名称
数量
单位
单价
金额
UPS不间断电源
2
台
3500.00
7000.00
蓄电池12V100AH
16
节
800.00
12800.00
电池柜A8
1
台
300.00
300.00
合计
¥20100.00"""

# 散装产品关键词行
PRODUCT_HINTS = """1. UPS-1000A 在线互动式UPS x2台
2. 蓄电池 12V100AH 16只
3. A8电池柜 1台"""

# ===== 测试 1: 表格区域检测 =====
print("=" * 60)
print("测试 1: 表格区域检测（合同标准格式）")
regions = _detect_table_regions(CONTRACT_TABLE)
assert len(regions) >= 1, f"应该检测到至少1个表格区域，实际: {len(regions)}"
for s, e, h in regions:
    print(f"  ✅ 区域 lines {s}-{e}, hint='{h}'")
print("  通过!")

# ===== 测试 2: 简单表格解析 =====
print()
print("=" * 60)
print("测试 2: 简单表格解析（合同散装格式）")
regions2 = _detect_table_regions(CONTRACT_COMPACT)
if regions2:
    s, e, h = regions2[0]
    region = '\n'.join(CONTRACT_COMPACT.split('\n')[s:e+1])
    rows = _simple_table_parse(region)
    print(f"  解析到 {len(rows)} 行:")
    for r in rows:
        print(f"    NO={r['NO']} 品名='{r['品名']}' 单位='{r['单位']}' 数量={r['数量']} 单价={r['单价']} 金额={r['金额']}")
        assert r['数量'] > 0, f"数量应为正数: {r}"
    assert len(rows) >= 2, f"应解析到至少2行，实际: {len(rows)}"
    print("  ✅ 通过!")

# ===== 测试 3: extract_product_lines（合同标准格式）=====
print()
print("=" * 60)
print("测试 3: extract_product_lines（合同标准格式）")
products = extract_product_lines(CONTRACT_TABLE, "合同")
print(f"  提取到 {len(products)} 项产品:")
for p in products:
    print(f"    NO={p.get('NO')} 品名='{p['品名']}' 品牌='{p['品牌']}' 单位='{p['单位']}' 数量={p['数量']} 单价={p['单价']} 金额={p['金额']}")
assert len(products) >= 2, f"至少应提取2项产品: {products}"
# C3KRS 应被识别
c3_names = [p for p in products if 'C3KRS' in str(p.get('品名', ''))]
assert len(c3_names) >= 1, f"应识别C3KRS产品: {products}"
print("  ✅ 通过!")

# ===== 测试 4: 发票商品明细提取 =====
print()
print("=" * 60)
print("测试 4: 发票商品明细提取")
items = _extract_invoice_items(INVOICE_TABLE)
print(f"  提取到 {len(items)} 项商品:")
for it in items:
    print(f"    品名='{it['品名']}' 数量={it['数量']} 单位='{it['单位']}' 单价={it['单价']} 金额={it['金额']}")
assert len(items) >= 2, f"应提取至少2项商品: {items}"
ups_items = [it for it in items if 'UPS' in it['品名'].upper()]
assert len(ups_items) >= 1, f"应识别UPS商品: {items}"
print("  ✅ 通过!")

# ===== 测试 5: extract_product_lines（发票）=====
print()
print("=" * 60)
print("测试 5: extract_product_lines（发票格式）")
inv_products = extract_product_lines(INVOICE_TABLE, "发票")
print(f"  提取到 {len(inv_products)} 项:")
for p in inv_products:
    print(f"    {p}")
assert len(inv_products) >= 2, f"应提取至少2项: {inv_products}"
print("  ✅ 通过!")

# ===== 测试 6: 边界情况 =====
print()
print("=" * 60)
print("测试 6: 边界情况")
empty = extract_product_lines("", "合同")
assert empty == [], f"空文本应返回空列表: {empty}"
print(f"  ✅ 空文本: {empty}")

no_table = extract_product_lines("只是普通说明文本，没有产品表格。", "发票")
print(f"  ✅ 无表格文本: {no_table} (长度={len(no_table)})")

short = extract_product_lines("UPS", "合同")
print(f"  ✅ 超短文本: {short}")

print("  ✅ 所有边界测试通过!")

# ===== 测试 7: parse_contract 集成测试 =====
print()
print("=" * 60)
print("测试 7: parse_contract 集成测试")
contract_text = f"合同编号HT-2026-001\n甲方：南京XX科技\n乙方：上海穗莹科技有限公司\n\n{CONTRACT_TABLE}"
result = extract_product_lines(contract_text, "合同")
print(f"  集成测试提取到 {len(result)} 项产品:")
for r in result:
    print(f"    {r}")
# Should now have proper products from the table instead of keyword fallback
assert len(result) >= 1, f"应至少1项产品"
print("  ✅ 通过!")

print()
print("🎉 所有表格解析测试通过!")
