"""Compare R5 against an unpacked R4 root on six actual parser fixtures."""
import subprocess
import sys
import tempfile
from pathlib import Path
from compare_exporter_outputs import FIXTURES, EXPECTED, dxf_signature
from test_structures_r3 import DEFINITIONS, TRACK

ROOT = Path(__file__).resolve().parents[1]


def main(baseline):
    baseline = Path(baseline).resolve()
    if baseline == ROOT or not (baseline/'main_cui.py').is_file():
        raise ValueError('Provide a separate unpacked R4 project root')
    fixtures = dict(FIXTURES)
    fixtures['structures.csv'] = DEFINITIONS + TRACK
    fixtures['block20.csv'] = 'With Options\n.BlockLength 20\n' + DEFINITIONS + '''0, .RailStart 1;4;0;0, .Wall 1;1;1, .Dike 0;1;1, .Pole 0;0;-1;40;1
20, .RailEnd 1;4;0
40, .RailStart 1;4;0;0
60, .WallEnd 1, .DikeEnd 0, .PoleEnd 0
80, .RailEnd 1;4;0
100, .Pitch 0
'''
    count = 0
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp)
        railway = base/'Railway'
        (railway/'Object').mkdir(parents=True)
        (railway/'Route').mkdir()
        for name in ('marker','wl','wr','dl','dr','fl','fr','rl','rr','pole','multi','free'):
            (railway/'Object'/f'{name}.csv').write_text('CreateMeshBuilder\nCube,1,1,1\n',encoding='ascii')
        for name, source in fixtures.items():
            route = railway/'Route'/name
            route.write_text(source,encoding='ascii')
            outputs = [base/(route.stem+s) for s in ('-r4','-r5')]
            for project,dest in zip((baseline,ROOT),outputs):
                run = subprocess.run([sys.executable,'main_cui.py',str(route),'-o',str(dest)],cwd=project,capture_output=True,text=True,timeout=60)
                assert run.returncode == 0, run.stdout+run.stderr
                assert {p.name for p in dest.iterdir()} == EXPECTED
            detail = base/(route.stem+'-r5-detail')
            run = subprocess.run([sys.executable,'main_cui.py',str(route),'-o',str(detail),'--dxf-detail'],cwd=ROOT,capture_output=True,text=True,timeout=60)
            assert run.returncode == 0, run.stdout+run.stderr
            assert {p.name for p in detail.iterdir()} == EXPECTED|{'alignment_detail.dxf','profile.dxf'}
            import ezdxf
            for extra in ('alignment_detail.dxf','profile.dxf'):
                doc = ezdxf.readfile(detail/extra)
                assert doc.units == 6 and not doc.audit().errors, (name,extra)
            for filename in sorted(EXPECTED):
                a,b = (p/filename for p in outputs)
                if filename.endswith('.dxf'):
                    assert dxf_signature(a)==dxf_signature(b)==dxf_signature(detail/filename),(name,filename)
                else:
                    assert a.read_bytes()==b.read_bytes()==(detail/filename).read_bytes(),(name,filename)
                count += 1
            print(f'{name}: {len(EXPECTED)}/{len(EXPECTED)} matched',flush=True)
    print(f'PASS: {count}/{count} R4/R5 comparisons, with optional output preserving all 12 defaults (DXF geometry; others byte-for-byte)')

if __name__=='__main__':
    main(sys.argv[1])
