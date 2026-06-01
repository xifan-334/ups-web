#!/usr/bin/env python3
"""自测：收款/回款跟踪功能"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'backend'))
os.chdir(os.path.join(os.path.dirname(__file__), 'backend'))

from config import *
from excel_manager import ExcelManager
from openpyxl import load_workbook as openpyxl_load

test_path = "/tmp/test_ups_payment.xlsx"
if os.path.exists(test_path):
    os.remove(test_path)

em = ExcelManager(test_path)
em.init_template()
assert SHEET_PAYMENTS in openpyxl_load(test_path).sheetnames, "收款记录 Sheet 未创建"
print("1. 模板创建成功（含 收款记录 sheet）")

# Add a test contract
em.add_contract({
    "合同编号": "HT-TEST-001",
    "对方名称": "测试客户有限公司",
    "合同金额": 100000,
    "合同日期": "2026-04-15",
    "商品内容": "UPS-1000A x2",
    "我方角色": "销售方",
    "方向": "应收",
})

# Verify contract has default payment fields
contracts = em.get_contracts()
c = [c for c in contracts if c["合同编号"] == "HT-TEST-001"][0]
assert c.get("已收金额") == 0, f"已收金额应为0, got {c.get('已收金额')}"
assert c.get("回款状态") == "未回", f"回款状态应为未回, got {c.get('回款状态')}"
print("2. 合同已创建，默认已收金额=0，回款状态=未回")

# Record a payment
em.add_payment({
    "收款编号": "SK-20260415-0001",
    "合同编号": "HT-TEST-001",
    "收款日期": "2026-04-20",
    "收款金额": 30000,
    "付款方式": "银行转账",
    "备注": "首付款",
})

# Verify
payments = em.get_payments(contract_no="HT-TEST-001")
assert len(payments) == 1, f"应有一条收款记录, got {len(payments)}"
assert payments[0]["收款金额"] == 30000
print("3. 收款记录已添加并查询成功")

# Verify contract payment updated
contracts = em.get_contracts()
c = [c for c in contracts if c["合同编号"] == "HT-TEST-001"][0]
assert float(c["已收金额"]) == 30000, f"已收金额应为30000, got {c['已收金额']}"
assert c["回款状态"] == "部分", f"回款状态应为'部分', got {c['回款状态']}"
print("4. 合同已收金额已更新，回款状态=部分")

# Add full payment to settle
em.add_payment({
    "收款编号": "SK-20260415-0002",
    "合同编号": "HT-TEST-001",
    "收款日期": "2026-05-10",
    "收款金额": 70000,
    "付款方式": "转账",
    "备注": "尾款",
})

contracts = em.get_contracts()
c = [c for c in contracts if c["合同编号"] == "HT-TEST-001"][0]
assert float(c["已收金额"]) == 100000, f"已收金额应为100000, got {c['已收金额']}"
assert c["回款状态"] == "已结清", f"回款状态应为'已结清', got {c['回款状态']}"
print("5. 尾款已记录，回款状态=已结清")

# Test get_all_payments (no filter)
all_payments = em.get_payments()
assert len(all_payments) == 2, f"共应有2条收款记录, got {len(all_payments)}"
print("6. get_payments（无过滤）返回所有记录")

# Test get_receivable_aging
aging = em.get_receivable_aging()
assert aging["total_unpaid"] == 0, "已结清合同未回款应为0"
print(f"7. 账龄分析: total_unpaid={aging['total_unpaid']}")

# Test summary with payment stats
summary = em.get_dashboard_summary()
assert summary["total_received"] == 100000, f"total_received应为100000, got {summary['total_received']}"
assert summary["total_unpaid"] == 0, f"total_unpaid应为0, got {summary['total_unpaid']}"
print(f"8. Dashboard汇总: received={summary['total_received']}, unpaid={summary['total_unpaid']}")

# Add a contract with unpaid balance (old date = 90+ days aging)
from datetime import datetime
em2 = ExcelManager(test_path)
em2.add_contract({
    "合同编号": "HT-TEST-002",
    "对方名称": "逾期客户",
    "合同金额": 50000,
    "合同日期": "2025-01-01",
    "商品内容": "电池组",
    "我方角色": "销售方",
    "方向": "应收",
})
aging2 = em2.get_receivable_aging()
assert aging2["aging_90plus"] >= 50000, f"逾期90天以上应≥50000, got {aging2}"
assert aging2["total_unpaid"] >= 50000
print(f"9. 逾期合同账龄分析: aging_90plus={aging2['aging_90plus']}, total_unpaid={aging2['total_unpaid']}")

# Test payment validation — bad contract
try:
    em2.add_payment({
        "收款编号": "SK-0000",
        "合同编号": "NONEXIST",
        "收款金额": 1000,
    })
    raise AssertionError("应抛出ValueError")
except ValueError as e:
    assert "未找到合同" in str(e)
print("10. 不存在的合同添加收款抛出异常 ✅")

print()
print("=" * 50)
print("所有 10 项测试通过！ ✅")
