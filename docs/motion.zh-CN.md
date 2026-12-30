# 从拆件到动作复核

[English](motion.md) · [项目首页](../README.zh-CN.md) · [本轮研究](progress.zh-CN.md) · [离线工作台](../studio/README.zh-CN.md) · [外部工具配置](build.zh-CN.md)

只想看动作，打开 `studio/index.html` 即可。下面是制作端的复验办法。在仓库根目录运行，使用 Python 3.10 和新输出目录。各节示例可以共用 `private/`。如果已按工作台指南生成 `private/signal`，直接接着执行检查。

## 不用编辑器的检查

```sh
python -m pip install -r requirements.txt
python -B -m tools.signal_example private/signal
python -B .agents/skills/animare/scripts/flow.py qc private/signal/case v01 --out private/signal/case/review
python -B -m tools.part_example private/pin
python -B -m turnrig.layercheck private/pin/layout.json private/pin/poses.json private/pin/parts.json --regions private/pin/proof/regions.json --report private/pin/checked.json --sheets private/pin/check-sheets
python -B .agents/skills/animare/scripts/check_contacts.py tests/data/clasp.json
python -B -m turnrig.mesh_opening
```

- [Signal](../tools/signal_example.py) 用几何图形画出八层仪表。比较 `case/v01/source` 下的计划、冻结后的 `input` 和 `case/review` 下的原图配准、回拼、差分、细线与部件证据。`report.json` 的 `scope` 说明实际检查了哪些项。样例没提供独立遮挡底图真值。
- [挂点样例](../tools/part_example.py)里，扣钉跟着载体走，藏在后面的线要留在底面。检查 `checked.json` 与图板。剪开前还可以用[接缝草图](../.agents/skills/animare/references/parts-plan.md)估算两个接触面之间的相对行程。实物移开后按[拆件流程](layers.zh-CN.md)另验漏空和误填。
- [孔的方向](../turnrig/mesh_opening.py)在正面网格上圈定一个真实内孔，固定最长弦的两端。平移缩小、缩小再旋转，两种姿势的孔面积同为 5.12，方向变化分别为 0° 和 30°。给同一组顶点传入各姿势坐标。仅画在纹理里的透明孔、点序改变、断开或翻面的网格不适用。几何读数还需结合显示尺寸和遮挡。

## 重建两种转法与摆绳

按[构建指南](build.zh-CN.md)配置可信的 `PSD2LIVE_EXE`、`ANIMARE_RENDERER` 和 FFmpeg。本节整套复验还需要自行安装的兼容 64 位 Cubism Core 动态库，将 `ANIMARE_CORE` 设为它的绝对路径。请只加载自己信任的本机库。仓库不附这些外部工具。没有 Core 时可以运行 `--design` 路线，仍需原生渲染器出图，材料点采用设计场估算。原生取样包需要 Core。

```sh
python -B -m tools.signal_example private/swing --elastic
python -B -m tools.signal_example private/rigid --elastic --flat
python -B .agents/skills/animare/scripts/flow.py build private/swing/case v01
python -B .agents/skills/animare/scripts/flow.py build private/rigid/case v01
python -B .agents/skills/animare/scripts/flow.py check private/swing/case --version v01 --reopen
python -B .agents/skills/animare/scripts/flow.py turn-qc private/swing/case v01 --out private/swing/case/turn
python -B .agents/skills/animare/scripts/flow.py turn-qc private/rigid/case v01 --out private/rigid/case/turn
python -B .agents/skills/animare/scripts/flow.py turn-qc private/swing/case v01 --design --out private/swing/case/design
python -B .agents/skills/animare/scripts/flow.py physics-qc private/swing/case v01 --out private/swing/case/physics
python -B .agents/skills/animare/scripts/replay.py private/swing/case private/swing/case/play Sweep --version v01 --fps 30 --frames 144 --size 600
python -B .agents/skills/animare/scripts/physics_pairs.py private/swing/case private/swing/case/play/playback.json private/swing/case/pairs --frames 10 36 51 72 --size 600
python -B studio/pack_turn.py private/rigid/case/v01 private/paired.html --against private/swing/case/v01 --study studio/signal-study.json
```

