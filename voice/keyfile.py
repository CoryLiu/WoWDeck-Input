"""Find a MiniMax API key file on a mounted card.

The file is searched by name only, read once and never written to a log.
Nothing else on the card is inspected and no other file name is accepted.
"""
import os
import sys
from pathlib import Path

NAMES = ('minimax_key.txt', 'minimax-key.txt', 'minimax.txt')
ROOTS = ('/run/media', '/media')
MAX_DEPTH = 3
MAX_DIRS = 500
LIMIT = 400


def candidates(roots=ROOTS):
    for base in roots:
        root = Path(base)
        if not root.is_dir():
            continue
        stack = [(root, 0)]
        visited = 0
        while stack and visited < MAX_DIRS:
            current, depth = stack.pop()
            visited += 1
            try:
                entries = list(current.iterdir())
            except OSError:
                continue
            for entry in entries:
                try:
                    if entry.is_symlink():
                        continue
                    if entry.is_file():
                        if entry.name.lower() in NAMES:
                            yield entry
                    elif entry.is_dir() and depth < MAX_DEPTH:
                        stack.append((entry, depth + 1))
                except OSError:
                    continue


def read_key(path):
    try:
        data = path.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return ''
    for line in data.splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        # Accept both a bare key and a KEY=value style line.
        if '=' in line and ' ' not in line.split('=', 1)[0]:
            line = line.split('=', 1)[1].strip().strip('"\'')
        return line[:LIMIT]
    return ''


def find_key(roots=ROOTS):
    for path in candidates(roots):
        key = read_key(path)
        if key:
            return key
    return ''


def main():
    sys.stdout.write(find_key())
    sys.stdout.flush()


if __name__ == '__main__':
    main()
