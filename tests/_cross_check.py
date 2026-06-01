import sys, json
sys.path.insert(0,'backend')
from database import DatabaseManager

db = DatabaseManager()
contracts = db.get_contracts()

# Cross-check: new client_map vs old get_client_by_name for contracts with real parties
for c in contracts:
    party = c.get('对方名称', '')
    if not party:
        continue
    new_client = c.get('client', {})
    old_client = db.get_client_by_name(party)
    match = (new_client == old_client)
    print(f'{c["合同编号"]} | party={party} | match={match}')
    if not match:
        print(f'  NEW: {json.dumps(new_client, ensure_ascii=False)}')
        print(f'  OLD: {json.dumps(old_client, ensure_ascii=False)}')

print()
print('Cross-check complete.')
