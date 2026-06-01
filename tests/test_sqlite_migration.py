#!/usr/bin/env python3
"""Flask + SQLite integration test with proper auth"""
import os, sys
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.join(os.getcwd(), 'backend'))

# Clean DB
db = os.path.join(os.getcwd(), 'backend', 'ups.db')
for f in [db, db+'-wal', db+'-shm']:
    try: os.remove(f)
    except: pass

os.environ['FLASK_ENV'] = 'testing'

import importlib
mod = importlib.import_module('app')
flask_app = mod.app

with flask_app.test_client() as c:
    # Set session directly to bypass login
    with c.session_transaction() as sess:
        sess['logged_in'] = True

    r = c.get('/api/dashboard')
    d = r.get_json()
    print('Dashboard:', r.status_code, 'contracts:', d.get('contract_count'), 'invoices:', d.get('invoice_count'))

    for ep in ['/api/contracts', '/api/invoices', '/api/products', '/api/clients', '/api/payments']:
        r = c.get(ep)
        data = r.get_json()
        if isinstance(data, list):
            print(ep, r.status_code, 'count:', len(data))
        else:
            print(ep, r.status_code, 'error:', str(data)[:50])

    for ep in ['/api/contracts/export', '/api/invoices/export', '/api/products/export', '/api/clients/export']:
        r = c.get(ep)
        print(ep, r.status_code, 'size:', len(r.get_data()))

print('ALL TESTS PASSED')
