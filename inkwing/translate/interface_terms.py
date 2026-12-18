"""Exact English interface labels and recognizable technical compounds."""

import re

_LABELS = {
    # Dialogs and navigation
    "accept": "接受",
    "allow": "允许",
    "apply": "应用",
    "back": "返回",
    "cancel": "取消",
    "close": "关闭",
    "confirm": "确认",
    "continue": "继续",
    "decline": "拒绝",
    "deny": "拒绝",
    "dismiss": "关闭",
    "done": "完成",
    "exit": "退出",
    "finish": "完成",
    "forward": "前进",
    "home": "主页",
    "later": "稍后",
    "next": "下一步",
    "no": "否",
    "not now": "暂不",
    "previous": "上一步",
    "quit": "退出",
    "retry": "重试",
    "skip": "跳过",
    "try again": "重试",
    "yes": "是",
    # Files and editing
    "add": "添加",
    "browse": "浏览",
    "choose file": "选择文件",
    "clear": "清空",
    "clear all": "全部清空",
    "copy": "复制",
    "copy link": "复制链接",
    "create": "创建",
    "cut": "剪切",
    "delete": "删除",
    "discard": "放弃",
    "discard changes": "放弃更改",
    "download": "下载",
    "downloads": "下载内容",
    "duplicate": "创建副本",
    "edit": "编辑",
    "export": "导出",
    "file": "文件",
    "file name": "文件名",
    "files": "文件",
    "find": "查找",
    "find and replace": "查找和替换",
    "folder": "文件夹",
    "import": "导入",
    "new": "新建",
    "new file": "新建文件",
    "new folder": "新建文件夹",
    "open": "打开",
    "open file": "打开文件",
    "open folder": "打开文件夹",
    "open recent": "打开最近使用的项目",
    "paste": "粘贴",
    "preview": "预览",
    "print": "打印",
    "properties": "属性",
    "redo": "重做",
    "remove": "移除",
    "rename": "重命名",
    "replace": "替换",
    "replace all": "全部替换",
    "save": "保存",
    "save all": "全部保存",
    "save as": "另存为",
    "save changes": "保存更改",
    "select all": "全选",
    "select file": "选择文件",
    "select folder": "选择文件夹",
    "share": "分享",
    "undo": "撤销",
    "upload": "上传",
    # Settings and account
    "about": "关于",
    "account": "账户",
    "accessibility": "辅助功能",
    "advanced": "高级",
    "appearance": "外观",
    "check for updates": "检查更新",
    "dark mode": "深色模式",
    "disable": "禁用",
    "disabled": "已禁用",
    "display": "显示",
    "enable": "启用",
    "enabled": "已启用",
    "general": "常规",
    "help": "帮助",
    "install": "安装",
    "keyboard shortcuts": "键盘快捷键",
    "language": "语言",
    "light mode": "浅色模式",
    "log in": "登录",
    "log out": "退出登录",
    "network": "网络",
    "notifications": "通知",
    "options": "选项",
    "password": "密码",
    "permissions": "权限",
    "preferences": "偏好设置",
    "privacy": "隐私",
    "reset": "重置",
    "restart": "重新启动",
    "restore defaults": "恢复默认设置",
    "security": "安全",
    "settings": "设置",
    "sign in": "登录",
    "sign out": "退出登录",
    "sign up": "注册",
    "storage": "存储",
    "theme": "主题",
    "uninstall": "卸载",
    "update": "更新",
    "updates": "更新",
    "username": "用户名",
    # Window and browser controls
    "bookmarks": "书签",
    "close tab": "关闭标签页",
    "details": "详细信息",
    "extensions": "扩展程序",
    "favorites": "收藏夹",
    "filter": "筛选",
    "full screen": "全屏",
    "history": "历史记录",
    "loading": "正在加载",
    "maximize": "最大化",
    "menu": "菜单",
    "minimize": "最小化",
    "more options": "更多选项",
    "new tab": "新建标签页",
    "new window": "新建窗口",
    "pause": "暂停",
    "play": "播放",
    "refresh": "刷新",
    "reload": "重新加载",
    "resume": "继续",
    "search": "搜索",
    "show more": "显示更多",
    "sort by": "排序方式",
    "stop": "停止",
    "tools": "工具",
    "view": "视图",
    "window": "窗口",
    "zoom in": "放大",
    "zoom out": "缩小",
}


