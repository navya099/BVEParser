"""R6-C behavior regression tests, independent of machine-dependent speed."""
import copy, gc, sys, tempfile, unittest, weakref
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import ezdxf
from OpenBveApi.Math.Vectors.Vector2 import Vector2
from OpenBveApi.Routes.TrackElement import TrackElement
from Plugins.RouteCsvRw.RouteData import RouteData, clone_track_state, clone_rail_offset
from Plugins.RouteCsvRw.Plugin import Plugin
from RouteLoader import RouteLoader
from expor_module.dxf_bulk import add_lwpolyline_bulk
from benchmark_r6c import make_route
from test_dxf_r5 import signature, EXPECTED, EXTRA
from output_compare import comparable_bytes

class R6C(unittest.TestCase):
    def test_fast_track_clone_independent(self):
        state=TrackElement(CurveRadius=-500., Pitch=.02, CurveCant=.1)
        self.assertEqual(clone_track_state(state),copy.deepcopy(state))
        new=clone_track_state(state)
        new.WorldPosition.x=99; new.Events.append('event'); new.CurveRadius=0
        self.assertEqual(state.WorldPosition.x,0); self.assertEqual(state.Events,[]); self.assertEqual(state.CurveRadius,-500)
        for n in ('WorldPosition','WorldSide','WorldDirection','WorldUp'):
            self.assertIsNot(getattr(state,n),getattr(new,n))

    def test_extended_state_deepcopy(self):
        s=TrackElement(); s.WorldSide=s.WorldPosition; s.Events.append({'event':[1]});s.extension={'v':s.WorldPosition}
        c=clone_track_state(s)
        self.assertIs(c.WorldSide,c.WorldPosition);self.assertIs(c.extension['v'],c.WorldPosition)
        c.Events[0]['event'].append(2);self.assertEqual(s.Events[0]['event'],[1])
        v=Vector2(1,2);v.extra=[1];w=clone_rail_offset(v);w.extra.append(2);self.assertEqual(v.extra,[1])

    def test_block_offsets_not_shared(self):
        d=RouteData(False); d.create_missing_blocks(4,False)
        d.Blocks[1].Rails[0].RailStart.x=7
        self.assertEqual(d.Blocks[0].Rails[0].RailStart.x,0)
        self.assertEqual(d.Blocks[2].Rails[0].RailStart.x,0)
        self.assertEqual(d.Blocks[1].Rails[0].RailEnd.x,0)
        d.Blocks[1].CurrentTrackState.WorldPosition.x=8
        self.assertEqual(d.Blocks[2].CurrentTrackState.WorldPosition.x,0)

    def test_bulk_polyline_matches_public_api(self):
        d=ezdxf.new('R2010');m=d.modelspace()
        for legacy in (False,True):
            pts=[(i*.1, i*3.0, -i*.25) for i in range(2048)]
            a=m.add_lwpolyline(pts,format='xyseb' if legacy else 'xy',dxfattribs={'const_width':4})
            b=add_lwpolyline_bulk(m,pts,legacy_width=legacy,dxfattribs={'const_width':4})
            self.assertEqual(list(a.get_points('xyseb')),list(b.get_points('xyseb')))
            self.assertEqual(b.dxf.count,len(pts));self.assertEqual(b.dxf.const_width,4)
        self.assertFalse(d.audit().errors)

    def test_bulk_fallback(self):
        from ezdxf.entities.lwpolyline import LWPolylinePoints
        d=ezdxf.new();m=d.modelspace(); pts=[(1.,2.,3.),(4.,5.,6.)]
        original=LWPolylinePoints.extend
        def reject_bulk(self, points):
            if len(points)>1: raise NotImplementedError
            return original(self, points)
        with patch.object(LWPolylinePoints,'extend',reject_bulk):
            b=add_lwpolyline_bulk(m,pts,legacy_width=True)
        self.assertEqual(list(b.get_points('xyseb')),[(1.,2.,3.,0.,0.),(4.,5.,6.,0.,0.)])

    def test_unload_does_not_retain_route_or_clear_other_owner(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'route.csv';make_route(p,1)
            a=RouteLoader(p); self.assertEqual(a.load(),(True,None));ref=weakref.ref(a.current_route)
            a.close();self.assertIsNone(Plugin.CurrentRoute);self.assertIsNotNone(a.current_route.route_data)
            del a;gc.collect();self.assertIsNone(ref())
            a=RouteLoader(p);b=RouteLoader(p)
            try:
                self.assertEqual(a.load(),(True,None));self.assertEqual(b.load(),(True,None))
                a.close();self.assertIs(Plugin.CurrentRoute,b.current_route)
            finally:a.close();b.close()

    def test_repeat_actual_outputs(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'r.csv';make_route(p,2)
            dirs=[Path(t)/x for x in ('a','b')]
            for out in dirs:
                l=RouteLoader(p)
                try:
                    self.assertEqual(l.load(),(True,None)); self.assertEqual(l.export(out,dxf_detail=True),(True,None))
                finally:l.close()
            self.assertEqual({p.name for p in dirs[0].iterdir()},EXPECTED|EXTRA)
            for name in EXPECTED|EXTRA:
                a,b=(d/name for d in dirs)
                if name.endswith('.dxf'): self.assertEqual(signature(ezdxf.readfile(a)),signature(ezdxf.readfile(b)),name)
                else: self.assertEqual(comparable_bytes(a),comparable_bytes(b),name)

if __name__=='__main__':unittest.main(verbosity=2)
