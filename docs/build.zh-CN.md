# 从样例构建到复验和回退

[中文首页](../README.zh-CN.md) · [English](build.md) · [案例记录](cases.zh-CN.md)

建议先跑 [Beacon 合成仪表](../beacon.py)。四个简单图层组成一个仪表。指针和高光共用一个网格，更外层的网格抬升整个仪表。验收时看指针能否带着高光一起移动。这个试验不需要角色原图、账号、摄像头或面捕记录。

八层信号仪表从[离线工作台](../studio/README.zh-CN.md)和[动作复验](motion.zh-CN.md)开始。下文的四层 Beacon 样例沿用早期制作流程。

## 1. 只用 Python 验证输入

以下命令在仓库根目录用 PowerShell 运行。每轮使用新案例目录。本机验证环境为 Windows、64 位 Python 3.10.11。[依赖文件](../requirements.txt)固定了 Pillow、NumPy 和 OpenCV 版本。早期转头实验、运行声明检查和对白小样只需 Python 标准库。

```powershell
python -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements.txt
$tool = '.agents/skills/animare/scripts'
& $py -B "$tool/flow.py" doctor
```

如果只做[拆件与运动复核](layers.zh-CN.md)，依赖装到这里就够了。运行 `& $py -B -m tools.split_example private/split`，打开 `private/split/review/index.html`。这条流程在 CPU 上读取运动计划和 PNG 裁片。下面的 Beacon 另用绑定布局。

```powershell
$case = 'private/beacon'
& $py -B beacon.py $case
& $py -B -m turnrig check "$case/source/layout.json" "$case/source/poses.json"
& $py -B -m turnrig verify "$case/v01/input"
```

核对清单中有 8 个文件、4 个图层、2 个参数、2 个控制网格、6 个关键形和 1 个遮罩。样例自动生成 `source/`、测试姿势 `stills.json` 和冻结输入 `v01/input/`。只复制最后一个目录，运行 `python -B -m turnrig verify <副本路径>`，即可检查输入能否搬走。重要验收应把清单本身的摘要单独保存，清单内部一致无法证明文件由谁提供。

没有编辑器也能完成这一步。冻结输入尚未生成可选用的工程和运行包。`doctor` 能报告找到的依赖，实际兼容性要靠后面的构建与回放确认。

## 2. 导出，再从磁盘重开

