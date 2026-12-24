"""Sound heap management for mixed world-map music on USA A2DE."""

import struct


_LOAD_SITE = 0x020D02EC
_PLAY_SITE = 0x020D6AAC
_CAVE = 0x020EDD00
_PLAY_ENTRY = _CAVE + 0x2C

# Assembled from src/asm/map_music_hook.s at _CAVE.
_CODE = bytes.fromhex(
    "10402de91d00a0e3c98ffceb78409fe5000094e56ec5fdeb70108fe2000081e5"
    "0000e0e3040081e51080bde870402de90040a0e10150a0e150608fe2042096e5"
    "020054e10c00000a001096e5000051e3020000da30009fe5000090e523c5fdeb"
    "0000e0e3040086e50400a0e10885fdeb000050e37080bd08044086e50400a0e1"
    "0510a0e17040bde83b90fceab8fb080200000000ffffffff"
)


def _call(source: int, target: int) -> int:
    return 0xEB000000 | (((target - source - 8) >> 2) & 0xFFFFFF)


def patch_map_music_loader(overlay: bytes, ram_address: int) -> bytes:
    patched = bytearray(overlay)
    start = _CAVE - ram_address
    end = start + len(_CODE)
    if not 0 <= start < end <= len(patched) or any(patched[start:end]):
        raise ValueError("Overlay 8 has no free space for the randomized music loader.")
    for site, original, replacement in (
        (_LOAD_SITE, 0x02011BF8, _CAVE),
        (_PLAY_SITE, 0x02011E7C, _PLAY_ENTRY),
    ):
        offset = site - ram_address
        if struct.unpack_from("<I", patched, offset)[0] != _call(site, original):
            raise ValueError(f"Overlay 8 music loader signature mismatch at {site:#x}.")
        struct.pack_into("<I", patched, offset, _call(site, replacement))
    patched[start:end] = _CODE
    return bytes(patched)
