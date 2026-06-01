#!/usr/bin/env python3
"""
UPS销售管理系统 - Decimal精度 + 去重 + 测试样本 综合测试

测试内容：
  1. money_utils 核心函数测试（to_decimal / to_float / zero）
  2. Decimal 精度测试（消除 float 误差）
  3. ExcelManager 去重测试（合同编号 + 发票号码）
  4. 带 Decimal 的完整数据流测试（添加 → 读取 → 更新 → 删除）
  5. 解析器 Decimal 返回值测试
"""

import sys, os, shutil, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'backend'))
sys.path.insert(0, os.path.dirname(__file__))

from decimal import Decimal, ROUND_HALF_UP
from money_utils import to_decimal, to_float, zero

print("=" * 60)
print("📦 测试 1: money_utils 核心函数")
print("=" * 60)

# --- to_decimal ---
assert to_decimal(None) == Decimal('0.00'), "None → 0"
assert to_decimal(0) == Decimal('0.00'), "int 0"
assert to_decimal(100) == Decimal('100.00'), "int 100"
assert to_decimal(123.456) == Decimal('123.46'), "float → 2位四舍五入"
assert to_decimal('48000.50') == Decimal('48000.50'), "str"
assert to_decimal('0.1') == Decimal('0.10'), "str 0.1"
assert to_decimal(Decimal('99.99')) == Decimal('99.99'), "Decimal in → Decimal out"
assert to_decimal('abc', Decimal('10')) == Decimal('10.00'), "无效值使用默认值"
print("✅ to_decimal() 全部通过")

# --- to_float ---
assert to_float(Decimal('123.45')) == 123.45, "Decimal → float"
assert to_float(None) == 0.0, "None → 0.0"
assert to_float('99.99') == 99.99, "str → float"
assert abs(to_float(Decimal('0.1')) - 0.10) < 0.001, "Decimal 0.1 → float"
print("✅ to_float() 全部通过")

# --- zero ---
assert zero() == Decimal('0.00'), "zero() == Decimal('0.00')"
assert zero() + Decimal('1.00') == Decimal('1.00'), "zero() 可参与运算"
print("✅ zero() 全部通过")

# --- 精度消除测试 ---
# 经典的 float 精度问题: 0.1 + 0.2
float_result = 0.1 + 0.2
# float 1.1 + 2.2 的精度误差更明显
big_float_error = 1.1 + 2.2
assert str(float_result) != "0.3", f"float 有精度问题: 0.1 + 0.2 = {float_result!r}"
dec_result = to_decimal('0.1') + to_decimal('0.2')
assert dec_result == Decimal('0.30'), f"Decimal 消除精度误差: {dec_result}"
print("✅ Decimal 精度消除测试通过: 0.1 + 0.2 ==", dec_result)

# 更多精度测试
# float: 1.00 - 0.99 = 0.009999999999999995
bad_float = 1.00 - 0.99
good_decimal = to_decimal('1.00') - to_decimal('0.99')
assert good_decimal == Decimal('0.01'), f"Decimal 减法: {good_decimal}"
assert bad_float != 0.01, f"float 减法有误差: {bad_float!r}"
print("✅ Decimal 减法精度测试通过: 1.00 - 0.99 ==", good_decimal)

print("\n" + "=" * 60)
print("📦 测试 2: 完整 ExcelManager 数据流 (Decimal + 去重)")
print("=" * 60)

from excel_manager import ExcelManager

# 使用临时文件
tmp_dir = tempfile.mkdtemp()
tmp_excel = os.path.join(tmp_dir, "test_ups.xlsx")
print(f"📄 临时测试文件: {tmp_excel}")

em = ExcelManager(tmp_excel)
em.init_template()
print("✅ 模板初始化成功")

# --- 添加合同 ---
em.add_contract({
    "合同编号": "HT-TEST-001",
    "对方名称": "测试科技公司",
    "合同金额": 48000.50,
    "合同日期": "2026-05-01",
    "商品内容": "UPS-500A ×3",
    "我方角色": "销售方",
    "方向": "应收",
})

em.add_contract({
    "合同编号": "HT-TEST-002",
    "对方名称": "另一测试公司",
    "合同金额": 25000.00,
    "合同日期": "2026-05-10",
    "商品内容": "电池组 ×10",
    "我方角色": "购买方",
    "方向": "应付",
})

