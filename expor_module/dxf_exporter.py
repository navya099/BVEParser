"""R4-compatible alignment DXF. New drawings live in dxf_detail.py."""
from pathlib import Path
import ezdxf
from .schemas import AlignmentRecord
from .dxf_bulk import add_lwpolyline_bulk


class DXFManager:
    def __init__(self):
        self._reset()

    def _reset(self):
        self.doc = ezdxf.new(dxfversion='R2010')
        self.msp = self.doc.modelspace()

    def create_dxf(self, alignmnets: list[AlignmentRecord], output_dir: str, filename: str):
        self._reset()
        self.alignments = alignmnets
        self.create_plan()
        self.doc.saveas(Path(output_dir) / filename)

    def create_plan(self):
        # Preserve R4 entity ordering, attributes and legacy xy tuple interpretation.
        self.doc.layers.new(name='plan2d', dxfattribs={'color': 1})
        self.doc.layers.new(name='plan3d', dxfattribs={'color': 1})
        xyz_coords = [(al.x, al.y, al.z) for al in self.alignments]
        for al in self.alignments:
            self.msp.add_text(str(al.starting_distance), dxfattribs={
                'height': 4, 'layer': 'chainage', 'insert': (al.x, al.y)})
        self.msp.add_polyline3d(xyz_coords, dxfattribs={'layer': 'plan3d'})
        add_lwpolyline_bulk(self.msp, xyz_coords, legacy_width=True,
                            dxfattribs={'layer': 'plan2d', 'const_width': 4})


# Keep the historical spelling used by R4 and external callers.
DXFManger = DXFManager
