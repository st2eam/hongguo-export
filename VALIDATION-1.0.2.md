# 红果视频下载器 v1.0.2 验收记录

2026-12-20 · Windows x64 · Python 3.12 · FFmpeg / FFprobe 9.0.2 · openhongguo v0.4.1 签名修复版

[Windows 便携包](https://github.com/st2eam/hongguo-export/releases/download/v1.0.2/hongguo-export-1.0.2-windows-x64-portable.zip) · [SHA-256](https://github.com/st2eam/hongguo-export/releases/download/v1.0.2/hongguo-export-1.0.2-windows-x64-portable.zip.sha256) · [使用说明](README.md)

## 本次修复

多个下载批次同时启动时会让 `ohg` 子进程竞争同一个匿名设备档案，红果接口可能返回空播放模型。下载服务现在按批次顺序传输，每批最多 6 集，分集校验仍可并行执行。

## 验证结果

- 第 1–18 集按 6 集一批顺序下载，三批全部完成。
- 分集身份、文件大小、媒体流和时长校验通过。
- 18 集完成合并和成片体检，命令退出码为 0。
- 成片体检通过，章节连续，时间戳和完整音视频解码检查通过。

## 限制

同一下载任务的传输批次按顺序执行，峰值网络并发低于 v1.0.1。多个独立任务仍可按队列调度。
