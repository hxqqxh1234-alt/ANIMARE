# ANIMARE

[English](README.md) · [下载 ZIP](https://github.com/hxqqxh1234-alt/ANIMARE/archive/refs/heads/main.zip) · [搭建与复验](docs/build.zh-CN.md) · [案例与失败记录](docs/cases.zh-CN.md)

**给一张插画，用对话指导角色动起来。** ANIMARE 正在试验一条让没有绑定经验的人也能制作可编辑 Live2D® 半身角色的流程。你提供原画，描述她应该怎么动，最后判断像不像她。

[![GPT 的 4 秒模型回放。视线先动，头部右转，眨眼、开口，再回到正面。](docs/media/GPT.gif)](docs/media/GPT.mp4)

**GPT** · [高清成片](https://raw.githubusercontent.com/hxqqxh1234-alt/ANIMARE/main/docs/media/GPT.mp4) · [右转定格](docs/media/GPT.jpg) · 4 秒 · 每秒 30 帧 · 无声

这段画面来自一个只提供了正面图的实际模型。可以先看视线什么时候移向右侧，再看头部如何跟上。试作保留了较小的转幅。发丝和丝带由预先编排的曲线驱动，片中没有实时发丝物理或真人面捕。

## 从哪里开始

| 手边的工具 | 可以试什么 |
| --- | --- |
| 浏览器 | 下载并解压，在本机打开 [`docs/studio.html`](docs/studio.html)，逐帧检查右转、对照光色和取景。打开 [`docs/index.html`](docs/index.html) 可以操作转头几何实验。两页均可离线使用。 |
| Python 3.10 及以上 | 运行 `python -B -m inspection.demo` 查找同一参数的多个写入来源，或运行 `python -B -m dialogue.demo` 看分支对白如何定位到同一时刻。均只用标准库。 |
| Python 和 Pillow | 运行 `python -B beacon.py private/beacon`，再运行 `python -B -m turnrig verify private/beacon/v01/input`，生成一个四层的合成仪表，复验可迁移的制作输入。 |
| 编程智能体和自己的图 | 用支持项目技能的编程环境打开仓库，按[搭建说明](docs/build.zh-CN.md)准备工具，调用[项目技能](.agents/skills/animare/SKILL.md)。编辑器和可选渲染器需另行安装。 |
| Node.js | 运行 `node controls/demo.mjs` 试验[发束接触、身体动作、视线和口型控制](controls/README.zh-CN.md)。 |

> 用 $animare 处理我附上的角色图。先做一个小幅右转、眨眼和回正。保留原件，给我看同一机位下的对照，再决定要不要加大转幅。

技能会指导智能体完成制作和返修。每张画仍需要单独判断分件边界、补出转动后露出的区域、编写绑定并回看实际效果。遇到重要的遮挡或透视信息缺失，可能需要补画。任意单图一键成模仍是未解决的问题。

## 已经验证到哪一步

[Beacon 合成仪表](beacon.py)覆盖父子网格、遮罩、透明度、表情和动作。集成测试会重开工程、核对运行文件，测量指针是否横移 **224 像素**、底座是否抬高 **36 像素**，有 FFmpeg 时再解码检查 120 帧。

GPT 的本机复验从**已经画好分件、设好关键形的输入**开始。用公开工具链重新构建，重开工程后，11 个运行文件与本次导出完全一致。再与当初验收的版本比较，10 个文件逐字节相同，编译后的模型文件有差异。420 帧中 16 个参数的读回全部一致。[查看画面对照、失败过程、耗时和限制。](docs/cases.zh-CN.md#gpt)

换一位使用者、换一张陌生原画，从头独立完成制作，仍待验证。仓库提供工具与合成小样。角色画面仅展示 GPT 的成片节选和预览，其余案例只有文字。

## 代码和实验

- [制作与回退](docs/build.zh-CN.md) · [绑定校验](turnrig/model.py) · [冻结输入](turnrig/bundle.py) · [编辑器适配](turnrig/compiler.py) · [原生回放](turnrig/player.py)
- [耳颈和发根连接](docs/build.zh-CN.md#geometry) · [画面对比](turnrig/review.py) · [运行包检查](inspection/README.md)
- [转头实验笔记](docs/engineering-notes.md)解释固定点和可见轮廓为什么会分开运动，以及怎样只修转头中段，同时保住正面和端点。
- [运动与接触实验](controls/README.zh-CN.md) · [分支对白时钟](dialogue/README.md) · [从早期试作到今天](docs/cases.zh-CN.md#development-notes)

## 项目状态

ANIMARE 全称为 *A Natural-language Interface for Model Authoring, Rigging and Evaluation*。项目独立开发，制作与工程有 AI 辅助。GPT 为非官方拟人案例，与 OpenAI、Live2D 或其他工具方无隶属或背书关系。

源码公开供查阅，**目前没有授予开源许可**。仓库不包含第三方源码、SDK、运行库、角色原画、分件、角色模型或面捕记录。自研实现和外部工具各自负责的部分见[公开范围与依赖](docs/build.zh-CN.md#scope)。
