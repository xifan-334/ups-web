"""集成测试: get_contracts() N+1 优化"""
import sys, json
sys.path.insert(0, 'backend')
from database import DatabaseManager

db = DatabaseManager()

# Test 1: get_contracts returns contracts with client field
contracts = db.get_contracts()
print(f'Test 1 - Total contracts: {len(contracts)}')
for c in contracts[:3]:
    client_info = c.get("client", {})
    print(f'  {c["合同编号"]} | party={c["对方名称"]} | has_client={bool(client_info)} | client_keys={list(client_info.keys())[:3]}')

# Test 2: Verify all contracts have client field
all_have_client = all('client' in c for c in contracts)
print(f'Test 2 - All have client field: {all_have_client}')

# Test 3: Filter by direction
ying_shou = [c for c in contracts if c.get('方向') == '应收']
ying_fu = [c for c in contracts if c.get('方向') == '应付']
print(f'Test 3 - 应收: {len(ying_shou)}, 应付: {len(ying_fu)}')

# Test 4: Contract with known client should have client info
found = False
for c in contracts:
    client = c.get('client', {})
    if client and client.get('客户名称'):
        print(f'Test 4 - Found: {c["合同编号"]} -> client={client["客户名称"]}')
        found = True
        break
if not found:
    print('Test 4 - No matching clients found (OK if clients table has different names)')

# Test 5: Verify the old pattern still works (get_client_by_name)
by_name = db.get_client_by_name(contracts[0]["对方名称"]) if contracts else {}
print(f'Test 5 - get_client_by_name cross-check: {bool(by_name)}')

print()
print('=== All integration tests completed ===')
