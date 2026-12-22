function quantile(samples, fraction) {
  if (!Array.isArray(samples) || samples.length < 5 || ![...samples].every(Number.isFinite)) {
    throw new RangeError('Expected at least five finite samples');
  }
  const sorted = [...samples].sort((x, y) => x - y);
  return sorted[Math.floor((sorted.length - 1) * fraction)];
}

function validate({ low, center, high, dead }) {
  if (![low, center, high, dead].every(Number.isFinite) || dead < 0 ||
      !(high > center + dead) || !(low === center || low < center - dead)) {
    throw new RangeError('Insufficient travel outside the dead band');
  }
  return { low, center, high, dead };
}

// Omit low for a unipolar input such as aperture.
export function calibrate({ low, center, high }) {
  const rest = quantile(center, 0.5);
  const dead = 1.25 * quantile(center.map(x => Math.abs(x - rest)), 0.95);
  const bottom = low === undefined ? rest : quantile(low, 0.5);
  if (low !== undefined && bottom >= rest) throw new RangeError('No negative travel');
  return validate({ low: bottom, center: rest, high: quantile(high, 0.5), dead });
}

// One instance per channel. Every tick, including missing measurements, advances time.
export class Tracker {
  #profile; #hold; #release; #tau; #threshold;
  #time; #seen; #value; #last;

  constructor(profile, { holdMs = 60, releaseMs = 200, tauMs = 25, threshold = 0.5 } = {}) {
    this.#profile = validate(profile);
    if (![holdMs, releaseMs, tauMs, threshold].every(Number.isFinite) ||
        holdMs < 0 || releaseMs <= 0 || tauMs <= 0 || threshold < 0 || threshold > 1) {
      throw new RangeError('Invalid tracking settings');
    }
    this.#hold = holdMs;
    this.#release = releaseMs;
    this.#tau = tauMs;
    this.#threshold = threshold;
    this.reset();
  }

  reset() {
    this.#time = this.#seen = -Infinity;
    this.#value = this.#last = 0;
  }

  step(ms, raw, confidence = 1) {
    if (!Number.isFinite(ms) || ms < 0 || ms <= this.#time) throw new RangeError('Reset before seeking');
    const dt = ms - this.#time;
    this.#time = ms;
    if (!Number.isFinite(raw) || !Number.isFinite(confidence) || confidence < this.#threshold || confidence > 1) {
      const age = ms - this.#seen;
      const w = Math.min(1, Math.max(0, (age - this.#hold) / this.#release));
      this.#value = this.#last * (1 - w*w*(3 - 2*w)) || 0;
      return { value: this.#value, status: w === 1 ? 'rest' : w === 0 ? 'hold' : 'release' };
    }
    const { low, center, high, dead } = this.#profile;
    const target = raw > center + dead ? Math.min(1, (raw - (center + dead)) / (high - (center + dead)))
      : raw < center - dead && low < center ? Math.max(-1, (raw - (center - dead)) / (center - dead - low))
      : 0;
    const gap = this.#time - this.#seen > this.#hold + this.#release;
    if (gap) this.#value = 0;
    const alpha = dt === Infinity ? 1 : -Math.expm1(-Math.min(dt, 2 * this.#tau) / this.#tau);
    this.#value += alpha * (target - this.#value);
    this.#seen = ms;
    this.#last = this.#value;
    return { value: this.#value, status: 'tracked' };
  }
}
