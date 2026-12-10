"""R6-2 analytical and real parser checks. No Civil3D installation required."""
import csv
import math
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import date, time
from pathlib import Path
from dataclasses import replace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from expor_module.landxml_exporter import LandXMLExporter as XML
from expor_module.schemas import AlignmentRecord

NS = {'l': 'http://www.landxml.org/schema/LandXML-1.2'}

def record(sta, x, y, *, radius=0, pitch=0, direction=(0, 1)):
    return AlignmentRecord(sta, x, y, 0, *direction, 0, 1, 0, 0, 0, 0, 1, 0, pitch, radius)


def point(elem, tag):
    node = elem.find(tag)
    if node is None:
        node = elem.find('l:'+tag, NS)
    y,x = map(float, node.text.split())
    return x,y


def validate_output(csv_path, xml_path):
    """Independent checks of sampled endpoints, length, center, tangents and bearing."""
    with csv_path.open(encoding='utf-8', newline='') as f:
        rows = [{k: float(v) for k,v in row.items()} for row in csv.DictReader(f)]
    root = ET.parse(xml_path).getroot()
    date.fromisoformat(root.attrib['date']); time.fromisoformat(root.attrib['time'])
    a = root.find('l:Alignments/l:Alignment', NS)
    geom = list(a.find('l:CoordGeom', NS))
    assert len(geom) == len(rows)-1
    assert float(a.attrib['staStart']) == rows[0]['starting_distance']
    total = []
    max_error = 0.0
    for start,end,g in zip(rows,rows[1:],geom):
        p1,p2 = point(g,'Start'),point(g,'End')
        assert p1 == (start['x'],start['y']) and p2 == (end['x'],end['y'])
        step = end['starting_distance'] - start['starting_distance']
        horizontal = step/math.sqrt(1+start['pitch']**2)
        r = start['radius']; length = float(g.attrib['length']); total.append(length)
        max_error = max(max_error,abs(length-horizontal))
        assert math.isclose(length,horizontal,rel_tol=1e-5,abs_tol=1e-6),(start,length,horizontal)
        if r == 0:
            assert g.tag.endswith('Line')
            assert math.isclose(length, math.dist(p1,p2),abs_tol=1e-9)
            bearings = [('dir', math.degrees(math.atan2(p2[0]-p1[0],p2[1]-p1[1]))%360)]
        else:
            assert g.tag.endswith('Curve') and g.attrib['rot'] == ('cw' if r>0 else 'ccw')
            c,pi = point(g,'Center'),point(g,'PI')
            rad = abs(r)
            for p in (p1,p2):
                assert math.isclose(math.dist(c,p),rad,rel_tol=1e-10,abs_tol=1e-8)
                dot = (p[0]-c[0])*(pi[0]-p[0])+(p[1]-c[1])*(pi[1]-p[1])
                assert abs(dot) <= max(1e-6,rad*math.dist(pi,p)*1e-9),dot
                assert math.isclose(math.dist(pi,p),float(g.attrib['tangent']),rel_tol=1e-9,abs_tol=1e-8)
            delta = math.radians(float(g.attrib['delta']))
            assert math.isclose(length,rad*delta,rel_tol=1e-12)
            assert math.isclose(float(g.attrib['chord']),math.dist(p1,p2),rel_tol=1e-12)
            assert math.isclose(float(g.attrib['chord']),2*rad*math.sin(delta/2),rel_tol=1e-12)
            assert math.isclose(float(g.attrib['midOrd']),rad*(1-math.cos(delta/2)),abs_tol=1e-9)
            assert math.isclose(float(g.attrib['external']),rad*(1/math.cos(delta/2)-1),abs_tol=1e-9)
            bearings = []
            for label,p in (('dirStart',p1),('dirEnd',p2)):
                vx,vy=p[0]-c[0],p[1]-c[1]
                tx,ty=(vy,-vx) if r>0 else (-vy,vx)
                bearings.append((label,math.degrees(math.atan2(tx,ty))%360))
        # For these continuous fixture routes, the curve/line start tangent
        # also agrees with the parser's horizontal direction.
        key = 'dir' if r == 0 else 'dirStart'
        parser_heading = math.degrees(math.atan2(start['direction_x'],start['direction_y']))%360
        assert abs((float(g.attrib[key])-parser_heading+180)%360-180)<1e-6
        for key,expected in bearings:
            actual = float(g.attrib[key]); error = (actual-expected+180)%360-180
            assert abs(error)<1e-7,(key,actual,expected)
    assert math.isclose(float(a.attrib['length']),math.fsum(total),rel_tol=1e-13)
    return len(geom), float(a.attrib['length']), max_error


