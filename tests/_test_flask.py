#!/usr/bin/env python3
"""Test export endpoints via Flask test client"""
import sys, os
sys.path.insert(0, '/home/wdw855846/workspace/ups-web')
os.chdir('/home/wdw855846/workspace/ups-web')

from app import app
from flask import Response

app.config['TESTING'] = True
client = app.test_client()

# Simulate login
with client.session_transaction() as sess:
    sess['logged_in'] = True

# Test /data page
resp = client.get('/data')
assert resp.status_code == 200
html = resp.data.decode('utf-8')
assert 'searchInput' in html, 'Missing searchInput'
assert 'exportCSV' in html, 'Missing exportCSV'
assert 'contracts' in html, 'Missing contracts tab'
assert 'invoices' in html, 'Missing invoices tab'
print(f'✓ /data page: {len(html)} bytes')

# Test export endpoints
for path, name in [
    ('/api/contracts/export', 'contracts'),
    ('/api/invoices/export', 'invoices'),
    ('/api/products/export', 'products'),
    ('/api/clients/export', 'clients'),
]:
    resp = client.get(path)
    content = resp.data.decode('utf-8')
    print(f'✓ {name} export: HTTP {resp.status_code}, {len(content)} bytes')
    # Should be CSV
    if name == 'contracts':
        assert '合同编号' in content
    elif name == 'invoices':
        assert '发票号码' in content
    elif name == 'products':
        assert '产品型号' in content
    elif name == 'clients':
        assert '客户名称' in content

# Test with params
resp = client.get('/api/contracts/export?search=测试&direction=应收')
print(f'✓ contracts export with params: HTTP {resp.status_code}, {len(resp.data)} bytes')

# Test product export with category
resp = client.get('/api/products/export?category=UPS主机')
print(f'✓ products export with category: HTTP {resp.status_code}, {len(resp.data)} bytes')

print('\n✅ All export endpoint tests passed!')
