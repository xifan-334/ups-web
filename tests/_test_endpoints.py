import urllib.request, json

try:
    resp = urllib.request.urlopen('http://localhost:5050/api/report', timeout=5)
    data = json.loads(resp.read())
    print(f'Status: {resp.status}')
    print(f'Summary rows: {len(data.get("summary", []))}')
    print(f'Total: {data.get("total", 0)}')
    print(f'Clients: {data.get("clients", [])}')
    print(f'Brands: {data.get("brands", [])}')
    if data.get("summary"):
        print(f'First row: {data["summary"][0]}')
    print('API test PASSED')
except Exception as e:
    print(f'API test FAILED: {e}')

# Test with filters
try:
    resp = urllib.request.urlopen('http://localhost:5050/api/report?direction=应收', timeout=5)
    data = json.loads(resp.read())
    print(f'\nFiltered (direction=应收): {len(data["summary"])} rows')
except Exception as e:
    print(f'Filtered test FAILED: {e}')

# Test the report page
try:
    resp = urllib.request.urlopen('http://localhost:5050/report', timeout=5)
    html = resp.read().decode()
    print(f'\nReport page: {resp.status}, length={len(html)}')
    print(f'Contains "销售报表": {"销售报表" in html}')
    print('Page test PASSED')
except Exception as e:
    print(f'Page test FAILED: {e}')

# Test sidebar in base.html
try:
    resp = urllib.request.urlopen('http://localhost:5050/', timeout=5)
    html = resp.read().decode()
    print(f'\nDashboard page contains "报表": {"报表" in html}')
except Exception as e:
    print(f'Dashboard test FAILED: {e}')

# Test export endpoint (just check content-type)
try:
    resp = urllib.request.urlopen('http://localhost:5050/api/report/export?direction=应收', timeout=5)
    print(f'\nExport endpoint: {resp.status}')
    print(f'Content-Type: {resp.headers.get("Content-Type")}')
    print('Export test PASSED')
except Exception as e:
    print(f'Export test FAILED: {e}')
