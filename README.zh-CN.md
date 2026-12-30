# ANIMARE

[English](README.md) · [下载 ZIP](https://github.com/hxqqxh1234-alt/ANIMARE/archive/refs/heads/main.zip) · [搭建与复验](docs/build.zh-CN.md) · [角色与实验记录](docs/cases.zh-CN.md) · [订阅提交动态（Atom）](https://github.com/hxqqxh1234-alt/ANIMARE/commits/main.atom)

**从一张角色图出发，用对话制作和修改可编辑的 Live2D® 半身模型。** ANIMARE 的目标是让没有绑定经验的人也能做出自己愿意在 VTube Studio 里使用的角色。

## 2026 年 12 月 30 日 · 在 Studio 里试一次转向

[下载 ZIP](https://github.com/hxqqxh1234-alt/ANIMARE/archive/refs/heads/main.zip)，解压后用浏览器打开 **`studio/index.html`**，点 **试用信号仪表 → 验收**。拖到右上角，按空格切换两版。表盘整体平移时，刻度间距保持不变。局部转向时，右边的红色刻度会挤近。点 **单看部件**，还能固定一点看周围怎样变形。

[![离线 Studio 播放八层信号仪表，指针扫过表盘](docs/signal.webp)](studio/README.zh-CN.md)

**这次还能试什么**

- [排一场《末班渡船》](studio/README.zh-CN.md)。导入台本，改台词或机位，选西栈桥和东栈桥看两条路线。工作台和自绘仪表都能离线使用。
- [复验转头、回弹和动作打断](docs/motion.zh-CN.md)。检查挂点、侧转的轮廓与材质、停下后的摆绳，以及手势和语音分别控制哪些参数。
- [读这周的研究与反例](docs/progress.zh-CN.md)。为什么分缝角度变了，整束头发仍可能显得平？为什么每段物理都有输出，发梢却几乎不动？

## 拆件时，哪一笔该跟着动？

两种拆法都能逐像素拼回原图。把扣环向右移 14 像素、向下移 8 像素，B 版扣环左边的金线就露出一道 **10 × 6 像素的断口**。

[![A、B 原位相同。挪开扣环，B 版的金线在环框前断开。](docs/split.svg)](docs/layers.zh-CN.md)

**直接看对照。** [下载 ZIP](https://github.com/hxqqxh1234-alt/ANIMARE/archive/refs/heads/main.zip) 并解压，用浏览器打开 `docs/split.html`，依次点 **原位 → 移开 → 放大断处 → 撤下**。样例由几何图形生成，可以离线查看，无需安装制作工具。

[检查自己的 PNG 分件](docs/layers.zh-CN.md) · [重建这个样例](tools/split_example.py) · [研究结果与失败对照](docs/research.zh-CN.md)

## 怎样用对话修改角色

> 她转到一半时，远处那只眼睛显得太宽。只改中间这段，保留正面和转到最侧面时的样子。让我在同一机位来回看。

你描述动作，判断神态。编程智能体根据画面拆件、补出遮挡下的内容、编写绑定。ANIMARE 保存每版制作输入，检查网格和遮挡，调用外部编辑器生成可编辑的 `.psd2live` 工程、`.cmo3` 文件和 VTube Studio 运行包。你可以在同一姿势下对比两个版本，随时切回旧版。

**一张正面图可以起步。** 要把转幅做大，左右两边的参考图能告诉我们，远眼该收窄多少、脸颊怎样展开、耳朵何时被头发挡住。已有角色分别走过单图和补充视图两条路线。

## 从角色绑定到互动演出

以下成果来自不同角色和本机原型。查看[案例记录](docs/cases.zh-CN.md)了解各自的验收范围，或从[项目技能](.agents/skills/animare/SKILL.md)和[公开样例](docs/build.zh-CN.md)开始试用。

| 动作或场景 | 已经验证的效果 |
| --- | --- |
| [双向转头与表情](docs/cases.zh-CN.md#turns) | 用正面、左右中段和两端五张图调整眼窝、颌线和耳廓。保留独立视线、眨眼、六个表情及发束物理。 |
| [耳朵、颈部和长发](docs/cases.zh-CN.md#attachments) | 保持转幅，减少耳根滑动。在 2,268 组姿势中，颈顶外露超过颈宽 1% 的情况从 100 组减至 0 组。急停时可以看到不同发束先后回落。 |
| [眼口与上半身](docs/cases.zh-CN.md#performance) | 开口和笑容不变时，嘴唇还能收圆或横展。扩展模型可倾身、转移重心和交替提肩。一次定头倾身中，胸花移动约 26 px，鼻尖保持不动。 |
| [ANIMARE Studio](docs/cases.zh-CN.md#studio) | 公开工作台支持同姿对照、逐帧检查、恢复机位与分支演出。另有本机光色试验，分开调整背景、角色受光与整幅滤镜。 |
| [互动立绘](docs/cases.zh-CN.md#dialogue) | 用同一段对白做了三版浏览器演出，能停在选择处、换分支、打断和读档。仓库提供分支对白的时间轴样例。 |

## 单图案例 · GPT娘

[![GPT娘先看向右侧，接着转头、眨眼、开口，再回正。](docs/media/GPT.gif)](docs/media/GPT.mp4)

[高清片段](https://raw.githubusercontent.com/hxqqxh1234-alt/ANIMARE/main/docs/media/GPT.mp4) · [右转定格](docs/media/GPT.jpg) · [案例与重建结果](docs/cases.zh-CN.md#gpt) · 4 秒 · 30 fps · 无声

这次只给了一张正面图。先看眼睛，再看头部什么时候跟上。画面来自验收版模型的原生回放，转幅有限，发丝和丝带用预设曲线驱动。片中没有真人面捕或实时发丝物理。

## 下载后可以试什么

- **直接看效果**　解压后在浏览器打开 [Studio 成片查看器](docs/studio.html)，逐帧看右转、缩放取景、对照整幅光色。打开[转头实验](docs/index.html)，观察可见轮廓和固定点怎样分开移动。两页均可离线使用。
- **用自己的图制作**　在支持项目技能的编程环境中打开仓库，按[搭建说明](docs/build.zh-CN.md)安装工具，调用 [`$animare`](.agents/skills/animare/SKILL.md)。编辑器 PSD2Live 和可选原生渲染库需单独安装。每张图仍需单独判断分层和动作，有时需要补画。
- **修改已有版本**　按[返修流程](.agents/skills/animare/references/revision.md)保留原版，给新版本限定修改区域，检查保护区域，选择、撤销或恢复。[一处肩后发尾的返修](docs/cases.zh-CN.md#revision)记录了如何用相同动作核对结果。

| 在仓库根目录运行 | 可以检查什么 |
| --- | --- |
| `python -B -m tools.split_example private/split` | [对比原稿、移动后的分件和底面](docs/layers.zh-CN.md)。拆件工具需先安装 [Python 依赖](requirements.txt)。 |
| `python -B -m tools.strand_example private/ribbons` | [检查谁带走色块、根部是否脱开、交叉处谁在前](docs/layers.zh-CN.md#strands) |
| `python -B -m inspection.demo` | [多个动作或表情是否写入同一参数](inspection/README.md) |
| `python -B -m dialogue.demo` | [分支、跳转和存读档能否回到同一时刻](dialogue/README.md) |
| `node controls/demo.mjs` | [发束接触、身体动作、追踪信号与口型控制](controls/README.zh-CN.md) |
| `python -B beacon.py private/beacon` | 安装 Pillow 后生成[四层合成仪表](beacon.py)的制作输入。按[构建指南](docs/build.zh-CN.md)重开工程、导出和回放。 |

进一步阅读　[转头几何原理](docs/engineering-notes.md) · [耳颈、发根和画面检查](docs/build.zh-CN.md#geometry) · [编辑器适配](turnrig/compiler.py) · [原生回放](turnrig/player.py) · [公开范围与依赖](docs/build.zh-CN.md#scope)

## 项目状态

ANIMARE 全称为 *A Natural-language Interface for Model Authoring, Rigging and Evaluation*。目前处于实验阶段。换一位没有绑定经验的使用者，换一台机器和一张陌生原画，能否稳定复现仍待验证。

**源码公开供查阅，尚未授予开源许可。** 公开仓库包含制作工具、离线工作台、实验和合成样例。角色专用的工作台数据和工程留在本机。其余角色仅以文字介绍。仓库不含角色原画、角色分件、角色模型、面捕记录、第三方源码、SDK 或运行库。

项目独立开发，制作与工程有 AI 辅助。GPT娘为非官方拟人案例，与 OpenAI、Live2D 及其他工具方无隶属或背书关系。
