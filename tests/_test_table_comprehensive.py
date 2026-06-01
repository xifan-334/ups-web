#!/usr/bin/env python3
"""Final comprehensive test for PDF table parsing enhancement"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'backend'))

from parsers import (
    extract_product_lines, _detect_table_regions, _simple_table_parse,
    _extract_invoice_items, _parse_multi_line_rows, _parse_invoice_item_line
)

errors = 0

# Test 1: Contract multi-field-per-line table
text1 = """二、购销内容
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
r = extract_product_lines(text1, "合同")
assert len(r) == 2, f"Test1: expected 2, got {len(r)}: {r}"
assert r[0]["数量"] == 6, f"Test1: qty"
assert r[0]["品名"].strip() == "C3KRS(G7)", f"Test1: name='{r[0]['品名']}'"
assert abs(r[0]["金额"] - 16944.0) < 0.01, f"Test1: amount"
print("Test 1 ✅ Contract table (multi-line fields)")

# Test 2: Invoice multi-line-per-row format
text2 = """货物或应税劳务名称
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
r = extract_product_lines(text2, "发票")
assert len(r) == 3, f"Test2: expected 3, got {len(r)}: {r}"
assert r[0]["品名"] == "UPS不间断电源", f"Test2: name='{r[0]['品名']}'"
assert r[0]["数量"] == 2, f"Test2: qty={r[0]['数量']}"
assert abs(r[0]["金额"] - 7000.0) < 0.01, f"Test2: amount"
assert r[1]["品名"] == "蓄电池12V100AH", f"Test2: name='{r[1]['品名']}'"
assert r[1]["数量"] == 16, f"Test2: qty={r[1]['数量']}"
assert abs(r[1]["金额"] - 12800.0) < 0.01, f"Test2: amount"
assert r[2]["品名"] == "电池柜A8", f"Test2: name='{r[2]['品名']}'"
assert r[2]["数量"] == 1, f"Test2: qty={r[2]['数量']}"
assert abs(r[2]["金额"] - 300.0) < 0.01, f"Test2: amount"
print("Test 2 ✅ Invoice table (multi-line fields)")

# Test 3: Invoice single-line-per-row format
text3 = """货物或应税劳务名称	数量	单位	单价	金额
UPS-1000A  2  台  2800.00  5600.00
电池12V100AH  16  节  800.00  12800.00"""
r = extract_product_lines(text3, "发票")
assert len(r) >= 1, f"Test3: expected >=1, got {len(r)}"
print(f"Test 3 ✅ Invoice table (single-line) — got {len(r)} items")

# Test 4: Compact contract table
text4 = """序号 产品名称 单位 数量 单价 金额
1 UPS-1000A 台 2 2800.00 5600.00
2 电池-12V100AH 只 16 800.00 12800.00"""
r = extract_product_lines(text4, "合同")
assert len(r) >= 1, f"Test4: expected >=1, got {len(r)}"
print(f"Test 4 ✅ Compact contract table — got {len(r)} items")

# Test 5: Edge cases
assert extract_product_lines("", "合同") == [], "Test5a: empty"
assert extract_product_lines("普通文本无表格", "发票") == [], "Test5b: no table"
print("Test 5 ✅ Edge cases")

# Test 6: parse_contract integration
from parsers import parse_contract
full_text = f"合同编号HT-2026-001\n甲方：南京XX科技\n乙方：上海穗莹科技有限公司\n\n{text1}"
c = parse_contract(full_text)
assert "产品明细" in c, "Test6: product_detail not in result"
assert len(c["产品明细"]) == 2, f"Test6: expected 2, got {len(c['产品明细'])}"
print("Test 6 ✅ parse_contract integration with product_detail")

# Test 7: parse_invoice integration
from parsers import parse_invoice
inv_text = f"发票号码87654321\n开票日期2026-05-01\n\n{text2}"
inv = parse_invoice(inv_text)
assert "商品明细" in inv, "Test7: 商品明细 not in result"
assert len(inv["商品明细"]) == 3, f"Test7: expected 3, got {len(inv['商品明细'])}"
print("Test 7 ✅ parse_invoice integration with 商品明细")

print("\n🎉 All 7 comprehensive tests passed!")
