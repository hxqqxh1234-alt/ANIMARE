const smooth = x => x >= 1 ? 1 : x <= 0 ? 0 : x*x*(3 - 2*x);

function bounded(x, minimum = 0) {
  if (!Number.isFinite(x) || x < minimum || x > 1) throw new RangeError('Invalid mouth value');
  return x;
}

// The caller supplies all shapes. A cue can override either weighted mean.
export function articulate(cue) {
  if (!cue || typeof cue !== 'object' || Array.isArray(cue) ||
      Object.keys(cue).some(k => !['mix', 'open', 'width', 'close', 'pause'].includes(k)) ||
      (cue.pause !== undefined && typeof cue.pause !== 'boolean') ||
      (cue.mix !== undefined && !Array.isArray(cue.mix))) throw new TypeError('Invalid speech cue');
  let total = 0, aperture = 0, spread = 0;
  for (const { weight, open, width } of cue.mix ?? []) {
    total += bounded(weight);
    aperture += weight * bounded(open);
    spread += weight * bounded(width, -1);
  }
  const close = bounded(cue.close ?? 0);
  const open = bounded(cue.open ?? (total ? aperture / total : 0)) * (1 - close);
  const width = bounded(cue.width ?? (total ? spread / total : 0), -1);
  if (cue.pause) return { open: 0, width: 0, press: 0 };
  // Fade width near closure. Pressure should not be visible on an open mouth.
  const visible = smooth(open / 0.15);
  return { open, width: visible ? width * visible : 0, press: close * (1 - visible) };
}

export function level(pcm, reference) {
  if (!pcm?.length || !Number.isFinite(reference) || reference <= 0) throw new RangeError('Invalid block');
  let sum = 0;
  for (const x of pcm) {
    if (!Number.isInteger(x) || x < -32768 || x > 32767) throw new RangeError('Expected signed 16-bit PCM');
    sum += x*x;
  }
  return Math.min(1, Math.sqrt(sum / pcm.length) / reference);
}

export class Speech {
  #time; #previous; #release;
  constructor() { this.reset(); }
  reset() {
    this.#time = -Infinity;
    this.#previous = this.#release = null;
  }

  // Supply a fresh host frame on every tick. Optional width and press work as a pair.
  step(ms, base, cue = null, blocked = false) {
    if (!Number.isFinite(ms) || ms < 0 || ms <= this.#time) throw new RangeError('Reset before seeking');
    if (typeof blocked !== 'boolean') throw new TypeError('Expected a boolean ownership flag');
    const shape = Object.hasOwn(base, 'width') && Object.hasOwn(base, 'press');
    const host = { open: bounded(base.open), width: shape ? bounded(base.width, -1) : 0,
      press: shape ? bounded(base.press) : 0 };
    const target = cue === null ? null : articulate(cue);
    const dt = ms - this.#time;
    if (blocked || dt > 250) this.#previous = this.#release = null;
    let values = null, status = blocked ? 'host' : 'idle';
    if (!blocked && target) {
      const from = this.#previous ?? host;
      const alpha = dt === Infinity ? 1 : -Math.expm1(-Math.min(dt, 50) / 25);
      values = {};
      for (const k of Object.keys(host)) values[k] = from[k] + (target[k] - from[k]) * alpha;
      status = cue.pause ? 'pause' : 'speech';
      this.#release = null;
    } else if (!blocked && this.#previous) {
      this.#release ??= { ms: this.#time, from: this.#previous };
      const weight = smooth((ms - this.#release.ms) / 120);
      if (weight < 1) {
        values = {};
        for (const k of Object.keys(host)) values[k] = this.#release.from[k] * (1-weight) + host[k] * weight;
        status = 'release';
      }
    }
    this.#time = ms;
    this.#previous = values;
    if (!values) return { frame: base, status };
    return { frame: { ...base, ...(shape ? values : { open: values.open }) }, status };
  }
}
