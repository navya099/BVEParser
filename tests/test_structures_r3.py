"""R3 real parser structure fixtures and independent coordinate assertions."""
import json
import os
import time
import subprocess
from unittest.mock import patch
import sys
import tempfile
import unittest
from output_compare import comparable_bytes
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from RouteLoader import RouteLoader
from OpenBveApi.Math.Vectors.Vector3 import Vector3
from expor_module.helper import calculate_world_position, to_export_xyz
from expor_module.exporter import BVEExporter

DEFINITIONS = '''With Structure
.WallL(1) wl.csv
.WallR(1) wr.csv
.DikeL(1) dl.csv
.DikeR(1) dr.csv
.FormL(1) fl.csv
.FormR(1) fr.csv
.RoofL(1) rl.csv
.RoofR(1) rr.csv
.Pole(0;1) pole.csv
.Pole(1;1) multi.csv
.FreeObj(1) free.csv
With Track
'''
TRACK = '''100, .RailStart 1;4;0;0, .Wall 1;0;1, .Dike 0;-1;1, .Pole 0;0;1;50;1, .Pole 1;1;2;50;1, .Form 0;1;1;1
110, .FreeObj 1;1;2;1
125, .Rail 1;4;0;0, .Form 0;L;1;1
150, .WallEnd 1, .DikeEnd 0, .PoleEnd 0, .PoleEnd 1
175, .RailEnd 1;4;0
200, .Pitch 0
'''

