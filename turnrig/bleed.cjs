'use strict';
// Extend straight-alpha RGB into a six-pixel band on a temporary export.
// The source art, coverage and every non-transparent pixel stay untouched.
const fs = require('node:fs');
const { PNG } = require('pngjs');
const version = require('pngjs/package.json').version;

function extend(file) {
  const png = PNG.sync.read(fs.readFileSync(file));
  const { data, width, height } = png;
  const original = Buffer.from(data);
  const distance = new Uint8Array(width * height);
  for (let i = 0; i < distance.length; ++i)
    if (data[4*i+3] === 0) distance[i] = 255;

  const queue = [];
  for (let i = 0; i < distance.length; ++i) {
    if (distance[i] !== 255) continue;
    const x = i % width;
    if ((x && distance[i-1] === 0) || (x+1 < width && distance[i+1] === 0)
        || distance[i-width] === 0 || distance[i+width] === 0) {
      distance[i] = 1;
      queue.push(i);
    }
  }
  let filled = 0;
  for (const i of queue) {
    const x = i % width, depth = distance[i];
    let red = 0, green = 0, blue = 0, total = 0;
    for (const k of [x ? i-1 : -1, x+1 < width ? i+1 : -1, i-width, i+width]) {
      if (k < 0 || k >= distance.length) continue;
      if (distance[k] < depth) {
        const weight = distance[k] === 0 ? data[4*k+3] : 1;
        red += weight * data[4*k];
        green += weight * data[4*k+1];
        blue += weight * data[4*k+2];
        total += weight;
      } else if (depth < 6 && distance[k] === 255) {
        distance[k] = depth + 1;
        queue.push(k);
      }
    }
    if (!total) throw new Error('no color source');
    if (data[4*i] || data[4*i+1] || data[4*i+2]) continue;
    data[4*i] = Math.round(red / total);
    data[4*i+1] = Math.round(green / total);
    data[4*i+2] = Math.round(blue / total);
    ++filled;
  }
  const output = PNG.sync.write(png, { deflateLevel: 6 });
  const check = PNG.sync.read(output).data;
  for (let i = 0; i < check.length; i += 4) {
    if (check[i+3] !== original[i+3] ||
        (original[i+3] && original.readUInt32LE(i) !== check.readUInt32LE(i)))
      throw new Error('visible pixel changed');
  }
  fs.writeFileSync(file, output);
  return { width, height, filled };
}

const files = process.argv.slice(2);
console.log(JSON.stringify({ node: process.version, pngjs: version, pages: files.map(extend) }));
