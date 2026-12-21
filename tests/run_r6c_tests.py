"""Run all R1-R6-C regression suites independently."""
import subprocess, sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
for name in ('run_r6b_tests.py','test_performance_r6c.py'):
    subprocess.run([sys.executable,str(root/'tests'/name)],cwd=root,check=True)
