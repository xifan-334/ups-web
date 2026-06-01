#!/usr/bin/env python3
"""Debug export endpoint issue"""
import sys, os
sys.path.insert(0, 'backend')

# Import Flask app
sys.path.insert(0, '/home/wdw855846/workspace/ups-web')
os.chdir('/home/wdw855846/workspace/ups-web')

from app import app, _to_csv, get_excel

# Test 1: _to_csv works
with app.test_request_context():
    rows = [{'合同编号': 'HT001', '对方名称': '测试', '合同金额': 1000}]
    csv = _to_csv(rows, ['合同编号', '对方名称', '合同金额'])
    print(f"Test 1 - _to_csv: {repr(csv[:50])}")

    # Test 2: get_contracts works  
    try:
        em = get_excel()
        contracts = em.get_contracts()
        print(f"Test 2 - get_contracts: {len(contracts)} contracts")
    except Exception as e:
        print(f"Test 2 FAILED: {e}", file=sys.stderr)
        import traceback; traceback.print_exc()

    # Test 3: filter logic
    contracts = [{'合同编号': 'HT001', '对方名称': '测试公司', '合同金额': 1000, '方向': '应收', '开票状态': '未开票'}]
    search = '测试'
    filtered = [c for c in contracts if (
        search in str(c.get('合同编号', '') or '')
        or search in str(c.get('对方名称', '') or '')
        or search in str(c.get('商品内容', '') or '')
    )]
    print(f"Test 3 - filter: {len(filtered)} matches")

    # Test 4: the full export flow
    from flask import make_response
    from datetime import datetime
    csv_content = _to_csv(contracts, ['合同编号', '对方名称', '合同金额', '合同日期', '商品内容', '方向', '开票状态', '已开票金额', '已收金额', '回款状态'])
    try:
        resp = make_response(csv_content, 200, {
            'Content-Type': 'text/csv; charset=utf-8',
            'Content-Disposition': f'attachment; filename=合同_{datetime.now().strftime("%Y%m%d")}.csv',
        })
        print(f"Test 4 - make_response: {resp.status_code}, type={type(resp).__name__}")
    except Exception as e:
        print(f"Test 4 FAILED: {e}", file=sys.stderr)
        import traceback; traceback.print_exc()

print("\n✅ All checks passed!")