class Structures(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.railway = self.base/'Railway'
        (self.railway/'Object').mkdir(parents=True)
        (self.railway/'Route').mkdir()
        for name in ('wl','wr','dl','dr','fl','fr','rl','rr','pole','multi','free'):
            (self.railway/'Object'/f'{name}.csv').write_text('CreateMeshBuilder\nCube,1,1,1\n')

    def load(self, text):
        path = self.railway/'Route'/'route.csv'; path.write_text(text)
        loader = RouteLoader(path); self.addCleanup(loader.close)
        ok, error = loader.load(); self.assertTrue(ok,error)
        return loader.current_route.route_data, loader.current_route

    def xyz(self, record, expected):
        for actual, value in zip((record.x,record.y,record.z), expected):
            self.assertAlmostEqual(actual,value,places=8)

    def test_local_basis_absolute_origin(self):
        origin = Vector3(1000, 40, 2000)
        pos = calculate_world_position(origin, 500, 510, Vector3(0,0,-1),
                 Vector3(0,1,0), Vector3(1,0,0), lateral=2, vertical=3)
        self.assertEqual(to_export_xyz(pos),(1010,1998,43))
        self.assertEqual(to_export_xyz(origin),(1000,2000,40))

    def test_wall_and_dike_actual_ranges_and_sides(self):
        data, route = self.load(DEFINITIONS+TRACK)
        exporter = BVEExporter(str(self.base/'out'))
        records = exporter.extract_structure(data,route)
        walls = [r for r in records if r.category=='wall']
        dikes = [r for r in records if r.category=='dike']
        self.assertEqual([(r.starting_distance,Path(r.object_name).name) for r in walls],
                         [(100,'wl.csv'),(100,'wr.csv'),(125,'wl.csv'),(125,'wr.csv')])
        self.assertEqual([(r.starting_distance,Path(r.object_name).name) for r in dikes],[(100,'dl.csv'),(125,'dl.csv')])
        for r in walls: self.xyz(r,(4,r.starting_distance-100,0))
        for r in dikes: self.xyz(r,(0,r.starting_distance-100,0))
        self.assertIsNot(data.Blocks[4].RailWall[1],data.Blocks[5].RailWall[1])
        self.assertTrue(data.Blocks[4].RailWall[1].exists)
        self.assertFalse(data.Blocks[6].RailWall[1].exists)

    def test_pole_interval_and_offsets(self):
        data, route = self.load(DEFINITIONS+TRACK)
        records = BVEExporter(str(self.base/'out')).extract_structure(data,route)
        poles = [r for r in records if r.category=='pole']
        self.assertEqual([(r.starting_distance,r.rail_key) for r in poles],[(100,0),(100,1)])
        self.xyz(poles[0],(0,0,0)); self.xyz(poles[1],(11.6,0,0))
        self.assertTrue(data.Blocks[4].RailPole[0].Exists)
        self.assertFalse(data.Blocks[6].RailPole[0].Exists)
        self.assertIsNot(data.Blocks[4].RailPole[0],data.Blocks[5].RailPole[0])

    def test_form_roof_edges(self):
        data, route = self.load(DEFINITIONS+TRACK)
        records = BVEExporter(str(self.base/'out')).extract_structure(data,route)
        edges = [r for r in records if r.category in ('form','roof')]
        self.assertEqual([(r.starting_distance,r.rail_key,Path(r.object_name).name) for r in edges],
                         [(100,0,'fr.csv'),(100,0,'rr.csv'),(100,1,'fl.csv'),(100,1,'rl.csv'),(125,0,'fl.csv'),(125,0,'rl.csv')])
        for r in edges:self.xyz(r,(4*r.rail_key,r.starting_distance-100,0))

    def test_freeobj_snapshot_and_json(self):
        data, route = self.load(DEFINITIONS+TRACK)
        exporter = BVEExporter(str(self.base/'out'))
        snap = exporter.extract(data,route)
        self.assertEqual(snap.structures,exporter.extract_structure(data,route))
        free = [r for r in snap.structures if r.category=='freeobj']
        self.assertEqual(len(free),1); self.xyz(free[0],(6,10,1))
        self.assertEqual(snap.free_objects[0].track_position,110)
        self.xyz(snap.free_objects[0],(6,10,1))
        exporter.save(snap)
        records = json.loads((self.base/'out'/'structures.json').read_text())
        self.assertEqual(len(records),15)
        self.assertTrue(all(set(r)=={'starting_distance','category','rail_key','object_name','x','y','z'} for r in records))

    def test_rail_end_restart_and_nondefault_block_length(self):
        text = 'With Options\n.BlockLength 20\n'+DEFINITIONS+'''0, .RailStart 1;4;0;0, .Wall 1;1;1, .Dike 0;1;1, .Pole 0;0;-1;40;1
20, .RailEnd 1;4;0
40, .RailStart 1;4;0;0
60, .WallEnd 1, .DikeEnd 0, .PoleEnd 0
80, .RailEnd 1;4;0
100, .Pitch 0
'''
        data, route = self.load(text)
        self.assertEqual(data.BlockInterval,20)
        rec = BVEExporter(str(self.base/'out')).extract_structure(data,route)
        self.assertEqual([r.starting_distance for r in rec if r.category=='wall'],[0,40])
        self.assertEqual([r.starting_distance for r in rec if r.category=='dike'],[0,20,40])
        self.assertEqual([r.starting_distance for r in rec if r.category=='pole'],[0,40])

    def test_curved_sloping_rail_anchors(self):
        data, route = self.load(DEFINITIONS+'''0, .Curve -500;0, .Pitch 20, .RailStart 1;4;1;0, .Wall 1;-1;1
25, .Rail 1;5;1;0
35, .FreeObj 1;1;2;1
50, .WallEnd 1, .RailEnd 1;5;1
75, .Curve 0;0, .Pitch 0
''')
        records = BVEExporter(str(self.base/'out')).extract_structure(data,route)
        for r in [r for r in records if r.category=='wall']:
            e = route.Tracks[1].Elements[int(r.starting_distance/25)]
            self.xyz(r,(e.WorldPosition.x,e.WorldPosition.z,e.WorldPosition.y))
        r = next(r for r in records if r.category=='freeobj')
        e = route.Tracks[1].Elements[1]
        components = [getattr(e.WorldPosition,k)+2*getattr(e.WorldSide,k)+getattr(e.WorldUp,k)+10*getattr(e.WorldDirection,k) for k in ('x','z','y')]
        self.xyz(r,components)

    def test_ground_freeobj_parse_only(self):
        # Ground mesh/basis is not implemented in the current parser. The
        # valid -1 command must load without indexing Rails[-1].
        data, route = self.load(DEFINITIONS+"0, .Pitch 0\n10, .FreeObj -1;1;2;1\n50, .Pitch 0\n")
        self.assertEqual(len(data.Blocks[0].GroundFreeObj),1)
        self.assertEqual(data.Blocks[0].GroundFreeObj[0].TrackPosition,10)
        snap = BVEExporter(str(self.base/'out')).extract(data,route)
        self.assertEqual(snap.free_objects,[])
        self.assertEqual(snap.structures,[])

    def test_gui_cui_structure_outputs(self):
        if os.name != 'nt' and not os.environ.get('DISPLAY'):
            self.skipTest('Use xvfb-run for native GUI comparison')
        from Program import Program
        import LoadingR
        from tkinter import messagebox
        from compare_exporter_outputs import EXPECTED, dxf_signature
        route = self.railway/'Route'/'route.csv'
        route.write_text(DEFINITIONS+TRACK)
        cui, gui = self.base/'cui', self.base/'gui'
        result = subprocess.run([sys.executable, str(Path(__file__).resolve().parents[1]/'main_cui.py'),
                                 str(route), '-o', str(cui)], capture_output=True,text=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        app = Program(); app.withdraw(); self.addCleanup(app.destroy)
        with patch.object(LoadingR,'askfile',return_value=str(route)), \
             patch.object(LoadingR,'askdirectory',return_value=str(gui)), \
             patch.object(messagebox,'showinfo'), patch.object(messagebox,'showerror'):
            app.file_open(); deadline = time.monotonic()+20
            while app.loading.busy:
                app.update(); time.sleep(.01)
                self.assertLess(time.monotonic(),deadline)
            self.assertIn('추출 성공',app.status['text'])
        self.assertEqual({p.name for p in gui.iterdir()},EXPECTED)
        self.assertEqual(len(json.loads((gui/'structures.json').read_text())),15)
        for name in EXPECTED:
            if name.endswith('.dxf'):
                self.assertEqual(dxf_signature(cui/name),dxf_signature(gui/name))
            else:
                self.assertEqual(comparable_bytes(cui/name),comparable_bytes(gui/name),name)

if __name__=='__main__':unittest.main(verbosity=2)
