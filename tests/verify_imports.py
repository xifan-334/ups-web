#!/usr/bin/env python3
"""Verify imports for payment module"""
import sys
sys.path.insert(0, 'backend')
from config import *
print(f'PAYMENT_COLUMNS: {PAYMENT_COLUMNS}')
print(f'SHEET_PAYMENTS: {SHEET_PAYMENTS}')
print(f'CONTRACT_COLUMNS len: {len(CONTRACT_COLUMNS)}')
print(f'SUMMARY_COLUMNS len: {len(SUMMARY_COLUMNS)}')
from excel_manager import ExcelManager
print('ExcelManager import OK')
methods = [m for m in dir(ExcelManager) if not m.startswith('_')]
payment_methods = [m for m in methods if 'payment' in m.lower() or 'aging' in m.lower() or 'received' in m.lower()]
print(f'Payment methods: {payment_methods}')
