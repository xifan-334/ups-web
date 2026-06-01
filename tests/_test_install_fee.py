#!/usr/bin/env python3
"""Test installation fee field changes"""
import sys
sys.path.insert(0, 'backend')
from backend.report_generator import ReportGenerator

gen = ReportGenerator()
result = gen.parse_requirement('深圳XX科技 2台UPS-500A 安装费500 含运费')
print(f"安装费: {result.get('安装费')}")
print(f"合计: {result.get('合计')}")
print(f"含安装: {result.get('含安装')}")
print("OK" if result.get('安装费') == 500 else "FAIL")
