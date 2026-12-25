// Velocidad, tonalidad y tempo, sin navegador ni modelos: node pruebas/probar_sonido.js
const fs = require('fs'), path = require('path'), assert = require('assert');
const html = fs.readFileSync(path.join(__dirname, '../app/index.html'), 'utf8').replace(/\r\n/g, '\n');
const SR = 44100, RET = 8192;
let Tono;
globalThis.AudioWorkletProcessor = class { constructor() { this.port = {}; } };
globalThis.registerProcessor = (_, c) => Tono = c;
new Function(html.match(/id="estirador">([^]*?)<\/script>/)[1])();
const tempo = new Function(html.match(/\/\* -+ tempo -+ \*\/([^]*?)\/\* -+ controles/)[1] + ';return{ataques,tempoDe,primerPulso}')();

// imita al navegador: playbackRate interpola en línea recta y luego pasa por el nodo
function pasar(musica, bateria, v, semitonos) {
  const n = Math.floor((musica || bateria).length / v), total = Math.ceil((n + RET) / 128) * 128;
  const leer = x => x && Float32Array.from({ length: total }, (_, i) => { const t = i * v, b = Math.floor(t), f = t - b; return i < n ? x[b] * (1 - f) + (x[b + 1] || 0) * f : 0; });
  const M = leer(musica), B = leer(bateria), p = new Tono({ processorOptions: { v, semitonos } }), L = new Float32Array(total), R = new Float32Array(total);
  const trozo = (x, i) => x ? [x.subarray(i, i + 128), x.subarray(i, i + 128)] : [];
  for (let i = 0; i < total; i += 128) p.process([trozo(M, i), trozo(B, i)], [[L.subarray(i, i + 128), R.subarray(i, i + 128)]]);
  assert(L.every((x, i) => Math.abs(x - R[i]) < 1e-5), 'los dos lados deben salir iguales');
  return L.slice(RET, RET + n);
}
function amplitud(x, f) {
  let a = 0, b = 0, w = 0;
  for (let i = 0; i < SR; i++) { const h = .5 - .5 * Math.cos(2 * Math.PI * i / SR), t = 2 * Math.PI * f * i / SR; a += h * x[SR / 2 + i] * Math.cos(t); b += h * x[SR / 2 + i] * Math.sin(t); w += h; }
  return 2 * Math.hypot(a, b) / w;
}
const notas = [110, 440, 1000, 5000], acorde = Float32Array.from({ length: SR * 3 }, (_, i) => notas.reduce((s, f) => s + .1 * Math.sin(2 * Math.PI * f * i / SR), 0));
for (const [v, s] of [[.5, 0], [.75, 2], [1.2, 0], [1, -6], [1, 6]]) {
  const y = pasar(acorde, null, v, s);
  for (const f of notas) assert(Math.abs(amplitud(y, f * 2 ** (s / 12)) - .1) < .003, `velocidad ${v}, tono ${s}, ${f} Hz`);
}
console.log('Velocidad y tonalidad: bien');

function golpes(bpm, segundos) {
  const x = new Float32Array(SR * segundos), en = []; let azar = 1;
  for (let t = .37; t < segundos - .5; t += 60 / bpm) { en.push(t); for (let i = 0, s = Math.round(t * SR); i < 3000; i++) { azar = azar * 16807 % 2147483647; x[s + i] = (azar / 2147483647 - .5) * Math.exp(-i / 400); } }
  return [x, en];
}
const [bat, en] = golpes(120, 6);
for (const v of [.5, .75, 1.2]) {
  const y = pasar(null, bat, v, 3);
  for (const t of en.slice(1)) { // cada golpe, a menos de 4 ms de su sitio
    const p = Math.round(t / v * SR); let i = p - 2000; while (Math.abs(y[i]) < .1 && i < p + 2000) i++; assert(Math.abs(i - p) < SR * .004, `golpe a ${((i - p) / 44.1).toFixed(1)} ms de su sitio, velocidad ${v}`); }
}
const igual = pasar(null, bat, 1, 5);
assert(igual.every((x, i) => x === bat[i]), 'la batería no debe cambiar al cambiar solo la tonalidad');
console.log('Batería: bien');

for (const bpm of [84, 98, 122, 148]) {
  const [x, donde] = golpes(bpm, 40), o = tempo.ataques({ sampleRate: SR, length: x.length, getChannelData: () => x });
  assert.strictEqual(tempo.tempoDe(o), bpm);
  const sig = donde.find(t => t > 20); assert(Math.abs(tempo.primerPulso(o, 20, 60 / bpm) - sig) < .03 || Math.abs(donde.findLast(t => t <= 20) - tempo.primerPulso(o, 20, 60 / bpm)) < .03);
}
assert.strictEqual(tempo.tempoDe(new Float32Array(3000)), 0);
console.log('Tempo: bien');
