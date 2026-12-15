"""Per-user Windows Credential Manager storage for explicitly remembered API keys."""

import ctypes as ct
from ctypes import wintypes as wt
from hashlib import sha256

_GENERIC = 1
_LOCAL_MACHINE = 2  # Current user, on this machine only. No roaming.
_NOT_FOUND = 1168


class _Credential(ct.Structure):
    _fields_ = [
        ("Flags", wt.DWORD),
        ("Type", wt.DWORD),
        ("TargetName", wt.LPWSTR),
        ("Comment", wt.LPWSTR),
        ("LastWritten", wt.FILETIME),
        ("CredentialBlobSize", wt.DWORD),
        ("CredentialBlob", ct.c_void_p),
        ("Persist", wt.DWORD),
        ("AttributeCount", wt.DWORD),
        ("Attributes", ct.c_void_p),
        ("TargetAlias", wt.LPWSTR),
        ("UserName", wt.LPWSTR),
    ]


_advapi = ct.WinDLL("advapi32", use_last_error=True)
_PCredential = ct.POINTER(_Credential)
_read = _advapi.CredReadW
_read.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ct.POINTER(_PCredential)]
_read.restype = wt.BOOL
_write = _advapi.CredWriteW
_write.argtypes = [_PCredential, wt.DWORD]
_write.restype = wt.BOOL
_delete = _advapi.CredDeleteW
_delete.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD]
_delete.restype = wt.BOOL
_free = _advapi.CredFree
_free.argtypes = [ct.c_void_p]
_free.restype = None


def _target(url: str) -> str:
    # Never normalize, truncate, or fall back to another endpoint's credential.
    return "CrowOverlay/CodeAPI/" + sha256(url.encode("utf-8")).hexdigest()


def read_key(url: str) -> str:
    if not url:
        return ""
    result = _PCredential()
    if not _read(_target(url), _GENERIC, 0, ct.byref(result)):
        error = ct.get_last_error()
        if error == _NOT_FOUND:
            return ""
        raise ct.WinError(error)
    try:
        data = result.contents.CredentialBlob
        size = result.contents.CredentialBlobSize
        if not size:
            return ""
        if not data or size % 2:
            raise OSError("保存的 API 密钥格式无效，请重新保存。")
        try:
            return ct.wstring_at(data, size // 2)
        finally:
            ct.memset(data, 0, size)
    finally:
        _free(result)


def save_key(url: str, key: str) -> None:
    """Call only after the user explicitly opts in to remembering this key."""
    if not url or not key:
        raise ValueError("请填写 API 地址和密钥。")
    item = _Credential(Type=_GENERIC, TargetName=_target(url),
                       Persist=_LOCAL_MACHINE, UserName="Crow Overlay")
    buffer = ct.create_unicode_buffer(key)
    try:
        item.CredentialBlob = ct.addressof(buffer)
        item.CredentialBlobSize = ct.sizeof(buffer) - ct.sizeof(ct.c_wchar)
        if not _write(ct.byref(item), 0):
            raise ct.WinError(ct.get_last_error())
    finally:
        ct.memset(ct.addressof(buffer), 0, ct.sizeof(buffer))


def delete_key(url: str) -> None:
    if url and not _delete(_target(url), _GENERIC, 0):
        error = ct.get_last_error()
        if error != _NOT_FOUND:
            raise ct.WinError(error)
