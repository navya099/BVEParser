"""Independent snapshot writers. Output directory must exist.

Every writer exposes write(snapshot, output_dir). No writer parses routes.
The registry preserves R3's default order and supports optional selection.
"""
from .txt_writer import TXTWriter
from .csv_writer import CSVWriter
from .json_writer import JSONWriter
from .landxml_writer import LandXMLWriter
from .dxf_writer import DXFWriter, DXFDetailWriter

_WRITERS = {
    'txt': TXTWriter,
    'csv': CSVWriter,
    'json': JSONWriter,
    'landxml': LandXMLWriter,
    'dxf': DXFWriter,
}
DEFAULT_FORMATS = tuple(_WRITERS)
_WRITERS['dxf_detail'] = DXFDetailWriter


def select_writers(formats=None):
    """Validate the entire selection before writing; use canonical R3 order."""
    if formats is None:
        formats = DEFAULT_FORMATS
    if isinstance(formats, str):
        formats = (formats,)
    selected = set()
    for name in formats:
        if not isinstance(name, str):
            raise ValueError(f'Unknown export format: {name!r}')
        name = name.strip().lower()
        if name == 'xml':
            name = 'landxml'
        if name not in _WRITERS:
            raise ValueError(f'Unknown export format: {name!r}')
        selected.add(name)
    return tuple(_WRITERS[name]() for name in _WRITERS if name in selected)
