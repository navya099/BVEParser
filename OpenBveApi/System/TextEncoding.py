"""Shared text decoding for CSV/RW routes and includes (R6-B).

Legacy encodings are inherently ambiguous. UTF BOMs and valid UTF-8 win;
otherwise use a validated detector result and East Asian text heuristics.
An explicit codec can override detection, but cannot override a Unicode BOM.
"""
import codecs
import logging
import os
from enum import IntEnum
from typing import Optional

import chardet

logger = logging.getLogger("my_app.encoding")

# UTF-32 LE shares the first two bytes of the UTF-16 LE BOM.
_BOMS = ((codecs.BOM_UTF32_LE, 'utf-32', 'UTF32_LE'),
         (codecs.BOM_UTF32_BE, 'utf-32', 'UTF32_BE'),
         (codecs.BOM_UTF8, 'utf-8-sig', 'UTF8'),
         (codecs.BOM_UTF16_LE, 'utf-16', 'UTF16_LE'),
         (codecs.BOM_UTF16_BE, 'utf-16', 'UTF16_BE'))

_CODEC_NAMES = {
    'IBM855':'cp855', 'IBM866':'cp866', 'SHIFT_JIS':'cp932', 'EUC_KR':'cp949',
    'BIG5':'big5', 'UTF16_LE':'utf-16-le', 'UTF16_BE':'utf-16-be',
    'WIN1251':'cp1251', 'WIN1252':'cp1252', 'WIN1253':'cp1253', 'WIN1255':'cp1255',
    'MAC_CYRILLIC':'mac_cyrillic', 'UTF32_LE':'utf-32-le', 'UTF32_BE':'utf-32-be',
    'ASCII':'ascii', 'KOI8_R':'koi8-r', 'EUC_JP':'euc_jp', 'ISO8859_2':'iso8859-2',
    'ISO8859_5':'iso8859-5', 'ISO8859_7':'iso8859-7', 'ISO8859_8':'iso8859-8',
    'ISO2022_JP':'iso2022_jp', 'ISO2022_KR':'iso2022_kr', 'ISO2022_CN':'iso2022_cn',
    'HZ_GB_2312':'hz', 'GB18030':'gb18030', 'UTF7':'utf-7', 'UTF8':'utf-8',
}


def _codec(name):
    canonical = codecs.lookup(name).name
    # These supersets cover common Windows extensions of the route encodings.
    return {'shift_jis':'cp932', 'euc_kr':'cp949', 'gb2312':'gb18030'}.get(canonical, canonical)


def _decoded(data, codec):
    try:
        return data.decode(codec, errors='strict')
    except (UnicodeError, LookupError):
        return None


def _asian_score(text, codec):
    # Prefer coherent full-width writing over half-width mojibake. For Korean,
    # KS X 1001 syllables are generally more frequent than extension syllables.
    score = 0.0
    for c in text:
        n = ord(c)
        if 0xac00 <= n <= 0xd7a3:
            try:
                c.encode('euc_kr')
                common = len(c.encode('euc_kr')) == 2
            except UnicodeError:
                common = False
            score += (3 if common else 0.6) if codec == 'cp949' else -2
        elif 0x3041 <= n <= 0x30ff:
            score += 4 if codec in ('cp932', 'euc_jp') else -1
        elif 0x4e00 <= n <= 0x9fff or 0xf900 <= n <= 0xfaff:
            score += 2 if codec in ('cp932', 'euc_jp') else 0.5
        elif 0xff61 <= n <= 0xff9f:
            score -= 1.5
        elif n >= 128 and (c.isalpha() or c.isprintable()):
            score -= 0.5
        elif n >= 128:
            score -= 4
    return score


