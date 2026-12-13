"""Write the build-time values (version, Azure client ID) into gtnh_launcher/_build_info.py.

    python packaging/stamp_version.py v1.2.3 [azure-client-id]

Used by the build workflow; the tag is validated because it comes from a release name.
"""

import re
import sys
from pathlib import Path

TARGET = Path(__file__).resolve().parent.parent / "gtnh_launcher" / "_build_info.py"
VERSION_RE = re.compile(r"^v?(\d+\.\d+\.\d+(?:[-+.][0-9A-Za-z.-]+)?)$")
CLIENT_ID_RE = re.compile(r"^[0-9A-Fa-f-]{0,64}$")


def main(argv: list[str]) -> int:
    if not 1 <= len(argv) <= 2:
        print(__doc__, file=sys.stderr)
        return 2
    match = VERSION_RE.match(argv[0].strip())
    if not match:
        print(f"Not a version tag: {argv[0]!r} (expected something like v1.2.3)", file=sys.stderr)
        return 2
    client_id = argv[1].strip() if len(argv) == 2 else ""
    if not CLIENT_ID_RE.match(client_id):
        print("The Azure client ID must be a GUID (hex digits and dashes).", file=sys.stderr)
        return 2
    TARGET.write_text(
        '"""Build-time values, written by packaging/stamp_version.py during the release build."""\n\n'
        f'VERSION = "{match.group(1)}"\n'
        f'MS_CLIENT_ID = "{client_id}"\n',
        encoding="utf-8",
    )
    print(f"stamped version {match.group(1)}" + (" with a Microsoft client ID" if client_id else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
