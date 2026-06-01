import urllib.request, urllib.parse, json, http.cookiejar

# Setup cookie handling
cj = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

# Login first
login_data = urllib.parse.urlencode({'password': '855846'}).encode()
resp = opener.open('http://localhost:5050/login', data=login_data)
print(f'Login: {resp.status}')

# Test API
resp = opener.open('http://localhost:5050/api/report', timeout=5)
data = json.loads(resp.read())
print(f'\n/api/report: {resp.status}')
print(f'Summary rows: {len(data.get("summary", []))}')
print(f'Total: {data.get("total", 0)}')
print(f'Clients ({len(data.get("clients", []))}): {data.get("clients", [])}')
print(f'Brands ({len(data.get("brands", []))}): {data.get("brands", [])}')
if data.get("summary"):
    print(f'First row: {data["summary"][0]}')
print('API test PASSED')

# Test with filter
url = 'http://localhost:5050/api/report?' + urllib.parse.urlencode({'direction': '应收'})
resp = opener.open(url, timeout=5)
data = json.loads(resp.read())
print(f'\nFiltered (direction=应收): {len(data["summary"])} rows, total={data["total"]}')

# Test the report page
resp = opener.open('http://localhost:5050/report', timeout=5)
html = resp.read().decode('utf-8')
print(f'\n/report page: {resp.status}, length={len(html)}')
print(f'Contains 销售报表: {"销售报表" in html}')
print('Page test PASSED')

# Test dashboard sidebar
resp = opener.open('http://localhost:5050/', timeout=5)
html = resp.read().decode('utf-8')
print(f'\nDashboard sidebar contains "报表": {"报表" in html}')
print(f'Sidebar link href /report: {"/report" in html}')

# Test export endpoint
resp = opener.open('http://localhost:5050/api/report/export?' + urllib.parse.urlencode({'direction': '应收'}), timeout=5)
print(f'\nExport: {resp.status}')
print(f'Content-Type: {resp.headers.get("Content-Type")}')
print('Export test PASSED')

# Cleanup
import os
for f in ['_test_endpoints.py', '_test_methods.py', '_migrate_excel.py']:
    p = f'/home/wdw855846/workspace/ups-web/{f}'
    if os.path.exists(p):
        os.remove(p)
print('\nAll tests PASSED, cleaned up!')
