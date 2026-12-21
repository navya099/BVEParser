"""Independent writer, selection and compatibility regression tests."""
import csv
import json
import subprocess
import sys
import tempfile
import unittest
from output_compare import comparable_bytes
from pathlib import Path
from unittest.mock import patch
from dataclasses import asdict

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from expor_module.schemas import AlignmentRecord, StructureRecord, BlockRecord, RouteExportData
from expor_module.exporter import BVEExporter
from expor_module.extractor import RouteDataExtractor
from expor_module.legacy_writer import write_legacy_files
from expor_module.writers import CSVWriter, JSONWriter, TXTWriter, DXFWriter, LandXMLWriter
from compare_exporter_outputs import EXPECTED, dxf_signature


def snapshot():
    def align(sta):
        return AlignmentRecord(sta, 0, sta, 0, 0, 1, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0)
    return RouteExportData(alignments=[align(0), align(25)],
        structures=[StructureRecord(0, 'wall', 0, '벽체.csv', 0, 0, 0)],
        blocks=[BlockRecord(0, 0, 0, 0, 0, 0, 0, 0, 0)])


class Writers(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.data = snapshot()

    def folder(self, name):
        p = self.base/name; p.mkdir(); return p

    def test_independent_writers_and_full_output(self):
        all_dir = self.folder('all')
        independent = self.folder('independent')
        before = asdict(self.data)
        with patch.object(RouteDataExtractor, 'extract', side_effect=AssertionError('unexpected extraction')):
            BVEExporter(str(all_dir)).save(self.data)
            for writer in (CSVWriter(), JSONWriter(), TXTWriter(), DXFWriter(), LandXMLWriter()):
                writer.write(self.data, independent)
        self.assertEqual(asdict(self.data), before)
        self.assertEqual({p.name for p in all_dir.iterdir()}, EXPECTED)
        self.assertEqual({p.name for p in independent.iterdir()}, EXPECTED)
        for name in EXPECTED:
            a,b = all_dir/name,independent/name
            if name.endswith('.dxf'):
                self.assertEqual(dxf_signature(a),dxf_signature(b))
            else:
                self.assertEqual(comparable_bytes(a),comparable_bytes(b))

    def test_selected_formats_and_alias(self):
        p = self.folder('selected')
        exporter = BVEExporter(str(p))
        exporter.save(self.data, formats=[' CSV ', 'json', 'csv', 'XML'])
        self.assertEqual({x.name for x in p.iterdir()}, {'alignment.csv','structures.json','alignment.xml'})
        exporter.save(self.data, formats='dxf')
        self.assertEqual({x.name for x in p.iterdir()}, {'alignment.csv','structures.json','alignment.xml','alignment.dxf'})
        exporter.save(self.data, formats=[])
        self.assertEqual(len(list(p.iterdir())),4)

    def test_invalid_format_no_partial_output(self):
        p = self.folder('invalid')
        exporter = BVEExporter(str(p))
        with self.assertRaises(ValueError):
            exporter.save(self.data, formats=['csv','pdf'])
        self.assertEqual(list(p.iterdir()),[])
        with self.assertRaises(ValueError):
            exporter.save(self.data, formats=[123])
        self.assertEqual(list(p.iterdir()),[])

    def test_csv_json_legacy_methods_and_unicode(self):
        p = self.folder('compat')
        exporter = BVEExporter(str(p))
        exporter._save_csv(self.data.alignments, 'custom.csv')
        exporter._save_json(self.data.structures, 'custom.json')
        with (p/'custom.csv').open(encoding='utf-8',newline='') as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(list(rows[0]), list(asdict(self.data.alignments[0])))
        self.assertEqual(json.loads((p/'custom.json').read_text(encoding='utf-8')), [asdict(self.data.structures[0])])
        self.assertIn('벽체.csv', (p/'custom.json').read_text(encoding='utf-8'))
        write_legacy_files(self.data,p)
        self.assertEqual(len(list(p.glob('*.txt'))),8)

    def test_empty_records_preserve_r3_semantics(self):
        p = self.folder('empty')
        BVEExporter(str(p)).save(RouteExportData(), formats=['csv','json','txt'])
        self.assertFalse((p/'alignment.csv').exists())
        self.assertEqual((p/'structures.json').read_text(), '[]')
        self.assertEqual(len(list(p.glob('*.txt'))),8)
        self.assertEqual((p/'bve_alignment.txt').read_text(encoding='utf-8'), '측점,X,Y,Z,Bearing,Radius,Cant,Pitch,height\n')

    def test_non_dxf_writer_import_without_ezdxf_or_parser(self):
        code = '''
import sys
from importlib.abc import MetaPathFinder
class Block(MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in ('ezdxf','Plugins','RouteManager2','tkinter'):
            raise ImportError(fullname)
sys.meta_path.insert(0, Block())
from expor_module.writers import CSVWriter, JSONWriter, TXTWriter, LandXMLWriter
from expor_module.schemas import RouteExportData
CSVWriter().write(RouteExportData(), sys.argv[1])
JSONWriter().write(RouteExportData(), sys.argv[1])
TXTWriter().write(RouteExportData(), sys.argv[1])
assert 'ezdxf' not in sys.modules
'''
        p = self.folder('headless')
        result = subprocess.run([sys.executable,'-c',code,str(p)], cwd=ROOT, capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertEqual(len(list(p.iterdir())),9)

    def test_extract_and_save_selection_and_failure_contract(self):
        p = self.folder('facade')
        exporter = BVEExporter(str(p))
        with patch.object(exporter,'extract',return_value=self.data) as extract:
            self.assertTrue(exporter.extract_and_save(None,None,formats='json'))
            extract.assert_called_once_with(None,None)
        self.assertEqual({x.name for x in p.iterdir()},{'structures.json'})
        with patch.object(exporter,'extract',return_value=self.data):
            self.assertFalse(exporter.extract_and_save(None,None,formats='bad'))
        self.assertEqual({x.name for x in p.iterdir()},{'structures.json'})

if __name__ == '__main__':
    unittest.main(verbosity=2)
