"""JSON serialization; preserve R3 keys, order and Unicode formatting."""
import json
from dataclasses import asdict
from pathlib import Path
from ..schemas import RouteExportData


class JSONWriter:
    @staticmethod
    def write_records(records, output_dir, filename):
        path = Path(output_dir) / filename
        data = [asdict(record) for record in records]
        with path.open('w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=4)

    def write(self, snapshot: RouteExportData, output_dir):
        self.write_records(snapshot.structures, output_dir, 'structures.json')
