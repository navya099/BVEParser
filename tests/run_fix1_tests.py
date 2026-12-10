"""Run existing R6-C and FIX1 suites in isolated subprocesses."""
import subprocess,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
for name in ('run_r6c_tests.py','test_fix1.py'):
    subprocess.run([sys.executable,str(root/'tests'/name)],cwd=root,check=True)
