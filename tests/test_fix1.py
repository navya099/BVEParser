"""R6-C-FIX1: real route parser, reference paths and independent Fog records."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from RouteLoader import RouteLoader
from OpenBveApi.System.Path import Path as BVEPath
from OpenBveApi.Colors.Color24 import Color24
from expor_module.exporter import BVEExporter

class Fix1(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)/'railway';self.route=self.root/'route';self.obj=self.root/'object'
        self.route.mkdir(parents=True);self.obj.mkdir()
    def load(self,text,ok=True,extension='csv'):
        p=self.route/('root.'+extension);p.write_text(text,encoding='utf-8')
        l=RouteLoader(p);self.addCleanup(l.close)
        result,error=l.load();self.assertEqual(result,ok,error)
        if not ok:
            self.assertFalse(l.plugin.IsLoading)
            self.assertFalse(l.export(self.root/'output')[0])
        return l,error
    def test_fog_independent_blocks_and_reset(self):
        l,_=self.load('With Track\n0,.Pitch 0\n25,.Fog 125;225;255;255;255\n50,.Fog 100;200;5;6;7\n75,.Fog 0;0;128;128;128\n100,.Pitch 0\n')
        blocks=l.current_route.route_data.Blocks
        self.assertEqual(blocks[0].Fog.color,Color24(128,128,128))
        a,b,c=[blocks[i].Fog for i in (1,2,3)]
        self.assertEqual((a.start,a.end,a.track_position,a.color),(125,225,25,Color24(255,255,255)))
        self.assertEqual((b.start,b.end,b.track_position,b.color),(100,200,50,Color24(5,6,7)))
        self.assertEqual((c.start,c.end),(l.current_route.NoFogStart,l.current_route.NoFogEnd))
        self.assertIsNot(a,b);self.assertIsNot(b,c)
        self.assertTrue(all(blocks[i].FogDefined for i in (1,2,3)))
        self.assertFalse(blocks[4].FogDefined)
    def test_fog_same_block_last_definition_and_rgb_clamp(self):
        l,_=self.load('With Track\n0,.Fog 1;2;1;2;3\n25,.Fog 10;20;1;2;3\n30,.Fog 15;25;-1;300;44\n100,.Pitch 0\n')
        a=l.current_route.route_data.Blocks[1].Fog
        self.assertEqual((a.start,a.end,a.track_position,a.color),(15,25,30,Color24(0,255,44)))
    def test_nested_include_case_separator_offset_and_repeat(self):
        sub=self.route/'하위';sub.mkdir();(sub/'Child.TXT').write_text('$Include(../공통.txt)\n',encoding='utf-16')
        (self.route/'공통.txt').write_text('0,.Fog 10;20;1;2;3\n25,.Pitch 10\n',encoding='utf-8-sig')
        l,_=self.load('With Track\n$Include(하위\\child.txt:25)\n$Include(하위/CHILD.txt:100)\n150,.Pitch 0\n')
        blocks=l.current_route.route_data.Blocks
        self.assertEqual([b.Fog.track_position for b in blocks if b.FogDefined],[25,100])
    def test_missing_include_is_skipped_and_reported(self):
        l,_=self.load('With Track\n$Include(없는\\file.txt)\n100,.Pitch 5\n150,.Pitch 0\n')
        self.assertEqual(l.current_route.route_data.Blocks[4].Pitch,0.005)
        self.assertEqual(l.warnings,['없는\\file.txt (root.csv 2행)'])
    def test_nested_include_is_relative_to_main_route(self):
        sub=self.route/'본선';sub.mkdir()
        (sub/'본선.txt').write_text('$Include(본선\\구배.txt)\n',encoding='utf-8')
        (sub/'구배.txt').write_text('100,.Pitch 5\n',encoding='utf-8')
        l,_=self.load('With Track\n$Include(본선\\본선.txt)\n150,.Pitch 0\n')
        self.assertEqual(l.current_route.route_data.Blocks[4].Pitch,0.005);self.assertEqual(l.warnings,[])
    def test_cyclic_include_fails(self):
        (self.route/'child.txt').write_text('$Include(root.csv)\n',encoding='utf-8')
        _,err=self.load('With Track\n$Include(child.txt)\n100,.Pitch 0\n',False)
        self.assertIn('Cyclic $Include',err)
    def test_object_reference_with_lowercase_root(self):
        sub=self.obj/'철도';sub.mkdir();obj=sub/'Marker.CSV';obj.write_text('CreateMeshBuilder\nCube,1,1,1\n',encoding='utf-8')
        l,_=self.load('With Structure\n.FreeObj(1) 철도\\marker.csv\nWith Track\n0,.FreeObj 0;1;2;1\n100,.Pitch 0\n')
        snap=BVEExporter(str(self.root)).extract(l.current_route.route_data,l.current_route)
        self.assertEqual([Path(x.object_name).resolve() for x in snap.structures],[obj.resolve()])
    def test_exact_match_ambiguity_and_no_stale_cache(self):
        p=self.obj/'Foo.csv';p.write_text('a');self.assertEqual(Path(BVEPath.resolve_reference(self.obj,'foo.csv')).resolve(),p.resolve())
        if os.name!='nt':
            q=self.obj/'FOO.csv';q.write_text('b');self.assertEqual(BVEPath.resolve_reference(self.obj,'Foo.csv'),str(p))
            with self.assertRaisesRegex(OSError,'Ambiguous'):BVEPath.resolve_reference(self.obj,'foo.csv')
            q.unlink()
        p.unlink();self.assertFalse(Path(BVEPath.resolve_reference(self.obj,'foo.csv')).exists())
        self.assertTrue(BVEPath.is_absolute_path('/test'));self.assertFalse(BVEPath.is_absolute_path('ab\\test'))
    def test_directory_is_not_include_file(self):
        (self.route/'child').mkdir();l,_=self.load('With Track\n$Include(child)\n100,.Pitch 0\n')
        self.assertEqual(len(l.warnings),1)
if __name__=='__main__':unittest.main(verbosity=2)
