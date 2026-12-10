"""Run R3 and R4 regression scripts in isolated processes."""
import subprocess
import sys
from pathlib import Path
root = Path(__file__).resolve().parents[1]
for name in ('run_r3_tests.py','test_writers_r4.py'):
    subprocess.run([sys.executable,str(root/'tests'/name)],cwd=root,check=True)
