#!/usr/bin/env python3
"""测试Excel写入锁 + 安全文件名功能"""
import os, sys, tempfile, shutil

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BASE, 'backend'))

# === Test 1: safe_filename ===
# Import from app module
sys.path.insert(0, BASE)

# Test the safe_filename logic directly
import re
from datetime import datetime

def safe_filename(filename):
    filename = os.path.basename(filename)
    filename = filename.replace('..', '').replace('~', '')
    filename = filename.replace(' ', '_')
    safe = re.sub(r'[^\w\u4e00-\u9fff\-.()（）]', '_', filename)
    safe = re.sub(r'_+', '_', safe)
    safe = safe.strip('. _')
    if not safe or safe.lower() in ('.pdf', 'pdf', ''):
        safe = f"file_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
    if len(safe) > 200:
        name, ext = os.path.splitext(safe)
        safe = name[:200 - len(ext)] + ext
    return safe

# Test cases for safe_filename
tests = [
    ("../../../etc/passwd", "passwd", "path traversal → safe basename"),
    ("../../恶意文件.pdf", "恶意文件.pdf", "path traversal + Chinese"),
    ("正常中文合同_2026.pdf", "正常中文合同_2026.pdf", "Chinese preserved"),
    ("space file name.pdf", "space_file_name.pdf", "spaces→underscores"),
    (".pdf", None, "bare extension → timestamp"),
    ("../a/b/c.pdf", "c.pdf", "multi-dir traversal"),
    ("合同_报价单_2026_05_01_版本2(终版).pdf", "合同_报价单_2026_05_01_版本2(终版).pdf", "parens preserved"),
    ("file<>:name?.pdf", "file_name_.pdf", "special chars removed"),
]

all_ok = True
for filename, expected, desc in tests:
    result = safe_filename(filename)
    ok = False
    if expected is not None:
        # For specific expected values, check match
        ok = (result == expected)
    else:
        # For timestamp fallback cases, check pattern
        ok = result.startswith("file_") and result.endswith(".pdf")
    if not ok:
        print(f"❌ [{desc}] safename({filename!r}) = {result!r}, expected={expected!r}")
        all_ok = False
    else:
        print(f"✅ [{desc}] safe_filename({filename!r}) → {result!r}")

if not all_ok:
    print("\n❌ safe_filename tests FAILED")
    sys.exit(1)

# === Test 2: ExcelManager lock ===
from config import *
from excel_manager import ExcelManager

test_path = "/tmp/test_ups_locks.xlsx"
if os.path.exists(test_path):
    os.remove(test_path)

em = ExcelManager(test_path)
em.init_template()
print("\n✅ ExcelManager init OK")

# Test concurrent-like sequential writes (lock isn't tested for concurrency here,
# but we verify the lock doesn't break normal operation)
print("\n--- Testing add_contract ---")
em.add_contract({"合同编号": "HT-TEST-001", "对方名称": "测试客户", "合同金额": 10000})
print("get_contracts after add...")
contracts = em.get_contracts()
print(f"Contracts count: {len(contracts)}")
for c in contracts:
    print(f"  contract: {c.get('合同编号')}")
assert len(contracts) == 1, f"Expected 1 contract, got {len(contracts)}"
em.add_invoice({"发票号码": "INV-TEST-001", "发票金额": 5000, "关联合同编号": "HT-TEST-001"})
# add_client 已经由 add_contract 自动创建，不再重复调用
em.update_invoice_status("HT-TEST-001", 5000)

contracts = em.get_contracts()
invoices = em.get_invoices()
clients = em.get_clients()

assert len(contracts) == 1, f"Expected 1 contract, got {len(contracts)}"
assert len(invoices) == 1, f"Expected 1 invoice, got {len(invoices)}"
assert len(clients) == 1, f"Expected 1 client, got {len(clients)}"
print(f"✅ Lock works normally: {len(contracts)} contract, {len(invoices)} invoice, {len(clients)} client")

# Test delete (calls _rollback_invoice_status internally)
em.delete_invoice("INV-TEST-001")
assert len(em.get_invoices()) == 0, "Invoice should be deleted"
print("✅ Delete invoice (with rollback) via lock OK")

# Test replace_all_products
em.replace_all_products([{"产品型号": "UPS-1000", "规格": "1000VA", "单价": 3000}])
products = em.get_products()
assert len(products) == 1, f"Expected 1 product, got {len(products)}"
print("✅ replace_all_products via lock OK")

# Cleanup
os.remove(test_path)
print("\n🎉 All tests passed!")
