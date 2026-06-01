import sys, os
os.chdir('/home/wdw855846/workspace/ups-web')
sys.path.insert(0, 'backend')

import openpyxl
from config import EXCEL_PATH, CLIENT_COLUMNS, PAYMENT_COLUMNS

wb = openpyxl.load_workbook(EXCEL_PATH)
sheets = wb.sheetnames
print(f'Current sheets: {sheets}')

if '客户信息' not in sheets:
    ws = wb.create_sheet('客户信息')
    for i, col in enumerate(CLIENT_COLUMNS, 1):
        ws.cell(row=1, column=i, value=col)
    print('Added 客户信息 sheet')

if '收款记录' not in sheets:
    ws = wb.create_sheet('收款记录')
    for i, col in enumerate(PAYMENT_COLUMNS, 1):
        ws.cell(row=1, column=i, value=col)
    print('Added 收款记录 sheet')

wb.save(EXCEL_PATH)
print('Excel migration done')
