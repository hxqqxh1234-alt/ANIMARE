'use strict';
// The public source is a flattened, silent 120-frame clip. Timing here has
// no access to the model, a camera, the user's files or a tracking stream.
const el = id => document.getElementById(id);
const video = el('video');
const frames = 120, fps = 30, hero = 74;
const presets = [
  [0, 0, [1, 1, 1], 0],
  [10, 13, [1, .89, .65], .19],
  [-10, 53, [1, .37, .19], .45],
  [-60, -51, [.23, .43, 1], .52],
];
const state = { preset: 0, raw: false, step: hero };
const labels = {
  en: {
    lang: '简体中文', lab: 'Turn Lab ↗', kicker: 'SINGLE-VIEW STUDY', fan: 'Unofficial portrait',
    description: 'A right turn made from one illustration. Watch the eyes lead the head, then follow the return to center.',
    jump: 'Inspect a frame', light: 'Display lighting', reset: 'Reset',
    exposure: 'Exposure', temp: 'Warmth', zoom: 'Framing',
    credit: 'ANIMARE · 4 s · 30 fps · silent', clip: 'Open clip ↗',
    note: 'Recorded model playback. Color and crop affect this video only. No live tracking or 3D relighting.',
    original: 'ORIGINAL', edited: 'GRADED', compare: 'Show original light', resume: 'Show adjustments',
    stops: ['Front', 'Blink', 'Speech', 'Turn'], filters: ['Original', 'Morning', 'Sunset', 'Night'],
    play: 'Play', pause: 'Pause', head: 'Frame', rate: 'Speed', prev: 'Previous frame', next: 'Next frame',
    problem: 'Video unavailable. Keep the media folder next to this page and use a browser with H.264 playback.',
  },
  zh: {
    lang: 'English', lab: '转头实验 ↗', kicker: '单张正面图试作', fan: '非官方拟人',
    description: '观察右转时视线如何带动头部，再看眨眼、开口和回正时五官的位置。',
    jump: '定格检查', light: '画面调色', reset: '重置',
    exposure: '曝光', temp: '冷暖', zoom: '取景',
    credit: 'ANIMARE · 4 秒 · 30 帧/秒 · 无声', clip: '打开成片 ↗',
    note: '这里播放模型录制成片。调色和取景只作用于整段画面，不含真人面捕或三维光照重建。',
    original: '原色', edited: '调色预览', compare: '对照原色', resume: '查看调色',
    stops: ['正面', '眨眼', '口型', '右转'], filters: ['原色', '晨光', '夕照', '夜色'],
    play: '播放', pause: '暂停', head: '帧', rate: '速度', prev: '上一帧', next: '下一帧',
    problem: '无法播放。请保留和页面同级的 media 文件夹，使用支持 H.264 的浏览器。',
  }
};
let zh = location.hash === '#zh' || (location.hash !== '#en' && navigator.language.startsWith('zh'));
const words = () => labels[zh ? 'zh' : 'en'];
const identify = (id, title) => {
  el(id).setAttribute('aria-label', title);
  el(id).title = title;
};

function timeUI(frame) {
  state.step = Math.max(0, Math.min(frames - 1, frame));
  el('head').value = String(state.step);
  el('counter').textContent = String(state.step + 1).padStart(3, '0') + ' / ' + frames;
  el('head').setAttribute('aria-valuetext', el('counter').textContent);
  document.querySelectorAll('[data-frame]').forEach(b =>
    b.setAttribute('aria-pressed', String(Number(b.dataset.frame) === state.step)));
}
function seek(frame) {
  video.pause();
  timeUI(frame);
  // Aim inside the sample, including frame zero and the last frame.
  if (video.readyState >= 1) video.currentTime = (state.step + .25) / fps;
}
function playing() {
  el('play').querySelector('use').setAttribute('href', video.paused ? '#triangle' : '#pause');
  for (const id of ['play', 'surface']) identify(id, words()[video.paused ? 'play' : 'pause']);
}
function monitor() {
  if (video.paused) return;
  timeUI(Math.floor(video.currentTime * fps));
  requestAnimationFrame(monitor);
}
function unavailable() {
  el('problem').hidden = false;
  for (const id of ['surface', 'prev', 'next', 'rate', 'play', 'head']) el(id).disabled = true;
  document.querySelectorAll('[data-frame]').forEach(b => b.disabled = true);
}
function toggle() {
  if (video.paused) video.play().catch(err => { if (err.name !== 'AbortError') unavailable(); });
  else video.pause();
}

