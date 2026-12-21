import hashlib
import os


class Path:
    InvalidPathChars = [':', '*', '?', '"', '<', '>', '|']
    PathSeparationChars = ['/', '\\']
    InvalidFileNameChars = {
        "'", '<', '>', '|', '\0', '\u0001', '\u0002', '\u0003', '\u0004', '\u0005',
        '\u0006', '\a', '\b', '\t', '\n', '\v', '\f', '\r', '\u000e', '\u000f',
        '\u0010', '\u0011', '\u0012', '\u0013', '\u0014', '\u0015', '\u0016', '\u0017', '\u0018', '\u0019',
        '\u001a', '\u001b', '\u001c', '\u001d', '\u001e', '\u001f', ':', '*', '?', '\\',
        '/'
    }

    @staticmethod
    def get_checksum(file_path: str) -> str:
        if not file_path or not os.path.isfile(file_path):
            return ''

        sha256 = hashlib.sha256()

        with open(file_path, 'rb') as f:
            for block in iter(lambda: f.read(4096), b''):
                sha256.update(block)

        return sha256.hexdigest().upper()

    @staticmethod
    def is_absolute_path(path: str) -> bool:
        return bool(path) and (path[0] in Path.PathSeparationChars or
            (len(path) >= 3 and path[1] == ':' and path[2] in Path.PathSeparationChars))

    @staticmethod
    def resolve_reference(base: str, reference: str) -> str:
        """Resolve BVE separators and unique case-insensitive names on disk.

        Exact spelling wins; ambiguous case matches must not pick arbitrary files.
        Missing paths are returned for the caller's normal missing-file handling.
        No persistent cache: repeated GUI loads see changes on disk.
        """
        reference = os.fspath(reference).replace('\\', os.sep).replace('/', os.sep)
        # A foreign drive or UNC path cannot be mapped safely on POSIX.
        if os.name != 'nt' and (reference.startswith('//') or
                (len(reference) >= 2 and reference[1] == ':')):
            raise FileNotFoundError(f'Unsupported Windows absolute reference: {reference}')
        candidate = os.path.join(os.fspath(base), reference)
        if os.path.exists(candidate):
            return candidate
        def resolve(path):
            if os.path.exists(path):
                return path
            parent, name = os.path.split(path)
            if not name or parent == path:
                return path
            parent = resolve(parent) if parent else ''
            exact = os.path.join(parent, name)
            if os.path.exists(exact):
                return exact
            try:
                matches = [entry for entry in os.listdir(parent or '.')
                           if entry.casefold() == name.casefold()]
            except (FileNotFoundError, NotADirectoryError):
                return exact
            if len(matches) > 1:
                raise OSError(f'Ambiguous case-insensitive reference: {exact} ({matches})')
            return os.path.join(parent, matches[0]) if matches else exact
        return resolve(candidate)

    @staticmethod
    def contains_invalid_chars(expression: str) -> bool:
        if not Path.is_absolute_path(expression):
            if any(char in Path.InvalidPathChars for char in expression):
                return True

        for char in expression:
            if char in Path.InvalidFileNameChars and char in Path.InvalidPathChars:
                return True

        return False
