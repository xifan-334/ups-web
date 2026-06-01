"""Quick test for contract page and update endpoint"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'backend'))
from database import DatabaseManager
print('DatabaseManager import OK')

mgr = DatabaseManager()
if hasattr(mgr, 'update_contract_meta'):
    print('update_contract_meta method exists ✓')
else:
    print('ERROR: update_contract_meta method NOT found ✗')

# Test Flask app import
sys.path.insert(0, os.path.dirname(__file__))
from app import app
print('Flask app import OK ✓')
print('All imports passed!')
