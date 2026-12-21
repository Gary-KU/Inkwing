"""Offline Traditional-to-Simplified conversion provided by Windows NLS."""

import ctypes as ct
from functools import cache

_SIMPLIFIED = 0x02000000


@cache
def _map():
    convert = ct.WinDLL("kernel32", use_last_error=True).LCMapStringEx
    convert.argtypes = (
        ct.c_wchar_p, ct.c_ulong, ct.c_wchar_p, ct.c_int, ct.c_wchar_p, ct.c_int,
        ct.c_void_p, ct.c_void_p, ct.c_ssize_t,
    )
    convert.restype = ct.c_int
    return convert


def simplified(text: str) -> str:
    if not text or "\0" in text:
        return text
    args = ("zh-CN", _SIMPLIFIED, text, -1)
    tail = (None, None, 0)
    size = _map()(*args, None, 0, *tail)
    if size:
        output = ct.create_unicode_buffer(size)
        if _map()(*args, output, size, *tail):
            return output.value
    return text