class R6LandXML(unittest.TestCase):
    def geometry(self, rows):
        root = XML.create_landxml_templete(); XML.create_alignment_templete(root, rows)
        a=root.find('Alignments/Alignment'); return a,list(a.find('CoordGeom'))

    def test_nonzero_start_variable_spacing_and_north_bearing(self):
        a,g=self.geometry([record(100,0,0),record(120,0,20),record(157,37,20)])
        self.assertEqual(float(a.attrib['staStart']),100)
        self.assertEqual(float(a.attrib['length']),57)
        self.assertEqual([float(x.attrib['length']) for x in g],[20,37])
        self.assertEqual([float(x.attrib['dir']) for x in g],[0,90])

    def test_sloped_line_horizontal_length(self):
        p=.1; d=20; h=d/math.hypot(1,p)
        a,g=self.geometry([record(100,0,0,pitch=p),record(120,0,h)])
        self.assertAlmostEqual(float(a.attrib['length']),h,places=10)
        self.assertNotEqual(float(a.attrib['length']),d)

    def test_analytical_right_and_left_arcs(self):
        r=500.; step=37.; pitch=.04; length=step/math.hypot(1,pitch); angle=length/r
        for sign in (-1,1):
            # Start heading north; center on the right (+X) for positive radius.
            end=(sign*r*(1-math.cos(angle)),r*math.sin(angle))
            a,g=self.geometry([record(100,0,0,radius=sign*r,pitch=pitch),record(137,*end)])
            c=g[0]
            self.assertEqual(c.attrib['rot'],'cw' if sign==1 else 'ccw')
            self.assertAlmostEqual(float(c.attrib['length']),length,places=9)
            self.assertAlmostEqual(float(c.attrib['delta']),math.degrees(angle),places=9)
            self.assertAlmostEqual(point(c,'Center')[0],sign*r,places=8)
            self.assertAlmostEqual(point(c,'Center')[1],0,places=8)
            self.assertAlmostEqual(point(c,'PI')[0],0,places=8)
            self.assertAlmostEqual(point(c,'PI')[1],r*math.tan(angle/2),places=8)
            self.assertAlmostEqual((float(c.attrib['dirStart'])+180)%360-180,0,places=8)
            self.assertAlmostEqual((float(c.attrib['dirEnd'])+180)%360-180,sign*math.degrees(angle),places=8)

    def test_bad_data_rejected_before_alignment_attached(self):
        a=record(0,0,0)
        for rows in ([],[a],[a,record(0,0,20)],[a,record(20,0,0)],
                     [a,record(20,float('nan'),0)],
                     [replace(a,radius=1),record(20,0,3)],
                     [replace(a,radius=10),record(20,0,3)],
                     [replace(a,radius=10),record(40,0,3)]):
            root=XML.create_landxml_templete()
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                XML.create_alignment_templete(root,rows)
            self.assertIsNone(root.find('Alignments'))

    def test_non_dxf_xml_writer(self):
        with tempfile.TemporaryDirectory() as d:
            code='''import sys
from importlib.abc import MetaPathFinder
class Block(MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in ('ezdxf','numpy','Plugins','RouteManager2','tkinter'):
            raise ImportError(fullname)
sys.meta_path.insert(0,Block())
from expor_module.schemas import AlignmentRecord,RouteExportData
from expor_module.writers import LandXMLWriter
rows=[AlignmentRecord(s,0,s,0,0,1,0,1,0,0,0,0,1,0,0,0) for s in (0,20)]
LandXMLWriter().write(RouteExportData(alignments=rows),sys.argv[1])
'''
            run=subprocess.run([sys.executable,'-c',code,d],cwd=ROOT,capture_output=True,text=True)
            self.assertEqual(run.returncode,0,run.stdout+run.stderr)
            self.assertTrue((Path(d)/'alignment.xml').is_file())

    def test_actual_parser_custom_interval_pitch_and_curves(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d); route=base/'track.csv'; out=base/'out'
            route.write_text('With Options\n.BlockLength 20\nWith Track\n100, .Pitch 40, .Curve 0;0\n120, .Curve 500;0\n160, .Curve -250;0\n200, .Curve 0;0, .Pitch -30\n240, .Pitch 0\n',encoding='ascii')
            run=subprocess.run([sys.executable,'main_cui.py',str(route),'-o',str(out)],cwd=ROOT,capture_output=True,text=True,timeout=60)
            self.assertEqual(run.returncode,0,run.stdout+run.stderr)
            n,length,err=validate_output(out/'alignment.csv',out/'alignment.xml')
            print(f'Actual 20 m fixture: {n} elements, horizontal length={length:.9f} m, max segment error={err:.3g} m')
            a=ET.parse(out/'alignment.xml').find('l:Alignments/l:Alignment',NS)
            self.assertEqual(float(a.attrib['staStart']),100)
            self.assertTrue(any(x.attrib.get('rot')=='cw' for x in a.find('l:CoordGeom',NS)))
            self.assertTrue(any(x.attrib.get('rot')=='ccw' for x in a.find('l:CoordGeom',NS)))

if __name__=='__main__': unittest.main(verbosity=2)
