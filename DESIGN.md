---
name: 红果视频下载器
description: Windows 多任务工作台与 beUI 迁移规范
colors:
  window: "#FCFCFC"
  window-dark: "#151515"
  panel: "#F5F5F5"
  panel-dark: "#1C1C1C"
  field: "#FFFFFF"
  field-dark: "#212121"
  text: "#0B0B0B"
  text-dark: "#F2F2F2"
  muted: "#636363"
  muted-dark: "#A1A1A1"
  disabled: "#858585"
  disabled-dark: "#868686"
  outline: "#DEDEDE"
  outline-dark: "#333333"
  frame: "#EDEDED"
  frame-dark: "#272727"
  hover: "#EEEEEE"
  hover-dark: "#292929"
  pressed: "#E5E5E5"
  pressed-dark: "#353535"
  accent: "#171717"
  accent-dark: "#F5F5F5"
  accent-hover: "#303030"
  accent-hover-dark: "#E1E1E1"
  accent-pressed: "#0B0B0B"
  accent-pressed-dark: "#CCCCCC"
  on-accent: "#FAFAFA"
  on-accent-dark: "#151515"
  tint: "#E7E7E7"
  tint-dark: "#343434"
  on-tint: "#171717"
  on-tint-dark: "#F5F5F5"
  focus: "#007778"
  focus-dark: "#00DFE1"
  error: "#B22229"
  error-dark: "#FF8185"
  error-bg: "#FDE9E9"
  error-bg-dark: "#381E20"
  success: "#007843"
  success-dark: "#47DA96"
  success-bg: "#DFF7EC"
  success-bg-dark: "#143226"
  track: "#E4E4E4"
  track-dark: "#343434"
  aqua: "#00C5C7"
  aqua-dark: "#00DFE1"
typography:
  body:
    fontFamily: "Segoe UI Variable, Segoe UI Variable Text, Segoe UI, Microsoft YaHei UI, Microsoft YaHei"
    fontSize: "14px"
    fontWeight: 400
  hint:
    fontFamily: "Segoe UI Variable, Segoe UI Variable Text, Segoe UI, Microsoft YaHei UI, Microsoft YaHei"
    fontSize: "12px"
    fontWeight: 400
  action:
    fontFamily: "Segoe UI Variable, Segoe UI Variable Text, Segoe UI, Microsoft YaHei UI, Microsoft YaHei"
    fontSize: "14px"
    fontWeight: 600
  title:
    fontFamily: "Segoe UI Variable, Segoe UI Variable Text, Segoe UI, Microsoft YaHei UI, Microsoft YaHei"
    fontSize: "20px"
    fontWeight: 600
  headline:
    fontFamily: "Segoe UI Variable, Segoe UI Variable Text, Segoe UI, Microsoft YaHei UI, Microsoft YaHei"
    fontSize: "24px"
    fontWeight: 600
  display:
    fontFamily: "Segoe UI Variable, Segoe UI Variable Text, Segoe UI, Microsoft YaHei UI, Microsoft YaHei"
    fontSize: "28px"
    fontWeight: 600
  number:
    fontFamily: "Segoe UI Variable, Segoe UI Variable Text, Segoe UI, Microsoft YaHei UI, Microsoft YaHei"
    fontSize: "32px"
    fontWeight: 600
rounded:
  meter: "4px"
  notice: "10px"
  selection: "12px"
  panel: "16px"
  toast: "18px"
  button: "20px"
  field: "22px"
spacing:
  tight: "3px"
  small: "6px"
  base: "8px"
  grid: "12px"
  section: "16px"
  dialog: "24px"
  wide: "32px"
components:
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.on-accent}"
    rounded: "{rounded.button}"
    typography: "{typography.action}"
    height: "40px"
  button-secondary:
    backgroundColor: "{colors.field}"
    textColor: "{colors.text}"
    rounded: "{rounded.button}"
    height: "40px"
  button-quiet:
    textColor: "{colors.text}"
    height: "40px"
  button-danger:
    backgroundColor: "#BB2029"
    textColor: "#FFFFFF"
    height: "40px"
  input:
    backgroundColor: "{colors.field}"
    textColor: "{colors.text}"
    rounded: "{rounded.field}"
    height: "44px"
    padding: "6px 15px"
  task-row:
    backgroundColor: "{colors.field}"
    rounded: "{rounded.selection}"
    height: "56px"
  meter:
    backgroundColor: "{colors.track}"
    rounded: "{rounded.meter}"
    height: "8px"
  composer:
    backgroundColor: "{colors.field}"
    rounded: "{rounded.panel}"
    padding: "14px 16px 12px"
---

# 红果视频下载器 · beUI 设计与动效规范

## 1 视觉语言

**让用户一眼看清当前任务和下一步操作**

左侧按状态组织任务，右侧每次只显示一个工作区。首次只需粘贴分享文案，解析成功后再选集数、画质和目录。

中性底色承载正文。黑白主按钮提示下一步，青色表示分集进度，绿色只用于成片成功。图标、文字和数值共同表达状态。

- 任务之间保留各自的表单、日志和结果。
- 进度来自已确认分集数。
- 折叠侧栏后仍能通过图标和提示定位任务。

[DOC] 为 beUI 公开文档与演示，[CODE] 为可查源码，[MEASURE] 为指定环境实测，[ADAPT] 为本项目选用值或网站迁移建议，[UNKNOWN] 为证据不足。文首 YAML 与 Qt 列为 [CODE][ADAPT]，尺寸按 Qt 逻辑 px 记，网页用 CSS px。浅色在前、深色在后。色号后两位为透明度时采用 RRGGBBAA。未标延迟的即时更新为 0 ms，异步服务的等待时间由实际任务决定。

### V1 · 官网主题与语义别名