class TextEncoding:
    class Encoding(IntEnum):
        Unknown = 0
        IBM855 = 855
        IBM866 = 866
        SHIFT_JIS = 932
        EUC_KR = 949
        BIG5 = 950
        UTF16_LE = 1200
        UTF16_BE = 1201
        WIN1251 = 1251
        WIN1252 = 1252
        WIN1253 = 1253
        WIN1255 = 1255
        MAC_CYRILLIC = 10007
        UTF32_LE = 12000
        UTF32_BE = 12001
        ASCII = 20127
        KOI8_R = 20866
        EUC_JP = 20932
        ISO8859_2 = 28592
        ISO8859_5 = 28595
        ISO8859_7 = 28597
        ISO8859_8 = 28598
        ISO2022_JP = 50220
        ISO2022_KR = 50225
        ISO2022_CN = 50227
        HZ_GB_2312 = 52936
        GB18030 = 54936
        UTF7 = 65000
        UTF8 = 65001

    @staticmethod
    def resolve_encoding(data: bytes, requested: Optional[str] = None,
                         default_encoding: Optional[str] = None) -> str:
        for bom, decoder, endian in _BOMS:
            if data.startswith(bom):
                if requested:
                    name = codecs.lookup(requested).name
                    allowed = {decoder, codecs.lookup(_CODEC_NAMES[endian]).name}
                    if name not in allowed:
                        raise UnicodeError(f"BOM {decoder} conflicts with requested encoding {requested}")
                data.decode(decoder, errors='strict')
                return decoder
        if requested:
            # Explicit requests respect the exact Python codec (not its superset).
            name = codecs.lookup(requested).name
            data.decode(name, errors='strict')
            return name

        # BOM-less UTF-16/32 ASCII-heavy route commands have recognizable NUL lanes.
        if b'\x00' in data:
            for size, codecs_ in ((4, ('utf-32-le','utf-32-be')), (2, ('utf-16-le','utf-16-be'))):
                if len(data) % size or len(data) < size * 4:
                    continue
                lanes = [data[i::size] for i in range(size)]
                rates = [lane.count(0)/len(lane) for lane in lanes]
                for index, name in enumerate(codecs_):
                    content = 0 if index == 0 else size-1
                    if rates[content] < .3 and all(r > .55 for i,r in enumerate(rates) if i != content):
                        if _decoded(data, name) is not None:
                            return name
        # Escape-based legacy encodings can be entirely ASCII bytes.
        if b'\x1b$' in data or b'\x1b)C' in data:
            name = 'iso2022_kr' if b'\x1b$)C' in data else 'iso2022_jp'
            if _decoded(data, name) is not None:
                return name
        if _decoded(data, 'utf-8') is not None:
            return 'ascii' if data.isascii() else 'utf-8'

        result = chardet.detect(data)
        name = result.get('encoding')
        detected = None
        if name:
            try:
                candidate = _codec(name)
                if _decoded(data, candidate) is not None:
                    detected = candidate
            except LookupError:
                pass
        confidence = result.get('confidence') or 0.0
        if detected and confidence >= .90:
            return detected

        candidates = []
        for candidate in ('cp949', 'cp932', 'euc_jp'):
            text = _decoded(data, candidate)
            if text is not None:
                score = _asian_score(text, candidate)
                if candidate == detected:
                    score += 1
                candidates.append((score, candidate))
        candidates.sort(reverse=True)
        if candidates and candidates[0][0] > 0:
            # Parent file encoding is a hint only when the evidence is close.
            best_score, best = candidates[0]
            if default_encoding:
                try:
                    hint = _codec(default_encoding)
                    for score, candidate in candidates:
                        if candidate == hint and score > 0 and best_score - score <= 1:
                            best = hint
                except LookupError:
                    pass
            logger.warning('Legacy encoding heuristic: %s (detector=%s, confidence=%.2f); use explicit encoding if text is incorrect', best, name, confidence)
            return best
        if detected:
            logger.warning('Legacy encoding detector: %s (confidence=%.2f)', detected, confidence)
            return detected
        if default_encoding and _decoded(data, default_encoding) is not None:
            return codecs.lookup(default_encoding).name
        raise UnicodeError('Unable to determine text encoding; specify the encoding explicitly')

    @staticmethod
    def get_encoding_from_bytes(data: bytes) -> 'TextEncoding.Encoding':
        for bom, _, endian in _BOMS:
            if data.startswith(bom):
                return TextEncoding.Encoding[endian]
        try:
            name = TextEncoding.resolve_encoding(data)
        except (UnicodeError, LookupError):
            return TextEncoding.Encoding.Unknown
        for key, codec in _CODEC_NAMES.items():
            try:
                if codecs.lookup(codec).name == name:
                    return TextEncoding.Encoding[key]
            except LookupError:
                continue
        return TextEncoding.Encoding.Unknown

    @staticmethod
    def convert_to_system_encoding(encoding_enum: 'TextEncoding.Encoding', default_encoding: Optional[str] = None) -> str:
        name = _CODEC_NAMES.get(encoding_enum.name, default_encoding or 'utf-8')
        try:
            return codecs.lookup(name).name
        except LookupError:
            return codecs.lookup(default_encoding or 'utf-8').name

    @staticmethod
    def get_system_encoding_from_bytes(data: bytes, default_encoding: Optional[str] = None) -> str:
        return TextEncoding.resolve_encoding(data, default_encoding=default_encoding)

    @staticmethod
    def get_system_encoding_from_file(file_path: str, default_encoding: Optional[str] = None, *, requested: Optional[str] = None) -> str:
        with open(file_path, 'rb') as f:
            return TextEncoding.resolve_encoding(f.read(), requested, default_encoding)

    @staticmethod
    def read_lines(file_path, encoding=None, *, default_encoding=None):
        """Read text strictly, removing only a leading BOM; return lines and codec."""
        with open(file_path, 'rb') as f:
            data = f.read()
        try:
            name = TextEncoding.resolve_encoding(data, encoding, default_encoding)
            text = data.decode(name, errors='strict')
        except (UnicodeError, LookupError) as ex:
            raise UnicodeError(f'{file_path}: {ex}') from ex
        # Preserve open(..., newline=None) behavior, not str.splitlines' extra delimiters.
        import io
        return io.StringIO(text, newline=None).readlines(), name

    @staticmethod
    def get_system_encoding_from_folder_and_file(folder: str, filename: str, default_encoding: Optional[str] = None) -> str:
        return TextEncoding.get_system_encoding_from_file(os.path.join(folder, filename), default_encoding)
