"""R6-1: cache lifetime and repeat extraction."""
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from expor_module.helper import is_empty_object
from expor_module.extractor import RouteDataExtractor
from RouteLoader import RouteLoader

class Stability(unittest.TestCase):
    def test_standalone_cache_opt_in(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'rail.csv';p.write_text('CreateMeshBuilder\n');cache={}
            self.assertTrue(is_empty_object(str(p),cache=cache))
            p.write_text('CreateMeshBuilder\nCube,1,1,1\n')
            self.assertTrue(is_empty_object(str(p),cache=cache))
            self.assertFalse(is_empty_object(str(p)))

    def test_extraction_reloads_modified_rail_object(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'Railway'; (p/'Route').mkdir(parents=True); (p/'Object').mkdir()
            obj=p/'Object'/'rail.csv'; obj.write_text('CreateMeshBuilder\n')
            route=p/'Route'/'test.csv';route.write_text('With Structure\n.Rail(1) rail.csv\nWith Track\n0, .RailType 0;1\n100, .Pitch 0\n')
            loader=RouteLoader(route);self.addCleanup(loader.close)
            ok,error=loader.load();self.assertTrue(ok,error)
            extractor=RouteDataExtractor(loader.current_route,loader.current_route.route_data)
            before=extractor.extract();self.assertTrue(before.rails)
            self.assertEqual({r.drawn for r in before.rails},{0})
            obj.write_text('CreateMeshBuilder\nCube,1,1,1\n')
            after=extractor.extract();self.assertEqual({r.drawn for r in after.rails},{1})
            self.assertEqual({r.drawn for r in before.rails},{0})
            self.assertEqual({r.drawn for r in extractor.extract_legacy().rails},{1})

if __name__=='__main__':unittest.main(verbosity=2)
