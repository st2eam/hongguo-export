# 红果视频下载器 · hongguo-export

从红果排行榜或分享链接选择剧集，按集号导出带章节的 MP4。支持批量下载、校验后续传、缺集与重复检查、整片解码验证。请仅用于有权访问和保存的内容。

**Windows 10 / 11 x64** 用户可直接下载便携版，完整解压后双击 `HongguoDownloader.exe`。GitHub 自动生成的 Source code 压缩包供开发者使用。

命令行支持 Windows、macOS 和 Linux，需要 Python 3.9+、FFmpeg 和 FFprobe，也可整理本地 hgplayer 缓存。`bin/` 附带 [openhongguo CLI v0.4.1](https://github.com/beilunyang/openhongguo/tree/v0.4.1)，其[许可证](bin/openhongguo-LICENSE.txt)随附。

## Windows 便携版 v1.0.6

[下载便携 ZIP](https://github.com/st2eam/hongguo-export/releases/download/v1.0.6/hongguo-export-1.0.6-windows-x64-portable.zip) · [SHA-256](https://github.com/st2eam/hongguo-export/releases/download/v1.0.6/hongguo-export-1.0.6-windows-x64-portable.zip.sha256) · [验收记录](VALIDATION-1.0.6.md)

v1.0.6 统一了成片命名，例如 `全球终考_第3季_1080p.mp4`。无季号时使用 `剧名_画质.mp4`。已有成片不会自动改名。升级后选择原来的保存目录和画质，即可复用通过核验的分集。

从 v1.0.0 开始使用新的版本编号。此版本保留此前 v2.2.0 的排行榜、导出功能和分集缓存格式。请以 GitHub [最新发布](https://github.com/st2eam/hongguo-export/releases/latest)为准。

### 剧集详情与多季下载

在排行榜点击剧名或封面，或选中一行后按右方向键，打开**剧集详情**。分享链接解析成功后也可以点击**详情与选季**。按 **Ctrl+W** 返回，按 **F5** 重新读取目录。

- 详情页展示海报、简介、本季集数和系列季数。程序根据平台的系列目录关联各季，暂无分集的季不可勾选。平台目录不可用时，仍可选择已核验的当前季。
- 缺少某一季时，点击**关联剧集**，粘贴它的红果分享链接或分享文案并确认。核验通过后，记录保存在本机，重新打开同一系列时可见。点击手动关联条目旁的 **×** 可解除关联，已下载文件不受影响。
- 默认勾选当前季。勾选多个季或点击**全选**，确认总集数、画质和保存目录后，点击**下载所选**。每季下载全部可用分集，按列表顺序加入队列，分别生成带章节的 MP4。各季可独立暂停、重试或取消。单季指定集数仍使用原有**选集下载**入口。

### 排查集数不一致

选季页会按剧集编号核对各季详情。若整季任务的集数与分集清单不符，程序会再次查询单季详情。只有确认已到清单末页、单季总数一致、集号从 1 连续到末集且分集身份有效，才会校正整季下载范围。手动指定的集数不会自动调整。下载后若清单发生变化，程序仍会停止合并。

点击任务中的 **展开日志**，可按时间查看任务、集数来源、清单范围、分页状态、缓存命中、批次退出码、重试和合并耗时。遇到问题可点击 **复制日志**，分享前请检查剧名及其他个人信息。

### 排行榜

![排行榜界面](预览/21-rank.png)

1. 在侧栏点 **排行榜**，也可以按 **Ctrl+R**。第一次打开时联网读取红果作品分类和榜单，优先显示「全部」下的热播榜。平台调整分类时以实际结果为准。小窗口下用下拉框切换榜单。
2. 滚动到列表底部自动翻页。每项展示海报、剧名、集数和平台原始指标（如热度、评分、期待人数）。推广单独标注，正式排名按跨页位置扣除推广位。涨跌只在平台返回变动信息时显示。推荐结果可能因人而异。
3. 点击 **选集下载**，或在列表中用方向键选中后按 **回车**。应用联网按剧集 ID 核对详情，使用核验后的剧名和集数创建待确认任务。沿用上个任务的画质和目录，集数留空表示全集。只有点击 **开始下载** 才会提交。已有未完成的同剧任务时可以切回原任务。没有分集信息的作品暂不可选集。
4. **Ctrl+W** 从榜单返回当前任务，切换页面不会暂停下载。再次打开保留当前分类、榜单和浏览位置。**F5** 刷新当前榜单，刷新成功后从第一页重新显示。

榜单按分类和榜单组合缓存 15 分钟，时间为本机成功读取首页的时间。刷新失败时保留已有列表及时间提示。网络恢复后点刷新即可重试。海报按需获取，最多 4 路并行，缩略图缓存上限 200 MiB。离线时未缓存的图片显示占位。榜单和缩略图位于 Qt 应用缓存目录的 `rank-v1`，与分集缓存分开。关闭应用后可以单独清理该目录。仅在有权保存时使用下载功能。

[浅色榜单](预览/21-rank.png) · [深色榜单](预览/22-rank-dark.png) · [窄窗口](预览/23-rank-narrow.png) · [选集确认](预览/24-rank-task.png)

## 分集与成片完整性检查

**缺少平台分集 ID 的旧缓存会保留，使用时重新下载。**桌面版在保存目录、命令行在分集根目录下使用独立的 `.hongguo-cache/v2/<剧集ID>-<画质>/`。请预留新缓存和合并临时文件的空间。要直接使用已有明文文件，可显式运行本地 `merge`，不会联网。

- 在线下载会核对剧集与分集 ID、集号和来源清单。只合并本次选中的分集，按集号从小到大排列。首次下载和复用都检查文件大小、SHA-256、完整音视频流指纹和时长。
- 不同集号的文件完全相同，或两条音视频流都相同，会重试涉及的分集。该检查可以识别仅容器元数据变化的副本，不判断相似画面、局部重复或重新编码后的内容。
- 实际时长偏差超过 2 秒和来源时长 2% 中的较大值时重试。没有可信参考时长且不足 15 秒时只提醒。每集的网络和内容异常共用两次额外重试，无法确认的分集不会进入成片。
- 在目标卷暂存并完成整片解码、时间戳、音视频时长差、章节编号与边界检查，成功后才发布。命令行与桌面版都拒绝覆盖同名文件。使用 `--no-chapters` 时不写章节。

[历史分集校验记录](VALIDATION-2.1.0.md)

## Windows 安装与多任务下载

[便携版 1.0.6 ZIP](https://github.com/st2eam/hongguo-export/releases/download/v1.0.6/hongguo-export-1.0.6-windows-x64-portable.zip) 适用于 Windows 10/11 x64。完整解压后双击 **HongguoDownloader.exe**，无需另外安装 Python、Qt 或 FFmpeg。不要只复制 EXE，其余文件夹包含运行组件。若手上只有源码，可在安装本节下方的 GUI 依赖后，将 PyInstaller 安装到同一虚拟环境，并用 `scripts/build_portable.py --ffmpeg <Gyan FFmpeg 构建根目录>` 生成 ZIP。

下载时点侧栏的 **新建任务** 或按 **Ctrl+N**，即可继续解析其他链接。左侧按状态分组，右侧显示所选任务的表单、进度、日志和结果。按 **Ctrl+B** 切换侧栏，按 **Ctrl+Tab** 切换任务，按 **Ctrl+W** 关闭当前任务。点击开始下载后，任务按提交顺序自动执行。切换任务或最小化窗口不会中断下载。关闭整个程序会提示取消所有未完成的任务，队列不会跨重启恢复。

桌面版每批最多下载 6 集，同一任务按批次顺序传输。下载期间最多 4 个校验线程检查已到达的文件。临时网络错误会降低并发，缺失分集最多再试 2 次。上一部剧开始合并时，下一项可以开始下载，同时最多运行两个导出任务。同剧同画质会等待前一项完全结束。暂停会保留下载位置，排队任务等待当前下载继续或取消，其他链接仍可解析。

## Windows 图形界面（从源码运行）

GUI 和原命令行可以独立使用。GUI 用 PySide6，建议 Python 3.12。下载使用随项目提供的 `ohg`，合并需要 FFmpeg 和 FFprobe。[多任务界面预览](预览/06-downloading.png)和[窄屏预览](预览/11-drawer.png)使用演示数据。

首次使用，在项目目录的 PowerShell 里安装 GUI 依赖：

```powershell
uv venv --python 3.12
uv pip install --python .venv\Scripts\python.exe -r requirements-gui.txt
winget install --id Gyan.FFmpeg.Essentials --exact  # 已装 FFmpeg 可跳过
```

没有 `uv` 时，可用 Python Launcher：

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-gui.txt
```

双击 [Launch-Downloader.cmd](Launch-Downloader.cmd)，或运行 `.\.venv\Scripts\python.exe .\scripts\hg_gui.py`。如果刚安装 FFmpeg 且程序提示找不到媒体工具，重开终端或重新登录 Windows 让 `PATH` 生效。

1. 粘贴单条红果 App 分享短链、整段分享文案，或能解析出剧集的红果 HTTPS 视频页面（`novelquickapp.com`），点 **解析**。直链 MP4、HLS 和其他网站不在支持范围内。
2. 确认剧名和集数，选全集或指定集数（如 `5` 或 `1-10,12`）、画质及保存文件夹，点 **开始下载**。
3. 下载百分比按**已完成集数**计算。已下载体积和速度基于已写入并核验的分集，不是网卡实时流量；总大小和剩余时间是估算，数据不足时显示 `—`。下载之后还会单独显示合并和体检阶段。
4. **暂停**会等已启动的批次处理完，**继续**只下载未完成分集。**取消**会停止当前任务进程并保留已确认分集。已确认分集存放在所选目录的 `.hongguo-cache` 中，同剧、同画质在同一目录重试时可复用。分集内部不支持按字节断点续传。
5. 只在合并并校验成功后生成最终 MP4；不会覆盖同名成片。失败时展开日志查看原因。视频不默认重新编码，「最高可用」代表平台提供的片源档位，不保证高码率。

成片默认按 `剧名_第N季_画质.mp4` 命名，例如 `全球终考_第3季_1080p.mp4`。无季号时省略该段，例如 `短剧名_best.mp4`。最高可用和最低可用分别记为 `best` 和 `worst`。整季和指定集数使用相同的命名规则，若要保留同一季、同一画质的多个选集版本，请分目录保存。

## 界面与验证

[设计与动效规范](DESIGN.md) · [产品约束](PRODUCT.md) · [历史界面验收记录](VALIDATION.md) · [全部界面预览](预览/contact.png)

侧栏底部选择跟随系统、深色或浅色。动画遵循系统减少动态效果设置。分集下载进度达到 100% 后仍需合并和体检，应用收到发布成功事件才显示成片操作。退出后保留已确认的分集缓存，排队状态不保留。

## 速度测试（历史引擎基线）

在项目根目录运行 `python scripts/benchmark_download.py <剧集ID> --episodes 1-18 --rounds 2`。每轮都会联网下载两次指定分集，消耗相应流量。脚本交替运行旧版和新版桌面下载流程，每次使用独立临时目录，核对文件大小和 SHA-256 后清理。统计范围从开始下载到分集校验和缓存写入完成，不含分享链接解析、合并和整片解码。

| 同机测试 | 旧版有效吞吐 | 新版有效吞吐 | 倍数 |
|---|---:|---:|---:|
| 前 18 集，两轮中位数 | 4.33 MB/s | 10.47 MB/s | 2.42× |
| 前 36 集，一轮 | 5.24 MB/s | 12.72 MB/s | 2.43× |

测试使用剧集 `7706131163806436377` 的最高可用画质。MB/s 按十进制计，界面使用 MiB/s。结果取决于片源、网络和设备，不能据此确定宽带上限。命令行 `new` 与桌面版共用分批下载逻辑。`--jobs` 为每批内部的并发上限，默认 12，每批最多 6 集，批次按顺序传输。

## 安装到其它电脑（命令行）

1. 把整个 `hongguo-export/` 文件夹拷过去（或解压 zip）。
2. 确认有 ffmpeg：

   ```bash
   ffmpeg -version
   ```

   没有就装：

   - macOS: `brew install ffmpeg`
   - Windows: `winget install Gyan.FFmpeg`，装完重开终端
   - Linux: `sudo apt install ffmpeg`

3. 跑一次：

   ```bash
   python3 scripts/hg_skill.py setup
   # Windows: py -3 scripts\hg_skill.py setup
   ```

4. 下载一部：

   ```bash
   python3 scripts/hg_skill.py new "https://novelquickapp.com/s/XXXX/"
   ```

## 安装成 agent skill

不同 agent 的技能目录不同，放进去即可：

| Agent | 目录 |
|---|---|
| Codex | `~/.codex/skills/hongguo-export/` |
| Claude Code | `~/.claude/skills/hongguo-export/` |
| 其它支持 SKILL.md 的 agent | 按其文档放到 skills 目录 |

也可以不安装，直接把文件夹路径告诉 agent，让它运行 `scripts/hg_skill.py`。

## 需要用户提供什么

发一条红果 App 的分享链接即可，形如：

```
https://novelquickapp.com/s/XXXX/
```

红果 App：打开剧集 → 分享 → 复制链接。整段分享文案直接粘贴也可以，脚本会自动抓 URL。
也可以给剧集 ID 或精确剧名。

## 常用命令

```bash
# 新剧（分享链接 / 剧集 ID / 剧名）
python3 scripts/hg_skill.py new "<链接>"
python3 scripts/hg_skill.py new "<链接>" --quality 720p
python3 scripts/hg_skill.py new "<链接>" --episodes 1-10
python3 scripts/hg_skill.py new "<链接>" --h264

# 已有 hgplayer 缓存
python3 scripts/hg_skill.py cache 7711774188112972825

# 明文分集目录
python3 scripts/hg_skill.py merge ./episodes ./out.mp4
python3 scripts/hg_skill.py merge ./episodes ./selected.mp4 --episodes 1,3,5
python3 scripts/hg_skill.py cache 7711774188112972825 --episodes 1,3,5

# 体检
python3 scripts/hg_skill.py verify ./out.mp4
python3 scripts/hg_skill.py verify ./out.mp4 --full
```

## 本地选集

`merge` 和 `cache` 默认要求从第 1 集到目录内最大集号连续，缺口会列出并停止。明确选择部分集可用 `--episodes 1,3,5`，章节保留原集号。文件名使用 `第001集.mp4`、`001.mp4` 或 `EP01.mp4` 等可识别格式。重号、无法识别集号、缺少所选文件或所需侧车时停止。请将成片放在分集目录之外。

本地整理不读取在线清单，无法确认剧集归属或推断最后一集之后是否有遗漏。若知道全剧应为 71 集，可用 `--episodes 1-71` 明确要求末集存在。发现内容重复或异常时，先检查文件再重试。`cache` 使用本次独立的临时目录，不读取历史 `clear_*` 中的文件。

## 输出

- 默认成片保存在当前目录，文件名为 `剧名_第N季_画质.mp4` 或 `剧名_画质.mp4`。可用 `--out` 指定输出路径。
- 命令行分集根目录默认是 `~/Downloads/hongguo/<剧集ID>/`，可用 `--raw` 调整，实际缓存位于其下的 `.hongguo-cache/v2/`
- 章节：每集一个 chapter，IINA/VLC/PotPlayer 可直接跳集

## 验收

- 视频为 HEVC 或 AVC，音频为 AAC，无 `encv/enca/senc/saiz/saio/pssh/tenc`
- 视频 DTS 回退 0
- 音视频时长差 < 0.5s
- 每次导出均完整解码，`--full` 额外运行 FFmpeg 警告检查
- macOS 上独立 `verify` 在 QuickLook 可用时还会检查缩略图

## 注意

- 侧车 `<文件>.mp4.json` 是密钥载体，不能删。
- 分享链接对应哪一季就下哪一季；多季剧要换链接。
- 清晰度只在重新下载时能选；已有缓存无法变出更高分辨率。
- 本工具只处理用户有权访问/备份的内容。
