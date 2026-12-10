"""R5 DXF coordinate, option and actual parser/GUI regression tests."""
import copy
import os
import subprocess
import sys
import tempfile
import time
import unittest
from output_compare import comparable_bytes
from pathlib import Path
from unittest.mock import patch
import ezdxf
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from expor_module.schemas import (AlignmentRecord, BlockRecord, RailRecord, RouteExportData,
                                  StationRecord, StructureRecord)
from expor_module.dxf_detail import DXFDetailManager, DXFDetailOptions, rail_segments
from expor_module.dxf_exporter import DXFManger, DXFManager
from expor_module.exporter import BVEExporter
from expor_module.writers import DXFDetailWriter, DEFAULT_FORMATS
from RouteLoader import RouteLoader
from compare_exporter_outputs import EXPECTED, dxf_signature
from test_structures_r3 import DEFINITIONS, TRACK

EXTRA = {'alignment_detail.dxf','profile.dxf'}

def snapshot():
    stations = (100,120,140,160,180,200,220,240)
    a = [AlignmentRecord(s, 10,s-100,3+i,0,1,0,1,0,0,0,0,1,0,0,0) for i,s in enumerate(stations)]
    b = [BlockRecord(r.starting_distance,r.x,r.y,r.z,0,0,0,0,2) for r in a]
    rail = [RailRecord(s,1,14,s-100,3+i,v,d) for i,(s,v,d) in enumerate(zip(stations,(1,1,0,0,1,1,1,0),(1,1,1,1,0,1,1,1))) ]
    return RouteExportData(alignments=a,blocks=b,rails=rail,stations=[StationRecord(120,10,20,'시험역')],
                           structures=[StructureRecord(120,cat,1,'a\\'+cat+'.csv',14,20,4) for cat in DXFDetailManager.CATEGORIES])

def entities(doc, layer, kind=None):
    return [e for e in doc.modelspace() if e.dxf.layer==layer and (kind is None or e.dxftype()==kind)]

def signature(doc):
    result=[]
    for e in doc.modelspace():
        k=e.dxftype(); props=[]
        if k=='LWPOLYLINE': props=[list(e.get_points('xyseb')),e.dxf.const_width]
        elif k=='POLYLINE': props=[[tuple(v.dxf.location) for v in e.vertices]]
        elif k=='POINT': props=[tuple(e.dxf.location)]
        elif k=='CIRCLE': props=[tuple(e.dxf.center),e.dxf.radius]
        elif k=='TEXT': props=[e.dxf.text,tuple(e.dxf.insert),e.dxf.height]
        elif k=='LINE': props=[tuple(e.dxf.start),tuple(e.dxf.end)]
        result.append((k,e.dxf.layer,props))
    return result

