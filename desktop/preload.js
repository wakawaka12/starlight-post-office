/**
 * Secure Preload Bridge exposing minimal Steam & Desktop APIs to the renderer.
 */

const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('steamBridge', {
  isDesktop: true,
  loadBackup: () => ipcRenderer.invoke('spo:loadBackup'),
  saveMeta: (meta) => ipcRenderer.invoke('spo:saveMeta', meta),
  unlockAchievement: (achievementId) => ipcRenderer.invoke('spo:unlockAchievement', achievementId),
  toggleFullscreen: () => ipcRenderer.invoke('spo:toggleFullscreen'),
  getAppInfo: () => ipcRenderer.invoke('spo:getAppInfo'),
});
