# 红果视频下载器 v1.0.1 验收记录

2026-12-20 · Windows x64 · Python 3.12 · FFmpeg / FFprobe 9.0.2 · openhongguo v0.4.1 签名修复版

[Windows 便携包](https://github.com/st2eam/hongguo-export/releases/download/v1.0.1/hongguo-export-1.0.1-windows-x64-portable.zip) · [SHA-256](https://github.com/st2eam/hongguo-export/releases/download/v1.0.1/hongguo-export-1.0.1-windows-x64-portable.zip.sha256) · [使用说明](README.md)

## 本次修复

内置 Windows x64 和 ARM64 下载器合入 openhongguo 提交 `730b6c3`。该修复清零设备风险位，并在播放请求保留 `x-medusa`，解决红果接口返回空播放模型导致的下载失败。

## 验证结果

- `scripts/hg_skill.py setup` 通过，FFmpeg、FFprobe 和内置 `ohg` 均可运行。
- 分享链接成功解析为《万妖图录传第十六季》，剧集 ID `7719756167643155480`，共 210 集。
- 选取第 1 集完成下载、解密、流拷贝合并和成片体检，命令退出码为 0。
- 成片体检通过，视频为 HEVC、音频为 AAC，无加密 box，音视频时长差 0.181 秒，DTS 回退 0，章节数 1。
- 便携包构建完成并通过 ZIP CRC 检查。

## 限制

ARM64 下载器完成交叉编译，未在 ARM64 实机运行验证。Windows x64 便携包完成实际端到端验证。
