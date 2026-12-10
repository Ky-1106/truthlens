// Manifest V3 service worker: adds the "Analyse with TruthLens" entry to the right-click menu of images.
// It never scans pages and never uploads anything by itself.
import { handleMenuClick, registerMenu, type ChromeApi } from "./handlers";

const api = chrome as unknown as ChromeApi;

chrome.runtime.onInstalled.addListener(() => registerMenu(api));

chrome.contextMenus.onClicked.addListener((info) => {
  void handleMenuClick(info, api, { fetchImpl: fetch.bind(globalThis) });
});
