# ANIMARE Studio · 离线工作台

[English](README.md) · [项目首页](../README.zh-CN.md) · [下载 ZIP](https://github.com/hxqqxh1234-alt/ANIMARE/archive/refs/heads/main.zip) · [动作实测](../docs/progress.zh-CN.md)

解压后用支持 WebGL 2 和 DecompressionStream 的浏览器打开 `studio/index.html`。在开场页切换语言，点 **试用信号仪表**。无需登录、联网、安装编辑器或下载模型。GitHub 的[文件页](index.html)只显示源码。

![仪表在纸面舞台上转向，指针随之摆动](../docs/signal.webp)

## 两种转法，先看刻度

1. **展示** 里播放 Sweep。若系统偏好减少动态效果，点播放键开始。切换到 **操控**，依次试 Port、Starboard 和 Both，看看两面信号旗何时落下。
2. 打开 **验收**，点九宫格右上角。A 整体平移，B 让表盘内部与边缘走不同的距离。按 `1`、`2` 原位切换，`3` 并排。盯住指针轴两边的刻度，哪一侧变窄了？切换前后的姿势相同。
3. 按 `0` 回正。点 **单看部件**，再点表盘刻度之间的浅色底。拖动时这个点会留在原处。若选中了指针或螺钉，按 `Esc` 重选。先看周围的线条如何绕过固定点，再回到整机核对连接。
4. 左键拖动后松手定姿，按住 `Shift` 横拖侧倾，按住 `Alt` 拖动平移，滚轮缩放。按 `S` 存姿势，在 **记录** 里恢复或导出。姿势记录跟工程对应，换工程前先导出。**研究** 可以逐帧读数、调整机位。

## 自己排一场《末班渡船》

点 **编排 → 文件 → 导入演出或剧本**，选解压目录中的 [last-ferry.zh-CN.dialogue.json](last-ferry.zh-CN.dialogue.json)。点 **演出**。第 3.6 秒停下来选码头，西栈桥升左旗，东栈桥升右旗，最后双旗一起送船。每条分支长 4.35 秒。结尾可回到选择点试另一条路。

在分镜里改台词，或者在台本里改分支，试着给一幕设置起止机位。用 **文件 → 导出演出稿** 保存 `.show.json`。演出稿依赖同一工程，包含镜头、动作与读到的位置。另存对白时间表只用于带选择的 `animare.dialogue/1` 剧本，保留台词、时间和参数轨道。两种格式都不带音频。旧的 [Python 对话时钟](../dialogue/README.md)有自己的演示数据格式。

## 打开自己的工程

- **打开文件夹** 可以读 TurnRig 的 `v01/input` 冻结目录，或有 `layout.json` 和 `poses.json` 的制作目录。优先用冻结输入。普通目录会按一版打开。工程里的 PNG、动作和参数都会在本机处理。
- **打开角色包** 可以读 `.animare` 数据包。左上角项目菜单可导出当前包。使用可信输入，保管好导出件，包内可能包含完整贴图。浏览器本地存储不可用时，关页会丢失未导出的草稿、姿势与机位。
- 如果 `layers/layout.json` 明明存在却提示缺失，可把整个文件夹拖到舞台，或用 **打开角色包** 选择 `Signal-AB.animare` 或自己的包。一次 Windows 自动化复测中，Edge 120 的目录选择器只传入 16 个文件里的顶层 3 个，单文件包可用。Chrome 传入了全部 16 个文件。
- 在仓库根目录按[搭建说明](../docs/build.zh-CN.md)安装 Python 依赖后，下面四行能生成单版、平移基线和同姿对照包。请使用新输出目录。一般工程将 `--base` 指向较早的冻结输入，A、B 共用当前版的动作。图层文件、参数、遮罩、层级和控制器顺序必须匹配。

```sh
python -B -m tools.signal_example private/signal
python -B -m tools.signal_example private/flat --flat
python -B -m studio.pack_source private/signal/case/v01/input private/single.animare
python -B -m studio.pack_source private/signal/case/v01/input private/pair.animare --base private/flat/case/v01/input --labels Flat Turn
```

## 三种画面的边界

| 入口 | 画面依据 | 适合回答什么 |
| --- | --- | --- |
| [工作台](index.html)的内置仪表、文件夹和 [源码打包器](pack_source.py) | 在 PNG 上铺预览网格，按源关键形、透明度和动作曲线采样。没有实时求解物理。 | 相同输入下哪里被拉长了，手调和分支是否可读？ |
| [原生取样打包器](pack_turn.py)生成的专用验收包 | 通过用户本机配置的 Core 读取导出网格，在预采样点间插值。表情和物理固定。两版需要兼容的图集、拓扑和输入。 | 固定一个点以后，两版的局部轮廓还有什么不同？见[制作与复验](../docs/motion.zh-CN.md)。 |
| [旧版成片查看器](../docs/studio.html) | 已经合成背景的视频 | 某帧的动作、裁切或整幅光色如何？ |

源工程预览不会载入任意 `.moc3`、`.cmo3` 或 VTube Studio 安装目录。要判断回弹时机、输出精度或最终边缘，请检查原生帧和原速回放。实际浏览器复测使用 Windows 上的桌面 Chrome，窄屏为模拟窗口。手机触控、其他系统和实时面捕仍待验证。
