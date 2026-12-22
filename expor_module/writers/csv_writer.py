"""CSV serialization; preserve R3 column order, encoding and empty behavior."""
import csv
from dataclasses import asdict
from pathlib import Path
from ..schemas import RouteExportData


class CSVWriter:
    @staticmethod
    def write_records(records, output_dir, filename):
        if not records:
            return
        path = Path(output_dir) / filename
        fields = list(asdict(records[0]).keys())
        with path.open('w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            for record in records:
                writer.writerow(asdict(record))

    def write(self, snapshot: RouteExportData, output_dir):
        self.write_records(snapshot.alignments, output_dir, 'alignment.csv')
