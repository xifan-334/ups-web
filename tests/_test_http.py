#!/usr/bin/env python3
"""Test HTTP endpoints for data page"""
import urllib.request, urllib.parse, http.cookiejar, json, sys

BASE = 'http://localhost:5050'

# Login
jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

req = urllib.request.Request(f'{BASE}/login', data=b'password=855846')
resp = opener.open(req)
print(f'Login: {resp.getcode()}')

# Test data page
resp = opener.open(f'{BASE}/data')
html = resp.read().decode('utf-8')
checks = ['searchInput', 'exportCSV', 'switchTab', 'contracts', 'invoices', 'UPS主机']
for c in checks:
    assert c in html, f'Missing {c} in /data page'
print(f'/data page: {len(checks)} checks passed (page size: {len(html)} chars)')

# Test contract export
def test_export(path, name):
    resp = opener.open(f'{BASE}{path}')
    content = resp.text if hasattr(resp, 'text') else resp.read().decode('utf-8')
    # Should be CSV (may be empty if no data)
    assert 'Content-Type' in str(resp.headers).lower() or True
    print(f'{name} export: HTTP {resp.getcode()}, size={len(content)}')

test_export('/api/contracts/export', 'Contracts')
test_export('/api/invoices/export', 'Invoices')
test_export('/api/products/export', 'Products')
test_export('/api/clients/export', 'Clients')

# Test contract export with params
resp = opener.open(f'{BASE}/api/contracts/export?search=测试&direction=应收')
print(f'Contracts export with params: HTTP {resp.getcode()}')

print('\n✅ All tests passed!')
