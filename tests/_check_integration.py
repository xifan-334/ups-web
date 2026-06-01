#!/usr/bin/env python3
"""Quick integration test"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'backend'))
from excel_manager import ExcelManager
from config import EXCEL_PATH
print("Imports OK")

# Test lock attribute exists
em = ExcelManager("/tmp/_test_int.xlsx")
assert hasattr(em, '_excel_lock'), "Lock attribute missing"
assert str(type(em._excel_lock)) == "<class 'threading.RLock'>", "Wrong lock type"
print("Lock type OK -", type(em._excel_lock).__name__)

# Test replace_all_products exists
assert hasattr(em, 'replace_all_products'), "replace_all_products missing"
print("replace_all_products method OK")

# Cleanup
import os
if os.path.exists("/tmp/_test_int.xlsx"):
    os.remove("/tmp/_test_int.xlsx")

print("All integration checks passed")
