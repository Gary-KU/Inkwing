"""Exact English interface labels for immediate offline Chinese translation."""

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
