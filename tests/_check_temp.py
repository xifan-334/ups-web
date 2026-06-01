#!/usr/bin/env python3
"""Syntax check for app.py and verify temp-preview route exists"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))

# 1. Compile check
import py_compile
try:
    py_compile.compile(os.path.join(os.path.dirname(__file__), 'app.py'), doraise=True)
    print("[PASS] Python syntax OK")
except py_compile.PyCompileError as e:
    print(f"[FAIL] Syntax error: {e}")
    sys.exit(1)

# 2. Verify the route exists
from flask import Flask
# Just check the source text for the route
with open(os.path.join(os.path.dirname(__file__), 'app.py'), 'r', encoding='utf-8') as f:
    content = f.read()
    if '@app.route(\'/temp-preview/<filename>\')' in content:
        print("[PASS] Route /temp-preview/<filename> found")
    else:
        print("[FAIL] Route NOT found")
        sys.exit(1)
    
    if 'def temp_preview' in content:
        print("[PASS] temp_preview() function found")
    else:
        print("[FAIL] temp_preview() NOT found")
        sys.exit(1)

print("\nAll checks passed!")
