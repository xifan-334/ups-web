import os

# Remove cleanup files
for f in ['_lint_check.py', '_fix.py', '_fix2.py', '_fix3.py', '_check.py', '_dbg.py', '_cleanup.py']:
    p = f'/home/wdw855846/workspace/ups-web/{f}'
    if os.path.exists(p):
        os.remove(p)
