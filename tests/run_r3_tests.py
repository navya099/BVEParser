"""Run all R3 test scripts in isolated interpreters (xvfb-run on Linux for GUI)."""
import subprocess
import sys
from pathlib import Path
root = Path(__file__).resolve().parents[1]
for name in ('test_adapters.py','test_exporter_helpers.py','test_extraction_model.py','test_integration.py','test_structures_r3.py'):
    print(f'\n=== {name} ===', flush=True)
    subprocess.run([sys.executable, str(root/'tests'/name)],cwd=root,check=True)
