"""Minimal BPS patch writer and applier (the format Flips, Rom Patcher JS,
Lunar IPS and most emulators accept). Standard library only.

Spec: byuu's "BPS patch format" (https://www.romhacking.net/documents/746/)
"""

import zlib

SOURCE_READ, TARGET_READ, SOURCE_COPY, TARGET_COPY = range(4)
MIN_MATCH = 4  # end a literal run once this many bytes match the source again


def _enc(n):
    out = bytearray()
    while True:
        x = n & 0x7F
        n >>= 7
        if n == 0:
            out.append(0x80 | x)
            return bytes(out)
        out.append(x)
        n -= 1


def _dec(buf, pos):
    data, shift = 0, 1
    while True:
        x = buf[pos]
        pos += 1
        data += (x & 0x7F) * shift
        if x & 0x80:
            return data, pos
        shift <<= 7
        data += shift


def _crc(b):
    return (zlib.crc32(b) & 0xFFFFFFFF).to_bytes(4, "little")


def create(source, target):
    """A BPS patch that turns `source` into `target`."""
    out = bytearray(b"BPS1")
    out += _enc(len(source)) + _enc(len(target)) + _enc(0)
    i, n, ns = 0, len(target), len(source)

    def same(k):
        return k < ns and source[k] == target[k]

    while i < n:
        if same(i):
            j = i
            while j < n and same(j):
                j += 1
            out += _enc(((j - i - 1) << 2) | SOURCE_READ)
        else:
            j = i
            while j < n:
                if same(j) and all(same(k) for k in range(j, min(j + MIN_MATCH, n))):
                    break
                j += 1
            out += _enc(((j - i - 1) << 2) | TARGET_READ) + target[i:j]
        i = j
    out += _crc(source) + _crc(target)
    out += _crc(bytes(out))
    return bytes(out)


class PatchError(Exception):
    pass


def apply(patch, source):
    """Apply a BPS patch, checking every checksum. Raises PatchError."""
    if patch[:4] != b"BPS1":
        raise PatchError("not a BPS patch")
    if _crc(patch[:-4]) != patch[-4:]:
        raise PatchError("patch file is corrupt (patch checksum mismatch)")
    if _crc(source) != patch[-12:-8]:
        raise PatchError("this isn't the ROM the patch was made for (source checksum mismatch)")
    pos = 4
    src_size, pos = _dec(patch, pos)
    tgt_size, pos = _dec(patch, pos)
    meta_size, pos = _dec(patch, pos)
    pos += meta_size
    if src_size != len(source):
        raise PatchError("source size mismatch")
    target = bytearray()
    src_rel = tgt_rel = 0
    end = len(patch) - 12
    while pos < end:
        data, pos = _dec(patch, pos)
        cmd, length = data & 3, (data >> 2) + 1
        if cmd == SOURCE_READ:
            o = len(target)
            target += source[o:o + length]
        elif cmd == TARGET_READ:
            target += patch[pos:pos + length]
            pos += length
        else:
            d, pos = _dec(patch, pos)
            off = (-1 if d & 1 else 1) * (d >> 1)
            if cmd == SOURCE_COPY:
                src_rel += off
                target += source[src_rel:src_rel + length]
                src_rel += length
            else:
                tgt_rel += off
                for _ in range(length):
                    target.append(target[tgt_rel])
                    tgt_rel += 1
    if len(target) != tgt_size:
        raise PatchError("patched ROM has the wrong size")
    if _crc(bytes(target)) != patch[-8:-4]:
        raise PatchError("patched ROM doesn't match (target checksum mismatch)")
    return bytes(target)
