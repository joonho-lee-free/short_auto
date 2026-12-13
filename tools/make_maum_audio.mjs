// 오디오 직접 합성 (저작권 없음, Content ID 걸릴 일 없음): 효과음 bubble(뽀롱)·chime(반짝) + 마음서재 피아노 BGM + 모든 채널 기본 밝은 BGM
// 사용: node tools/make_maum_audio.mjs → assets/sfx/bubble.wav, chime.wav, assets/channels/마음서재/bgm_raw.wav, assets/bgm/channel_bgm_raw.wav
//   mp3 변환: ffmpeg -i <raw.wav> -af loudnorm=I=-16 -b:a 192k <bgm.mp3>
import fs from "node:fs";

const SR = 44100;
const wav = (path, data) => {
  const b = Buffer.alloc(44 + data.length * 2);
  b.write("RIFF", 0); b.writeUInt32LE(36 + data.length * 2, 4); b.write("WAVEfmt ", 8);
  b.writeUInt32LE(16, 16); b.writeUInt16LE(1, 20); b.writeUInt16LE(1, 22); b.writeUInt32LE(SR, 24);
  b.writeUInt32LE(SR * 2, 28); b.writeUInt16LE(2, 32); b.writeUInt16LE(16, 34); b.write("data", 36); b.writeUInt32LE(data.length * 2, 40);
  const peak = data.reduce((m, v) => Math.max(m, Math.abs(v)), 0) || 1;
  data.forEach((v, i) => b.writeInt16LE(Math.round((v / peak) * 0.9 * 32767), 44 + i * 2));
  fs.writeFileSync(path, b);
};
const buf = (sec) => new Float64Array(Math.round(sec * SR));

// 방울 하나: 짧게 위로 미끄러지는 사인파 (물방울 '뽀')
const blip = (out, at, f0, f1, len = 0.11, amp = 1) => {
  let ph = 0;
  for (let i = 0; i < len * SR; i++) {
    const t = i / SR, f = f0 + (f1 - f0) * Math.min(1, t / (len * 0.5));
    ph += (2 * Math.PI * f) / SR;
    const j = Math.round(at * SR) + i;
    if (j < out.length) out[j] += amp * Math.sin(ph) * Math.exp(-t * 38) * Math.min(1, t * 400);
  }
};
const bubble = buf(0.4);
blip(bubble, 0, 520, 1150); blip(bubble, 0.1, 700, 1500, 0.12, 0.8); blip(bubble, 0.2, 900, 1900, 0.13, 0.6);
wav("assets/sfx/bubble.wav", Array.from(bubble));

// 피아노 같은 음: 배음 + 감쇠
const note = (out, at, freq, dur, amp) => {
  const start = Math.round(at * SR);
  for (let i = 0; i < dur * SR && start + i < out.length; i++) {
    const t = i / SR, env = Math.exp(-t * 2.2) * Math.min(1, t * 300);
    const v = Math.sin(2 * Math.PI * freq * t) + 0.35 * Math.sin(4 * Math.PI * freq * t) * Math.exp(-t * 3) + 0.12 * Math.sin(6 * Math.PI * freq * t) * Math.exp(-t * 5);
    out[start + i] += amp * env * v;
  }
};
const chime = buf(1.6);
[1318.5, 1760, 2637].forEach((f, k) => note(chime, k * 0.07, f, 1.5, 0.6));
wav("assets/sfx/chime.wav", Array.from(chime));

// BGM: Cmaj7 - Am7 - Fmaj7 - G6, 66 BPM, 분산화음, 16마디(약 58초)
const hz = (m) => 440 * 2 ** ((m - 69) / 12);
const chords = [[48, 55, 64, 71, 76], [45, 52, 60, 67, 72], [41, 48, 57, 64, 69], [43, 50, 59, 64, 71]];
const beat = 60 / 66, bars = 16;
const bgm = buf(bars * 4 * beat + 4);
for (let bar = 0; bar < bars; bar++) {
  const c = chords[bar % 4], t0 = bar * 4 * beat;
  note(bgm, t0, hz(c[0] - 12), 4 * beat + 1, 0.5);
  [1, 2, 3, 4, 3, 2].forEach((k, s) => note(bgm, t0 + s * beat * 0.66, hz(c[k]), 2.5, 0.28 - s * 0.015));
  if (bar % 2 === 1) note(bgm, t0 + 3 * beat, hz(c[4] + 12), 2, 0.12);
}
wav("assets/channels/마음서재/bgm_raw.wav", Array.from(bgm));
// 기본 BGM (모든 채널): D-A-Bm-G, 108 BPM, 베이스·킥·박수·셰이커·뜯는 화음 + 8마디 뒤 종소리 멜로디, 24마디(약 53초, 끊김 없이 반복)
let seed = 7;
const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647) * 2 - 1; // 매번 같은 곡이 나오게
const noise = (out, at, len, amp, decay) => {
  for (let i = 0, j = Math.round(at * SR); i < len * SR && j + i < out.length; i++) out[j + i] += amp * rnd() * Math.exp((-i / SR) * decay);
};
const kick = (out, at) => {
  let ph = 0;
  for (let i = 0, j = Math.round(at * SR); i < 0.25 * SR && j + i < out.length; i++) {
    const t = i / SR;
    ph += (2 * Math.PI * (50 + 90 * Math.exp(-t * 30))) / SR;
    out[j + i] += 0.9 * Math.sin(ph) * Math.exp(-t * 12);
  }
};
const pluck = (out, at, freq, amp) => {
  for (let i = 0, j = Math.round(at * SR); i < 0.25 * SR && j + i < out.length; i++) {
    const t = i / SR;
    out[j + i] += amp * Math.exp(-t * 9) * Math.min(1, t * 500) * (Math.sin(2 * Math.PI * freq * t) + 0.5 * Math.sin(4 * Math.PI * freq * t) + 0.25 * Math.sin(6 * Math.PI * freq * t));
  }
};
const upChords = [[50, 62, 66, 69, 74], [45, 61, 64, 69, 73], [47, 62, 66, 71, 74], [43, 62, 67, 71, 74]];
const tune = [4, 3, 2, 3, 4, 4, 2, 1]; // 8분음표마다 화음 안의 음
const b8 = 60 / 108 / 2, upBars = 24;
const pop = buf(upBars * 8 * b8);
for (let bar = 0; bar < upBars; bar++) {
  const c = upChords[bar % 4], t0 = bar * 8 * b8, part = Math.floor(bar / 8);
  for (let s = 0; s < 8; s++) {
    const t = t0 + s * b8;
    if (s % 2 === 0) note(pop, t, hz(c[0] - 12), b8 * 2, 0.55);
    if (s % 4 === 0) kick(pop, t);
    if (s % 4 === 2) noise(pop, t, 0.15, 0.35, 25);
    noise(pop, t, 0.04, 0.08, 120);
    if (s % 2 === 1) [1, 2, 3].forEach((k) => pluck(pop, t, hz(c[k]), 0.12));
    if (part >= 1 && (s < 6 || bar % 2 === 0)) note(pop, t, hz(c[tune[s]] + 12), 0.6, part === 2 ? 0.16 : 0.12);
  }
}
wav("assets/bgm/channel_bgm_raw.wav", Array.from(pop));
console.log("done");
