"""Offline integrity check: python -m app.verify /path/to/packet.zip"""
import json
import sys
from pathlib import Path

from .archive import verify_packet


def main():
    if len(sys.argv) != 2:
        print('Usage: python -m app.verify path/to/research-packet.zip', file=sys.stderr)
        return 2
    try:
        result = verify_packet(Path(sys.argv[1]).read_bytes())
    except (ValueError, OSError) as e:
        print(f'NOT VERIFIED: {e}', file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
