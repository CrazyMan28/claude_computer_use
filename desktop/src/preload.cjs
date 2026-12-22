// The page gets these three things and nothing else.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('ccu', {
  platform: 'desktop',
  call: (method, path, body) => ipcRenderer.invoke('ccu:call', method, path, body),
  onEvent: (fn) => { ipcRenderer.on('ccu:event', (_e, data) => fn(data)); },
});
