"""Snapshot adapter for the existing DXF geometry engine (unchanged in R4)."""
from ..schemas import RouteExportData


class DXFWriter:
    def write(self, snapshot: RouteExportData, output_dir):
        # Lazy import: non-DXF export does not require ezdxf.
        from ..dxf_exporter import DXFManger
        DXFManger().create_dxf(snapshot.alignments, output_dir=output_dir,
                               filename='alignment.dxf')
