// PIS 管家 · 逐幀動畫展示
// 真正的姿勢轉換：AI 生成過渡關鍵幀，連續播放形成動作
const $ = s => document.querySelector(s);
const layers = [$('#layerA'), $('#layerB')];
let active = 0, playing = false, playToken = 0;

const FRAME_DIR = './characters/';
const seq = n => FRAME_DIR + n + '.png';

// 揮手問候的逐幀序列（男管家）
const WAVE_UP = ['butler-male-idle','trans-greeting-1','trans-greeting-2','trans-greeting-3','butler-male-greeting'];
// 揮舞循環：在「舉高」與「全揮」之間來回，模擬左右揮手
const WAVE_LOOP = ['trans-greeting-3','butler-male-greeting'];

for (const n of [...WAVE_UP]) { const i = new Image(); i.src = seq(n); }

function showFrame(name, fade = 90) {
  const prev = layers[active], next = layers[1 - active];
  next.style.transitionDuration = fade + 'ms';
  prev.style.transitionDuration = fade + 'ms';
  next.src = seq(name);
  next.classList.add('show');
  prev.classList.remove('show');
  active = 1 - active;
  $('#frameLabel').textContent = name.replace('butler-male-','').replace('trans-greeting-','過渡幀 ');
  document.querySelectorAll('.filmstrip img').forEach(im =>
    im.classList.toggle('current', im.dataset.name === name));
}

const wait = ms => new Promise(r => setTimeout(r, ms));

async function playGreeting() {
  if (playing) return;
  playing = true;
  const token = ++playToken;
  $('#playBtn').disabled = true;
  $('#playBtn').textContent = '播放中……';
  const frameMs = Number($('#speed').value);   // 每幀停留時間

  // 1) 抬手：逐幀播放
  for (const n of WAVE_UP) {
    if (token !== playToken) return;
    showFrame(n, 80);
    await wait(frameMs);
  }
  // 2) 揮舞兩個來回
  for (let k = 0; k < 4; k++) {
    if (token !== playToken) return;
    showFrame(WAVE_LOOP[k % 2], 110);
    await wait(frameMs * 1.2);
  }
  // 3) 停留於問候姿勢
  if (token === playToken) {
    showFrame('butler-male-greeting', 120);
    $('#playBtn').disabled = false;
    $('#playBtn').textContent = '再播一次：抬手揮舞';
    $('#backBtn').disabled = false;
    playing = false;
  }
}

async function playBack() {
  if (playing) return;
  playing = true;
  const token = ++playToken;
  $('#backBtn').disabled = true;
  const frameMs = Number($('#speed').value);
  for (const n of [...WAVE_UP].reverse()) {
    if (token !== playToken) return;
    showFrame(n, 80);
    await wait(frameMs);
  }
  $('#backBtn').disabled = true;
  $('#playBtn').textContent = '播放：待機 → 抬手揮舞';
  $('#playBtn').disabled = false;
  playing = false;
}

$('#playBtn').addEventListener('click', playGreeting);
$('#backBtn').addEventListener('click', playBack);

// 膠卷列：點單幀可直接查看
const strip = $('.filmstrip');
for (const n of WAVE_UP) {
  const im = document.createElement('img');
  im.src = seq(n);
  im.dataset.name = n;
  im.alt = n;
  im.addEventListener('click', () => { playToken++; playing = false; $('#playBtn').disabled = false; showFrame(n, 120); });
  strip.appendChild(im);
}
showFrame('butler-male-idle', 0);
