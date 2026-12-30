# 绑定前怎样检查拆件

[中文首页](../README.zh-CN.md) · [English](layers.md) · [研究与反例](research.zh-CN.md) · [构建模型](build.zh-CN.md)

**从一个动作开始。** 扣环滑动时，投影跟它走，金线留在布面。扣环可以摘掉时，底下的金线还得接得上。画第一张精细蒙版前，先把这张图真正需要的状态写下来。

[![左图为原位，中、右两图是扣环同幅移动后的同位置特写。](split.svg)](research.zh-CN.md)

[下载 ZIP](https://github.com/hxqqxh1234-alt/ANIMARE/archive/refs/heads/main.zip) 并解压，在本机打开 `docs/split.html`。依次点 **原位 → 移开 → 放大断处 → 撤下**，看断口如何露出来。点 **看小钉**，对照一处可以留给人工判断的微小变化。页面自带画面和读数。直接点 GitHub 里的 HTML 文件会看到源码。

## 运行样例

在仓库根目录用新环境里的 Python 运行。Windows 环境配置见[搭建指南](build.zh-CN.md)。下面的检查用 Pillow、NumPy 和 OpenCV，在 CPU 上运行，无需编辑器、模型权重、在线服务或显卡。每次运行都用新目录。

```powershell
python -m pip install -r requirements.txt
python -B -m tools.split_example private/split --standalone
python -B -m tools.exposure_example private/exposure
python -B -m tools.cutout_example private/patches
python -B -m tools.strand_example private/ribbons
```

| 输出位置 | 重点看什么 |
| --- | --- |
| [扣环](../tools/split_example.py) · `private/split/preview.html` | 原位无差，正向移开有 60 个差异点，全撤有 156 个。完整数据在 `review/report.json`。可选参数还会生成 `comparison.svg`。 |
| [双遮挡](../tools/exposure_example.py) · `private/exposure/result/report.json` | 全部一起平移，实底缺口为 0。两件分开时露出 938 点。全撤时露出 2,345 点。全撤还能看到正常动作以外的底面。 |
| [局部取件](../tools/cutout_example.py) · `private/patches/{buckle,dash,bar}/result/` | 将 `receiver.png` 和 `foreground.png` 与单独保存的 `reference/` 对照。看内孔、周期虚线，以及仅凭两端无法判断是否连通的实线。 |
| [双色带](../tools/strand_example.py) · `private/ribbons/roots/review.png` | 红色提示可能跟错对象的区域。再单独查[根部和绘制顺序](#strands)。 |

<a id="plan"></a>
## 用自己的分件检查

需要一张坐标已对齐的原稿、实际 PNG 裁片和一份运动计划。工具会测量这些选择的后果。在哪儿切、隐藏部分画什么，仍需制作者或智能体根据该图判断。原件和产物放在 `private/` 或仓库外。报告本身也含画面和图层名。

**1. 写下谁跟谁动。** 样例的 `private/split/plan.json` 使用画布像素，向右、向下为正。

```json
{
  "format": "animare.split/1",
  "canvas": [640, 400],
  "view": [320, 200],
  "actions": {
    "Buckle": {"shift": [14, 8], "over": ["Cloth"], "followers": ["Shadow"]},
    "Stud": {"shift": [-8, 4], "over": ["Cloth"]}
  },
  "together": {"Together": ["Buckle", "Stud"]}
}
```

- 每个动作都单独测。给一个非零整数位移，工具会试正、反方向，再撤下整组。只试撤下写 `null`。`followers` 里的部件始终跟主件走。能独立开关的另列动作。`together` 在独动之外追加合动。
- `over` 列出应当露出的承接面。已知是自由外缘才写 `[]`。不确定时省略该字段，[计划预检](../turnrig/split_plan.py)会提醒补查。
- `view` 是日常看整幅画时的像素尺寸，保持宽高比且不放大。未知时可省略。关键五官或重要轮廓等微小变化也需要复核的动作，加 `"critical": true`。

**2. 导出实际图层。** 照 `private/split/v01/layout.json` 的格式写。顶层字段为 `width`、`height`、`source`（原稿文件的 SHA-256）、`origin`（`top-left`）、`order`（`bottom-to-top`）和 `layers`。按从下到上的绘制顺序列出所有可见层，静止层也保留。每层有唯一 `id`、单帧直通道 RGBA PNG 的相对 `path`、该文件的 SHA-256 `hash`，以及画布内整数 `x, y, w, h`。[样例导出代码](../tools/split_example.py)直接从实际裁片写这些值。

命令支持普通 Alpha 叠加。两版使用同一张原稿和同一机位。`psd2live-layout` 绑定布局、隐式剪贴、隐藏组、混合效果和形变网格需要另验。可以导出已落实显隐与遮罩的静态层，也可以在编辑器里检查真实模型。

**3. 对齐名称和归属。** 参考 `private/split/map.json`。每个运动对象或承接面对应一层或多层实际 ID。只对应一层且名称相同的可省略映射。两个能独动的对象不能共用同一裁片。区域采用左闭右开、上闭下开的 `[左, 上, 右, 下]`。也可写 `{"origin":[x,y],"path":"mask.png"}`，附相对路径的 0/255 灰度 PNG。可选 `sha256` 用于锁定文件。

```json
{
  "roles": {"Buckle":["buckle"], "Shadow":["shade"], "Stud":["stud"], "Cloth":["cloth"]},
  "checks": {
    "frame": {"action":"Buckle", "receiver":"Cloth", "carry":[230,192,238,204],
              "open":[270,177,340,221], "support":[230,192,238,204]}
  }
}
```

| 字段 | 实际检查 |
| --- | --- |
| `carry` | 原位可见的笔画必须由主件自己带走，随动件不能代替。 |
| `open` | 主件在这里要有孔，后面的底面仍可有完整材料。 |
| `support` | 原位由本组遮挡。整组移开后要露出指定承接层，其自身 Alpha ≥ 250。 |
| `air` | 指定承接层在这里必须完全透明，即使更深层有实色也一样。 |
| `scope` | 在实际移开区以外附加想复看的区域，不授予补画或取色许可。 |

只标有依据的位置。主件覆盖和最上层判断用 Alpha 128 作筛查界限。混色边仍要另看。

<a id="report"></a>
## 在同一套动作下比较两个版本

下面复用前面生成的样例。实际制作时换成自己的文件。两版可以分别映射到不同层名，运动计划保持一致。

```powershell
python -B -m turnrig.split_review plan private/split/plan.json
python -B -m turnrig.split_review check private/split/plan.json private/split/source.png private/split/v01/layout.json private/first --map private/split/map.json
python -B -m turnrig.split_review check private/split/plan.json private/split/source.png private/split/v02/layout.json private/pair --map private/split/map.json --before private/split/v01/layout.json --before-map private/split/map.json
```

**预期退出码依次为 0、0、1。** 最后一条故意报告被擦断的金线。打开 `private/pair/index.html`，结合 `report.json` 看。移动复核页时保留整个目录。

1. **先看原位。** `neutral` 把每版整幅回拼图和原稿对照，包含 Alpha。仅在双方都完全透明时忽略 RGB。`difference.png` 的白点是本版差异位置。`returnExact` 另查回中能否恢复自己的起点。
2. **正移、反移、撤下。** 既看移开区，也看全图变化最大处。前者集中检查露出来的地方，后者还能看到新压住的一侧。比较时分别扣除各版的原位画面。两种材料同色时，仍须核对[露出的是哪一层](../turnrig/split_surfaces.py)。
3. **按观看尺寸决定是否再修。** [显示测量](../turnrig/motion_review.py)在浅、暗两种底色上按声明的显示网格平均带符号的变化量。放大检查后再回到常用尺寸。[提示阈值](../turnrig/split_review.py)只安排复核顺序，未经人眼校准。

`checked` 退出 0，表示自动检查没有待处理警报，但可能仍需首次看图或人工判定小差异。`review` 和 `blocked` 都退出 1。看 `alerts` 里的复核项和 `blockers` 里的明确冲突。`split_review` 输入错误退出 2。命令成功不能证明隐藏画法正确或绑定后自然。

## 只修会露出的材料

先看[双遮挡样例](../turnrig/exposure.py)。在承接面坐标里算相对位移，也要看动作中途。真实开孔和缺底分开标。合成图完全透明的地方，可以排除不透明的可见层。合成图有实底时，单靠它无法判断前件有没有孔。

要核对取色，参考样例映射中的 `paint`。每个作业只针对一个承接层 `receiver`。`allowed` 圈出候选色源，`forbidden` 排除污染区，`repair` 指定全遮下的修补区，`surface` 可限制连通的材料范围。可用 `samples` 声明实际取样位置。[取色检查](../turnrig/sampling.py)要求原稿和承接层都不透明、颜色相同、上方没有任何覆盖，并能四连通到补区。旧稿曾被遮住的位置也可能被排除。不连通的部分留给人工。程序能核验申报，无法知道外部画笔真正取过什么颜色。

单一不透明 RGB 底材的局部裁片，可查看 `private/patches` 里生成的[取件作业](../turnrig/cutout.py)。下面的可选命令分别保留两种解释。

```powershell
python -B -m tools.review_openings private/patches/buckle/job.json private/opening --point 166 87 --lift
python -B -m tools.review_bands private/patches/bar/source.png private/patches/bar/result/repair.png private/patches/bar/result/receiver.png private/bands --samples private/patches/bar/result/observed.png --coverage private/patches/bar/front.png --stop 0.25 0.75
python -B -m tools.review_motion private/patches/bar/job.json private/alternatives --a private/bands/1/join.png private/patches/bar/result/foreground.png --b private/bands/1/break.png private/patches/bar/result/foreground.png
```

指定点用于试开内孔。线条的两种候选共用同一前件。一版接通，一版中断，先看移开与撤下，再查两版原位。整段被挡的笔画可能有多种合理解释。另有 [Alpha 上界](../turnrig/alpha_bounds.py)、[线条接续](../turnrig/continuation.py)和[逐阶段细线检查](../turnrig/fidelity.py)可分别定位。

<a id="strands"></a>
## 一笔该跟哪束头发动？

双色带样例故意把 12 像素宽的绿色带交给橙色层。三个问题可以分别验证。运行 `tools.strand_example` 后，用以下命令在新位置重跑。

```powershell
python -B -m turnrig.strand_motion private/ribbons/source.png private/ribbons/plan.json private/ribbons/layout.json private/ribbons/anchors.json private/roots
python -B -m turnrig.strand_pins private/ribbons/source.png private/ribbons/plan.json private/ribbons/layout.json private/ribbons/pins.json private/contact.json
python -B -m turnrig.strand_depth private/ribbons/source.png private/ribbons/plan.json private/ribbons/layout.json private/ribbons/slots.json private/depth.json
```

- [运动归属](../turnrig/strand_motion.py)比较通向两处内部锚点的路径。本窗口标出 1,008 点。穿插细线可能在交叉处串到另一束同色头发。改蒙版前沿两端追笔，保留真实空隙。
- [根部接触](../turnrig/strand_pins.py)单独查指定裁片和夹座。6 个有相对位移的状态里，整件刚性平移有 4 次脱座。另一条中心线方案让根部跟夹座走、末端自由活动。中心线不能验证整个根宽、网格形变和物理。
- [绘制先后](../turnrig/strand_depth.py)把 `Outer` 放到 `Inner` 正下方，保持运动不变。原位没有可见变化，12 个测试状态有 3 个不同。可以共用运动，也可以各自占用不同绘制深度。

用于自己的裁片时，三条命令都可用 `--mapping` 提供名称映射。既定动作无法区分的解释先并存。真正选版前，用[原生回放](build.zh-CN.md)检查实际形变、停头余动和回中。
