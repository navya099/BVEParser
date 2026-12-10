"""Compatibility facade: orchestrate extraction and existing output formats."""
import os
import csv
import json
import tempfile
from dataclasses import asdict
from pathlib import Path

from Plugins.RouteCsvRw.RouteData import RouteData
from RouteManager2.CurrentRoute import CurrentRoute
from .dxf_exporter import DXFManger
from .helper import calculate_world_position
from .landxml_exporter import LandXMLExporter
from .extractor import RouteDataExtractor
from .schemas import RouteExportData
from .legacy_writer import write_legacy_files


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

    def save(self, snapshot: RouteExportData):
        """Serialize a snapshot without re-reading parser data; writers retain format-specific geometry."""
        write_legacy_files(snapshot, self.output_dir)
        self._save_csv(snapshot.alignments, "alignment.csv")
        self._save_json(snapshot.structures, "structures.json")
        LandXMLExporter.extract_and_save(snapshot.alignments, self.output_dir)
        DXFManger().create_dxf(snapshot.alignments, output_dir=self.output_dir,
                               filename="alignment.dxf")

    def extract_and_save(self, data: RouteData, current_route: CurrentRoute) -> bool:
        try:
            self.save(self.extract(data, current_route))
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
        write_legacy_files(snapshot, self.output_dir)

    def _save_csv(self, records, filename):
        if not records:
            return
        path = os.path.join(self.output_dir, filename)
        fields = list(asdict(records[0]).keys())
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            for r in records:
                writer.writerow(asdict(r))

    def _save_json(self, records, filename):
        path = os.path.join(self.output_dir, filename)
        data_list = [asdict(r) for r in records]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data_list, f, ensure_ascii=False, indent=4)
