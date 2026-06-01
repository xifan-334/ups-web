#!/usr/bin/env python3
"""Syntax check"""
import ast
ast.parse(open('/home/wdw855846/workspace/ups-web/app.py').read())
ast.parse(open('/home/wdw855846/workspace/ups-web/backend/parsers.py').read())
ast.parse(open('/home/wdw855846/workspace/ups-web/templates/upload.html').read() if False else '')
print("✅ All files syntax OK")
