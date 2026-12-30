# Predict contact before cutting

Record a point on each side of a seam in the source image. For each named pose, estimate two shifts from rest in that same coordinate system. Use the relative shift. A cuff and a wrist travelling together reveal no additional wrist. The inward normal points into the occluder.

```json
{
  "poses": ["Rest", "Extend", "Return"],
  "contacts": [{
    "id": "Cuff near edge", "relation": "overlap",
    "front": "Cuff", "behind": "Wrist", "reveal": ["Skin"], "exclude": ["Trim"],
    "points": [{"at":[120,180], "intoCover":[0,1],
      "frontShift":[[0,0],[2,11],[-4,-1]], "backShift":[[0,0],[1,3],[2,0]]}]
  }]
}
```

The largest inward travel is 8 px. Lateral travel ranges from −1 to 6 px. These bounds cover the sampled translations of this point. Add intermediate samples at reversals and additional points along a bend. Check internal holes, attaching seams and occluders that can move apart separately.

Use [check_contacts.py](../scripts/check_contacts.py) on your sketch or the [clasp fixture](../../../../tests/data/clasp.json). Then verify the actual [moving layers](../../../../docs/layers.md). An attached seam has an allowance for relative slip. An overlap needs backing. A cap that never comes off during playback may still need a removal test if it can be switched off.