单独安装 [PSD2Live](https://github.com/tsunehimatoi/psd2live/releases/tag/v3.6.7)。当前适配的是 **3.6.7** 的无界面 MCP 工具。把示例路径换成本机可信的编辑器路径。脚本会启动自己的本机会话，使用临时存储，不接管已经打开的桌面工程。

```powershell
$env:PSD2LIVE_EXE = (Resolve-Path 'path/to/PSD2Live.exe').Path
& $py -B "$tool/flow.py" build $case v01
& $py -B "$tool/flow.py" check $case --version v01
& $py -B "$tool/flow.py" select $case v01 --note 'Beacon'
& $py -B "$tool/flow.py" check $case --reopen
```

检查 `v01/build/` 下的 `.psd2live`、`.cmo3`、运行目录、两份导出报告、编辑器读回 `authoring.json` 和回执 `receipt.json`。查看导出报告中的损失项。重开验证以保存的工程为起点，重新导出 VTube Studio 文件并核对。`.cmo3` 在此只验文件摘要，实际用 Cubism Editor 打开需要单独验证。

也可以直接使用 `python -B -m turnrig rebuild INPUT NEW_OUTPUT --editor EXE --cmo3`。目标必须是新目录。已有工程用 `python -B -m turnrig verify INPUT --built OUTPUT` 只读核查，加 `--editor EXE` 后会在临时目录重导。

## 3. 看动作是否真的生效

原生离屏功能另需匹配的 [PSD2Live 渲染库](https://github.com/tsunehimatoi/psd2live/tree/v3.6.7/native/live2d_renderer)、配套着色器和上游说明要求的外部组件。只安装编辑器未必包含渲染库。请使用与本机匹配、来源可信的库。视频编码还要求能从 PATH 调用支持 H.264 编码的 FFmpeg。

```powershell
$env:ANIMARE_RENDERER = (Resolve-Path 'path/to/live2d_renderer.dll').Path
& $py -B "$tool/flow.py" render $case "$case/stills" --poses "$case/stills.json" --size 512
& $py -B "$tool/replay.py" $case "$case/clip" Test --size 512
& $py -B -m turnrig.review compare "$case/stills/center.png" "$case/stills/right.png"
```

左、右两帧的琥珀色指针应相差 224 像素。从 `right` 切到 `both`，指针水平位置应保持不变，同时升高 36 像素。在 `stills/frames.json` 中检查回正。动作来自 `source/groups.json` 的 `Test` 组，时长 4 秒。播放器每帧先推进一次，再记录读回。`clip/playback.json` 应有 120 帧，`ParamSlide` 范围接近 −1 到 +1。这只能证明该合成样例在当前后端的表现。实机还要看输入映射和灵敏度。

## 4. 从自己的角色图开始

在支持项目技能的编程智能体里打开仓库。[技能入口](../.agents/skills/animare/SKILL.md)和脚本按相对位置寻找 `turnrig`，请保留整个仓库结构。[制作流程](../.agents/skills/animare/references/production.md)给出输入格式和每张图需要单独完成的工作。[返修流程](../.agents/skills/animare/references/revision.md)说明同帧对比和恢复方式。

- `intake` 原样保存用户指定的单张图，不会自动拆件。案例放在 `private/` 或仓库外，每版保留对应的生成脚本、标注和改动理由。
- `freeze` 检查分件、尺寸、路径和关键形。可按需传入动作、图集位置和与当前角色匹配的客户端配置。图片和配置留在本机。目前不支持附带声音的动作文件。
- `select`、`undo` 和 `redo` 只改变本机版本指针，不改播放器安装。保留已验收的版本目录。原件不匹配时恢复对应备份。构建中断时保存现场，将已验证的输入复制到新版本再试。
- 用[运行包检查器](../inspection/README.md)核对引用、同一通道的写入来源和参数名。动作可播、物理接管和面捕输入映射分别验证。

<a id="geometry"></a>
## 几何和画面排查

| 现象 | 先查哪里 |
| --- | --- |
| 转头时像在往外探 | 用[固定衣饰标记](../turnrig/review.py)排除镜头漂移，再看鼻尖、下巴和领口的相对行程。[转头实验](engineering-notes.md)区分可见轮廓与固定表面点。 |
| 耳朵脱离、伸缩 | 从[可见标记拟合附着](../turnrig/articulation.py)，依次核对[颈部](../turnrig/cervical.py)、[前景遮挡](../turnrig/occlusion.py)和[后发连接](../turnrig/scalp.py)。[回归测试](../tests/test_scalp.py)展示父级不兼容时如何放弃错误连接。 |
| 线条变软 | 在相同姿势和机位用 `python -B -m turnrig.review compare A.png B.png --box 20 20 120 120`，区分透明覆盖损失、边缘强度和位置偏移。线条移动后可能依然很锐。 |
| 两端都好，中途出错 | [关键形校验](../turnrig/model.py)检查两条对角线。[关节检查](../turnrig/jointcheck.py)对插值网格采样。[头部检查](../turnrig/headcheck.py)要求已核实的构建及分开的指定图层，可用 `python -B -m turnrig.headcheck --help` 查看参数。 |

对齐可用 `python -B -m turnrig.review align pins.json`。输入示例为 `{"strap":[[10,10],[20,20]],"badge":[[40,30],[80,60]],"hidden":null}`。每组先填待校准视图坐标，再填正面坐标。多取几个真正不动的标记，检查残差再采用统一缩放和平移。命令只给测量值，原图保持不变。

耳部标记按画面左右，解剖命名按角色左右，未镜像时两者方向相反。当前适配器不接受直接挂在旋转控制下的网格。任何阈值都不能代替观看整个动作。

## 运行测试

```powershell
& $py -B -m unittest discover -s tests -v
& $py -B -m unittest discover -s inspection -v
& $py -B -m unittest discover -s dialogue -v
node --test controls/test.mjs
```

集成测试前设置 `$env:ANIMARE_TEST_EDITOR = $env:PSD2LIVE_EXE`。原生仪表测试还会检查 `ANIMARE_RENDERER`。可选透明边扩色依赖 Node.js 和 pngjs 7.0.0，确保能从仓库解析该模块后，设置 `$env:ANIMARE_TEST_BLEED = '1'`。注意本次输出中跳过了哪些测试。独立的 JS 控制实验只需 Node 内置模块。

<a id="scope"></a>
## 公开范围与依赖

ANIMARE 提供制作与返修流程、校验工具、本机接口客户端、合成案例和控制实验。编辑器负责生成工程和编译模型，可选渲染库执行模型，FFmpeg 编码视频。这些外部实现不随仓库分发，各自的使用条件需单独核对。

[离线成片查看器](studio.html)复用[光色实验](studio/actor.frag)中的整幅颜色变换。另附的 WebGL 2 片元着色器面向独立集成，输入为预乘透明度的角色层、视口原点、归一化取景框、线性环境色和曝光、冷暖、侧光、轮廓光控制。公开成片已合成背景，无法单独取得角色透明度。公开工作台自带合成工程。角色图集和原始轨迹留在本机。
