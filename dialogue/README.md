# A clock for branching dialogue / 分支对白时钟

Run both commands from the repository root with Python 3.10+ and its standard library.

在仓库根目录用 Python 3.10 或更高版本执行。只需标准库。

```sh
python -B -m dialogue.demo
python -B -m unittest discover -s dialogue -v
```

[The demo](demo.py) asks which signal to send. The common lines take 1,500 ms. Even a 5,000 ms step stops at the choice and discards the excess time. The demo saves this point and tries each answer. At 450 ms it pauses, reloads the saved cursor and advances a second while paused. The frame still matches a direct seek to 450 ms.

[演示](demo.py)询问要发出哪种灯光信号。公共段共 1,500 毫秒。一次推进 5,000 毫秒也会停在选择点，丢弃多出的时间。演示保存这个位置并分别选择两种回答。每条分支到 450 毫秒时暂停、存档、读档，暂停期间推进一秒，恢复后的输出仍与直接定位 450 毫秒一致。

| Option / 选项 | Caption / 字幕 | Glow / 亮度 | Result / 结局 |
| --- | --- | ---: | --- |
| `flash` | One quick flash. | 0.5 | `short` |
| `hold` | Keep it lit. | 1.0 | `long` |

```python
from dialogue.cursor import sample, seek, validate
from dialogue.demo import SCENE

validate(SCENE)
state = seek(SCENE, "quick", 300, option_id="flash")
frame = sample(SCENE, state)
assert frame["owners"]["glow"] == "fade"
assert frame["values"]["glow"] == 1
```

[The cursor](cursor.py) uses integer milliseconds. Each track owns a channel from its first key up to, but excluding, its last key. At 300 ms the rising light hands control to the fade. Values interpolate linearly. Replace the whole frame on every sample to release old channels after a jump. A choice or ending clears the caption and returns all channels to defaults.

[游标](cursor.py)按整数毫秒计时。每条轨道从首个关键点起接管通道，到最后一个关键点时释放。第 300 毫秒由渐亮交给渐暗，关键点之间线性插值。每次采样要替换整个输出，跳转后旧通道才能释放。选择点和结局清空字幕，所有通道回到默认值。

Call `validate` once on a prepared scene and keep it unchanged. Bump `revision` when editing. Use `restore` after reading a JSON save to reject stale versions, mixed branches and inconsistent endings. [Tests](test_cursor.py) check all 3,600 line offsets in the sample. The experiment covers timing and data only. It includes no game engine, audio or character renderer.

准备场景后先调用一次 `validate`，运行期间保持数据不变，改稿时更新 `revision`。读取 JSON 存档后用 `restore` 检查版本、分支和结局是否一致。[测试](test_cursor.py)覆盖样例全部 3,600 个句内毫秒位置。实验只验证时钟和数据，未接入游戏引擎、声音或角色渲染。
