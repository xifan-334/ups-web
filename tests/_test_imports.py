#!/home/wdw855846/workspace/ups-web/venv/bin/python
"""Test that all app imports work"""
import sys, os
sys.path.insert(0, '/home/wdw855846/workspace/ups-web/backend')
os.chdir('/home/wdw855846/workspace/ups-web')

from flask import Flask
from waitress import serve
from config import *
import app_config
from werkzeug.security import check_password_hash
from werkzeug.utils import secure_filename
from database import DatabaseManager, get_db_path
from parsers import extract_pdf_text, detect_document_type
from report_generator import ReportGenerator, ReconciliationGenerator, ContractGenerator
from money_utils import to_decimal, to_float, zero
print("✓ All imports OK")
print(f"✓ SECRET_KEY length: {len(app_config.SECRET_KEY)}")
print(f"✓ PASSWORD_HASH: {app_config.UPS_PASSWORD_HASH[:16]}...")
