"""오브젝트 파일이 180도 돌려도 같은 모양인지 꼭짓점으로 판단한다."""
import os

_CUBE = [(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
# 꼭짓점 좌표를 바꾸지 않는 명령만 무시한다. 여기 없는 명령이 있으면 판단하지 않는다.
_HARMLESS = {'generatenormals', 'setcolor', 'color', 'setcolorall', 'colorall', 'setemissivecolor', 'emissivecolor',
             'setemissivecolorall', 'emissivecolorall', 'setblendmode', 'blendmode', 'setblendingmode',
             'blendingmode', 'setwrapmode', 'wrapmode', 'loadtexture', 'load', 'texture', 'transparent',
             'setdecaltransparentcolor', 'settexturecoordinates', 'coordinates', 'addface', 'face', 'addface2',
             'face2', 'enablecrossfading', 'crossfading', 'loadlightmap', 'lightmap', 'settext', 'text',
             'settextcolor', 'textcolor', 'setbackgroundcolor', 'backgroundcolor', 'settextpadding', 'textpadding',
             'setfont', 'font', 'enableshadowcasting', 'shadowcasting'}


def _numbers(arguments, count):
    values = [float(a) if a else 0.0 for a in (arguments + [''] * count)[:count]]
    return values


def read_vertices(path: str):
    """CSV/B3D 오브젝트의 꼭짓점 목록. 읽을 수 없거나 다루지 않는 명령이 있으면 None"""
    extension = os.path.splitext(path)[1].lower()
    if extension not in ('.csv', '.b3d'):
        return None
    try:
        with open(path, 'rb') as file:
            raw = file.read()
    except OSError:
        return None
    text = raw.decode('utf-16' if raw[:2] in (b'\xff\xfe', b'\xfe\xff') else 'utf-8-sig', 'replace')
    done, mesh = [], []
    try:
        for line in text.splitlines():
            line = line.split(';', 1)[0].strip()
            if extension == '.b3d':
                command, _, rest = line.partition(' ')
                arguments = [a.strip() for a in rest.split(',')]
            else:
                command, *arguments = [a.strip() for a in line.split(',')]
            command = command.lower()
            if not command or command in _HARMLESS:
                continue
            if command in ('createmeshbuilder', '[meshbuilder]', '[texture]'):
                if command != '[texture]':
                    done, mesh = done + mesh, []
            elif command in ('addvertex', 'vertex'):
                mesh.append(tuple(_numbers(arguments, 3)))
            elif command == 'cube':
                x, y, z = _numbers(arguments, 3)
                if len(arguments) < 3 or not arguments[1]:
                    y = z = x
                mesh += [(a * x, b * y, c * z) for a, b, c in _CUBE]
            elif command in ('translate', 'translateall'):
                x, y, z = _numbers(arguments, 3)
                mesh = [(a + x, b + y, c + z) for a, b, c in mesh]
                if command == 'translateall':
                    done = [(a + x, b + y, c + z) for a, b, c in done]
            else:
                return None
    except ValueError:
        return None
    return done + mesh


def turns_onto_itself(path: str, length: float, tolerance: float = 0.02) -> bool:
    """길이 length 인 블록의 반대쪽 끝에 180도 돌려 놓아도 같은 자리를 채우는가. 모르면 False"""
    vertices = read_vertices(path)
    if vertices is None:
        return False
    cells = {}
    for x, y, z in vertices:
        cells.setdefault((round(x / tolerance), round(y / tolerance), round(z / tolerance)), []).append((x, y, z))
    for x, y, z in set(vertices):
        turned = -x, y, length - z
        cx, cy, cz = (round(v / tolerance) for v in turned)
        if not any(max(abs(p - q) for p, q in zip(turned, other)) <= tolerance
                   for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1)
                   for other in cells.get((cx + i, cy + j, cz + k), ())):
            return False
    return True
