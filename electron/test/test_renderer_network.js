'use strict';

async function main() {
  const pages = await (await fetch('http://127.0.0.1:9226/json')).json();
  const socket = new WebSocket(pages.find((page) => page.type === 'page').webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    socket.addEventListener('open', resolve, { once: true });
    socket.addEventListener('error', reject, { once: true });
  });
  let id = 0;
  const pending = new Map();
  socket.addEventListener('message', (event) => {
    const message = JSON.parse(event.data);
    if (message.id && pending.has(message.id)) {
      pending.get(message.id)(message.result);
      pending.delete(message.id);
    } else if (/Network\.(loadingFailed|webSocketCreated|requestWillBeSent)|Runtime\.exceptionThrown/.test(message.method || '')) {
      console.log(JSON.stringify(message));
    }
  });
  const send = (method, params = {}) => new Promise((resolve) => {
    const next = ++id;
    pending.set(next, resolve);
    socket.send(JSON.stringify({ id: next, method, params }));
  });
  await send('Network.enable');
  await send('Runtime.enable');
  const result = await send('Runtime.evaluate', {
    expression: "fetch('http://127.0.0.1:8765/health').then(r=>r.text()).catch(e=>String(e))",
    awaitPromise: true,
    returnByValue: true,
  });
  console.log('Fetch result:', JSON.stringify(result));
  await new Promise((resolve) => setTimeout(resolve, 1000));
  socket.close();
}

main().catch((error) => { console.error(error); process.exit(1); });