打开 `private/paired.html`，对照两次独立构建的网格。`turn/report.json` 的 `deltaPP.band` 记录中点沿截面的相对位置变化，单位为百分点。检查 21 个姿势的图片，特别看斜角和回正。`review-required` 表示仍需看图。单点位移无法说明整个表盘有没有转过去。

`physics/report.json` 里有双向 10%、20%、60% 转幅的六项。先看 `turn+` 的中段和梢端，再看 `play/motion.mp4`。`pairs/frames` 中的两帧共享已求解姿势，只将指定的物理输出复位。`--mute` 可缩小复位范围，下游参数保留原值。这是单帧归因。评估改动后的回弹时间需要重新求解。仪表缺少躯干、眨眼和视线，结果标为 `limited`。

## 给新工程加复核

普通 `intake` 和历史 Beacon 路径保留。要让新制作按计划核查，在 [制作流程](../.agents/skills/animare/references/production.md)的 `intake` 命令末尾加 `--production`。先定动作和观察部位，再为各版创建 `v01/source`。工具不会自动识别脸部结构。不要把示例坐标直接套给角色。

| 阶段 | 留存什么 | 怎样读 |
| --- | --- | --- |
| 拆件与挂点 | `parts.json`，按需加 `proof/regions.json`、`sketch.json`、`art-qc.json`、`strokes.json` | 对照 [layercheck](../turnrig/layercheck.py) 和 [art_qc](../.agents/skills/animare/scripts/art_qc.py)。`qc` 优先检查冻结栈。需要跨版本锁定拆件动作时，接收原图时另给 `--split-plan`。 |
| 回拼 | 新证据目录里的 `report.json` 和 `review-template.json` | 先修阻断项。对有意保留或误报的提示，在 `source/art-review.json` 保留本轮指纹，逐条写 `intentional` 或 `false-positive`、理由和版本内的证据图片路径。输入改变后重查。 |
| 转头与物理 | `source/turn-qc.json`、`source/physics-qc.json` 和原始帧、测量记录 | [横转检查](../.agents/skills/animare/scripts/turn_qc.py)沿材质截面、挂点、轮廓与可见度复核。[物理检查](../.agents/skills/animare/scripts/physics_qc.py)分开记录输入、反向行程、峰值和残留。缺少的通道要明确说明。自选 `--plan` 仅供诊断。 |
| 选版 | 直接位于案例目录下的 `physics` 和 `turn` 证据目录 | 对需验转头的新版本，制作人看过逐帧图与原速回放后，在 `turn/review.json` 填写转向、覆盖、神态和运动意见。确定保留才写 `keep`，再给 `select` 添加 `--physics-qc CASE/physics --turn-qc CASE/turn`。这只改变本机指针。本人观感和直播验证单独记录。 |

[挂点](../turnrig/attachment.py)传递父级运动。[发束路径](../.agents/skills/animare/scripts/hair_paths.py)核对定义顺序。迁移已有控制时，按[覆盖与内部修正说明](../.agents/skills/animare/references/turn-qc.md)核对锚点、单位、超界节点和中立姿势。需要自己提供有权使用的参考网格。

## 动作、表情与声音分别写哪些参数

[身体控制](../.agents/skills/animare/scripts/body_actions.py)里的 `follow` 保留已有标定，`presets` 让每个互斥动作写完共用的专用轴，闲置侧写中立。先查表情、物理、追踪映射和已有快捷键。不要让动作抢写这些输出。Signal 的左右旗共用一组动作轴。Sweep 的指针轨道和 High 预设供分开查看。

[离线语音](../turnrig/voice.py)需要自己提供同一人的一句话和五段独立参考音 `A.wav`、`I.wav`、`U.wav`、`E.wav`、`O.wav`。均为 22,050 Hz、单声道、16 位 PCM WAV。输入放在本机私有目录。

```sh
python -B -m turnrig.voice private/take.wav private/vowels private/speech.motion3.json
```

每秒 30 个样本，生成 `ParamVoiceLevel` 与五个 `ParamVowel*` 通道。输出只描述音量和频谱相似程度。它不能识别台词，也不会自动让一个没有口型绑定的模型说话。`dual_aperture` 可将现有 0 到 1 的单轴张口网格扩成双输入，保留实时开口控制。检查无声、单独开口、微笑、说话和切场后的复位。公开测试用固定种子的滤波噪声，不附录音。
