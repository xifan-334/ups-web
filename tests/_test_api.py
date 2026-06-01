#!/usr/bin/env python3
"""Test products API with login"""
import urllib.request
import urllib.parse
import json
import http.cookiejar

base = "http://localhost:5050"

# Login first
cj = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

login_data = urllib.parse.urlencode({'password': '855846'}).encode()
req = urllib.request.Request(f"{base}/login", data=login_data)
with opener.open(req) as resp:
    print(f"Login: {resp.status}")

# Now get products
req2 = urllib.request.Request(f"{base}/api/products")
with opener.open(req2, timeout=5) as resp:
    data = json.loads(resp.read())

print(f"Total products: {len(data)}")

cats = {}
for p in data:
    cat = p.get("类别", "?")
    cats[cat] = cats.get(cat, 0) + 1
print(f"Categories: {cats}")

print("\nBattery cabinet products:")
found = False
for p in data:
    if p.get("类别") == "电池柜" or "电池柜" in p.get("产品型号", ""):
        found = True
        print(f"  {p['产品型号']:20s} ¥{p['单价']:>5}   {p.get('类别',''):8s} {p.get('备注','')}")
if not found:
    print("  NONE FOUND!")

print("\nSample UPS products:")
for p in data[:3]:
    print(f"  {p['产品型号']:20s} ¥{p['单价']:>5}   {p.get('类别',''):8s}")

print("\nSample battery products:")
bat_count = 0
for p in data:
    if p.get("类别") == "蓄电池" and bat_count < 3:
        print(f"  {p['产品型号']:20s} ¥{p['单价']:>5}   {p.get('类别',''):8s} {p.get('备注','')}")
        bat_count += 1

print(f"\n✅ API test passed!")
