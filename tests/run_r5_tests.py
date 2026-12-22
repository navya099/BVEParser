"""Run all regression scripts in independent interpreters. On Linux use xvfb-run."""
import subprocess
import sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
for name in ('run_r4_tests.py','test_dxf_r5.py'):
    subprocess.run([sys.executable,str(root/'tests'/name)],cwd=root,check=True)
