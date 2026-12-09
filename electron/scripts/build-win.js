/* 直接呼叫 electron-builder API，避開宿主環境的命令列參數干擾。 */
'use strict';

const path = require('path');
const { build, Platform, Arch } = require('electron-builder');

const electronRoot = path.resolve(__dirname, '..');

async function main() {
  const artifacts = await build({
    projectDir: electronRoot,
    targets: Platform.WINDOWS.createTarget(['zip'], Arch.x64),
  });
  console.log(JSON.stringify({ artifacts }, null, 2));
}

main().catch((error) => {
  console.error(error.stack || error);
  process.exitCode = 1;
});
