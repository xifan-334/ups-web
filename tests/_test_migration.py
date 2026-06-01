#!/usr/bin/env python3
"""Test migration on existing Excel file"""
import sys, os
sys.path.insert(0, '/home/wdw855846/workspace/ups-web/backend')

# Backup
os.system('cp "/home/wdw855846/workspace/ups-web/backend/UPS业务管理.xlsx" "/home/wdw855846/workspace/ups-web/backend/UPS业务管理_backup.xlsx"')

from config import *
import openpyxl

# Load and check state
wb = openpyxl.load_workbook(EXCEL_PATH)
ws = wb[SHEET_PRODUCTS]

# Check header
header = [ws.cell(row=1, column=c).value for c in range(1, ws.max_column + 1)]
print(f"Before migration — header: {header}")
print(f"Max col: {ws.max_column}, Max row: {ws.max_row}")

# Run the migration
print("\n--- Running migration ---")
cat_col = 8
# Style the header
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
ws.cell(row=1, column=cat_col, value='类别').font = Font(name="微软雅黑", size=11, bold=True, color="FFFFFF")
ws.cell(row=1, column=cat_col).fill = PatternFill(start_color="1565C0", end_color="1565C0", fill_type="solid")
ws.column_dimensions['H'].width = 12

# Fill categories for existing rows
power_col = PRODUCT_COLUMNS.index('功率(W)') + 1
for row in range(2, ws.max_row + 1):
    if ws.cell(row=row, column=1).value is not None:
        power = ws.cell(row=row, column=power_col).value or 0
        cat = 'UPS主机' if (power > 0) else '蓄电池'
        ws.cell(row=row, column=cat_col, value=cat)

# Check existing models
existing_models = set()
for row in range(2, ws.max_row + 1):
    m = ws.cell(row=row, column=1).value
    if m:
        existing_models.add(str(m).strip())
print(f"Existing models: {sorted(existing_models)}")

# Add battery cabinets
cabinet_products = [
    ("A4电池柜", "", 260, 0, 0, 0, "可装4节电池", "电池柜"),
    ("A8电池柜", "", 300, 0, 0, 0, "可装8节电池", "电池柜"),
    ("A16电池柜", "", 500, 0, 0, 0, "可装16节电池", "电池柜"),
    ("A32电池柜", "", 1100, 0, 0, 0, "可装32节电池", "电池柜"),
]
for prod in cabinet_products:
    if prod[0] not in existing_models:
        row = ws.max_row + 1
        for col, val in enumerate(prod, 1):
            ws.cell(row=row, column=col, value=val)
        print(f"  Added: {prod[0]} at row {row}")

# Save
wb.save(EXCEL_PATH)

# Verify
print("\n--- After migration ---")
wb2 = openpyxl.load_workbook(EXCEL_PATH)
ws2 = wb2[SHEET_PRODUCTS]
print(f"Max col: {ws2.max_column}, Max row: {ws2.max_row}")
header2 = [ws2.cell(row=1, column=c).value for c in range(1, ws2.max_column + 1)]
print(f"Header: {header2}")
# Print last 8 rows
for row in range(max(2, ws2.max_row - 7), ws2.max_row + 1):
    vals = [ws2.cell(row=row, column=c).value for c in range(1, ws2.max_column + 1)]
    print(f"  Row {row}: {vals}")
wb2.close()

# Restore backup
os.system('cp "/home/wdw855846/workspace/ups-web/backend/UPS业务管理_backup.xlsx" "/home/wdw855846/workspace/ups-web/backend/UPS业务管理.xlsx"')
print("\nBackup restored. Migration test completed.")