const linear = x => x <= .04045 ? x/12.92 : ((x+.055)/1.055)**2.4;
const encode = x => x <= .0031308 ? 12.92*x : 1.055*x**(1/2.4)-.055;
// A flat video has no silhouette mask. Tabulate only the spatially uniform
// part of actor.frag so a file:// page can preview lighting without WebGL.
function channelTable(channel, ev, warmth, tint, mix) {
  const gain = 2**(ev + warmth*[.39,.015,-.54][channel]);
  const fill = 1 + mix*(.36 + .75*tint[channel] - 1);
  const blend = Math.min(1, 2*Math.abs(ev) + Math.abs(warmth) + mix);
  return Array.from({length: 256}, (_, i) => {
    const c = linear(i/255)*gain*fill;
    const t = Math.max(c - .82, 0);
    const knee = Math.min(c, .82) + t/(1+t/.18);
    return Math.min(1, encode(c + blend*(knee-c))).toFixed(6);
  }).join(' ');
}
function display() {
  const ev = Number(el('exposure').value)/100, warmth = Number(el('temp').value);
  const crop = Number(el('zoom').value);
  const [baseEV, baseTemp, tint, mix] = presets[state.preset];
  const neutral = !ev && !warmth && !mix;
  if (neutral) state.raw = false;
  const processed = !neutral && !state.raw;
  const t = words();
  const number = v => (v > 0 ? '+' : '') + v;
  el('exposure').nextElementSibling.textContent = number(ev)+' EV';
  el('temp').nextElementSibling.textContent = number(warmth);
  el('scale').textContent = el('zoom').nextElementSibling.textContent = crop+'%';
  el('mode').textContent = processed ? t.edited : t.original;
  el('compare').disabled = neutral;
  el('compare').setAttribute('aria-pressed', String(state.raw));
  el('compare').querySelector('span').textContent = state.raw ? t.resume : t.compare;
  video.style.transform = 'scale(' + crop/100 + ')';
  if (processed) {
    document.querySelectorAll('#grade feComponentTransfer > *').forEach((func, i) =>
      func.setAttribute('tableValues', channelTable(i, ev, warmth/100, tint, mix)));
  }
  video.style.filter = processed ? 'url(#grade)' : 'none';
  document.querySelectorAll('[data-preset]').forEach(b => {
    const match = Number(b.dataset.preset) === state.preset && baseEV === Math.round(ev*100) && baseTemp === warmth;
    b.setAttribute('aria-pressed', String(match));
  });
}
function apply(index) {
  state.preset = index;
  state.raw = false;
  el('exposure').value = presets[index][0];
  el('temp').value = presets[index][1];
  display();
}
function language() {
  const t = words();
  document.documentElement.lang = zh ? 'zh-CN' : 'en';
  for (const id of ['lang','lab','kicker','fan','description','jump','light','credit','clip','note','problem'])
    el(id).textContent = t[id];
  for (const id of ['exposure','temp','zoom']) el(id).previousElementSibling.textContent = t[id];
  for (const id of ['head','prev','next','rate']) identify(id, t[id]);
  el('reset').querySelector('span').textContent = t.reset;
  document.querySelectorAll('[data-frame]').forEach((b,i) => b.textContent = t.stops[i]);
  document.querySelectorAll('[data-preset] span').forEach((span,i) => span.textContent = t.filters[i]);
  display();
  playing();
}
el('lang').onclick = () => { zh = !zh; language(); };
el('rate').onchange = () => { video.playbackRate = Number(el('rate').value); };
el('surface').onclick = el('play').onclick = toggle;
el('prev').onclick = () => seek(state.step-1);
el('next').onclick = () => seek(state.step+1);
el('head').oninput = e => seek(Number(e.target.value));
document.querySelectorAll('[data-frame]').forEach(b => { b.onclick = () => seek(Number(b.dataset.frame)); });
document.querySelectorAll('[data-preset]').forEach(b => { b.onclick = () => apply(Number(b.dataset.preset)); });
for (const id of ['exposure', 'temp']) el(id).oninput = () => { state.raw=false; display(); };
el('zoom').oninput = display;
el('compare').onclick = () => { state.raw = !state.raw; display(); };
el('reset').onclick = () => { el('zoom').value = 100; apply(0); };
video.addEventListener('play', () => { playing(); monitor(); });
video.addEventListener('pause', playing);
video.addEventListener('error', unavailable);
document.addEventListener('visibilitychange', () => { if (document.hidden) video.pause(); });
document.addEventListener('keydown', e => {
  if (e.target !== document.body || e.altKey || e.ctrlKey || e.metaKey) return;
  if (e.code === 'Space') { e.preventDefault(); toggle(); }
  if (e.code === 'ArrowLeft') seek(state.step-1);
  if (e.code === 'ArrowRight') seek(state.step+1);
});
language();
timeUI(hero);
if (video.error) unavailable();
else if (video.readyState >= 1) seek(hero);
else video.addEventListener('loadedmetadata', () => seek(state.step), {once:true});