# The small OPUS en→zh model sometimes loops on isolated greetings without
# punctuation, or appends a question that isn't in the source. Only match
# entire phrases in its own translation path, never substrings of prose.
_GREETINGS = {
    "good morning": "早上好",
    "good afternoon": "下午好",
    "good evening": "晚上好",
    "good night": "晚安",
    "hello there": "你好",
    "hello world": "你好，世界",
    "welcome back": "欢迎回来",
    "thank you": "谢谢",
}


def offline_greeting(text: str) -> str | None:
    match = re.fullmatch(r"([A-Za-z]+ [A-Za-z]+)([.!]?)", text.strip())
    if not match or not all(word.islower() or word.istitle() for word in match[1].split()):
        return None
    value = _GREETINGS.get(match[1].lower())
    if not value:
        return None
    return value + {"": "", ".": "。", "!": "！"}[match[2]]


# Keep a clipped identifier's separator with its adjective. A bare word in
# running text can have a different meaning and is left to the model.
_PREFIX = {
    "constant": "恒定",
    "variable": "可变",
    "maximum": "最大",
    "minimum": "最小",
    "default": "默认",
    "input": "输入",
    "output": "输出",
    "voltage": "电压",
    "frequency": "频率",
    "battery": "电池",
    "thermal": "温度",
    "power": "电源",
    "charging": "充电",
}
_QUANTITIES = {"current": "电流", "voltage": "电压", "power": "功率", "frequency": "频率"}
_UNITS = {
    "microamp": "微安",
    "milliamp": "毫安",
    "microvolt": "微伏",
    "millivolt": "毫伏",
    "microwatt": "微瓦",
    "milliwatt": "毫瓦",
    "hz": "赫兹",
}
_MODIFIERS = {
    "constant": "恒定",
    "charge": "充电",
    "charging": "充电",
    "discharge": "放电",
    "input": "输入",
    "output": "输出",
    "battery": "电池",
    "supply": "供电",
}
_LIMITS = {"max": "上限", "min": "下限", "limit": "限制"}


def _technical(label: str) -> str | None:
    """Recognize whole electrical property names, never rewrite a substring of code."""
    prefix = re.fullmatch(r"([a-z]+) *([-_])", label)
    if prefix and prefix[1] in _PREFIX:
        return _PREFIX[prefix[1]] + prefix[2]
    if not re.fullmatch(r"[a-z]+(?:[-_ ][a-z]+){1,6}", label):
        return None
    words = re.split("[-_ ]", label)
    unit = _UNITS.get(words[-1])
    if unit:
        words.pop()
    limit = _LIMITS.get(words[-1])
    if limit:
        words.pop()
    if not words or words[-1] not in _QUANTITIES:
        return None
    quantity = _QUANTITIES[words.pop()]
    if len(words) > 2 or any(word not in _MODIFIERS for word in words):
        return None
    name = "".join(_MODIFIERS[word] for word in words) + quantity
    return name + (limit or "") + (f"（{unit}）" if unit else "")


def translate_labels(text: str, source: str, target: str) -> str | None:
    """Preserve layout and return a translation only when every label is known."""
    if source not in ("auto", "en") or target != "zh-CN":
        return None

    output = []
    matched = False
    for line in text.splitlines(keepends=True):
        label = line.strip()
        if not label:
            output.append(line)
            continue
        for suffix in ("...", "…", ":", "："):
            if label.endswith(suffix):
                label = label[: -len(suffix)].rstrip()
                break
        technical = _technical(label)
        if technical:
            output.append(line.replace(label, technical, 1))
            matched = True
            continue
        # Keep acronyms, constants, mixed-case identifiers and lookalikes out.
        if not label.isascii():
            return None
        translation = _LABELS.get(label.lower())
        if translation is None or not all(
            word.islower() or word.istitle() for word in label.split()
        ):
            return None
        output.append(line.replace(label, translation, 1))
        matched = True
    return "".join(output) if matched else None
