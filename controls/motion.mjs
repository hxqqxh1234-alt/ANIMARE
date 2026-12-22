const minimum = { turn: -1, tilt: -1, shift: -1, left: 0, right: 0, breath: 0 };

// Quintic easing has zero velocity and acceleration at both joins.
function ease(x) {
  if (x <= 0) return 0;
  if (x >= 1) return 1;
  return x ** 3 * (10 - 15*x + 6*x*x);
}

// Sample freely in seconds. Sum simultaneous gestures before clamping each axis.
export function bodyAt(seconds, gestures) {
  if (!Number.isFinite(seconds) || !Array.isArray(gestures)) throw new TypeError('Invalid sample');
  const body = { turn: 0, tilt: 0, shift: 0, left: 0, right: 0, breath: 0 };
  for (const { times, axes } of gestures) {
    if (!Array.isArray(times) || times.length !== 4 || ![...times].every(Number.isFinite)) {
      throw new TypeError('Expected four times in seconds');
    }
    const [a, b, c, d] = times;
    if (!(a < b && b <= c && c < d)) throw new RangeError('Expected start < peak <= release < end');
    const weight = ease((seconds - a) / (b - a)) - ease((seconds - c) / (d - c));
    for (const [key, value] of Object.entries(axes)) {
      if (!Object.hasOwn(minimum, key) || !Number.isFinite(value) || value < minimum[key] || value > 1) {
        throw new RangeError('Unknown or out-of-range body axis');
      }
      body[key] += value * weight;
    }
  }
  for (const key of Object.keys(body)) body[key] = Math.max(minimum[key], Math.min(1, body[key]));
  return body;
}