em.add_contract({
    "合同编号": "HT-TEST-003",
    "对方名称": "精密测试有限公司",
    "合同金额": 123456.78,
    "合同日期": "2026-05-15",
    "商品内容": "UPS-2000A ×2 + 电池柜",
    "我方角色": "销售方",
    "方向": "应收",
})

contracts = em.get_contracts()
assert len(contracts) == 3, f"合同数应为3，实为{len(contracts)}"
print(f"✅ 3份合同已添加")

# --- 去重测试：重复添加相同合同编号 ---
em.add_contract({
    "合同编号": "HT-TEST-001",  # 重复
    "对方名称": "重复测试",
    "合同金额": 99999.00,
})
contracts = em.get_contracts()
assert len(contracts) == 3, f"去重后合同数应为3，实为{len(contracts)}"
print(f"✅ 合同去重通过: 重复 HT-TEST-001 被跳过")

# --- 验证金额精度 ---
for c in contracts:
    no = c.get("合同编号", "")
    amt = c.get("合同金额", 0)
    assert isinstance(amt, (int, float)), f"Excel返回的金额类型: {type(amt)}"
    if no == "HT-TEST-001":
        assert abs(amt - 48000.50) < 0.001, f"金额精度: got {amt}"
    elif no == "HT-TEST-003":
        assert abs(amt - 123456.78) < 0.001, f"金额精度: got {amt}"
print("✅ 合同金额精度验证通过")

# --- 添加发票 ---
em.add_invoice({
    "发票号码": "INV-2026001",
    "开票日期": "2026-05-20",
    "关联合同编号": "HT-TEST-001",
    "发票金额": 48000.50,
    "对方名称": "测试科技公司",
    "销账标记": "已销账",
})

em.add_invoice({
    "发票号码": "INV-2026002",
    "开票日期": "2026-05-22",
    "发票金额": 10000.00,
    "对方名称": "某供应商",
    "销账标记": "未销账",
})

invoices = em.get_invoices()
assert len(invoices) == 2, f"发票数应为2，实为{len(invoices)}"
print(f"✅ 2张发票已添加")

# --- 发票去重测试 ---
em.add_invoice({
    "发票号码": "INV-2026001",  # 重复
    "开票日期": "2026-06-01",
    "发票金额": 99999.00,
})
invoices = em.get_invoices()
assert len(invoices) == 2, f"发票去重后数应为2，实为{len(invoices)}"
print(f"✅ 发票去重通过: 重复 INV-2026001 被跳过")

# --- 更新开票状态 ---
em.update_invoice_status("HT-TEST-001", Decimal('48000.50'))
contracts = em.get_contracts()
for c in contracts:
    if c["合同编号"] == "HT-TEST-001":
        assert c["开票状态"] == "已开完", f"开票状态: {c['开票状态']}"
        print(f"✅ 开票状态更新成功: {c['合同编号']} → {c['开票状态']}")
        break

# --- 删除发票回滚测试 ---
em.add_contract({
    "合同编号": "HT-TEST-004",
    "对方名称": "回滚测试",
    "合同金额": 50000.00,
    "合同日期": "2026-06-01",
    "方向": "应收",
})
em.add_invoice({
    "发票号码": "INV-2026003",
    "关联合同编号": "HT-TEST-004",
    "发票金额": 30000.00,
    "对方名称": "回滚测试",
})
contracts = em.get_contracts()
for c in contracts:
    if c["合同编号"] == "HT-TEST-004":
        assert abs(c["已开票金额"] - 30000) < 0.01, f"已开票金额: {c['已开票金额']}"
        break
em.delete_invoice("INV-2026003")
contracts = em.get_contracts()
for c in contracts:
    if c["合同编号"] == "HT-TEST-004":
        assert abs(c["已开票金额"] - 0) < 0.01, f"回滚后已开票金额应为0: {c['已开票金额']}"
        assert c["开票状态"] == "未开票", f"回滚后开票状态: {c['开票状态']}"
        print(f"✅ 删除发票回滚通过: {c['合同编号']} → {c['开票状态']}, 已开票={c['已开票金额']}")
        break

# --- 收款管理 ---
em.add_payment({
    "收款编号": "SK-20260601-0001",
    "合同编号": "HT-TEST-001",
    "收款日期": "2026-06-01",
    "收款金额": 20000.00,
    "付款方式": "转账",
})
contracts = em.get_contracts()
for c in contracts:
    if c["合同编号"] == "HT-TEST-001":
        assert abs(c["已收金额"] - 20000) < 0.01, f"已收金额: {c['已收金额']}"
        print(f"✅ 收款管理通过: {c['合同编号']} 已收={c['已收金额']}, 状态={c['回款状态']}")
        break

