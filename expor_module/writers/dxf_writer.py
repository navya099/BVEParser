"""Snapshot adapter for the existing DXF geometry engine (unchanged in R4)."""
from ..schemas import RouteExportData


class DXFWriter:
    def write(self, snapshot: RouteExportData, output_dir):
        # Lazy import: non-DXF export does not require ezdxf.
        from ..dxf_exporter import DXFManger
        DXFManger().create_dxf(snapshot.alignments, output_dir=output_dir,
                               filename='alignment.dxf')


class DXFDetailWriter:
    """Opt-in R5 drawings, keeping the original DXF untouched."""
    def __init__(self, options=None):
        self.options = options

    def write(self, snapshot: RouteExportData, output_dir):
        from ..dxf_detail import DXFDetailManager
        DXFDetailManager(self.options).write(snapshot, output_dir)
