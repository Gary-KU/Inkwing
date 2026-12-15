"""Shared appearance for the translator, code reader, and model dialog."""
import winreg

THEMES = ("冰蓝玻璃", "深色编辑器", "奶油暖色")
_KEY = r"Software\CrowOverlay"
_STYLES = {
    THEMES[0]: dict(
        bg="#dce9ff", paper="#f2f7ff", ink="#132344", mute="#485f86", tile="#cbdcf8",
        active="#1966ee", accent="#2258ca", note="#137449", line="#b8cceb",
        hint="#edf3ff", primary="#1966ee", on_primary="#ffffff", hover="#c1d7ff"),
    THEMES[1]: dict(
        bg="#1c2226", paper="#171c20", ink="#f5fafb", mute="#a6b9be", tile="#2a3237",
        active="#68e5a3", accent="#73eab0", note="#86de93", line="#414d52",
        hint="#242d31", primary="#68e5a3", on_primary="#0b2c1d", hover="#354347"),
    THEMES[2]: dict(
        bg="#fff6ee", paper="#edf5e8", ink="#22291f", mute="#586454", tile="#eae6dd",
        active="#196647", accent="#176848", note="#17723b", line="#d5decc",
        hint="#ffefc7", primary="#196647", on_primary="#ffffff", hover="#d8e9d4"),
}


def theme_name():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _KEY) as handle:
            name = winreg.QueryValueEx(handle, "Appearance")[0]
            if name in THEMES:
                return name
    except OSError:
        pass
    return THEMES[0]


def save_theme(name):
    if name not in THEMES:
        raise ValueError(name)
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _KEY, 0, winreg.KEY_SET_VALUE) as handle:
        winreg.SetValueEx(handle, "Appearance", 0, winreg.REG_SZ, name)


def palette(name):
    return _STYLES[name].copy()
