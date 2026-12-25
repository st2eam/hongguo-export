---
name: hongguo-export
description: 红果短剧（红果免费短剧 / 番茄系）分享链接、剧集 ID 或剧名 → 全集下载、CENC 解密、合并成带章节的整部 MP4；也支持导出「短剧播放器 / hgplayer」已经下到本机的加密缓存。当用户说“下载这部红果短剧”“把红果下载的视频解密/合并”“导出整部短剧”“红果视频别的播放器打不开”时使用。
---

# 红果短剧 下载 / 解密 / 合并

一个自包含 skill：分享链接 → 全下 → 解密 → 合并 → 体检。
macOS / Linux / Windows 通用，随包带 openhongguo CLI 的五个平台二进制。

## 快速开始

先跑一次环境检查：

```bash
python3 scripts/hg_skill.py setup
# Windows: py -3 scripts\hg_skill.py setup
```

然后：

```bash
python3 scripts/hg_skill.py new "<分享链接>"
```

例：

```bash
python3 scripts/hg_skill.py new "https://novelquickapp.com/s/XXXX/"
```

输出默认在当前目录，文件名为 `剧名_第N季_画质.mp4`，无季号时为 `剧名_画质.mp4`。同一季、同一画质的不同选集可用 `--out` 分别命名。

## 怎么向用户要链接（agent 可照抄）

首次回复可以直接说：

> 把红果 App 里这部剧的分享链接发我，形如：
> `https://novelquickapp.com/s/XXXX/`
> （红果 App：打开剧集 → 分享 → 复制链接。整段分享文案直接粘贴也行。）

也可以收：

- 剧集 ID：`7702763145030290457`
- 精确剧名：`万妖图录传第十四季`
- 整段分享口令（脚本会自动从里面抓第一个 URL）

收到后运行：

```bash
python3 scripts/hg_skill.py new "<链接或整段分享文案>"
```

## 输入格式

`new` 接受三种输入，任选：

1. **红果分享链接**（推荐）：`https://novelquickapp.com/s/XXXX/`
   - 红果 App 里「分享 → 复制链接」得到的链接
   - 会自动解析 `video_id` / `series_id`，拿不到就按页面标题搜索
2. **剧集 ID**：纯数字，如 `7702763145030290457`
3. **精确剧名**：如 `万妖图录传第十四季`（取搜索第一个结果，可能不准，优先用链接）

多季剧：链接指向哪一季就下哪一季；要别的季就换那一季的链接。

## 常用参数

```bash
python3 scripts/hg_skill.py new "<链接>" --quality 720p
python3 scripts/hg_skill.py new "<链接>" --quality 1080p --jobs 8
python3 scripts/hg_skill.py new "<链接>" --h264
python3 scripts/hg_skill.py new "<链接>" --out /path/to/out.mp4
python3 scripts/hg_skill.py new "<链接>" --raw /path/to/episodes
python3 scripts/hg_skill.py new "<链接>" --full
```

| 参数 | 作用 |
|---|---|
| `--quality` | `best`(默认) / `worst` / `360p` / `480p` / `540p` / `720p` / `1080p` |
| `--episodes` | 只下部分集，如 `1-10` 或 `1-10,12`（默认全集） |
| `--jobs` | 下载并发，默认 12 |
| `--h264` | 合并时转 H.264/AAC，老播放器、Windows、电视盒子都能播（慢） |
| `--out` | 指定成片路径 |
| `--raw` | 指定分集缓存目录（默认 `~/Downloads/hongguo/<剧集ID>`） |
| `--no-chapters` | 不写每集章节 |
| `--full` | 合并后整片逐帧解码体检（慢，但最稳） |

仅复用分集根目录下 `.hongguo-cache/v2/` 中有平台分集 ID、通过指纹和时长核验的分集。保留旧缓存。不同集号内容相同或与可信时长明显不符时只重试涉及的分集，仍异常就停止。无参考时长的短片仅提示。

## 已有 hgplayer 缓存

「短剧播放器 / hgplayer」下到本机的视频是 CENC 加密的，只能在本软件里播。
用 `cache` 直接导出，不需要网络、不需要登录：

```bash
python3 scripts/hg_skill.py cache <剧集ID>
# 或
python3 scripts/hg_skill.py cache "/path/to/hgplayer/downloads/<剧集ID>"
```

它会：

