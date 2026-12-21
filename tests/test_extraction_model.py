"""R2 extraction model and compatibility tests."""
import sys
import tempfile
import unittest
from output_compare import comparable_bytes
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from OpenBveApi.Math.Vectors.Vector3 import Vector3
from expor_module.exporter import BVEExporter
from expor_module.extractor import RouteDataExtractor
from expor_module.schemas import RouteExportData
from compare_exporter_outputs import dxf_signature, EXPECTED
from RouteLoader import RouteLoader


class CountedList(list):
    def __init__(self, items):
        super().__init__(items)
        self.iterations = 0

    def __iter__(self):
        self.iterations += 1
        return super().__iter__()


def sample():
    def element(sta, x):
        return NS(StartingTrackPosition=sta, WorldPosition=Vector3(x, 2, 3),
                  WorldDirection=Vector3(0, 0, 1), WorldUp=Vector3(0, 1, 0),
                  WorldSide=Vector3(1, 0, 0), Pitch=.012, CurveRadius=-500,
                  CurveCant=.03)
    elements = CountedList([element(100, 1), element(125, 2), element(0, 3)])
    route = NS(Tracks={0: NS(Elements=elements)}, Stations=[NS(Name='시험역')])
    def block(**kw):
        return NS(**dict(dict(Pitch=.01, Height=0, Station=-1, Forms=[],
                     Rails={0: NS(RailStarted=True)}, RailFreeObj={}, RailType=[],
                     RailWall={}), **kw))
    wall = NS(exists=True, object_type=1, direction=-1, left_objects={1:'wall.csv'}, right_objects={})
    blocks = CountedList([block(RailWall={0: wall}), block(), block(), block(),
                         block(RailWall={0:wall}, Station=0, Forms=[NS(primary_rail=0, secondary_rail=1,
                             roof_type=2, form_type=3)]), block(), block()])
    data = NS(FirstUsedBlock=4, BlockInterval=25, Blocks=blocks,
              Structure=NS(WallL={1:'wall.csv'}, RailObjects={}))
    return data, route


class ExtractionModel(unittest.TestCase):
    def test_single_pass_and_distinct_views(self):
        data, route = sample()
        with patch('expor_module.extractor.to_export_xyz', wraps=__import__('expor_module.helper', fromlist=['to_export_xyz']).to_export_xyz) as transform:
            calc = lambda **kw: Vector3(4, 5, 6)
            snapshot = RouteDataExtractor(route, data, world_position=calc).extract()
        self.assertIsInstance(snapshot, RouteExportData)
        self.assertEqual(route.Tracks[0].Elements.iterations, 1)
        self.assertEqual(data.Blocks.iterations, 1)
        self.assertEqual([r.starting_distance for r in snapshot.alignments], [100, 125])
        self.assertEqual([r.starting_distance for r in snapshot.blocks], [100, 125, 150])
        self.assertEqual(snapshot.alignments[0].pitch, .012)
        self.assertEqual(snapshot.blocks[0].pitch, .01)
        self.assertEqual(snapshot.stations[0].name, '시험역')
        self.assertEqual(snapshot.forms[0].secondary_rail, 1)
        # R3 excludes unparsed and padded stations from structure placement.
        self.assertEqual(snapshot.structures[0].starting_distance, 100)
        self.assertEqual(snapshot.structures[0].object_name, 'wall.csv')
        for elem in route.Tracks[0].Elements:
            self.assertEqual(sum(call.args[0] is elem.WorldPosition for call in transform.call_args_list), 1)

    def test_reextract_does_not_reuse_stale_positions(self):
        data, route = sample()
        extractor = RouteDataExtractor(route, data, world_position=lambda **kw: Vector3(4,5,6))
        before = extractor.extract()
        route.Tracks[0].Elements[0].WorldPosition.x = 99
        after = extractor.extract()
        self.assertEqual(before.alignments[0].x, 1)
        self.assertEqual(after.alignments[0].x, 99)
        self.assertEqual(after.blocks[0].x, 99)
        self.assertEqual(extractor.extract_alignment()[0].x, 99)

    def test_legacy_api_writes_only_txt(self):
        data, route = sample()
        with tempfile.TemporaryDirectory() as temp:
            exporter = BVEExporter(temp)
            # Legacy API must not run structure calculation (known R1 issue).
            exporter.export_route_data(route, data)
            self.assertEqual({p.name for p in Path(temp).iterdir()}, {n for n in EXPECTED if n.endswith('.txt')})
            self.assertEqual((Path(temp)/'form_info.txt').read_text(), '100,0,1,2,3\n')
            self.assertEqual((Path(temp)/'bve_stationcoordinates.txt').read_text(), '100,1,3,시험역\n')
            self.assertEqual(len(exporter.extract_alignment(route)), 2)

    def test_real_snapshot_resave_without_parser(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            railway = base/'Railway'
            (railway/'Object').mkdir(parents=True)
            (railway/'Route').mkdir()
            path = railway/'Route'/'test.csv'
            path.write_text('With Track\n0, .Pitch 0, .Curve 0;0\n25, .Pitch 10\n50, .Curve 500;0\n100, .Curve 0;0\n150, .Pitch 0\n')
            loader = RouteLoader(path)
            self.addCleanup(loader.close)
            ok, err = loader.load()
            self.assertTrue(ok, err)
            first = BVEExporter(str(base/'one'))
            second = BVEExporter(str(base/'two'))
            snapshot = first.extract(loader.current_route.route_data, loader.current_route)
            self.assertEqual(list((base/'one').iterdir()), [])
            loader.close()
            with patch.object(RouteDataExtractor, 'extract', side_effect=AssertionError('must not extract')):
                first.save(snapshot)
                second.save(snapshot)
            self.assertEqual({p.name for p in (base/'one').iterdir()}, EXPECTED)
            for name in EXPECTED:
                a, b = base/'one'/name, base/'two'/name
                if name.endswith('.dxf'):
                    self.assertEqual(dxf_signature(a), dxf_signature(b))
                else:
                    self.assertEqual(comparable_bytes(a), comparable_bytes(b))

    def test_facade_extract_once(self):
        with tempfile.TemporaryDirectory() as temp:
            exporter = BVEExporter(temp)
            snapshot = RouteExportData()
            with patch.object(exporter,'extract',return_value=snapshot) as extract, patch.object(exporter,'save') as save:
                self.assertTrue(exporter.extract_and_save(None,None))
                extract.assert_called_once_with(None,None)
                save.assert_called_once_with(snapshot)

if __name__ == '__main__':
    unittest.main(verbosity=2)
