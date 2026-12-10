"""Compatibility facade: orchestrate extraction and existing output formats."""
import os
import tempfile
from pathlib import Path

from Plugins.RouteCsvRw.RouteData import RouteData
from RouteManager2.CurrentRoute import CurrentRoute
from .helper import calculate_world_position
from .extractor import RouteDataExtractor
from .schemas import RouteExportData
from .writers import CSVWriter, JSONWriter, TXTWriter, select_writers


class BVEExporter:
    def __init__(self, output_dir: str = ''):
        if not output_dir or not output_dir.strip():
            output_dir = str(Path(tempfile.gettempdir()) / "BVEExporter_output")
        self.output_dir = output_dir
        os.makedirs(self.output_dir, exist_ok=True)

    def extract(self, data: RouteData, current_route: CurrentRoute) -> RouteExportData:
        """Build the snapshot once, independently of output formats."""
        return RouteDataExtractor(current_route, data,
                                  world_position=calculate_world_position).extract()

    def save(self, snapshot: RouteExportData, *, formats=None):
        """Write the snapshot; defaults to all five R3 output formats.

        Optional formats (txt, csv, json, landxml/xml, dxf, dxf_detail) are validated
        before any output is written. Existing files are not deleted.
        """
        for writer in select_writers(formats):
            writer.write(snapshot, self.output_dir)

    def extract_and_save(self, data: RouteData, current_route: CurrentRoute, *, formats=None) -> bool:
        try:
            snapshot = self.extract(data, current_route)
            if formats is None:
                self.save(snapshot)
            else:
                self.save(snapshot, formats=formats)
            print(f"데이터 추출 완료! 저장 위치: {self.output_dir}")
            return True
        except Exception as e:
            print(f"데이터 추출 예외 발생!\n {e}")
            return False

    def extract_alignment(self, current_route: CurrentRoute):
        return RouteDataExtractor(current_route).extract_alignment()

    def extract_structure(self, data: RouteData, current_route: CurrentRoute):
        return RouteDataExtractor(current_route, data,
                                  world_position=calculate_world_position).extract_structure()

    def export_route_data(self, current_route, data):
        """Legacy API: write only the eight original TXT files."""
        snapshot = RouteDataExtractor(current_route, data).extract_legacy()
        TXTWriter().write(snapshot, self.output_dir)

    def _save_csv(self, records, filename):
        """Compatibility shim for older callers."""
        CSVWriter.write_records(records, self.output_dir, filename)

    def _save_json(self, records, filename):
        """Compatibility shim for older callers."""
        JSONWriter.write_records(records, self.output_dir, filename)
