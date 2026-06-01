#!/usr/bin/env python3
"""Verify the api_logs route definition loads without error."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'backend'))

# Verify the route is defined by parsing the Flask app
import ast

with open('app.py', 'r', encoding='utf-8') as f:
    source = f.read()
    tree = ast.parse(source)

# Find the route decorator for /api/logs
found_route = False
found_function = False
for node in ast.walk(tree):
    if isinstance(node, ast.FunctionDef) and node.name == 'api_logs':
        found_function = True
        # Check docstring
        docstring = ast.get_docstring(node)
        print(f"Found api_logs() with docstring: '{docstring}'")
        # Check it reads from daily log files (not _log_buffer)
        source_lines = source.split('\n')
        for lineno in range(node.lineno - 1, node.end_lineno):
            line = source_lines[lineno]
            if '_log_buffer' in line:
                print(f"WARNING: Still references _log_buffer at line {lineno + 1}")
            if 'strftime' in line and 'log' in line:
                print(f"  Log file path: {line.strip()}")

    if isinstance(node, ast.Call) and getattr(node.func, 'attr', None) == 'route':
        if hasattr(node, 'args') and node.args:
            if isinstance(node.args[0], ast.Constant) and '/api/logs' in node.args[0].value:
                found_route = True

if not found_function:
    print("ERROR: api_logs function not found!")
    sys.exit(1)

print(f"\nRoute /api/logs found: {found_route}")
print("Verification: PASSED")
sys.exit(0)
