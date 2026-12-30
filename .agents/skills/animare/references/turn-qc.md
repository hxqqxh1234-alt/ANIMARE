# Testing a local change to a warp

Use [turn measurements](../scripts/turn_qc.py) before and after a change. Check how much of the target artwork lands outside the donor grid. Use selected material points and opaque coverage as well as the count of clamped grid nodes. Replace only the intended interior offsets. Preserve the outer ring and the neutral key.

```python
from copy import deepcopy
import numpy as np
from turn_surface import footprint, interior

fit = footprint(donor, source_anchor=src, target_anchor=dst, scale=xy_scale,
                alpha=tile_alpha, origin=tile_left_top, units=spec["scale"], marks=canvas_marks)
candidate = deepcopy(base_warp)
for f in candidate["forms"]:
    # 按本键在该变形器局部设计空间计算。未改的键原值保留。
    rows = local_rows(f["key"])
    if rows is None:
        continue
    d = interior(candidate, rows)
    f["offsets"] = (np.asarray(f["offsets"]) + d).tolist()
```

The transfer function in [j4.py](../scripts/j4.py) accepts an explicit control and returns a proposed warp and the number of clamped vertices. No donor is bundled. A large clamp count is a prompt to inspect the covered area. Verify visibility and silhouettes at intermediate angles before adopting the change.