1. 从每集旁边的 `<文件>.mp4.json` 的 `encrypt_info.spade_a` 离线派生 AES 密钥
2. `ffmpeg -decryption_key` 解 CENC，时间基统一 `1/15360`
3. 仅处理本次选中的文件，按集号顺序合并、写章节、体检。缺少侧车时停止，不复用旧的明文目录。

输出默认 `<剧名>_全集.mp4`。**侧车 json 是密钥载体，绝对不能删。**

默认缓存位置：

- macOS：`~/Library/Application Support/hgplayer/downloads/<剧集ID>`
- Windows：`%APPDATA%\hgplayer\downloads\<剧集ID>`

## 只有明文分集目录

其它工具（如 `ohg download`）下出来的是普通 MP4：

```bash
python3 scripts/hg_skill.py merge <分集目录> <输出.mp4>
python3 scripts/hg_skill.py merge <分集目录> <输出.mp4> --h264
```

`merge` 和 `cache` 默认要求从 1 到目录中最大集号连续。文件名采用 `第001集.mp4` 等明确集号格式。已知总集数时用 `--episodes 1-71` 核对末集。仅在用户明确要求跳集时指定 `--episodes 1,3,5`。不要猜测无法识别的文件顺序。

## 体检

`new` / `cache` / `merge` 均在正式发布前检查完整解码和章节，拒绝覆盖同名文件。可单独复核成片。

```bash
python3 scripts/hg_skill.py verify <成片.mp4>
python3 scripts/hg_skill.py verify <成片.mp4> --full
```

验收门槛（任一不过就不算完成）：

1. 视频为 HEVC 或 AVC、音频为 AAC，没有 `encv/enca/senc/saiz/saio/pssh/tenc`
2. 视频 DTS 回退 0
3. 音视频时长差 < 0.5s
4. `--full` 时视频、音频整片解码 0 警告
5. macOS QuickLook 能出缩略图（脚本自动检查）

## Agent 执行规则

- 用户给链接：先 `setup`，再 `new "<链接>"`；不要自己拼接 API 请求。
- 用户说“我下过了 / 在短剧播放器里”：用 `cache <剧集ID>`，不要重新下载。
- 用户没指定清晰度：默认 `best`；要兼容性就说 `--h264`。
- 交付前必须让 `verify` 返回 0；时间允许就加 `--full`。
- 报告给用户：成片绝对路径、集数、时长、大小、四项体检结果。
- 不要把密钥、spade_a、设备档案写进日志或回复。
- 不要删除用户的原始分集、侧车 json、`clear_<ID>` 中间目录（除非用户明确要求）。
- 不要用 `-c copy` 直接拼加密文件；不要跳过解密。
- 分享链接解析失败时：让用户重发链接，或提供剧集 ID / 精确剧名；不要猜。

## 常见问题

| 现象 | 处理 |
|---|---|
| `缺少 ffmpeg` | macOS `brew install ffmpeg`；Windows `winget install Gyan.FFmpeg`；Linux `sudo apt install ffmpeg` |
| `ohg` 缺失/被杀 | 重新解压 skill；`bin/` 里已带五平台二进制；macOS 执行 `xattr -dr com.apple.quarantine .` |
| 分享链接解析不到 | 确认是红果 App 的分享链接；或直接给剧集 ID / 精确剧名 |
| 某集下载失败 | 重新跑同一条命令，已存在的会跳过；仍失败就换网络/稍后再试 |
| 只有 720p 没有 1080p | 老剧片源最高就 720p；`best` 会逐集选最高可用 |
| 合并时 `Non-monotonic DTS` | 音轨相邻集重叠约 20ms 的正常修正，以最终 DTS 回退数为准 |
| 音频整片解码有警告 | 脚本会自动检测多种音频 profile 并只重编码音轨；仍有问题就用 `--h264` 再跑一次 |
| Windows 中文乱码 | 用 `py -3` 运行；脚本会把 stdout 设为 UTF-8 |

## 平台

- Python 3.9+
- macOS：Intel / Apple Silicon 都有对应 `ohg`
- Linux：amd64 / arm64
- Windows：amd64 / arm64（`ohg-*.exe`），建议 Git Bash 或 PowerShell 调 `py -3`
- 依赖：`ffmpeg`、`ffprobe`；`curl` 不需要（解析链接用 Python 内置 urllib）

## 目录

```
hongguo-export/
├── SKILL.md
├── README.md
├── scripts/hg_skill.py      # 全部逻辑
└── bin/ohg-*                # 五平台 openhongguo CLI v0.4.1
```
