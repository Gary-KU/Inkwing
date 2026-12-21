"""The official Baidu and Youdao text APIs, with fixed HTTPS destinations."""

from hashlib import md5, sha256
from time import time
from uuid import uuid4

from .transport import QUOTA, RATE_LIMIT, Unavailable

BAIDU = "百度翻译"
YOUDAO = "有道翻译"
ENDPOINTS = {
    BAIDU: "https://fanyi-api.baidu.com/api/trans/vip/translate",
    YOUDAO: "https://openapi.youdao.com/api",
}
LANGUAGE = {BAIDU: "zh", YOUDAO: "zh-CHS"}
_ERRORS = {
    BAIDU: {
        "52001": "连接超时",
        "52003": "检查应用 ID 和密钥",
        "54001": "检查应用 ID 和密钥",
        "54003": RATE_LIMIT,
        "54004": QUOTA,
        "54005": RATE_LIMIT,
        "58000": "密钥无效或没有权限",
        "58001": "不支持该翻译方向",
        "58002": "密钥无效或没有权限",
    },
    YOUDAO: {
        "102": "不支持该翻译方向",
        "103": "请缩短选区文字",
        "108": "检查应用 ID 和密钥",
        "110": "请在服务商控制台绑定文本翻译",
        "111": "检查应用 ID 和密钥",
        "202": "检查应用 ID 和密钥",
        "203": "密钥无效或没有权限",
        "206": "请检查 Windows 系统时间",
        "401": QUOTA,
        "411": RATE_LIMIT,
        "412": RATE_LIMIT,
    },
}


def form(kind: str, app_id: str, secret: str, text: str, source: str, target: str) -> dict:
    """Sign the UTF-8 source text before form encoding. Secrets never enter the form."""
    zh = LANGUAGE[kind]
    body = {
        "q": text, "from": zh if source == "zh-CN" else source,
        "to": zh if target == "zh-CN" else target,
    }
    salt = uuid4().hex
    if kind == BAIDU:
        # The legacy Baidu protocol requires MD5 over these exact fields.
        digest = md5((app_id + text + salt + secret).encode("utf8")).hexdigest()
        return body | {"appid": app_id, "salt": salt, "sign": digest}

    now = str(int(time()))
    # The official Python client counts Unicode code points, before URL encoding.
    snippet = text if len(text) <= 20 else text[:10] + str(len(text)) + text[-10:]
    digest = sha256((app_id + snippet + salt + now + secret).encode("utf8")).hexdigest()
    return body | {
        "appKey": app_id, "salt": salt, "curtime": now, "sign": digest,
        "signType": "v3", "strict": "true",
    }


def translated(kind: str, response: dict) -> str:
    baidu = kind == BAIDU
    code = response.get("error_code" if baidu else "errorCode")
    if (baidu and code is not None and str(code) not in ("0", "52000")) or (
        not baidu and str(code) != "0"
    ):
        raise Unavailable(_ERRORS[kind].get(str(code), "翻译服务暂不可用"))
    rows = response.get("trans_result" if baidu else "translation")
    if not isinstance(rows, list) or not rows:
        raise Unavailable("翻译服务返回异常")
    if baidu:
        rows = [row.get("dst") if isinstance(row, dict) else None for row in rows]
    if not all(isinstance(row, str) and row.strip() for row in rows):
        raise Unavailable("翻译服务返回异常")
    return "\n".join(rows)
