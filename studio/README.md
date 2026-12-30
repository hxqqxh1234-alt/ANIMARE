# ANIMARE Studio · Offline workbench

[简体中文](README.zh-CN.md) · [Project home](../README.md) · [Download ZIP](https://github.com/hxqqxh1234-alt/ANIMARE/archive/refs/heads/main.zip) · [Motion experiments](../docs/progress.md)

Unzip the repository and open `studio/index.html` in a browser with WebGL 2 and DecompressionStream. Choose a language on the opening screen and click **Try Signal**. The sample runs offline without a login, editor or model download. GitHub shows the [source](index.html) on the file page.

![Signal turning on the paper stage as its needle sweeps across the dial](../docs/signal.webp)

## Watch the tick marks

1. Play Sweep on **Stage**. If your system prefers reduced motion, press Play to start. In **Control**, try Port, Starboard and Both. Watch when each flag comes down.
2. Open **Turn** and click the top right of the nine-point pad. A translates the dial. In B, the rim and the interior travel different distances. Press `1` or `2` to switch in place, `3` for both. Which side of the hub has less space between ticks? The pose stays fixed while you switch.
3. Press `0` to reset. Click **Isolate**, then pick the pale face of the dial between tick marks. Drag to turn. The point you picked stays still. If you caught the needle or a screw, press `Esc` and try again. Look at how the lines move around that point. Return to the full view to check the joints.
4. Drag and release to hold a pose, `Shift`-drag horizontally to roll, `Alt`-drag to pan, scroll to zoom. Press `S` to save. **Saved** restores and exports records. Records belong to one project. Export them before switching. **Inspect** gives frame stepping, readings and camera controls.

## Direct *Last ferry*

Choose **Score → File → Import show or script** and load [last-ferry.dialogue.json](last-ferry.dialogue.json) from the extracted folder. Click **Run**. At 3.6 seconds choose a pier. West raises the left flag, east raises the right. Both wave the ferry off. Each branch lasts 4.35 seconds. At the end you can return to the choice and try the other pier.

Edit a line under Scenes or a branch under Script. Try setting the start and end framing for one scene. **File → Export show** writes a `.show.json` tied to the same project, including shots, actions and playback position. Saving a dialogue timeline separately works for imported `animare.dialogue/1` scripts with a choice. It preserves lines, timing and parameter tracks. Both formats are silent. The older [Python dialogue clock](../dialogue/README.md) uses a separate demo format.

## Bring your own work

- **Open folder** accepts a frozen TurnRig `v01/input` folder or an authoring folder with `layout.json` and `poses.json`. Prefer frozen inputs. Ordinary folders open as one version. PNGs, motion files and parameters are processed locally.
- **Open file** accepts an `.animare` package. The project menu at top left can export the current package. Open trusted inputs and keep the exports private. Packages may contain entire textures. When browser storage is unavailable, closing the page loses unexported drafts, poses and camera positions.
- If the picker reports a missing `layers/layout.json` even though it exists, drop the entire folder onto the stage or use **Open file** with `Signal-AB.animare` or your own package. In a Windows automation check, Edge 120 supplied only three top-level files from a 16-file folder. The package worked. Chrome supplied all 16 files.
- After installing the Python dependencies in the [build guide](../docs/build.md), run these commands at the repository root. Use fresh output paths. For your own comparison, point `--base` at the earlier input. A and B share the current motions. Layer files, parameter definitions, masks, hierarchy and control order must match.

```sh
python -B -m tools.signal_example private/signal
python -B -m tools.signal_example private/flat --flat
python -B -m studio.pack_source private/signal/case/v01/input private/single.animare
python -B -m studio.pack_source private/signal/case/v01/input private/pair.animare --base private/flat/case/v01/input --labels Flat Turn
```

## What each view shows

| Entry | How it draws | Question it can answer |
| --- | --- | --- |
| Built-in Signal, folders and [source packages](pack_source.py) in [Studio](index.html) | A preview mesh over PNGs samples source keyforms, opacity and motion curves. Physics stays fixed. | Where does the same input stretch an edge? Do the manual poses and branches read clearly? |
| A review package made by [the native sampler](pack_turn.py) | Reads exported geometry through a locally configured Core and interpolates between captured poses. Expressions and physics are held. A pair requires compatible atlases, topology and inputs. | With one material point held still, how do the two outlines differ? See the [motion guide](../docs/motion.md). |
| [Earlier clip viewer](../docs/studio.html) | A finished video with its background baked in | What happens to framing and color on a particular frame? |

Source preview cannot load arbitrary `.moc3` or `.cmo3` files or a VTube Studio installation. Use native frames and full-speed replay to judge spring timing, precision and final edges. Browser tests used desktop Chrome on Windows, including narrow simulated viewports. Physical touch devices, other operating systems and live tracking remain unverified.
