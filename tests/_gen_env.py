#!/home/wdw855846/workspace/ups-web/venv/bin/python
"""Generate .env with stable keys"""
import os, sys
sys.path.insert(0, '/home/wdw855846/workspace/ups-web/backend')

import secrets
from werkzeug.security import generate_password_hash

# Generate stable keys
secret_key = "ups-web-secret-key-2026-855846"
pw_hash = generate_password_hash("855846")

print(f"UPS_SECRET_KEY={secret_key}")
print(f"UPS_PASSWORD_HASH={pw_hash}")
