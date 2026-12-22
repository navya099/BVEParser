"""R6-A/R6-B comparison: preserve all outputs (XML date/time and DXF metadata excluded)."""
import subprocess
import sys
import tempfile
from pathlib import Path
import ezdxf
from compare_exporter_outputs import FIXTURES, EXPECTED
from test_structures_r3 import DEFINITIONS, TRACK
from test_dxf_r5 import signature, EXTRA
from test_landxml_r6 import validate_output
from output_compare import comparable_bytes

ROOT = Path(__file__).resolve().parents[1]

def main(baseline):
    baseline = Path(baseline).resolve()
    if baseline == ROOT or not (baseline/'main_cui.py').is_file():
        raise ValueError('Provide a separate unpacked R6-A project root')
    fixtures = dict(FIXTURES)
    fixtures['structures.csv'] = DEFINITIONS + TRACK
    fixtures['block20.csv'] = 'With Options\n.BlockLength 20\n' + DEFINITIONS + '''0, .RailStart 1;4;0;0, .Wall 1;1;1, .Dike 0;1;1, .Pole 0;0;-1;40;1
20, .RailEnd 1;4;0
40, .RailStart 1;4;0;0
60, .WallEnd 1, .DikeEnd 0, .PoleEnd 0
80, .RailEnd 1;4;0
100, .Pitch 0
'''
    matched, xmls, defaults, details, elements, max_error = 0,0,0,0,0,0.0
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp); railway=base/'Railway'
        (railway/'Object').mkdir(parents=True); (railway/'Route').mkdir()
        for name in ('marker','wl','wr','dl','dr','fl','fr','rl','rr','pole','multi','free'):
            (railway/'Object'/f'{name}.csv').write_text('CreateMeshBuilder\nCube,1,1,1\n',encoding='ascii')
        for name,source in fixtures.items():
            route=railway/'Route'/name; route.write_text(source,encoding='ascii')
            old,new,basic=[base/(route.stem+s) for s in ('-r6a','-r6b-detail','-r6b-default')]
            for project,dest,detail in ((baseline,old,True),(ROOT,new,True),(ROOT,basic,False)):
                command=[sys.executable,'main_cui.py',str(route),'-o',str(dest)]
                if detail: command+=['--dxf-detail']
                result=subprocess.run(command,cwd=project,capture_output=True,text=True,timeout=60)
                assert result.returncode==0,result.stdout+result.stderr
                assert {p.name for p in dest.iterdir()}==EXPECTED|(EXTRA if detail else set())
            for filename in sorted(EXPECTED|EXTRA):
                a,b=old/filename,new/filename
                if filename.endswith('.dxf'):
                    da,db=ezdxf.readfile(a),ezdxf.readfile(b)
                    assert signature(da)==signature(db),(name,filename)
                    assert not db.audit().errors,(name,filename)
                elif filename=='alignment.xml':
                    n,length,err=validate_output(new/'alignment.csv',b)
                    elements+=n;max_error=max(max_error,err);xmls+=1
                    assert comparable_bytes(a)==comparable_bytes(b),name
                else:
                    assert a.read_bytes()==b.read_bytes(),(name,filename)
                if filename!='alignment.xml': matched+=1
                if filename in EXPECTED:
                    if filename.endswith('.dxf'):
                        assert signature(ezdxf.readfile(basic/filename))==signature(ezdxf.readfile(b)),name
                    else:
                        assert comparable_bytes(basic/filename)==comparable_bytes(b),name
                    defaults+=1
                else: details+=1
            print(f'{name}: 14/14 unchanged; XML checked ({n} elements, horizontal length={length:.9f} m, max segment error={err:.3g} m); default 12/12 matches detailed',flush=True)
    print(f'PASS: {matched} unchanged outputs, {xmls} unchanged XML validated, {defaults} default/detail comparisons, {details} optional DXF comparisons; {elements} XML elements, max horizontal length error {max_error:.3g} m')

if __name__=='__main__': main(sys.argv[1])
