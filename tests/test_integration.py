"""Real parser/exporter integration. Run from project root.
python tests/test_integration.py (CUI only when no display)
xvfb-run -a python tests/test_integration.py (Linux GUI + CUI)
"""
import csv
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from output_compare import comparable_bytes
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FILES = {'alignment.csv', 'alignment.dxf', 'alignment.xml', 'structures.json',
         'bve_alignment.txt', 'bve_coordinates.txt', 'bve_freeobjcoordinates.txt',
         'bve_stationcoordinates.txt', 'curve_info.txt', 'form_info.txt', 'pitch_info.txt', 'rail_info.txt'}

class Integration(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        railway = self.base / 'Railway'
        (railway / 'Object').mkdir(parents=True)
        (railway / 'Route').mkdir()
        self.route = railway / 'Route' / '시험.csv'
        self.route.write_text('With Track\n0, .Pitch 0, .Curve 0;0\n25, .Pitch 10\n50, .Curve 500;0\n100, .Curve 0;0\n150, .Pitch 0\n', encoding='ascii')
        self.out = self.base / 'CUI 결과'

    def cui(self, *args):
        # Force an error if any GUI module is imported (even if Tk is installed).
        script = '''import sys, importlib.abc
class NoTk(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == 'tkinter' or fullname.startswith('tkinter.') or fullname == '_tkinter':
            raise ImportError('Tk forbidden in CUI')
sys.meta_path.insert(0, NoTk())
import main_cui
raise SystemExit(main_cui.main(sys.argv[1:]))'''
        return subprocess.run([sys.executable, '-c', script, *map(str,args)], cwd=ROOT,
                              capture_output=True, text=True, timeout=30)

    def check_outputs(self, out):
        import ezdxf
        self.assertEqual({p.name for p in out.iterdir()}, FILES)
        with (out / 'alignment.csv').open(encoding='utf-8') as f:
            records = list(csv.DictReader(f))
        self.assertGreater(len(records), 5)
        self.assertEqual(float(records[0]['starting_distance']), 0)
        self.assertTrue(any(float(r['radius']) == 500 for r in records))
        self.assertTrue(any(float(r['pitch']) != 0 for r in records))
        self.assertIsInstance(json.loads((out / 'structures.json').read_text()), list)
        self.assertTrue(ET.parse(out / 'alignment.xml').getroot().tag.endswith('LandXML'))
        doc = ezdxf.readfile(out / 'alignment.dxf')
        self.assertEqual(len(doc.modelspace().query('LWPOLYLINE')), 1)
        self.assertEqual(len(doc.modelspace().query('POLYLINE')), 1)
        return doc

    def test_cui_export_without_tk(self):
        result = self.cui(self.route, '-o', self.out)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.check_outputs(self.out)

    def test_rw_export(self):
        rw = self.route.with_suffix('.rw')
        rw.write_text('[Railway]\n; standalone comment\n0@Pitch 0\n25@Pitch 10\n50@Curve 500;0\n100@Curve 0;0\n150@Pitch 0\n', encoding='ascii')
        result = self.cui(rw, '-o', self.out)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.check_outputs(self.out)

    def test_cui_load_only_and_invalid(self):
        self.assertEqual(self.cui(self.route, '--load-only').returncode, 0)
        self.assertEqual(self.cui(self.base/'missing.csv', '--load-only').returncode, 1)
        obj = self.base/'object.csv'; obj.write_text('CreateMeshBuilder\n')
        self.assertEqual(self.cui(obj, '--load-only').returncode, 1)
        self.assertFalse(self.out.exists())

    def test_plugin_exception_and_interrupt_cleanup(self):
        from RouteLoader import RouteLoader
        from Plugins.RouteCsvRw.CsvRwRouteParser import Parser
        for error in (RuntimeError('parser failure'), KeyboardInterrupt()):
            loader = RouteLoader(self.route)
            with patch.object(Parser, 'parse_route', side_effect=error):
                if isinstance(error, KeyboardInterrupt):
                    with self.assertRaises(KeyboardInterrupt): loader.load()
                else:
                    ok, message = loader.load(); self.assertFalse(ok); self.assertIn('parser failure', message)
            self.assertFalse(loader.plugin.IsLoading)
            loader.close()

    def test_gui_repeat_and_compare(self):
        if os.name != 'nt' and not os.environ.get('DISPLAY'):
            self.skipTest('No display; use xvfb-run')
        from Program import Program
        import LoadingR
        from tkinter import messagebox
        self.assertEqual(self.cui(self.route, '-o', self.out).returncode, 0)
        app = Program(); app.withdraw()
        self.addCleanup(app.destroy)
        def exercise(route, output, expected):
            with patch.object(LoadingR, 'askfile', return_value=route), \
                 patch.object(LoadingR, 'askdirectory', return_value=output), \
                 patch.object(messagebox, 'showinfo'), patch.object(messagebox, 'showerror'):
                app.file_open()
                deadline = time.monotonic() + 20
                while app.loading.busy:
                    app.update(); time.sleep(.01)
                    self.assertLess(time.monotonic(), deadline, 'GUI timed out')
                self.assertEqual(str(app.new_task_button['state']), 'normal')
                self.assertIn(expected, app.status['text'])
        exercise('', '', '파일 선택 취소')
        exercise(str(self.route), '', '저장 취소')
        exercise(str(self.base/'missing.csv'), '', '루트 로딩 실패')
        for i in range(2):
            out = self.base/f'GUI 결과 {i}'
            exercise(str(self.route), str(out), '추출 성공')
            a = self.check_outputs(self.out); b = self.check_outputs(out)
            for name in FILES - {'alignment.dxf'}:
                self.assertEqual(comparable_bytes(self.out/name), comparable_bytes(out/name), name)
            # DXF headers contain timestamps and unique IDs, compare model geometry.
            def geometry(doc):
                m = doc.modelspace()
                return ([list(e.get_points()) for e in m.query('LWPOLYLINE')],
                        [[tuple(v.dxf.location) for v in e.vertices] for e in m.query('POLYLINE')],
                        [(e.dxf.text, tuple(e.dxf.insert)) for e in m.query('TEXT')])
            self.assertEqual(geometry(a), geometry(b))

if __name__ == '__main__':
    unittest.main(verbosity=2)
