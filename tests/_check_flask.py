import sys
sys.path.insert(0, '/home/wdw855846/workspace/ups-web')
try:
    import flask
    print(f"flask found, version: {flask.__version__}")
except ImportError:
    print("flask NOT found - need venv")
    import subprocess
    r = subprocess.run(["pip", "list", "--format=columns"], capture_output=True, text=True)
    print(r.stdout[:500])
