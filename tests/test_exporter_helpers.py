import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from OpenBveApi.Math.Vectors.Vector3 import Vector3
from expor_module.helper import (to_export_xyz, track_transformation,
                                 horizontal_direction, index_track_elements)
from expor_module.exporter import BVEExporter
from unittest.mock import patch

class Helpers(unittest.TestCase):
    def test_coordinate_order(self):
        v = Vector3(1, 2, 3)
        self.assertEqual(to_export_xyz(v), (1, 3, 2))
        self.assertEqual((v.x, v.y, v.z), (1, 2, 3))

    def test_track_basis(self):
        e = SimpleNamespace(WorldSide=Vector3(1,0,0), WorldUp=Vector3(0,1,0), WorldDirection=Vector3(0,0,1))
        t = track_transformation(e)
        self.assertIs(t.X, e.WorldSide)
        self.assertIs(t.Y, e.WorldUp)
        self.assertIs(t.Z, e.WorldDirection)

    def test_horizontal_direction(self):
        self.assertEqual(horizontal_direction(Vector3(3, 100, 4)), (0.6, 0.8))
        self.assertEqual(horizontal_direction(Vector3(0, 100, 0)), (0, 0))

    def test_first_match_station_index(self):
        a, b, padding = (SimpleNamespace(StartingTrackPosition=i) for i in (0, 25, 0))
        self.assertEqual(index_track_elements([a, b, padding]), {0:a, 25:b})
        self.assertIs(index_track_elements([a, b, padding])[0], a)

    def test_alignment_padding_and_structure_lookup(self):
        def element(s):
            return SimpleNamespace(StartingTrackPosition=s, WorldPosition=Vector3(1,2,3), WorldSide=Vector3(1,0,0), WorldUp=Vector3(0,1,0), WorldDirection=Vector3(0,0,1))
        a, b, pad = map(element, (0,25,0))
        route = SimpleNamespace(Tracks={0:SimpleNamespace(Elements=[a,b,pad])})
        # These pure extraction methods do not require an output directory.
        exporter = BVEExporter.__new__(BVEExporter)
        records = exporter.extract_alignment(route)
        self.assertEqual([r.starting_distance for r in records], [0,25])
        self.assertEqual((records[0].x,records[0].y,records[0].z), (1,3,2))
        wall = SimpleNamespace(exists=True,object_type=3)
        data = SimpleNamespace(BlockInterval=25, Blocks=[SimpleNamespace(RailWall={0:wall}),SimpleNamespace(RailWall={}),SimpleNamespace(RailWall={0:wall})], Structure=SimpleNamespace(WallL={3:'wall.csv'}))
        # The pre-existing wall geometry routine has a separate unresolved vector/basis issue.
        # Mock only that routine to exercise the optimized lookup, not the geometry.
        with patch('expor_module.exporter.calculate_world_position',return_value=Vector3(4,5,6)) as calc:
            structures = exporter.extract_structure(data,route)
        self.assertEqual(calc.call_count,1)
        self.assertEqual((structures[0].x,structures[0].y,structures[0].z),(4,6,5))
        self.assertEqual(structures[0].object_name,'wall.csv')

if __name__ == '__main__':
    unittest.main(verbosity=2)