class R5(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.base=Path(tmp.name)
        self.s=snapshot()

    def test_plan_dimensions_and_layer_registration(self):
        doc=DXFDetailManager().create_plan(self.s)
        self.assertEqual(doc.units,6)
        p=entities(doc,'PLAN_2D','LWPOLYLINE')[0]
        self.assertEqual(list(p.get_points('xy')),[(r.x,r.y) for r in self.s.alignments])
        self.assertTrue(all(a==b==bulge==0 for a,b,bulge in p.get_points('seb')))
        self.assertEqual([tuple(v.dxf.location) for v in entities(doc,'PLAN_3D','POLYLINE')[0].vertices],[(r.x,r.y,r.z) for r in self.s.alignments])
        self.assertTrue(all(e.dxf.layer in doc.layers for e in doc.modelspace()))
        self.assertFalse(doc.audit().errors)

    def test_profile_absolute_station_elevation_and_ground(self):
        doc=DXFDetailManager().create_profile(self.s)
        self.assertEqual(list(entities(doc,'PROFILE')[0].get_points('xy')),[(r.starting_distance,r.z) for r in self.s.alignments])
        self.assertEqual(list(entities(doc,'GROUND_REFERENCE')[0].get_points('xy')),[(r.starting_distance,r.z-r.height) for r in self.s.blocks])
        self.assertEqual(tuple(entities(doc,'PROFILE_STATION','CIRCLE')[0].dxf.center),(120,4,0))
        self.assertTrue(entities(doc,'PROFILE_GRID','LINE'))
        self.assertFalse(doc.audit().errors)

    def test_rail_end_restart_empty_and_missing(self):
        parts=list(rail_segments(self.s))
        self.assertEqual([(k,t,[p[1]+100 for p in pts]) for k,t,pts in parts],[(1,'DRAWN',[100,120,140]),(1,'EMPTY',[180,200]),(1,'DRAWN',[200,220,240])])
        self.s.rails=[r for r in self.s.rails if r.starting_distance!=120]
        self.assertEqual(list(rail_segments(self.s))[0][2],[(14,0,3)])
        doc=DXFDetailManager().create_plan(self.s)
        self.assertTrue(entities(doc,'RAIL_1_EMPTY_3D','POLYLINE'))

    def test_structure_anchors_and_station_label(self):
        doc=DXFDetailManager().create_plan(self.s)
        for r in self.s.structures:
            layer='OBJECT_'+r.category.upper()
            self.assertEqual(tuple(entities(doc,layer,'POINT')[0].dxf.location),(r.x,r.y,r.z))
            self.assertEqual(entities(doc,layer+'_TEXT','TEXT')[0].dxf.text,'R1 '+r.category+'.csv')
        self.assertEqual(entities(doc,'STATION_TEXT','TEXT')[0].dxf.text,'시험역')
        self.assertEqual(tuple(entities(doc,'STATION','CIRCLE')[0].dxf.center),(10,20,0))

    def test_selection_options_no_mutation_empty_repeat(self):
        original=copy.deepcopy(self.s)
        BVEExporter(str(self.base)).save(self.s,formats=['dxf_detail'])
        self.assertEqual({p.name for p in self.base.iterdir()},EXTRA)
        self.assertEqual(original,self.s)
        opt=DXFDetailOptions(profile=False,plan_3d=False,rails=False,stations=False,structures=False,labels=False)
        d=self.base/'custom';d.mkdir();DXFDetailWriter(opt).write(self.s,d)
        self.assertEqual({p.name for p in d.iterdir()},{'alignment_detail.dxf'})
        self.assertEqual([e.dxf.layer for e in ezdxf.readfile(d/'alignment_detail.dxf').modelspace()],['PLAN_2D'])
        for value in (0,-1,float('nan'),float('inf')):
            with self.assertRaises(ValueError): DXFDetailOptions(text_height=value)
        m=DXFDetailManager();self.assertEqual(signature(m.create_plan(self.s)),signature(m.create_plan(self.s)))
        self.assertEqual(len(m.create_profile(RouteExportData()).modelspace()),0)
        self.assertIs(DXFManger,DXFManager)
        legacy=DXFManger();legacy.create_dxf(self.s.alignments,str(d),'a.dxf');legacy.create_dxf(self.s.alignments,str(d),'b.dxf')
        self.assertEqual(dxf_signature(d/'a.dxf'),dxf_signature(d/'b.dxf'))

    def real_fixture(self):
        p=self.base/'Railway'; (p/'Route').mkdir(parents=True); (p/'Object').mkdir()
        for name in ('wl','wr','dl','dr','fl','fr','rl','rr','pole','multi','free'):
            (p/'Object'/f'{name}.csv').write_text('CreateMeshBuilder\nCube,1,1,1\n')
        route=p/'Route'/'route.csv'; route.write_text(DEFINITIONS+TRACK.replace('100, .RailStart','100, .Sta TestStation, .RailStart').replace('200, .Pitch 0','200, .Pitch 20\n225, .RailStart 1;5;0;0\n250, .RailEnd 1;5;0\n275, .Pitch 0'))
        return route

    def test_actual_parser_and_cui_dxf(self):
        route=self.real_fixture();out=self.base/'out';
        result=subprocess.run([sys.executable,'main_cui.py',str(route),'-o',str(out),'--dxf-detail'],cwd=ROOT,capture_output=True,text=True,timeout=60)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertEqual({p.name for p in out.iterdir()},EXPECTED|EXTRA)
        loader=RouteLoader(route);self.addCleanup(loader.close);ok,error=loader.load();self.assertTrue(ok,error)
        s=BVEExporter(str(self.base/'tmp')).extract(loader.current_route.route_data,loader.current_route)
        plan=ezdxf.readfile(out/'alignment_detail.dxf');profile=ezdxf.readfile(out/'profile.dxf')
        self.assertEqual(signature(plan),signature(DXFDetailManager().create_plan(s)))
        self.assertEqual(signature(profile),signature(DXFDetailManager().create_profile(s)))
        self.assertTrue(s.stations);self.assertTrue(entities(plan,'STATION','CIRCLE'))
        self.assertEqual(len(entities(plan,'RAIL_1_DRAWN_3D','POLYLINE')),2)
        self.assertTrue(all(entities(plan,'OBJECT_'+cat.upper(),'POINT') for cat in DXFDetailManager.CATEGORIES))
        self.assertFalse(plan.audit().errors);self.assertFalse(profile.audit().errors)

    def test_gui_opt_in_matches_cui(self):
        if os.name!='nt' and not os.environ.get('DISPLAY'): self.skipTest('use xvfb-run')
        route=self.real_fixture();cui=self.base/'cui';gui=self.base/'gui'
        result=subprocess.run([sys.executable,'main_cui.py',str(route),'-o',str(cui),'--dxf-detail'],cwd=ROOT,capture_output=True,text=True,timeout=60)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        from Program import Program
        import LoadingR
        from tkinter import messagebox
        app=Program();app.withdraw();self.addCleanup(app.destroy);app.dxf_detail.set(True)
        with patch.object(LoadingR,'askfile',return_value=str(route)),patch.object(LoadingR,'askdirectory',return_value=str(gui)),patch.object(messagebox,'showinfo'),patch.object(messagebox,'showerror'):
            app.file_open();deadline=time.monotonic()+30
            while app.loading.busy:
                app.update();time.sleep(.01);self.assertLess(time.monotonic(),deadline)
        self.assertIn('추출 성공',app.status['text'])
        self.assertEqual({p.name for p in gui.iterdir()},EXPECTED|EXTRA)
        for name in EXPECTED|EXTRA:
            if name.endswith('.dxf'):
                self.assertEqual(signature(ezdxf.readfile(gui/name)),signature(ezdxf.readfile(cui/name)),name)
            else:self.assertEqual(comparable_bytes(gui/name),comparable_bytes(cui/name),name)

if __name__=='__main__':unittest.main(verbosity=2)
