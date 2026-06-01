#!/home/wdw855846/workspace/ups-web/venv/bin/python
"""Check DB queries"""
import sys, os
sys.path.insert(0, '/home/wdw855846/workspace/ups-web/backend')
os.chdir('/home/wdw855846/workspace/ups-web/backend')

import flask
print(f"flask ok: {flask.__version__}")

from database import DatabaseManager
import time

dm = DatabaseManager()
t0 = time.time()
contracts = dm.get_contracts()
t1 = time.time()
print(f"get_contracts: {len(contracts)} records in {t1-t0:.2f}s")

invoices = dm.get_invoices()
t2 = time.time()
print(f"get_invoices: {len(invoices)} records in {t2-t1:.2f}s")

products = dm.get_products()
t3 = time.time()
print(f"get_products: {len(products)} records in {t3-t2:.2f}s")

clients = dm.get_clients()
t4 = time.time()
print(f"get_clients: {len(clients)} records in {t4-t3:.2f}s")

# Also test the full get_excel flow
print("\n--- Testing per-contract N+1 ---")
# Spot check: how many clients = get_clients calls?
# get_contracts calls get_client_by_name for each contract, which calls get_clients
# For 14 contracts, that's 14 * get_clients() calls = 9 * 14 = 126 rows scanned
print(f"14 contracts -> 14 get_client_by_name calls -> 14 full get_clients scans = 14*9=126 rows scanned")
print(f"Performance test:")
t5 = time.time()
for c in contracts:
    name = c.get('对方名称', '')
    if name:
        cl = dm.get_client_by_name(name)
t6 = time.time()
print(f"  N+1 query time: {t6-t5:.4f}s (very fast for {len(contracts)} contracts)")

# Now let me test actual API loading speed
print("\n--- Simulating loadAll() ---")
import json
from decimal import Decimal
from flask import Flask

# Create a minimal test
from database import get_db_path
print(f"DB path: {get_db_path()}")
print(f"DB size: {os.path.getsize(get_db_path())} bytes")
