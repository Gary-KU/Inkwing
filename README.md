# 小乌鸦翻译 · Crow Overlay

Windows x64 截图翻译浮窗。基于 Crow Translate 4.1.0 附带的 Tesseract 运行库开发的独立辅助程序。

## 下载与安装

1. 登录 GitHub，在 [Releases](https://github.com/Gary-KU/crow-overlay/releases/latest) 下载 Crow-Overlay-Windows-x64.zip 并完整解压。
2. 使用 Windows 11 x64 和 [Python 3.12 x64](https://www.python.org/downloads/windows/)，安装 Python 时保留 Tcl/Tk、pip 和启动器。
3. 如小乌鸦正在运行，先在浮条的「···」菜单中退出。双击 Setup.cmd。安装需要联网，请保留解压后的全部文件直到安装结束。
4. 开始菜单搜索「Crow Overlay」。不用同时启动 Crow Translate 主程序。若按键冲突，请在其他应用中释放对应快捷键。

程序复用当前用户 LocalAppData 下 Programs\Crow Translate\bin 中的运行库。缺少整个程序目录时，安装脚本从 KDE 下载便携包，校验 SHA-256 后解压，补齐缺失的中英文 OCR 数据和独立 Python 环境。不会创建桌面图标或设置开机自启。

## 使用

| 操作 | 效果 |
| --- | --- |
| Alt + X | 框选单次翻译 |
| Alt + Shift + X | 实时翻译，画面改变时更新 |
| Esc | 结束当前翻译 |
| 按住小乌鸦、浮条、结果标题或正文拖动 | 移动整组窗口，间距保持 16 像素 |
| 移动鼠标至浮条，点击固定 | 保持位置，避免点击外部关闭 |
| 双击正文 | 复制当前显示的文字 |
| 结果卡获得焦点时按住空格 | 暂看原文 |
| 语言菜单、⇄ | 选择方向或切换方向 |
| 覆盖 | 在选区原位显示译文，再点取消 |

## 数据和限制

截图由本机识别。识别出的文字发往 Google 翻译，连接失败时可能经 mozhi.ducks.party 转发。请避免框选敏感信息。在线服务可能限流或超时。实时翻译只在选区活动时工作。最近 20 条记录保存在内存中，退出清空。Windows 朗读依赖已安装的本地语音。

## 验证与卸载

安装后在解压目录执行 py -3.12 -B install.py --check，可以用内置测试窗口做离线验证。该检查使用固定译文，不验证互联网连接。

卸载时退出浮窗，移除开始菜单中的Crow Overlay.cmd、bin\crow_overlay.pyw 和本安装包的 overlay-env 文件夹。保留原有 Crow Translate 和语言包。

本仓库仅提供辅助程序及安装脚本。上游项目为 [Crow Translate](https://apps.kde.org/crowtranslate/) 和 [Tesseract 语言包](https://github.com/tesseract-ocr/tessdata_fast)。