[DOC] [Theme setup](https://beui.dev/docs/theme) 的 `:root` 与 `.dark`，可对照 [theme.css](https://beui.dev/theme.css)。[ADAPT] 右列按各模式解析引用，将 OKLCH 转为线性 sRGB，逐通道裁到 [0,1]，再按 sRGB 传递函数编码，与 alpha 分别四舍五入到 8 位。结果是未合成的移植值，浏览器色域映射和底色混合可能改变截图像素。

| 变量 | :root | .dark | [ADAPT] sRGB 浅 / 深 |
|---|---|---|---|
| [DOC] `--background` | `oklch(99% 0 0)` | `#151515` | #FCFCFC / #151515 |
| [DOC] `--foreground` | `oklch(15% 0 0)` | `oklch(96% 0 0)` | #0B0B0B / #F2F2F2 |
| [DOC] `--card` | `oklch(97% 0 0)` | `#1c1c1c` | #F5F5F5 / #1C1C1C |
| [DOC] `--muted-foreground` | `oklch(50% 0 0)` | `oklch(62% 0 0)` | #636363 / #868686 |
| [DOC] `--border` | `oklch(15% 0 0 / 0.06)` | `rgb(255 255 255 / 0.05)` | #0B0B0B0F / #FFFFFF0D |
| [DOC] `--border-strong` | `oklch(15% 0 0 / 0.12)` | `rgb(255 255 255 / 0.1)` | #0B0B0B1F / #FFFFFF1A |
| [DOC] `--accent-fg` | `oklch(15% 0 0)` | `#151515` | #0B0B0B / #151515 |
| [DOC] `--neon` | `oklch(80% 0.22 145)` | 同左 | #45E059 / #45E059 |
| [DOC] `--danger` | `oklch(62% 0.22 25)` | 同左 | #EE343B / #EE343B |
| [DOC] `--success` | `oklch(70% 0.18 155)` | 同左 | #00BE6A / #00BE6A |
| [DOC] `--warning` | `oklch(78% 0.18 75)` | 同左 | #F9A300 / #F9A300 |
| [DOC] `--glass-bg` | `oklch(99% 0 0 / 0.55)` | `rgb(28 28 28 / 0.55)` | #FCFCFC8C / #1C1C1C8C |
| [DOC] `--glass-border` | `oklch(15% 0 0 / 0.08)` | `rgb(255 255 255 / 0.08)` | #0B0B0B14 / #FFFFFF14 |
| [DOC] `--glass-strong-bg` | `rgb(255 255 255 / 0.7)` | `rgb(28 28 28 / 0.6)` | #FFFFFFB3 / #1C1C1C99 |
| [DOC] `--glass-thin-bg` | `rgb(255 255 255 / 0.45)` | `rgb(21 21 21 / 0.45)` | #FFFFFF73 / #15151573 |
| [DOC] `--card-foreground` | `var(--foreground)` | 同左 | #0B0B0B / #F2F2F2 |
| [DOC] `--popover` | `var(--card)` | 同左 | #F5F5F5 / #1C1C1C |
| [DOC] `--popover-foreground` | `var(--foreground)` | 同左 | #0B0B0B / #F2F2F2 |
| [DOC] `--primary` | `#171717` | `#f5f5f5` | #171717 / #F5F5F5 |
| [DOC] `--primary-foreground` | `#fafafa` | `#151515` | #FAFAFA / #151515 |
| [DOC] `--secondary` | `var(--card)` | 同左 | #F5F5F5 / #1C1C1C |
| [DOC] `--secondary-foreground` | `var(--foreground)` | 同左 | #0B0B0B / #F2F2F2 |
| [DOC] `--muted` | `var(--card)` | 同左 | #F5F5F5 / #1C1C1C |
| [DOC] `--accent` | `oklch(72% 0.18 195)` | `oklch(80% 0.18 195)` | #00C5C7 / #00DFE1 |
| [DOC] `--accent-foreground` | `var(--accent-fg)` | 同左 | #0B0B0B / #151515 |
| [DOC] `--destructive` | `var(--danger)` | 同左 | #EE343B / #EE343B |
| [DOC] `--input` | `var(--border)` | 同左 | #0B0B0B0F / #FFFFFF0D |
| [DOC] `--ring` | `var(--border-strong)` | 同左 | #0B0B0B1F / #FFFFFF1A |

[DOC] Tailwind v4 的 `@theme inline` 将以下后缀同名映射为 `--color-后缀 → var(--后缀)`。`border`、`border-strong`、`neon`、`success`、`warning`、`background`、`foreground`、`card`、`card-foreground`、`popover`、`popover-foreground`、`primary`、`primary-foreground`、`secondary`、`secondary-foreground`、`muted`、`muted-foreground`、`accent`、`accent-foreground`、`destructive`、`input`、`ring`。玻璃、danger 和 accent-fg 使用原始变量，后两者经 destructive 和 accent-foreground 暴露。

### V2 · Windows 颜色映射

[CODE][ADAPT] [Theme、apply_theme、_windows_contrast_theme](scripts/hg_gui_theme.py)。Qt 的 `accent` 接官网 `--primary`，`aqua` 接 `--accent`。描边、状态、焦点和文字按桌面可读性单独取值。没有使用 neon 或 warning 着色的任务状态。

| Qt 属性 | 浅色 | 深色 | 用途 / 官网对应 |
|---|---|---|---|
| [CODE] `window` | #FCFCFC | #151515 | 主画布 / background |
| [CODE] `panel` | #F5F5F5 | #1C1C1C | 侧栏、日志 / card |
| [CODE] `field` | #FFFFFF | #212121 | 编辑区与次按钮 |
| [CODE] `text` | #0B0B0B | #F2F2F2 | 正文 / foreground |
| [CODE] `muted` | #636363 | #A1A1A1 | 说明、占位符 / muted-foreground |
| [CODE] `disabled` | #858585 | #868686 | 禁用文本 |
| [CODE] `outline` | #DEDEDE | #333333 | 字段边线 |
| [CODE] `frame` | #EDEDED | #272727 | 结构分隔线 |
| [CODE] `hover` | #EEEEEE | #292929 | 次按钮悬停 |
| [CODE] `pressed` | #E5E5E5 | #353535 | 选择器按下 |
| [CODE] `accent` | #171717 | #F5F5F5 | 主按钮 / primary |
| [CODE] `accent_hover` | #303030 | #E1E1E1 | 主按钮悬停 |
| [CODE] `accent_pressed` | #0B0B0B | #CCCCCC | 预留，按钮按压用缩放 |
| [CODE] `on_accent` | #FAFAFA | #151515 | 主按钮文字 / primary-foreground |
| [CODE] `tint` | #E7E7E7 | #343434 | 深色选中行、普通状态块 |
| [CODE] `on_tint` | #171717 | #F5F5F5 | 普通状态图标 |
| [CODE] `focus` | #007778 | #00DFE1 | 焦点描边 |
| [CODE] `error` | #B22229 | #FF8185 | 错误、失败 |
| [CODE] `error_bg` | #FDE9E9 | #381E20 | 错误提示底 |
| [CODE] `success` | #007843 | #47DA96 | 已发布、核验通过 |
| [CODE] `success_bg` | #DFF7EC | #143226 | 成功图标底 |
| [CODE] `track` | #E4E4E4 | #343434 | 进度底轨 |
| [CODE] `aqua` | #00C5C7 | #00DFE1 | 分集进度、胶片 / accent |

[CODE] Windows 高对比度优先于用户偏好。GetSysColor 的 5、8、13、14、17 分别提供底色、正文、选中底、选中文字和禁用文字。亮度 <128 视作深色。普通状态以 tint / on_tint 配对，失败与成功改用相应背景和文字。浅色危险确认单独使用 #BB2029 / #FFFFFF，深色使用 error / #151515，属于固定色例外。

### V3 · 表面、描边与阴影

| 来源 / 层 | 取值与应用 |
|---|---|
| [DOC] [glass](https://beui.dev/docs/theme) | glass-bg、背景模糊 20 px、饱和度 160%、glass-border 实线 1 px。内阴影 x/y/模糊/扩散为 0/1/0/0 px，白 6%（#FFFFFF0F）。外阴影 0/24/60/−24 px，黑 45%（#00000073）。 |
| [DOC] glass-strong / glass-thin | 各用同名前缀的 bg，背景模糊 16 / 12 px。thin 加 1 px glass-border。strong 自身未设边与阴影。 |
| [CODE][ADAPT] Qt | 主画布、侧栏、字段均为不透明平面，背景模糊 0 px，常驻阴影 0 层。侧栏右边线和日志横线为 1 px frame。抽屉遮罩 #00000050。确认面板圆角 16 px，1 层 Qt 阴影，偏移 (0,6) px、模糊半径 24 px、#00000020。 |

### V4 · 中文层级与图标

[CODE][ADAPT] [ui_font、_glyph](scripts/hg_gui_theme.py) 按已安装字体依次选 Segoe UI Variable → Segoe UI Variable Text → Segoe UI → Microsoft YaHei UI → Microsoft YaHei。默认 14 px / 400。[_label](scripts/hg_gui.py) 的 size 按 round(size × 4/3) 取整，[自绘控件](scripts/hg_widgets.py) 直接用 px。字号表给出转换后的数值。

| 用途 | 字号 px / 字重 | 行框和溢出 |
|---|---|---|
| [CODE] 分集百分比、新建下载、阶段 | 32 / 600、28 / 600、24 / 600 | 百分比最小高 48 px，宽度按“100%”字宽 + 5 px |
| [CODE] 已解析剧名、确认弹窗标题、侧栏品牌及任务区剧名 | 20 / 600、18 / 600、16 / 600 | 剧名 1 行，右省略 |
| [CODE] 指标数值、字段标签与按钮、普通说明 | 15 / 600、14 / 600、14 / 400 | 详情最多 2 行，行内错误换行 |
| [CODE] 任务行标题、状态、分组、快捷提示 | 14 / 500（选中 600）、12 / 400、12 / 600、12 / 400 | 任务标题与状态行框各高 21 / 19 px |
| [ADAPT] 网站中文字体回退 | 上述字体后接 PingFang SC、Noto Sans SC、sans-serif | 12/14/15/16/18/20/24/28/32 px 依次配 18/20/22/24/26/28/32/36/40 px 行高，字距 0 px |

[CODE] 图形按 24 × 24 px 坐标绘制，描边 1.65 px 等比缩放，圆头圆角。按钮、折叠箭头 16 px，主题 18 px，任务行 20 px，进度环内 16 px。阶段块 48 × 48 px、圆角 10 px、图标 24 px。保留 [应用图标](assets/app-icon.ico)，侧栏显示 34 × 34 px。初始插图 FilmMark 为 124 × 92 px，中心 (62,45) px，双层胶片各 72 × 52 px、圆角 12 px、边 2 px，分别旋转 −14° / +8° 后偏移 (−8,−5) / (6,4) px。

### V5 · 浏览器基准

[MEASURE] 2026-12-12，Windows x64、Chrome 158.0.8127.108、1440 × 900 CSS px、DPR 1、根字号 16 px。在对应组件演示加载后对可见控件读取 `getComputedStyle`。宽度包含当时英文文案，仅用作核验。表中字号与行高单位为 px，圆角取实际可见半径，上限为短边的一半。下列元素 `box-shadow` 实测均为 `none`。

| [MEASURE] 组件与测点 | 宽 × 高 px | 半径 px | 字号 / 行高 px |
|---|---:|---:|---:|
| [Sidebar](https://beui.dev/components/motion/animated-sidebar) · Inbox 行 | 231 × 36 | 18 | 14 / 20 |
| [Button](https://beui.dev/components/motion/button/base) · Continue | 124.516 × 40 | 20 | 14 / 20 |
| 同页 Small | 55.2812 × 32 | 16 | 12 / 16 |
| [Select](https://beui.dev/components/motion/select/default) · Next.js 触发器 | 224 × 40 | 20 | 14 / 20 |
| 同页选项 | 208 × 32 | 8 | 14 / 20 |
| [Input](https://beui.dev/components/motion/input) · 内层输入元素 | 318 × 42 | 0 | 16 / 24 |
| [Theme Toggle](https://beui.dev/components/motion/theme-toggle) · 图标按钮 | 42 × 42 | 21 | 16 / 24 |
| [Download Button](https://beui.dev/micro-interactions/download-button) · 展开态 | 192 × 40 | 20 | 14 / 20 |
| [Copy Button](https://beui.dev/micro-interactions/copy-button) · Copy | 81.4688 × 32 | 16 | 14 / 20 |
| [Tooltip](https://beui.dev/components/motion/tooltip) · Right 触发器 | 80 × 40 | 20 | 12 / 16 |
| [Action Swap](https://beui.dev/components/motion/action-swap/blur) · Copy link | 118.203 × 40 | 20 | 14 / 20 |

[CODE] C03 外层字段 `h-11 rounded-full border` 高 44 px，含上下边线各 1 px，内层 42 px。由 40 px 的 h-10 及 44 px 的 h-11 可交叉核对默认步长为 4 px。[ADAPT] 在缩放比例为 1、1.25、1.5、2 的桌面，1 个 Qt 逻辑 px 分别对应 1、1.25、1.5、2 个设备像素，只在绘制到设备时取整。

## 2 每个组件的核心交互动作

[DOC] 第一列链接指向交互参考。[CODE][ADAPT] 后两列对应 [DownloaderWindow、MainWindow、TaskSummary](scripts/hg_gui.py)、[自绘组件](scripts/hg_widgets.py) 与 [ComboBox](scripts/hg_gui_theme.py) 的桌面实现。按键沿用 Qt 控件语义，Tab / Shift+Tab 在可用控件间移动。所有动画共享 M3 降级规则。

| ID / 官网组件 | [CODE][ADAPT] 触发 → 目标 | [CODE][ADAPT] 反馈与例外 |
|---|---|---|
| C01 [Animated Sidebar](https://beui.dev/components/motion/animated-sidebar) | 切换列表或 Ctrl+B → 宽窗折叠，窄窗打开抽屉。Esc、遮罩、关闭键或选中任务收起抽屉。点行或 Space → 切换工作区，Ctrl+Tab / Ctrl+Shift+Tab 按创建顺序循环。 | 选中底随行移动，圆角 12 px。焦点 1.5 px，高对比度选中框 2 px。展开时聚焦关闭键，主区禁用。选中后依阶段聚焦链接、开始或阶段标题。见 L1、M2。 |
| C02 [Button Base](https://beui.dev/components/motion/button/base) | 点击或 Space → 触发一次操作。Ctrl+N 新建，仅继承目录和画质。Ctrl+W 关闭当前项，最后一项走退出流程。 | 主、次、无底、危险 4 种。常规 / 小号命中高 44 / 36 px，左右内缩 1 px、上下 2 px，绘制高 40 / 32 px，半径 20 / 16 px。文字宽 + 32 px，有图标再加 24 px。次按钮边 1 px，焦点 2 px，禁用且非忙碌时透明度 50%。见 M2。 |
| C03 [Input](https://beui.dev/components/motion/input) | Ctrl+L 定位可编辑分享框，粘贴按钮替换全文，Ctrl+Enter 解析。空输入或空剪贴板 → 就地报错。重写链接 → 清空解析结果、任务进度、成片和日志。集数留空为全集，支持 1-5,8。浏览 → 系统目录选择器。 | 分享框外圆角 16 px、边 1 px，聚焦换 focus，错误换 error。单行高 44 px、半径 22 px、内距上下 6 / 左右 15 px。悬停边改 muted，聚焦边 2 px，内距减至 5 / 14 px。Tab 移出分享框。见 C08、L2。 |
| C04 [Select](https://beui.dev/components/motion/select/default) | 点击或 Alt+↓ → 原生列表，↑↓ 选择、Enter 提交、Esc 关窗。画质依次为最高可用、1080p、720p、540p、480p、360p、最低可用。 | 高 44 px，圆角 22 px，文字左 16 px、右留 30 px，下箭头 16 px。建议宽为最长文字 + 58 px，最小建议宽取该值与 94 px 的较小值。按下填 pressed，焦点 2 px。见 C13。 |
| C05 [Collapsible](https://beui.dev/components/motion/collapsible) | 有日志才显示开关。点击或 Space → 展开 / 收起，文字和箭头同步替换。 | 工具按钮圆角 16 px、内距 6 × 10 px（垂直 × 水平），聚焦边 1 px。只读区高 6 × 字体行距 + 20 px，最多 350 段，任意位置换行。见 M2。 |
| C06 [Center Morph Modal](https://beui.dev/components/motion/center-morph-modal) | 停止解析、移出队列、取消下载、关闭进行中任务或退出全部 → 窗口模态确认。默认“返回”，Esc 驳回。确认退出 → 先取消排队，再取消执行中任务，全部结束才退出。 | 对话框宽 min(父窗口宽,440 px)、高 260 px，稳定面板内缩 20 px，内容内距 24 px，间距 12 px。驳回单任务取消后焦点返还取消按钮。保留已确认分集。 |
| C07 [Theme Toggle](https://beui.dev/components/motion/theme-toggle) | 展开侧栏选跟随系统 / 浅色 / 深色，紧凑侧栏点击图标按这 3 档循环 → QSettings 保存并同步所有任务。 | 主题文字左 42 px。配色和标题栏即时切换，只替换图标和选项内容。系统高对比度覆盖偏好。 |
| C08 [Alert](https://beui.dev/components/motion/alert) | 集数非法、目录为空 → 错误关联字段，聚焦并滚动至可见，编辑时清除。后台失败 → 显示说明与重试或修改入口。 | 字段错误上距 5 px。操作异常提示用 error_bg，圆角与内距各 10 px。失败详情最多 2 行，保留日志。支持时用 QAccessible 播报。 |
| C09 [Animated Toast Stack](https://beui.dev/components/motion/animated-toast-stack) | 复制日志或路径 → 当前工作区底部显示短消息。 | 底部距 24 px、水平居中，内距 8 × 18 px，圆角 18 px，accent / on_accent。每次独立创建，连续触发可能叠在同一位置。 |
| C10 [Tooltip](https://beui.dev/components/motion/tooltip) | 悬停任务行、快捷按钮、截断文本、成片路径或速度说明 → 原生提示框。 | field 底、text 字、outline 边 1 px、内距 4 px。任务行和截断标题同时保留完整可访问名称。 |
| C11 [Loader](https://beui.dev/components/motion/loader) | 解析提交 → 输入只读、粘贴与解析禁用，箭头替换成旋转弧。收到结果或取消 → 停转。 | 图标位 16 px，弧直径 14 px、笔宽 1.8 px、跨度 260°。不用假进度。 |
| C12 [Number Ticker](https://beui.dev/components/motion/number/ticker) | 分集事件 → 更新整数百分比、已完成集数、下载量、预计大小、速度、剩余时长。 | 令 r=done/total，total>0 才展示。进度值为 floor(1000r) 限定到 0…1000，显示 floor(进度值/10)%。暂停和取消中速度、剩余显示“—”。体积以 1024 进位，B 以上 1 位小数。 |
| C13 [Dropdown Menu](https://beui.dev/components/motion/dropdown-menu) | 画质或主题菜单打开 → 定位选中行。桌面复用 C04 原生列表，无二级操作菜单。 | 菜单边 1 px、内距 4 px，选项最小高 36 px、水平内距 8 px，选择底 tint。键盘同 C04。 |
| C14 [Action Swap Blur](https://beui.dev/components/motion/action-swap/blur) | 暂停 → 暂停中 → 服务确认后可继续。继续 → 继续中 → 下载中。等待确认时锁定重复操作。 | 暂停键宽 max(120 px, “继续下载”字宽 + 56 px)，暂停后升为主按钮。图标 pause / play 与文字同步替换，Qt 模糊 0 px。 |
| C15 [Download Button](https://beui.dev/micro-interactions/download-button) | 开始下载 → 校验设置、提交当前任务。排队显示等待，下载时按已确认分集填充。合并和体检显示阶段文案，收到下载 finished.success 才收成勾选。 | 开始按钮宽 192 px，状态胶囊另占 192 × 40 px，沿进度边界裁切反色文字。成功且有路径 → 只读路径、打开视频和文件夹。打开失败则提示复制路径。 |
| C16 [Copy Button](https://beui.dev/micro-interactions/copy-button) | 点击或 Space → 写入剪贴板，显示勾选并触发 C09。日志复制可见的脱敏纯文本，路径复制完整本机路径。 | 日志按钮高 36 px，路径按钮 36 × 36 px。日志有新内容时复位。事件消息脱敏后最多 2000 字再加省略号。 |
| C17 [Status Icon](https://beui.dev/micro-interactions/status-icon) | 状态事件 → 更新图标、标题、任务分组和可用操作。排队用时钟，合并用汇流箭头，体检用盾牌，失败用感叹号，取消用停止图形。 | 执行中环直径 26 px，描边 2 px，从 12 点顺时针 360° × r。待提交的勾选为中性色。失败和取消可重试，取消项归“需处理”。 |

**成片成功**只有收到下载成功事件才显示绿色勾选。 [CODE] 分集下载、合并视频、体检成片依次为 1/3、2/3、3/3。重试解析复用当前链接，重试下载重新校验设置。修改设置后只保留表单中的提交入口。

## 3 动画参数

### M1 · 公共曲线和弹簧

[CODE] [beUI lib/ease.ts](https://raw.githubusercontent.com/starc007/ui-components/main/lib/ease.ts) 与 [Qt hg_motion.py](scripts/hg_motion.py)。前 6 组弹簧依次为 stiffness / damping / mass，时间以秒进入方程 m·x″ + c·x′ + k·(x−目标)=0。参数沿用 Motion 的相对单位。它们没有固定时长。MORPH 用时长与回弹量描述。CENTER 出自 [C06](https://beui.dev/components/motion/center-morph-modal) 的 CENTER_UNFOLD_EASE。

| [CODE] 官网变量 | 参数 | [ADAPT] Qt 用途 |
|---|---|---|
| SPRING_PRESS | 500 / 30 / 0.6 | 按钮按压和释放 |
| SPRING_SWAP | 460 / 30 / 0.55 | 图标、文字、进度胶囊折叠 |
| SPRING_PANEL | 420 / 40 / 0.5 | 复制提示 |
| SPRING_LAYOUT | 360 / 32 / 0.6 | 侧栏、选中底、设置区、日志 |
| SPRING_MOUSE | 200 / 15 / 0.3 | 鼠标跟随，Qt 仅定义 |
| SPRING_GLIDE | 700 / 50 / 0.5 | 真实进度插值 |
| SPRING_MORPH | 500 ms / bounce 0.22 | 下拉窗显现 |
| EASE_OUT | cubic-bezier(0.16, 1, 0.3, 1) | 悬停、勾线和显隐 |
| EASE_IN | cubic-bezier(0.55, 0, 1, 0.45) | 下落，Qt 仅定义 |
| EASE_IN_OUT | cubic-bezier(0.77, 0, 0.175, 1) | 往返，Qt 仅定义 |
| EASE_DRAWER | cubic-bezier(0.32, 0.72, 0, 1) | 侧栏抽屉 |
| CENTER_UNFOLD_EASE | cubic-bezier(0.2, 0, 0.2, 1) | 确认对话框 |

[DOC] [主题工具类](https://beui.dev/docs/theme) 的 --ease-out、--ease-in-out、--ease-drawer 对应上表同名曲线。纯 CSS .press 在 120 ms 内按 OUT 缩至 0.97。Qt 主按钮采用 PRESS。纸面时长和物理弹簧不可相加。

### M2 · 逐项时间线

[CODE] 官网参数取 C01–C17 链接的源码或示例。[CODE][ADAPT] 项目参数见 [Button、ProgressPill、TaskRow、Disclosure、Confirm](scripts/hg_widgets.py)、[ComboBox](scripts/hg_gui_theme.py) 和 [界面事件](scripts/hg_gui.py)。透明度、行程和缩放都是无量纲比例，延迟从触发时刻起算。

| ID | [CODE] 官网参照 | [CODE][ADAPT] Qt 触发 → 动画终点 |
|---|---|---|
| C01 | [侧栏 motion.ts](https://beui.dev/r/animated-sidebar.json) · 16 / 4.25 / 18 rem。SIDEBAR_MORPH_TRANSITION 刚度 380、阻尼 35、质量 0.75。面板 DRAWER 360 ms。标签延迟 80 ms 后入场 200 ms，退场 120 ms，均 OUT | 展开 ↔ 紧凑宽 256 ↔ 68 px，选中底 y → 当前行 y，均 LAYOUT。抽屉 x −288 → 0 px，DRAWER 280 ms，收起与遮罩开关 0 ms。 |
| C02 | 按压比 0.97。可选波纹默认关闭，启用时比例 0.05 → 1、透明度 0.3 → 0，OUT 800 ms | 按下 1 → 0.97，开始下载 0.96，复制 0.95，释放回 1，均 PRESS。悬停覆盖层 0 ↔ 1，OUT 200 ms，危险按钮无覆盖。 |
| C03、C04、C13 | [Input 动画](https://beui.dev/r/input.json) 报错 x 依次 0、−6、6、−4、4、−2、0 px，共 450 ms。错误消息 y −4 → 0 px、模糊 4 → 0 px，200 ms；成功描线 350 ms OUT。[Select](https://beui.dev/r/select.json) UNFOLD_SPRING 视觉时长 200 ms、bounce 0.12，退场 OUT 150 ms。标签进出 180 / 120 ms，键盘触发 0 ms。C13 菜单 PANEL，减少动效 100 ms | 解析就绪 → 设置区透明度 0 → 1，LAYOUT。字段边色 0 ms。弹出列表透明度 0 → 1，MORPH 500 ms，选项内容 y +5 → 0 px，SWAP。 |
| C05 | 布局 LAYOUT，透明度进出 OUT 180 / 120 ms | 展开高度 0 ↔ 内容建议高度，LAYOUT，透明度同左。展开后 260 ms 滚至复制键，留 10 px。 |
| C06 | 四边裁切 48% ↔ 0%，圆角 16 px，CENTER 430 / 300 ms | 四边内缩 42 ↔ 20 px，窗口透明度 0 ↔ 1，CENTER 展开 430 ms、收回 300 ms。收回结束提交对话框结果。 |
| C07、C08、C09 | [主题](https://beui.dev/r/theme-toggle.json) 矩形揭示 400 ms，ease-out 为 (0,0,0.58,1)。圆形揭示 700 ms、半径 0 → 150%、(0.4,0,0.2,1)，模糊变体 8 → 0 px。C08 错误入场透明度 180 ms、位移 200 ms，退出 −6 px / 120 ms，均 OUT。[Toast](https://beui.dev/r/animated-toast-stack.json) ISLAND_SPRING 450 ms / bounce 0.08，折叠 250 ms，淡出 120 ms，示例停留 3200 ms | 主题颜色和错误提示 0 ms。复制 Toast 透明度 0 → 1，PANEL，触发后 1500 ms 删除，退出 0 ms。 |
| C10、C11 | [Tooltip](https://beui.dev/r/tooltip.json) 延迟 120 ms，关闭延迟 0 ms，跳过延迟窗口 300 ms，进出 180 / 120 ms OUT。Loader 默认为 32 px，spinner 默认线性 1000 ms / 圈 | 原生提示时序见 U1。解析弧顺时针 360°，线性 900 ms / 圈，解析结束即停。 |
| C12、C14 | [Ticker](https://beui.dev/r/number-ticker.json) 默认滚动 900 ms OUT，每位行高为字号 × 1.1，14 px 字号对应 15.4 px。模糊 10 → 0 px，时长 min(滚动时长 × 0.75, 320 ms)。[Action Swap Blur](https://beui.dev/r/action-swap-blur.json) BLUR_TRANSITION 用 SWAP，模糊 2 → 0 px，退场 OUT 160 ms | 数字整数变化 → 上边距 6 → 0 px。按钮文案或图标替换 → y +6 → 0 px，均 SWAP。保留原命中框。 |
| C15 下载 | 进度 GLIDE、斜纹 16 px / 700 ms、下落 IN 900 ms / 次，示例模拟总长 2400 ms | 进度条、环、胶囊按 GLIDE 追随 r。仅下载时斜纹向左 16 px / 700 ms 线性循环，倾角 45°、线宽 2 px、透明度 12%。前缘 40 px 白色渐变 0 → 76/255。省略下落与模拟计时。 |
| C15 完成 | 退出 140 ms、淡入 160 ms、弹出 PRESS 延迟 180 ms、勾线 OUT 延迟 220 ms 后绘制 320 ms、完成停留参数 1300 ms | 合并 / 体检填充宽 0 px。发布成功以 SWAP 居中将宽 192 → 40 px，行程 >50% 显示 24 px 勾，线宽 2 px，时序同左勾线。自成功起 1300 ms 后反向 SWAP，行程 <12% 显示结果文案。 |
| C16 | [Copy](https://beui.dev/r/copy-button.json) 图标缩放 0.5 ↔ 1、模糊 4 ↔ 0 px、淡入淡出各 120 ms，延迟 60 ms 后描线 280 ms OUT | 复制 → SWAP 换图，延迟 60 ms 后 OUT 描勾 280 ms，勾框 16 px，线宽 2 px。1500 ms 后复位，模糊 0 px。 |
| C17 | 旋转 420°/s，加速 400 ms、滑停 420 ms，弧长比 0.16 ↔ 0.62，周期 1400 ms，闭合 500 ms、bounce 0，标记延迟 180 ms 后进入 240 ms | 状态图标 0 ms 切换，圆环 GLIDE 跟随分集比例。成功勾线仅在 C15 播放。 |

### M3 · 时钟、中断与减少动态效果

[CODE] Clock 共用 1 个 16 ms 精确定时器，按 perf_counter 计算实际经过时间。普通弹簧位移误差 <0.0005 且速度绝对值 <0.01 单位/秒时归位，重定向时继承上次速度。MORPH 以 500 ms 截止，曲线反解二分 18 次。无活动轨道时停表。

[CODE][ADAPT] 应用 reduceMotion 属性优先，其次 Windows SPI_GETCLIENTAREAANIMATION。减少动态效果时新动画 0 ms 到终点，循环停在 0，保留 1300 / 1500 ms 的结果阅读时间。隐藏、最小化时移除轨道，恢复时重启可见的解析或下载循环。网页用 prefers-reduced-motion: reduce，同步取消位移、缩放、模糊和循环，保留状态文字、焦点及播报。

### M4 · 稳定时间与轨迹验证

[MEASURE] 按 M1 模型计算，起点 0、终点 1、初速 0，每隔 1 ms 取样。以下为首次满足 M3 位移和速度两个阈值的时刻，不能作为跨距离、跨初速度通用时长。实际归位时刻还受刷新间隔影响。

| 量 | PRESS | SWAP | PANEL | LAYOUT | MOUSE | GLIDE | MORPH |
|---|---:|---:|---:|---:|---:|---:|---:|
| [MEASURE] 首次达阈值 ms | 345 | 292 | 628 | 507 | 358 | 465 | 491 |

[CODE] MORPH 采用 500 ms 截止，bounce 0.22，初速为 0 时的阻尼比为 0.78。[MEASURE] [Download Button](https://beui.dev/micro-interactions/download-button) 的 Chrome 演示每 16 ms 采一次宽度，共 35 点。Qt SWAP 模型与官网宽度的最大绝对差为 0.02021 px。勾选在官网的 224 ms 首次可见，544 ms 完成。Windows Qt 的 3 次完成时间为 544.599、544.685、545.166 ms。[原始对照与限制](VALIDATION.md#动效实测)。

[ADAPT] 连续更新时以新目标替换旧目标。每次只动画可见的选中底、实际进度或状态变化的控件，不在任务列表批量触发进场动画。减少动态效果下按钮按下、收起面板、切换菜单和选中行直接到终态，等待时保留文字反馈。

## 4 布局规则

### L1 · 窗口与侧栏

[CODE][ADAPT] [DownloaderWindow.place、is_compact](scripts/hg_gui.py)。W 为主窗口客户区宽度，P 为右侧工作区宽度。初始 1120 × 760 px，最小 390 × 370 px。[CODE] [C01](https://beui.dev/components/motion/animated-sidebar) 的 rem 在 16 px 基准下换算为下表宽度。断点属于项目。

| [CODE] W | 常驻左栏 | P | 切换动作 |
|---|---|---|---|
| ≥960 px | 256 px 或 68 px | W 减实际栏宽 | 切换展开与紧凑 |
| 720–959 px | 68 px | W−68 px | 叠加 288 px 抽屉 |
| 390–719 px | 0 px | W | 顶栏显示新建键，叠加 288 px 抽屉 |

[CODE] 侧栏左右 12 px、上下 16 px、模块间距 16 px。品牌行水平内距 4 px，间隔 10 px。列表独立纵滚，行高 56 px、间隔 8 px。组名左 12、上 10、下 2 px，按执行中、等待下载、待提交、需处理、已完成排序，空组隐藏。栏宽 <200 px 隐去文字。图形中心 x=24 px，紧凑时水平居中。文字左 46 px、右 10 px。顶栏左右 16 px、上下 10 px、间隔 8 px，图标键 36 px，总高 56 px。

### L2 · 工作区与内容

| [CODE][ADAPT] 条件 | 几何规则 |
|---|---|
| 所有 P | 主列水平居中，最大宽 824 px 含内距，空余垂直空间上、下按 1∶2 分配。P≥640 px 四边内距 32 px，否则 16 px。初始 W=1120 px 展开时 P=864 px，净宽 760 px。 |
| 初始与就绪 | 初始介绍间隔 8 px、底距 24 px。分享容器左上右下 16/14/16/12 px，子项间距 8 px，文本区内距 2 px，初始高 80 px，其他阶段 44 px。P≥520 px 且初始时显示快捷提示。 |
| 表单 | 设置区顶距 18+6 px，确认信息间距 3 px、底距 14 px。集数与画质等分 2 列，列距 12 px、行距 6 px。目录上距 14 px，浏览键左距 8 px。提交键上距 16 px，靠右。 |
| 任务 | 与表单共存时上距 16 px。块间隔 8 px，阶段行间距 12 px、文字间距 3 px。P≥620 px 且下载、暂停中、暂停、合并、体检或成功才显示胶囊。P≥790 px 操作区在进度后，否则提前至进度前。 |
| 进度与结果 | 进度区顶距 17 px、间隔 7 px，进度条高 8 px、圆角 4 px。4 项指标按 2×2，列距 12 px、行距 3 px，中间空行最小 7 px。操作上距 12 px、间隔 8 px。路径区上距 10 px，日志上距 19 px、区内间距 6 px，内容间距 7 px。 |
| 溢出 | 列表与工作区关闭横滚。纵滚条宽 12 px、滑块最小高 28 px、边距 2 px、圆角 4 px。选中任务留 4 px 滚动余量，字段或提示留 10 px。 |

### L3 · 交互验收规则

| 原则 | [ADAPT] 设计约束 | [CODE] 项目复核点 |
|---|---|---|
| 菲茨定律 | 主操作命中区最小 44 × 44 px，图标操作最小 36 × 36 px，相邻操作间距 8 px | Button 缩放只改变绘制结果，任务行点击高度 56 px。日志折叠为单独的原生 QToolButton，尺寸由字体和样式决定。 |
| 希克定律 | 每个工作区阶段最多 1 个提交主操作，画质选择收纳为 1 个菜单、7 项 | 解析前隐藏集数、画质和路径，提交后只显示当前阶段的操作，日志默认收起。 |
| 雅各布定律 | 新建、关闭、定位、解析、侧栏分别保留 Ctrl+N、Ctrl+W、Ctrl+L、Ctrl+Enter、Ctrl+B | 大小两套侧栏共用任务实例。危险弹窗默认返回，Esc 取消。 |
| 格式塔原则 | 优先采用 4 px 基线。关联操作 8 px，字段组 16 px，跨区域 24 px，宽屏边距 32 px | 字体及边线补偿和具体例外见 L1、L2。 |

### U1 · 未固定或待核实的值

- [UNKNOWN] 官网主题未为所有组件统一指定中文字体、行高、字距或图标笔宽。V4 区分了项目取值和网站建议。Qt 实际字形与行距依字体安装及缩放变化。
- [UNKNOWN] Tooltip 出现及消失时间、系统选目录窗口尺寸和原生菜单边缘避让由系统与 Qt 样式控制，项目没有固定毫秒值或像素值。
- [UNKNOWN] 下载、合并及体检耗时由真实文件与运行环境决定。未知大小、速度或预计剩余时间以“—”表示。

- [UNKNOWN] 官方输入框报错位移和提示代码给出了时长与关键帧，未指定缓动对象。依赖版本与 Motion 默认处理影响曲线，不能把它们记成项目的 OUT 或某一组弹簧。
- [UNKNOWN] Qt 系统主题、原生选择器、抗锯齿和字体回退与浏览器渲染管线不同，未测得所有组件逐像素误差。M4 的结果只对下载胶囊宽度与勾选时序有效。

## 迁移应用方案

[ADAPT] 桌面列给出现有实现和复核入口。网站列以 React + Motion + Tailwind v4 为参考框架，只定义接口和验收方式。将窗口宽 W 改为应用容器宽，将 P 改为工作区容器宽。

| 优先级 / 参考 ID | Windows 桌面 | 未来网站 | 验收 |
|---|---|---|---|
| P0 基础 V1–V4 | Theme + QPalette + QPainter | globals.css 建立语义变量与 .dark，中文字体按 V4 回退 | 两主题均有清晰文字、焦点和图标 |
| P0 侧栏 C01–02、L1 | DownloaderWindow + TaskRow + QStackedWidget | AnimatedSidebar + 以任务 ID 索引的工作区，抽屉限制焦点 | 719/720、959/960 px 切换不丢任务 |
| P0 表单 C03–04、C10、C13、L2 | MainWindow + ComboBox + QFileDialog | textarea、Input、Select 与浏览器支持的保存接口，保留可见提交键 | 空输入、非法集数、目录不可用有纠错路径 |
| P0 动效 M1–M3 | Clock、弹簧、系统动画偏好 | MotionConfig、useReducedMotion、共享布局与单一帧调度 | 连续反向切换无跳帧式复位，减少动态效果时循环数 0 |
| P0 下载 C11–12、C14–15、C17 | _receive → _render_progress → Meter、ProgressPill | 服务事件驱动 progress 与状态文字，按任务 ID 过滤迟到事件 | 暂停时冻结进度，分集 100% 不触发成片成功 |
| P1 合并体检 C15、C17 | STEPS 切换阶段 | 阶段标题配 aria-live，隐藏分集百分比 | 阶段 2/3、3/3 不显示成片勾选 |
| P1 结果 C02、C15–16 | 只读路径、QDesktopServices | 仅在服务确认发布后提供可访问的成片链接和复制入口 | 打开失败仍可取得结果位置 |
| P1 失败和弹窗 C06、C08 | RETRIES + Confirm | Alert + 模态 dialog，默认安全操作，Esc 关闭并恢复焦点 | 取消单项不影响其他任务，退出全部单独确认 |
| P1 复制日志与主题 C05、C07、C09、C16 | Disclosure、剪贴板、QSettings | Collapsible、Clipboard API 成功后再提示，主题存本地并响应系统偏好 | 复制内容已脱敏，拒绝权限时保留手动选择，换肤不清空任务 |
| P2 验证性能 L1–L2、M3 | 390×370、720×540、960×640、1120×760、1440×900 px，100% / 125% / 150% / 200% 缩放 | 补测 360 px 视口、键盘、强制颜色、减少动态效果和后台标签页 | 目标 60 Hz 下每帧预算 16.7 ms，空闲动画计时器 0，逐一跨过 P=520/620/640/790 px 检查遮挡。此行为验收目标。 |

- [ADAPT] 校验失败时保留输入并定位字段。
- [ADAPT] 窄窗优先显示当前可用的操作。
- [ADAPT] 禁止用定时器模拟下载进度。
- [ADAPT] 禁止在日志、错误提示或日志副本中暴露敏感信息。

## Windows 2.2.0 排行榜
- 「排行榜」位于「新建任务」和任务分组之间。收起侧栏后保留领奖台图标和快捷键提示。浏览时不高亮后台任务。
- 分类用下划线标示当前选择，榜单用实色胶囊标示。空间不足时整行切为下拉框。刷新按钮保持在分类行末，更新状态及时间在榜单下方。
- 列表使用 Qt 原生虚拟列表。行高 136 px，竖版海报 84 × 112 px。列表视口窄于 520 px 时改为 108 px 行高和 63 × 84 px 海报。长标题省略，悬停或通过辅助技术可读出原文。
- 前三名分别以金、银、铜色标示，始终显示数字。系统高对比度下使用系统前景色。涨跌带箭头或文字。键盘上下移动，回车或空格选集，焦点描边可见。
