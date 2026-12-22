"""Run R1-R6-B regression suites independently."""
import subprocess
import sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
for name in ('run_r6_tests.py','test_encoding_r6b.py'):
    subprocess.run([sys.executable,str(root/'tests'/name)],cwd=root,check=True)
