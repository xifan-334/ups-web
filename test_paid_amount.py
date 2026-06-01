import urllib.request, urllib.parse, http.cookiejar, json, os

rm_file = '/tmp/ck.txt'
if os.path.exists(rm_file):
    os.remove(rm_file)

cj = http.cookiejar.MozillaCookieJar(rm_file)
opener = urllib.request.build_opener(
    urllib.request.HTTPCookieProcessor(cj),
    urllib.request.HTTPRedirectHandler()
)

# Login
login_data = urllib.parse.urlencode({'username': 'admin', 'password': 'admin'}).encode()
req = urllib.request.Request('http://localhost:5050/login', data=login_data)
resp = opener.open(req)
cj.save(ignore_discard=True, ignore_expires=True)
print('Login:', resp.status, resp.url)

# Test contract detail
req2 = urllib.request.Request('http://localhost:5050/api/contract-detail?contract_no=HT-20260101-001')
resp2 = opener.open(req2)
data = json.loads(resp2.read())
contract = data.get('contract', {})
print(f'Fields ({len(contract)}):')
for k, v in contract.items():
    print(f'  {k}: {v}')
print(f'\n已付金额 present: {"已付金额" in contract}')
if '已付金额' in contract:
    print(f'已付金额 value: {contract["已付金额"]}')
    print(f'已付金额 type: {type(contract["已付金额"]).__name__}')
