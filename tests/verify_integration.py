#!/usr/bin/env python3
"""Integration verification: API routes, config, templates"""
import sys, os, json, tempfile
os.chdir(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'backend'))

from excel_manager import ExcelManager
from config import *

# Create test excel
tmp = tempfile.mktemp(suffix='.xlsx')
em = ExcelManager(tmp)
em.init_template()

print('CLIENT_COLUMNS:', CLIENT_COLUMNS)
print('SHEET_CLIENTS:', SHEET_CLIENTS)

# Verify data.html has correct template tags
with open('templates/data.html', 'r') as f:
    html = f.read()
    assert '客户信息' in html
    assert 'loadClients()' in html
    assert '/api/clients' in html
    assert '客户名称' in html
    assert '联系人' in html
print('data.html: has client tab, CRUD functions, and API endpoints')

# Verify app.py has the client routes
with open('app.py', 'r') as f:
    app = f.read()
    assert '/api/clients' in app
    assert '/api/clients/update' in app
    assert '/api/clients/delete' in app
    assert 'def api_clients()' in app
    assert 'def api_client_update()' in app
    assert 'def api_client_delete()' in app
print('app.py: has all 3 client API routes')

os.unlink(tmp)
print('All integration checks passed!')
