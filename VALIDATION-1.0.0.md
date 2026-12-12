# 红果视频下载器 v1.0.0 验收记录

2026-12-13 · Windows x64 · Python 3.12 · FFmpeg / FFprobe 9.0.2 · ohg v0.4.1

[Windows 便携包](https://github.com/st2eam/hongguo-export/releases/download/v1.0.0/hongguo-export-1.0.0-windows-x64-portable.zip) · [SHA-256](https://github.com/st2eam/hongguo-export/releases/download/v1.0.0/hongguo-export-1.0.0-windows-x64-portable.zip.sha256) · [使用说明](README.md)

本次从 [v2.2.0](https://github.com/st2eam/hongguo-export/tree/v2.2.0) 重新编号并构建。应用代码只更改版本常量。排行榜、下载队列、分集缓存格式与导出检查保持一致。历史验收文档保留当时的版本号。

## 验证结果

- 在项目环境中使用 `python -X utf8 -m unittest discover -s tests -v` 运行 77 项自动化测试，全部通过，无跳过。
- Windows ZIP 包含 286 个文件，总计 131,699,509 字节。构建时及独立解压前均通过 CRC 检查。SHA-256 为 `e22fa986f31314101925ab53f948ac560c238c6c9d61b740a1cdab3ca36f8002`。
- 在带中文和空格的独立临时目录解压。包内 VERSION.txt、使用说明和源码中的命令行版本均为 1.0.0。核对 ohg 哈希及媒体组件版本，确认桌面窗口可正常启动和关闭。
- 通过打包后的后台程序读取实时榜单、翻页并核验剧集 ID。实测返回五个作品分类，首个可选剧目详情为 160 集。
- 对已有示例剧目选取第 1、3、5 集。后台完成下载、合并和体检，FFprobe 核对暂存 MP4 的章节依次为第 001、003、005 集。再次执行同一选集，三集全部复用。
- 本次单独验证窗口启动及后台功能，未在其他电脑上验证。Windows 便携包未做代码签名。
