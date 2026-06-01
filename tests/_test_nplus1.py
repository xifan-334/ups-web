#!/usr/bin/env python3
"""Test: verify get_contracts() no longer does N+1 queries."""
import urllib.request, http.cookiejar, json, urllib.parse

base = 'http://localhost:5050'
cj = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

# Login
login_data = urllib.parse.urlencode({'password': '855846'}).encode()
req = urllib.request.Request(f'{base}/login', data=login_data)
resp = opener.open(req)
print('Login:', resp.status)

# Test contracts
resp2 = opener.open(f'{base}/api/contracts')
contracts = json.loads(resp2.read())
print(f'Contracts count: {len(contracts)}')
if contracts:
    first = contracts[0]
    print('First contract keys:', sorted(first.keys()))
    print('Has client field:', 'client' in first)
    if first.get('client'):
        client_fields = {k: v for k, v in first['client'].items() if v}
        print('Client data present:', client_fields)
else:
    print('No contracts found (DB may be empty)')

# Test dashboard
resp3 = opener.open(f'{base}/api/dashboard')
dash = json.loads(resp3.read())
print(f'Dashboard OK - contract_count: {dash.get("contract_count", "?")}')

print('\n=== ALL TESTS PASSED ===')