# --- 匹配合同 ---
matched = em.match_contract("测试科技公司", Decimal('48000.50'))
assert matched, "合同匹配应成功"
assert matched["合同编号"] == "HT-TEST-001", f"应匹配到 HT-TEST-001: {matched}"
print(f"✅ 合同匹配通过: {matched['合同编号']}")

# --- Dashboard 汇总 ---
summary = em.get_dashboard_summary()
assert summary["contract_count"] == 4, f"合同数: {summary['contract_count']}"
assert summary["invoice_count"] == 2, f"发票数: {summary['invoice_count']}"
assert summary["total_receivable"] > 0, f"总应收: {summary['total_receivable']}"
assert summary["total_payable"] > 0, f"总应付: {summary['total_payable']}"
print(f"✅ Dashboard汇总通过")
print(f"   总应收: ¥{summary['total_receivable']:,.2f}")
print(f"   总应付: ¥{summary['total_payable']:,.2f}")
print(f"   净额: ¥{summary['net']:,.2f}")
print(f"   已收: ¥{summary['total_received']:,.2f}")
print(f"   未收: ¥{summary['total_unpaid']:,.2f}")

# --- 收款账龄分析 ---
aging = em.get_receivable_aging()
assert "total_unpaid" in aging
print(f"✅ 账龄分析通过: 未收总额 ¥{aging['total_unpaid']:,.2f}")

# --- 图表数据 ---
chart = em.get_chart_data()
assert "monthly_trend" in chart
assert "pie" in chart
print(f"✅ 图表数据通过: 应收/应付/已收饼图")

# --- 销售报表 ---
report = em.get_report_data()
assert report["total"] > 0
assert len(report["summary"]) > 0
print(f"✅ 销售报表通过: 总计 ¥{report['total']:,.2f}")

print("\n" + "=" * 60)
print("📦 测试 3: 解析器 Decimal 返回值")
print("=" * 60)

from parsers import _extract_amount, parse_contract, parse_invoice

# _extract_amount 测试
amt = _extract_amount("合同总金额：¥48,000.50")
assert isinstance(amt, Decimal), f"类型应为 Decimal: {type(amt)}"
assert amt == Decimal('48000.50'), f"金额应为 48000.50: {amt}"
print(f"✅ _extract_amount('合同总金额：¥48,000.50') = {amt}")

amt = _extract_amount("Total: RMB37596.00")
assert isinstance(amt, Decimal), f"类型应为 Decimal: {type(amt)}"
assert amt == Decimal('37596.00'), f"金额应为 37596.00: {amt}"
print(f"✅ _extract_amount('Total: RMB37596.00') = {amt}")

amt = _extract_amount("无金额文本")
assert amt == Decimal('0.00'), f"无金额应返回 0: {amt}"
print(f"✅ _extract_amount('无金额文本') = {amt}")

# parse_contract Decimal 返回值
result = parse_contract("合同编号HT-2026-001 甲方（需方）：上海穗莹科技有限公司 乙方（供方）：测试公司 合同金额：¥48000.50")
assert isinstance(result["合同金额"], Decimal), f"合同金额类型应为 Decimal: {type(result['合同金额'])}"
assert result["合同金额"] == Decimal('48000.50'), f"合同金额: {result['合同金额']}"
print(f"✅ parse_contract 返回 Decimal: 金额 = {result['合同金额']}")

# parse_invoice Decimal 返回值
result = parse_invoice("发票代码123456789012 发票号码87654321 价税合计（小写）¥48000.50")
assert isinstance(result["发票金额"], Decimal), f"发票金额类型应为 Decimal: {type(result['发票金额'])}"
assert result["发票金额"] == Decimal('48000.50'), f"发票金额: {result['发票金额']}"
print(f"✅ parse_invoice 返回 Decimal: 金额 = {result['发票金额']}")

# --- 清理临时文件 ---
shutil.rmtree(tmp_dir, ignore_errors=True)
print(f"\n🧹 临时文件已清理")

print("\n" + "🎉" * 15)
print("🎉  所有测试通过！")
print("🎉" * 15)
