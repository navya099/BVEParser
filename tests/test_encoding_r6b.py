"""R6-B: strict decoding, real CSV/RW, mixed includes and GUI/CUI."""
import codecs
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from OpenBveApi.System.TextEncoding import TextEncoding as T
from RouteLoader import RouteLoader
from Plugins.RouteCsvRw.Plugin import Plugin
from expor_module.helper import is_empty_object
from output_compare import comparable_bytes
from test_dxf_r5 import signature, EXPECTED, EXTRA
import ezdxf


def source(name, rw=False):
    if rw:
        return f'[Railway]\n0@Station {name}\n25@Pitch 10\n50@Curve 500;0\n100@Pitch 0\n'
    return f'With Track\n0, .Sta {name}\n25, .Pitch 10\n50, .Curve 500;0\n100, .Pitch 0\n'


class R6B(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.railway = self.base / 'Railway'
        (self.railway / 'Object').mkdir(parents=True)
        self.route_dir = self.railway / 'Route'; self.route_dir.mkdir()

    def load(self, path, encoding=None):
        loader = RouteLoader(path, encoding=encoding)
        self.addCleanup(loader.close)
        ok, err = loader.load()
        self.assertTrue(ok, err)
        return loader

    def compare(self, a, b):
        self.assertEqual({p.name for p in a.iterdir()}, EXPECTED|EXTRA)
        self.assertEqual({p.name for p in b.iterdir()}, EXPECTED|EXTRA)
        for name in EXPECTED|EXTRA:
            if name.endswith('.dxf'):
                self.assertEqual(signature(ezdxf.readfile(a/name)), signature(ezdxf.readfile(b/name)), name)
            else:
                self.assertEqual(comparable_bytes(a/name), comparable_bytes(b/name), name)

    def test_bom_priority_and_no_bom_unicode(self):
        text = source('서울역')
        for bom, codec, expected, enum in (
            (codecs.BOM_UTF8,'utf-8','utf-8-sig','UTF8'),
            (codecs.BOM_UTF16_LE,'utf-16-le','utf-16','UTF16_LE'),
            (codecs.BOM_UTF16_BE,'utf-16-be','utf-16','UTF16_BE'),
            (codecs.BOM_UTF32_LE,'utf-32-le','utf-32','UTF32_LE'),
            (codecs.BOM_UTF32_BE,'utf-32-be','utf-32','UTF32_BE')):
            with self.subTest(codec=codec):
                raw = bom + text.encode(codec)
                self.assertEqual(T.get_encoding_from_bytes(raw).name, enum)
                self.assertEqual(T.resolve_encoding(raw), expected)
                self.assertEqual(raw.decode(expected),text)
        for codec in ('utf-16-le','utf-16-be','utf-32-le','utf-32-be'):
            self.assertEqual(T.resolve_encoding(text.encode(codec)),codec)

    def test_codec_enum_mapping_and_detector_aliases(self):
        for enum in (T.Encoding.WIN1252, T.Encoding.WIN1251,T.Encoding.UTF32_LE,T.Encoding.MAC_CYRILLIC,T.Encoding.IBM855,T.Encoding.EUC_KR,T.Encoding.SHIFT_JIS):
            codecs.lookup(T.convert_to_system_encoding(enum))
        for detected,expected,text,codec in [('Windows-1252','cp1252','Café','cp1252'),('SHIFT_JIS','cp932','東京駅','cp932'),('EUC-KR','cp949','서울역','cp949')]:
            with patch('OpenBveApi.System.TextEncoding.chardet.detect',return_value={'encoding':detected,'confidence':.99}):
                self.assertEqual(T.resolve_encoding(text.encode(codec)),expected)

    def test_real_csv_rw_encoding_matrix(self):
        cases = [('ascii','Station A'),('utf-8','서울역'),('utf-8-sig','서울역'),('utf-16','서울역'),('utf-16-be','서울역'),('utf-32','서울역'),('cp949','똠방각하'),('euc_kr','서울역'),('cp932','髙﨑駅'),('shift_jis','東京駅')]
        for rw in (False, True):
            for codec,name in cases:
                with self.subTest(rw=rw,codec=codec):
                    p=self.route_dir/('route.rw' if rw else 'route.csv');p.write_bytes(source(name,rw).encode(codec))
                    l=self.load(p)
                    self.assertEqual([s.Name for s in l.current_route.Stations],[name])
                    l.close()

    def test_one_detector_call_and_object_rejection(self):
        p=self.route_dir/'r.csv';p.write_bytes(source('東京駅').encode('cp932'))
        from OpenBveApi.System import TextEncoding as module
        with patch.object(module.chardet,'detect',wraps=module.chardet.detect) as spy:
            l=self.load(p);self.assertEqual(spy.call_count,1);l.close()
        p.write_bytes('CreateMeshBuilder\nCube,1,1,1\n'.encode('utf-16'))
        self.assertFalse(Plugin().CanLoadRoute(str(p)))

    def test_nested_mixed_include_and_path(self):
        p=self.route_dir/'root.csv';sub=self.route_dir/'하위';sub.mkdir()
        p.write_bytes('With Track\n$Include(하위/child.csv)\n'.encode('utf-8-sig'))
        (sub/'child.csv').write_bytes('$Include(역.csv)\n'.encode('utf-16'))
        (sub/'역.csv').write_bytes(source('東京駅').replace('With Track\n','').encode('cp932'))
        l=self.load(p);self.assertEqual([s.Name for s in l.current_route.Stations],['東京駅']);l.close()

    def test_explicit_codec_and_strict_failure(self):
        p=self.route_dir/'route.csv';p.write_bytes(source('東京駅').encode('shift_jis'))
        l=self.load(p,'shift_jis');self.assertEqual(l.encoding,'shift_jis');l.close()
        for data,codec in [(b'\xef\xbb\xbf\xff','utf-8'),(source('서울역').encode('cp949'),'utf-8'),(source('서울역').encode('utf-16'),'cp949'),(source('서울역').encode('utf-8'),'not-a-codec')]:
            p.write_bytes(data);l=RouteLoader(p,encoding=codec);ok,msg=l.load();self.assertFalse(ok);self.assertIn(str(p),msg);self.assertFalse(l.plugin.IsLoading);l.close()
        p.write_bytes(source('서울역').encode('cp949'))
        result=subprocess.run([sys.executable,'main_cui.py',str(p),'--load-only','--encoding','utf-8'],cwd=ROOT,capture_output=True,text=True,timeout=30)
        self.assertEqual(result.returncode,1)

    def test_utf16_rail_object_geometry(self):
        p=self.railway/'Object'/'레일.csv'
        p.write_bytes('CreateMeshBuilder\nCube,1,1,1\n'.encode('utf-16'));self.assertFalse(is_empty_object(str(p)))
        p.write_bytes('CreateMeshBuilder\n; 빈 오브젝트\n'.encode('utf-16'));self.assertTrue(is_empty_object(str(p)))
        p.write_bytes(b'\xff\xfe\x00');self.assertFalse(is_empty_object(str(p)))

    def test_non_ascii_object_paths(self):
        from expor_module.exporter import BVEExporter
        for codec,name in [('cp949','철도표지'),('cp932','東京標識')]:
            with self.subTest(codec=codec):
                obj=self.railway/'Object'/f'{name}.csv'
                obj.write_bytes('CreateMeshBuilder\nCube,1,1,1\n'.encode('utf-16'))
                p=self.route_dir/'r.csv'
                p.write_bytes(f'With Structure\n.FreeObj(1) {name}.csv\nWith Track\n0, .FreeObj 0;1;2;1\n100, .Pitch 0\n'.encode(codec))
                l=self.load(p)
                snapshot=BVEExporter(str(self.base)).extract(l.current_route.route_data,l.current_route)
                self.assertEqual([Path(x.object_name) for x in snapshot.structures],[obj])
                l.close()

    def test_utf8_vs_legacy_outputs(self):
        # Same path and same decoded content: compare all 14 outputs.
        for codec,name in [('cp949','똠방각하'),('cp932','髙﨑駅'),('utf-16','서울역')]:
            p=self.route_dir/'r.csv';a=self.base/(codec+'-utf8');b=self.base/(codec+'-legacy')
            for enc,out in [('utf-8',a),(codec,b)]:
                p.write_bytes(source(name).encode(enc));l=self.load(p);self.assertEqual(l.export(out,dxf_detail=True),(True,None));l.close()
            self.compare(a,b)

    def test_gui_and_cui_explicit_encoding(self):
        if os.name!='nt' and not os.environ.get('DISPLAY'):
            self.skipTest('No display; use xvfb-run')
        from Program import Program
        import LoadingR
        from tkinter import messagebox
        p=self.route_dir/'시험.rw';p.write_bytes(source('東京駅',True).encode('cp932'))
        a=self.base/'cui';b=self.base/'gui'
        run=subprocess.run([sys.executable,'main_cui.py',str(p),'-o',str(a),'--encoding','cp932','--dxf-detail'],cwd=ROOT,capture_output=True,text=True,timeout=30)
        self.assertEqual(run.returncode,0,run.stdout+run.stderr)
        app=Program();app.withdraw();self.addCleanup(app.destroy)
        app.encoding.set('cp932');app.dxf_detail.set(True)
        with patch.object(LoadingR,'askfile',return_value=str(p)),patch.object(LoadingR,'askdirectory',return_value=str(b)),patch.object(messagebox,'showinfo'),patch.object(messagebox,'showerror'):
            app.file_open();deadline=time.monotonic()+20
            while app.loading.busy:
                app.update();time.sleep(.01);self.assertLess(time.monotonic(),deadline)
            self.assertIn('추출 성공',app.status['text'])
        self.compare(a,b)

    def test_legacy_rw_station_optional_fields(self):
        # RW Station (not CSV Sta) may omit arrival/departure; system is arg 5.
        p=self.route_dir/'legacy.rw'
        p.write_bytes('[Railway]\n0@Station 서울역\n25@Pitch 0\n100@Pitch 0\n'.encode('cp949'))
        l=self.load(p);s=l.current_route.Stations[0];self.assertEqual(s.Name,'서울역');self.assertEqual(s.ArrivalTime,-1);self.assertEqual(s.DepartureTime,-1);l.close()

if __name__=='__main__': unittest.main(verbosity=2)
