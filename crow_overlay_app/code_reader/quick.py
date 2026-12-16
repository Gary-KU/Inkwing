"""Conservative, ephemeral previews. Only static syntax; never run selected code."""

import ast
import re
import textwrap

from crow_overlay_app.code_reader.annotations import Explanation
from crow_overlay_app.config.language import ui


def _python(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.If) and isinstance(node.test, ast.Compare):
        if any(isinstance(v, ast.Constant) and v.value is None for v in node.test.comparators):
            if isinstance(node.test.ops[0], ast.Is):
                return ui("单独处理缺失值，零和空串不受影响")
    if isinstance(node, ast.For) and isinstance(node.iter, ast.Call):
        call = node.iter
        if isinstance(call.func, ast.Name):
            return {
                "enumerate": ui("遍历时同时取得序号和元素"),
                "range": ui("循环范围不包含终点"),
                "zip": ui("按位置配对遍历多个序列"),
            }.get(call.func.id)
    if isinstance(node, ast.With):
        return ui("离开代码块时自动调用退出逻辑")
    if isinstance(node, ast.Yield):
        return ui("交出一个值，下一次从这里继续")
    if isinstance(node, ast.Await):
        return ui("等待异步结果，期间可让出执行权")
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name):
            name = node.func.id
            if name in ("min", "max") and any(
                isinstance(arg, ast.Call)
                and isinstance(arg.func, ast.Name)
                and (name, arg.func.id) in (("min", "max"), ("max", "min"))
                for arg in node.args
            ):
                return ui("用上下界限制结果的取值范围")
            return {
                "sorted": ui("返回排序后的新列表"),
                "set": ui("去重后不保证原有顺序"),
                "sum": ui("把可迭代对象中的值累加"),
                "any": ui("遇到第一个真值就停止"),
                "all": ui("遇到第一个假值就停止"),
            }.get(name)
        if isinstance(node.func, ast.Attribute):
            return {
                "append": ui("把参数作为一个元素追加到末尾"),
                "extend": ui("逐个追加参数中的元素"),
                "items": ui("同时取得字典的键和值"),
                "strip": ui("只从两端移除指定字符或空白"),
                "join": ui("用分隔符把各段拼接起来"),
            }.get(node.func.attr)
    if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Slice):
        slice_node = node.slice
        if (
            not slice_node.lower
            and not slice_node.upper
            and isinstance(slice_node.step, ast.UnaryOp)
            and isinstance(slice_node.step.op, ast.USub)
            and isinstance(slice_node.step.operand, ast.Constant)
            and slice_node.step.operand.value == 1
        ):
            return ui("从末尾向前取，得到逆序结果")
        if slice_node.upper is not None:
            return ui("切片不包含结束位置")
    if isinstance(node, ast.BinOp):
        if (
            isinstance(node.op, ast.Div)
            and all(
                isinstance(side, ast.Call)
                and isinstance(side.func, ast.Name)
                and side.func.id == fn
                and len(side.args) == 1
                and isinstance(side.args[0], ast.Name)
                for side, fn in ((node.left, "sum"), (node.right, "len"))
            )
            and node.left.args[0].id == node.right.args[0].id
        ):
            return ui("用总和求平均值，空序列会除以零")
        if isinstance(node.op, ast.Mult):
            if isinstance(node.right, ast.Constant) and node.right.value == 2:
                return ui("数值翻倍，序列则重复两次")
            if (
                isinstance(node.left, ast.Name)
                and isinstance(node.right, ast.Name)
                and node.left.id == node.right.id
            ):
                return ui("对数值求平方")
        if isinstance(node.op, ast.FloorDiv):
            return ui("整除向下取整，负数也向下舍入")
        if (
            isinstance(node.op, ast.Mod)
            and isinstance(node.right, ast.Constant)
            and node.right.value == 2
        ):
            return ui("整数除以二的余数可判断奇偶")
    if isinstance(node, (ast.ListComp, ast.DictComp, ast.SetComp)):
        return ui("遍历输入并把结果收集为新容器")


