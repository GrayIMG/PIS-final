'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const { execFile } = require('child_process');
const { promisify } = require('util');
const { VoiceManager, containsWakeWord } = require('../voice-manager');

const execFileAsync = promisify(execFile);
const workDir = path.resolve(__dirname, '..', '..', '..', 'verification', 'e3-voice');
const manager = new VoiceManager();

async function main() {
  fs.mkdirSync(workDir, { recursive: true });
  const started = await manager.start();
  assert.strictEqual(started.local, true);
  assert.strictEqual(started.available, true);
  assert(started.engine.includes('Chinese Traditional'), '必須使用繁中辨識器');

  let speechStarted = false;
  let speechEnded = false;
  manager.on('speech-start', (event) => {
    speechStarted = true;
    assert(event.voice.includes('Hanhan'));
  });
  manager.on('speech-end', () => { speechEnded = true; });
  const playback = await manager.speak('PIS 本機語音測試完成。');
  assert.strictEqual(playback.ok, true);
  assert(speechStarted && speechEnded, '實際播音沒有完整結束');

  const sample = path.join(workDir, 'hanhan-sample.wav');
  await execFileAsync('powershell.exe', [
    '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', path.join(__dirname, 'make_voice_sample.ps1'),
    '-OutputPath', sample,
  ], { windowsHide: true, timeout: 30000 });
  assert(fs.statSync(sample).size > 10000, 'Hanhan 沒有產生有效測試音訊');
  await manager.configure({ assistantName: '小星', wakeEnabled: false });
  const recognized = await manager.recognizeFile(sample);
  assert.strictEqual(recognized.no_speech, false, '本機辨識器沒有讀出測試音訊');
  assert(recognized.text.trim().length > 0, '辨識結果不應為空');
  assert(containsWakeWord(recognized.text, '小星'), `動態名字未被正確辨識：${recognized.text}`);

  // 真實預設麥克風會被打開並完成一次十二秒聆聽；無人說話時 no_speech 是正常結果。
  const microphone = await manager.listen();
  assert.strictEqual(microphone.action, 'listen');
  assert.strictEqual(typeof microphone.no_speech, 'boolean');

  const result = {
    passed: true,
    recognizer: started.engine,
    input: started.input,
    speechVoice: 'Microsoft Hanhan Desktop',
    speakerPlaybackCompleted: speechEnded,
    syntheticRecognition: { text: recognized.text, confidence: recognized.confidence },
    microphoneOpenedAndListenCompleted: true,
    microphoneHeardSpeech: !microphone.no_speech,
    rawMicrophoneAudioSaved: false,
  };
  fs.writeFileSync(path.join(workDir, 'result.json'), JSON.stringify(result, null, 2));
  console.log(JSON.stringify(result, null, 2));
  console.log('E3 本機語音：Hanhan 實際播音、WAV 辨識與預設麥克風聆聽完成');
}

main().catch((error) => {
  console.error(error.stack || error);
  process.exitCode = 1;
}).finally(async () => {
  await manager.stop();
});
