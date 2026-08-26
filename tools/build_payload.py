"""
Compiles src/fivem_prop_tool.py to a code object, marshals it, compresses
it, and XORs it into build/payload.bin -- the opaque blob that
src/_launcher.py assembles and runs at startup. Run this before
PyInstaller; see build.ps1.
"""

import marshal
import zlib
from pathlib import Path

# Must match src/_launcher.py exactly -- it XORs with the same key.
_XOR_KEY = bytes((
    0x9F, 0x4C, 0xD1, 0x7A, 0x2E, 0x83, 0xB6, 0x11,
    0x5D, 0xF0, 0x3C, 0x67, 0x9A, 0x24, 0xE8, 0x58,
))


def _xor(data: bytes, key: bytes) -> bytes:
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(data))


def main():
    repo_root = Path(__file__).resolve().parent.parent
    src_path = repo_root / "src" / "fivem_prop_tool.py"
    out_path = repo_root / "build" / "payload.bin"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    source = src_path.read_text(encoding="utf-8")
    code = compile(source, "fivem_prop_tool.py", "exec")
    blob = _xor(zlib.compress(marshal.dumps(code), level=9), _XOR_KEY)
    out_path.write_bytes(blob)
    print(f"Wrote {out_path} ({len(blob)} bytes)")


if __name__ == "__main__":
    main()
