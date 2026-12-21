"""Snapshot adapter for the existing LandXML geometry engine."""
from ..schemas import RouteExportData


class LandXMLWriter:
    def write(self, snapshot: RouteExportData, output_dir):
        from ..landxml_exporter import LandXMLExporter
        LandXMLExporter.extract_and_save(snapshot.alignments, output_dir)
