# Which files write a parameter? / 哪些文件会写入同一参数？

Run both commands from the repository root with Python 3.10+ and its standard library.

在仓库根目录用 Python 3.10 或更高版本执行。只需标准库。

```sh
python -B -m inspection.demo
python -B -m unittest discover -s inspection -v
```

[The demo](demo.py) creates temporary declarations, a one-pixel PNG and a header stub. Motion 0 and the expression both write `Pulse`. Motion 1 shares no direct writes with the expression. The physics group writes `Swing`, so a direct writer exists. Requiring a client mapping for that same ID deliberately produces `not_mapped`.

[演示](demo.py)在临时目录合成声明、单像素 PNG 和文件头占位数据。动作 0 和表情都写入 `Pulse`，动作 1 与表情没有共同直接写入的参数。物理组写入 `Swing`。再单独要求客户端必须映射到它，就能复现 `not_mapped`。

## Inspect your own files / 检查自己的文件

Substitute your local filenames and exact IDs. Both requirements can be repeated.

换成本地文件名和精确参数 ID。两种要求都可以重复传入。

```sh
python -B -m inspection.audit sample.model3.json --authoring bounds.json --vts sample.vtube.json --require Swing --require-mapped Tilt
```

[The scanner](audit.py) reads local references under the model directory and the sidecars you specify. Use files from the same build. `--authoring` expects a JSON object with a `parameters` list of `id`, `min`, `default` and `max` records. Without it, ranges remain unknown. `--vts` optionally checks the model filename and output mappings. Without a readable matching list, `--require-mapped` yields `mapping_unknown`. The JSON report on stdout includes filenames, IDs and hashes. Review it before sharing.

[检查器](audit.py)只读模型目录内的引用和明确指定的附加文件。请使用同一批构建。`--authoring` 接收 JSON 对象，其中 `parameters` 数组每项含 `id`、`min`、`default` 和 `max`，缺少读回时范围留空。可选 `--vts` 核对模型文件名和输出映射。没有可读且匹配的配置时，`--require-mapped` 返回 `mapping_unknown`。标准输出中的 JSON 含文件名、ID 和摘要，分享前请核查。

| Output / 输出 | Interpretation / 含义 |
| --- | --- |
| `declared` · 0 | Supported declarations passed. 支持的声明检查通过。 |
| `degraded` · 1 | Read `issues` for missing, inconsistent or unsupported data. 查看缺失、失配或不支持的项目。 |
| `static_only` · 1 | Standalone PNG. 仅输入静态 PNG。 |
| `blocked` · 2 | Model declaration, MOC3 header or texture check failed. 模型声明、MOC3 文件头或贴图检查失败。 |

`pairs[].shared_ids` lists direct motion and expression overlaps. `[]` means no overlap was found, `null` means unknown. `physics_status` distinguishes `absent`, `unreadable`, `declared` and `unknown`. Only parameter references are checked for physics. Motion ranges cover endpoints only. The scanner does not load a model, decode image pixels, simulate physics or establish runtime conflicts or safe motion limits.

`pairs[].shared_ids` 记录动作与表情直接写入的交集。`[]` 表示未发现重叠，`null` 表示未知。`physics_status` 区分无引用、读不出、已声明和未知。物理只查参数引用，动作范围只统计端点。检查器不加载模型、不解码像素、不模拟物理，无法判定运行时冲突或安全动作范围。
