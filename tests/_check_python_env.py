#!/usr/bin/env python3
import sys, os

# Check the python path
print(f"Python: {sys.executable}")
print(f"Version: {sys.version}")

# Check if these modules can be imported
modules = ['paddle', 'paddleocr', 'fitz', 'PIL']
for mod in modules:
    try:
        __import__(mod)
        print(f"{mod}: OK")
    except ImportError as e:
        print(f"{mod}: MISSING - {e}")

# Check pip path
print(f"\nScript dir: {os.path.dirname(os.path.abspath(__file__))}")
