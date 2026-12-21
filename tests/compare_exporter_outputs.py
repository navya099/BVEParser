"""Compare the old and refactored exporters with actual parser fixtures.
Usage: python tests/compare_exporter_outputs.py <unpacked baseline project directory>
"""
import pathlib
import subprocess
import sys
import tempfile
import ezdxf
import json

ROOT = pathlib.Path(__file__).resolve().parents[1]
FIXTURES = {
    'csv.csv': 'With Track\n0, .Pitch 0, .Curve 0;0\n25, .Pitch 10\n50, .Curve 500;0\n100, .Curve 0;0\n150, .Pitch 0\n',
    'rw.rw': '[Railway]\n; standalone comment\n0@Pitch 0\n25@Pitch 10\n50@Curve 500;0\n100@Curve 0;0\n150@Pitch 0\n',
    'offset.csv': 'With Track\n100, .Pitch 0, .Curve 0;0\n125, .Pitch -10\n150, .Curve -500;0\n200, .Curve 0;0\n250, .Pitch 0\n',
    'rails.csv': 'With Structure\n.FreeObj(1) marker.csv\nWith Track\n0, .Pitch 0, .Curve 0;0\n25, .RailStart 1;4;0;0, .FreeObj 0;1;2;1\n50, .Rail 1;5;0;0, .FreeObj 1;1;2;1, .Curve 500;0\n75, .RailEnd 1;6;0\n100, .Curve 0;0\n150, .Pitch 0\n',
}
EXPECTED = {'alignment.csv', 'alignment.dxf', 'alignment.xml', 'structures.json',
            'bve_alignment.txt', 'bve_coordinates.txt', 'bve_freeobjcoordinates.txt',
            'bve_stationcoordinates.txt', 'curve_info.txt', 'form_info.txt',
            'pitch_info.txt', 'rail_info.txt'}

def dxf_signature(path):
    doc = ezdxf.readfile(path)
    model = doc.modelspace()
    return (
        [(e.dxftype(), e.dxf.layer) for e in model],
        [(e.dxf.layer, list(e.get_points()), e.dxf.const_width) for e in model.query('LWPOLYLINE')],
        [(e.dxf.layer, [tuple(v.dxf.location) for v in e.vertices]) for e in model.query('POLYLINE')],
        [(e.dxf.layer, e.dxf.text, e.dxf.height, tuple(e.dxf.insert)) for e in model.query('TEXT')],
    )

def main(baseline):
    baseline = pathlib.Path(baseline).resolve()
    if not (baseline / 'main_cui.py').is_file():
        raise ValueError('Baseline must be an unpacked project root')
    if baseline == ROOT:
        raise ValueError('Baseline and refactored directories must differ')
    with tempfile.TemporaryDirectory() as temp:
        base = pathlib.Path(temp)
        railway = base / 'Railway'
        (railway / 'Object').mkdir(parents=True)
        (railway / 'Route').mkdir()
        (railway / 'Object' / 'marker.csv').write_text('CreateMeshBuilder\nCube,1,1,1\n', encoding='ascii')
        count = 0
        for name, source in FIXTURES.items():
            route = railway / 'Route' / name
            route.write_text(source, encoding='ascii')
            outputs = [base / (route.stem + suffix) for suffix in ('-old', '-new')]
            for project, dest in zip((baseline, ROOT), outputs):
                result = subprocess.run([sys.executable, 'main_cui.py', str(route), '-o', str(dest)], cwd=project, capture_output=True, text=True, timeout=60)
                assert result.returncode == 0, result.stdout + result.stderr
                assert {p.name for p in dest.iterdir()} == EXPECTED
            if name == 'rails.csv':
                rows = (outputs[1] / 'rail_info.txt').read_text().splitlines()
                assert any(r.split(',')[1] == '1' and r.split(',')[5] == '1' for r in rows)
                assert any(r.split(',')[1] == '1' and r.split(',')[5] == '0' for r in rows)
                free = (outputs[1] / 'bve_freeobjcoordinates.txt').read_text().splitlines()
                assert len(free) == 2 and {r.split(',')[1] for r in free} == {'0', '1'}
            for filename in sorted(EXPECTED):
                old, new = (dest / filename for dest in outputs)
                if filename.endswith('.dxf'):
                    assert dxf_signature(old) == dxf_signature(new), (name, filename)
                elif filename == 'structures.json' and name == 'rails.csv':
                    before, after = json.loads(old.read_text()), json.loads(new.read_text())
                    assert before == [] and len(after) == 2
                    rows = (outputs[1] / 'bve_freeobjcoordinates.txt').read_text().splitlines()
                    for rec, row in zip(after, rows):
                        sta, key, typ, obj, x, y, z = row.split(',')
                        assert rec['category'] == 'freeobj' and rec['rail_key'] == int(key)
                        assert rec['starting_distance'] == float(sta)
                        assert tuple(rec[k] for k in ('x','y','z')) == tuple(map(float,(x,y,z)))
                else:
                    assert old.read_bytes() == new.read_bytes(), (name, filename)
                count += 1
            print(f'{name}: {len(EXPECTED)} outputs matched')
        print(f'PASS: {count}/{count} output comparisons (DXF geometry; 1 intentional JSON expansion; others byte-for-byte)')

if __name__ == '__main__':
    main(sys.argv[1])
