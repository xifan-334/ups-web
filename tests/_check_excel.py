#!/usr/bin/env python3
"""Check Excel product sheet state"""
import sys
sys.path.insert(0, '/home/wdw855846/workspace/ups-web/backend')
from config import *
import openpyxl

wb = openpyxl.load_workbook(EXCEL_PATH)
ws = wb[SHEET_PRODUCTS]
print(f"File: {EXCEL_PATH}")
print(f"Max row: {ws.max_row}, Max col: {ws.max_column}")
print(f"Header: {[ws.cell(row=1, column=c).value for c in range(1, ws.max_column+1)]}")
print(f"Last rows:")
for r in range(max(2, ws.max_row-5), ws.max_row+1):
    vals = [ws.cell(row=r, column=c).value for c in range(1, ws.max_column+1)]
    print(f"  Row {r}: {vals}")
wb.close()
