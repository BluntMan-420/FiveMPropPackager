"""
Bootstrap entry point for the packaged exe.

PyInstaller's onefile build only ever sees this tiny stub as the "main
script" -- the real application (fivem_prop_tool.py) is compiled,
marshaled, zlib-compressed, and XOR'd into an opaque blob (payload.bin,
built by tools/build_payload.py) that is only assembled and executed in
memory at runtime. This keeps the actual source out of the standard
PyInstaller archive layout that extraction tools (pyinstxtractor and
friends) expect, raising the bar against casual copying/editing without
needing a paid obfuscator. It is a deterrent, not real security: nothing
that runs on someone's own machine can be made truly unreadable.
"""

import marshal
import os
import sys
import zlib

# Must match tools/build_payload.py exactly -- it XORs with the same key.
_XOR_KEY = bytes((
    0x9F, 0x4C, 0xD1, 0x7A, 0x2E, 0x83, 0xB6, 0x11,
    0x5D, 0xF0, 0x3C, 0x67, 0x9A, 0x24, 0xE8, 0x58,
))


def _xor(data: bytes, key: bytes) -> bytes:
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(data))


def _payload_path() -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "payload.bin")


def main():
    with open(_payload_path(), "rb") as f:
        blob = f.read()
    code = marshal.loads(zlib.decompress(_xor(blob, _XOR_KEY)))
    module_globals = {"__name__": "__main__", "__file__": "fivem_prop_tool.py"}
    exec(code, module_globals)


if __name__ == "__main__":
    main()
