"""Compare every output from large synthetic routes across revisions."""
import argparse, gc, subprocess, sys, tempfile
from pathlib import Path
from benchmark_r6c import make_route
from test_dxf_r5 import signature, EXPECTED, EXTRA
from output_compare import comparable_bytes
import ezdxf
ROOT=Path(__file__).resolve().parents[1]

def main():
    p=argparse.ArgumentParser();p.add_argument('baseline',type=Path);p.add_argument('--km',type=int,nargs='+',default=[100,500]);a=p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);(root/'Railway/Route').mkdir(parents=True);(root/'Railway/Object').mkdir()
        for km in a.km:
            route=root/'Railway/Route'/f'{km}km.csv';make_route(route,km)
            outs=[root/'old',root/'new']
            for project,out in zip((a.baseline.resolve(),ROOT),outs):
                r=subprocess.run([sys.executable,'main_cui.py',str(route),'-o',str(out),'--dxf-detail'],cwd=project,capture_output=True,text=True,timeout=240)
                assert r.returncode==0,r.stdout+r.stderr
                assert {f.name for f in out.iterdir()}==EXPECTED|EXTRA
            for name in sorted(EXPECTED|EXTRA):
                old,new=(out/name for out in outs)
                if name.endswith('.dxf'):
                    d1=ezdxf.readfile(old);d2=ezdxf.readfile(new)
                    assert signature(d1)==signature(d2),name
                    assert not d2.audit().errors,name
                    del d1,d2;gc.collect()
                else: assert comparable_bytes(old)==comparable_bytes(new),name
            print(f'{km}km: 14/14 PASS',flush=True)
            for out in outs:
                for f in out.iterdir(): f.unlink()
    print(f'PASS: {14*len(a.km)} outputs compared',flush=True)
if __name__=='__main__':main()