# Rules require an operation, not a name in a comment or a string.
_RULES = (
    (r"\bif\s*\(\s*[\w.>\-]+\s*==\s*(?:NULL|nullptr|null)\s*\)", ui("先检查空指针或空引用")),
    (r"\bif\s*\(\s*(?:ret|rc|err|status|result)\s*<\s*0\s*\)", ui("负返回值走单独的处理分支")),
    (r"\bif\s+err\s*!=\s*nil\b", ui("优先处理这次调用返回的错误")),
    (r"\bIS_ERR\s*\(", ui("检查指针中是否编码了错误码")),
    (r"\bPTR_ERR\s*\(", ui("从错误指针中取出错误码")),
    (r"\bif\s*\(\s*\w+\s*&\s*(?:BIT\(|0[xX])", ui("检查掩码选中的位是否有置位")),
    (r"^\s*return\s+-(?:E[A-Z]+|errno)\s*;", ui("用负错误码向调用方报告失败")),
    (r"\b(?:memcpy|memmove)\s*\(", ui("从第二个地址复制到第一个地址")),
    (r"\bmemset\s*\(", ui("按字节填充指定区域")),
    (r"\bcalloc\s*\(", ui("申请内存并将各字节清零")),
    (r"\b(?:malloc|kmalloc)\s*\(", ui("分配内存，失败时可能返回空指针")),
    (r"^\s*(?:free|kfree)\s*\(", ui("释放内存，不会自动清空原指针")),
    (r"\b(?:pthread_mutex_lock|mutex_lock|spin_lock)\s*\(", ui("取得锁后再访问共享状态")),
    (r"\b(?:pthread_mutex_unlock|mutex_unlock|spin_unlock)\s*\(", ui("释放锁，允许其他执行流进入")),
    (r"\b(?:readl|readw|readb)\s*\(", ui("从映射的设备地址读取数据")),
    (r"\b(?:writel|writew|writeb)\s*\(", ui("将第一个参数写入设备地址")),
    (r"\b(?:msleep|usleep|udelay|mdelay)\s*\(", ui("延迟以等待后续操作")),
    (r"\b(?:snprintf|vsnprintf)\s*\(", ui("限制写入长度，结果仍可能截断")),
    (r"\bsizeof\s*\(\s*\w+\s*\)\s*/\s*sizeof\s*\(", ui("以总字节数除以单个元素的大小")),
    (r"\bsizeof\s*\(", ui("计算字节数，不一定是元素个数")),
    (r"[\w\]]\s*&=\s*~", ui("清除掩码选中的位，保留其余位")),
    (r"[\w\]]\s*\|=\s*[^=]", ui("把掩码中的置位合入原值")),
    (r"[\w\]]\s*\^=\s*[^=]", ui("翻转掩码选中的位")),
    (r"[\w\]]\s*&=\s*[^~= ]", ui("只保留掩码允许的位")),
    (r"[\w\]]\s*>>\s*\d+\s*\)?\s*&\s*0[xX]", ui("先右移，再用掩码提取目标位")),
    (r"\b1[uUlL]*\s*<<\s*[\w(]", ui("左移构造单个位的掩码")),
    (r"\b(?:await\s+)?Promise\.all\s*\(", ui("等待全部成功，任一失败即拒绝")),
    (r"\bJSON\.parse\s*\(", ui("解析 JSON，格式错误会抛异常")),
    (r"\bJSON\.stringify\s*\(", ui("把值序列化为 JSON 文本")),
    (r"\bawait\s+fetch\s*\(", ui("等到响应头，响应体还需读取")),
    (r"\bawait\s+\w", ui("等待异步结果，期间可让出执行权")),
    (r"\?\?\s*[^=]", ui("仅左侧为空值时使用备用值")),
    (r"\.filter\s*\(", ui("仅保留通过条件检查的项")),
    (r"\bdefer\s+[\w.]+\(", ui("推迟到当前函数返回时执行")),
    (r"^\s*finally\s*[:{]", ui("正常结束或抛出异常都会执行这里")),
    (r"^\s*for\s*\([^;]*;\s*[\w.]+\s*<\s*[^= ]", ui("循环条件不包含上界")),
    (r"^\s*for\s+\w+\s+in\s+range\(", ui("循环范围不包含终点")),
)
_RULES = tuple((re.compile(pattern), note) for pattern, note in _RULES)


def preview(code: str) -> Explanation | None:
    """Return a labelled preview or None. No guess for unsupported statements."""
    if not code.strip() or len(code) > 12000:
        return None
    lines = code.split("\n")
    if len(lines) > 300 or any(len(line) > 900 for line in lines):
        return None
    hints = {}
    language = "Unknown"
    try:
        tree = ast.parse(textwrap.dedent(code))
    except (ValueError, SyntaxError, RecursionError, OverflowError):
        tree = None
    if tree is not None:
        language = "Python"
        for node in ast.walk(tree):
            if isinstance(node, ast.stmt) and hasattr(node, "lineno"):
                expr = getattr(node, "value", None)
                hint = _python(node) or _python(expr)
                if hint and hint not in hints.values():
                    hints.setdefault(node.lineno, hint)
                    if len(hints) == 3:
                        break
    if not hints:
        language = "Unknown"
        if re.search(r"(?m)^\s*(?:async\s+)?def\s+\w+", code):
            language = "Python"
        elif re.search(r"\b(?:JSON\.(?:stringify|parse)|Promise\.all|await\s+fetch)\s*\(", code):
            language = "JavaScript"
        elif re.search(r"[;{}]|^\s*#include", code):
            language = "C/C++" if re.search(r"\b(?:int|void|NULL|uint\w+_t)\b", code) else "Unknown"
        # Ignore quoted strings, blocks of comments and unfinished string lines.
        masked = re.sub(
            r'/\*[\s\S]*?(?:\*/|\Z)|""".*?(?:"""|\Z)|\x27{3}.*?(?:\x27{3}|\Z)',
            lambda match: "\n" * match[0].count("\n"),
            code,
            flags=re.S,
        )
        for line_number, row in enumerate(masked.split("\n"), 1):
            line = re.split(r'//|#|["\x27\x60]', row, 1)[0].strip()
            if not line or line.startswith(("* ", "--", "/*")):
                continue
            for pattern, hint in _RULES:
                if pattern.search(line):
                    if hint not in hints.values():
                        hints[line_number] = hint
                    break
            if len(hints) == 3:
                break
    if not hints:
        return None
    return {
        "language": language,
        "summary": ui("本地提示 · 正在等待模型解读"),
        "comments": dict(sorted(hints.items())),
        "local": True,
    }
