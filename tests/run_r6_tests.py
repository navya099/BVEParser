"""Run R1-R6-2 tests separately to avoid global module pollution."""
import subprocess
import sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
for name in ('run_r5_tests.py','test_landxml_r6.py','test_stability_r6.py'):
    subprocess.run([sys.executable,str(root/'tests'/name)],cwd=root,check=True)
