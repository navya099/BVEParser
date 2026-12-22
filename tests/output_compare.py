"""Same-version output comparison; only LandXML creation time is volatile."""
import xml.etree.ElementTree as ET


def comparable_bytes(path):
    if path.suffix.lower() == '.xml':
        root = ET.parse(path).getroot()
        for key in ('date', 'time'):
            root.attrib.pop(key, None)
        return ET.tostring(root, encoding='utf-8')
    return path.read_bytes()
