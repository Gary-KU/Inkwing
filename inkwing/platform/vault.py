"""Per-user Windows Credential Manager storage for explicitly remembered secrets."""

import ctypes as ct
from ctypes import wintypes as wt
from functools import cache
from hashlib import sha256

from inkwing.config.language import ui

_GENERIC = 1
_LOCAL_MACHINE = 2  # Current user, on this machine only. No roaming.
_NOT_FOUND = 1168
_TRANSLATION = "CrowOverlay/Translation/v1"
_MAX_BLOB = 5 * 512  # CRED_MAX_CREDENTIAL_BLOB_SIZE in wincred.h, in bytes.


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


_PCredential = ct.POINTER(_Credential)


@cache
def _api() -> ct.WinDLL:
    """Bind Credential Manager on first use, never on module import."""
    api = ct.WinDLL("advapi32", use_last_error=True)
    api.CredReadW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ct.POINTER(_PCredential)]
    api.CredReadW.restype = wt.BOOL
    api.CredWriteW.argtypes = [_PCredential, wt.DWORD]
    api.CredWriteW.restype = wt.BOOL
    api.CredDeleteW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD]
    api.CredDeleteW.restype = wt.BOOL
    api.CredFree.argtypes = [ct.c_void_p]
    api.CredFree.restype = None
    return api


def _target(url: str) -> str:
    # Never normalize, truncate, or fall back to another endpoint's credential.
    return "CrowOverlay/CodeAPI/" + sha256(url.encode("utf-8")).hexdigest()


def read_key(url: str) -> str:
    return _read(_target(url)) if url else ""


def _translation_slot(kind: str) -> str:
    return _TRANSLATION if not kind else _TRANSLATION + "/" + sha256(kind.encode("utf8")).hexdigest()


def read_translation(kind: str = "") -> str:
    return _read(_translation_slot(kind))


def _read(target: str) -> str:
    api = _api()
    result = _PCredential()
    if not api.CredReadW(target, _GENERIC, 0, ct.byref(result)):
        error = ct.get_last_error()
        if error == _NOT_FOUND:
            return ""
        raise ct.WinError(error)
    try:
        data = result.contents.CredentialBlob
        size = result.contents.CredentialBlobSize
        if not size:
            return ""
        if not data or size > _MAX_BLOB:
            raise OSError(ui("保存的 API 密钥格式无效，请重新保存。"))
        try:
            if size % 2:
                raise OSError(ui("保存的 API 密钥格式无效，请重新保存。"))
            return ct.wstring_at(data, size // 2)
        finally:
            ct.memset(data, 0, size)
    finally:
        api.CredFree(result)


def save_key(url: str, key: str) -> None:
    """Call only after the user explicitly opts in to remembering this key."""
    if not url or not key:
        raise ValueError(ui("请填写 API 地址和密钥。"))
    _save(_target(url), key)


def save_translation(value: str, kind: str = "") -> None:
    if not value or len(value.encode("utf-16-le")) > _MAX_BLOB:
        raise ValueError(ui("翻译配置过长，无法保存到 Windows 凭据管理器。"))
    _save(_translation_slot(kind), value)


def _save(target: str, value: str) -> None:
    item = _Credential(
        Type=_GENERIC, TargetName=target, Persist=_LOCAL_MACHINE, UserName="Crow Overlay"
    )
    buffer = ct.create_unicode_buffer(value)
    try:
        item.CredentialBlob = ct.addressof(buffer)
        item.CredentialBlobSize = ct.sizeof(buffer) - ct.sizeof(ct.c_wchar)
        if not _api().CredWriteW(ct.byref(item), 0):
            raise ct.WinError(ct.get_last_error())
    finally:
        ct.memset(ct.addressof(buffer), 0, ct.sizeof(buffer))


def delete_key(url: str) -> None:
    if url:
        _delete(_target(url))


def delete_translation(kind: str = "") -> None:
    _delete(_translation_slot(kind))


def _delete(target: str) -> None:
    if not _api().CredDeleteW(target, _GENERIC, 0):
        error = ct.get_last_error()
        if error != _NOT_FOUND:
            raise ct.WinError(error)
