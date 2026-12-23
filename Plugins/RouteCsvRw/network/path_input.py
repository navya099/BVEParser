"""운행 경로 입력을 PathSegment 목록으로 바꾼다. 측점과 레일 번호는 모두 정방향 루트 기준.

- `route`                 : 루트에 적힌 .Switch 명령을 그대로 따른다
- `0:1, 43300:2`          : 지나야 할 측점:레일. 사이의 분기기는 자동으로 찾는다
- 파일                    : 한 줄에 `측점,레일` 이나 `측점;레일;`, 또는 `측점,.switch 0;2;...` 형식
"""
import os
import re

from OpenBveApi.System.TextEncoding import TextEncoding
from Plugins.RouteCsvRw.network.rail_network import PathError, PathSegment, RailNetwork

_POINT = re.compile(r'\s*(\d+(?:\.\d+)?)\s*[:,]\s*(\d+)\s*')
_LINE = re.compile(r'\s*(\d+(?:\.\d+)?)\s*[:,;]\s*(\d+)\s*(?:;.*)?')  # 뒤의 ; 부터는 주석
_SWITCH = re.compile(r'\.switcht?\s*\(?\s*(\d+)\s*;\s*(\d+)', re.IGNORECASE)
_NUMBER = re.compile(r'\d+(?:\.\d+)?')


def resolve_path(source: str, data, network: RailNetwork) -> list[PathSegment]:
    text = source.strip()
    if text.casefold() == 'route':
        switches = [(s.TrackPosition, s.FirstTrack, s.SecondTrack) for block in data.Blocks for s in block.Switches
                    if network.position(0) <= s.TrackPosition < network.position(len(network.active) - 1)]
        if not switches:
            raise PathError('루트에 .Switch 명령이 없습니다. 경로를 직접 지정하세요.')
        return network.switches_to_path(switches)
    if os.path.isfile(text):
        points, switches = _read_file(text)
    else:
        points, switches = read_points(text), []
    if points and switches:
        raise PathError('한 파일에 "측점,레일" 과 .Switch 를 함께 쓸 수 없습니다.')
    if switches:
        return network.switches_to_path(switches)
    if not points:
        raise PathError('경로가 비어 있습니다.')
    return network.find_path(points)


def read_points(source: str):
    """{측점: 레일}. .Switch 처럼 이 형식으로 바꿀 수 없으면 None"""
    text = source.strip()
    if text.casefold() == 'route':
        return None
    if os.path.isfile(text):
        points, switches = _read_file(text)
        return None if switches else points
    points = {}
    for item in filter(None, (part.strip() for part in text.split(','))):
        match = _POINT.fullmatch(item)
        if not match or ':' not in item:
            raise PathError(f'경로를 읽을 수 없습니다: {item!r}. 파일 이름이거나 "측점:레일" 이어야 합니다.')
        _add_point(points, match)
    return points


def _add_point(points, match):
    position, rail = float(match[1]), int(match[2])
    if points.setdefault(position, rail) != rail:
        raise PathError(f'측점 {position:g} 에 서로 다른 레일이 지정되었습니다.')


def _read_file(path):
    points, switches, position, unread = {}, [], None, None
    with open(path, encoding=TextEncoding.get_system_encoding_from_file(path), errors='replace') as file:
        for number, line in enumerate(file, 1):
            line = line.strip().lstrip('\ufeff')
            if not line or line.startswith(';'):
                continue
            match = _LINE.fullmatch(line)
            if match:
                _add_point(points, match)
                continue
            known = False
            for token in (part.strip() for part in line.split(',')):
                if _NUMBER.fullmatch(token):
                    position, known = float(token), True
                    continue
                switch = _SWITCH.match(token)
                if switch:
                    known = True
                    if position is None:
                        raise PathError(f'{number}행: .Switch 앞에 측점이 없습니다.')
                    switches.append((position, int(switch[1]), int(switch[2])))
            if not known and unread is None:
                unread = f'{number}행을 읽을 수 없습니다: {line[:40]!r}. "측점,레일" 이나 "측점;레일" 이어야 합니다.'
    if unread and not switches:
        raise PathError(unread)
    return points, switches
