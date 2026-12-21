"""Bulk LWPOLYLINE insertion with a public-API fallback for other ezdxf versions.

In ezdxf 1.4.4, append_points reallocates a NumPy array for each point.
Use the packed vertex array's extend method when available, keeping all five
xyseb components (including historical start-width values) unchanged.
"""

def add_lwpolyline_bulk(layout, points, *, legacy_width=False, dxfattribs=None):
    fmt = 'xyseb' if legacy_width else 'xy'
    entity = layout.add_lwpolyline([], format=fmt, dxfattribs=dxfattribs)
    if not points:
        return entity
    extend = getattr(getattr(entity, 'lwpoints', None), 'extend', None)
    if callable(extend):
        packed = [(p[0], p[1], p[2] if legacy_width else 0.0, 0.0, 0.0) for p in points]
        try:
            extend(packed)
            return entity
        except (TypeError, ValueError, AttributeError, NotImplementedError):
            # Reset even if a different ezdxf implementation partially appended.
            pass
    entity.set_points(points, format=fmt)
    return entity
