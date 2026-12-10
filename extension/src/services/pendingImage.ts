// Hands an image from the context-menu handler (service worker) to the popup. IndexedDB is shared by both and, unlike
// chrome.storage.session (10 MB), holds Blobs up to the 20 MB image limit. Nothing leaves the browser here, and an entry
// is deleted as soon as the popup takes it (or after 10 minutes).

const DB_NAME = "truthlens-pending";
const STORE = "pending";
const KEY = "item";
export const MAX_AGE_MS = 10 * 60 * 1000;

export interface PendingImage {
  kind: "image";
  name: string;
  type: string;
  blob: Blob;
  /** Host the image came from (shown to the user), or "embedded image" for data: URLs. */
  sourceHost: string;
  savedAt: number;
}

export interface PendingError {
  kind: "error";
  message: string;
  savedAt: number;
}

export type Pending = PendingImage | PendingError;

/** What is actually stored: raw bytes + MIME type (portable across every IndexedDB implementation), not a Blob. */
type StoredItem = (Omit<PendingImage, "blob"> & { data: ArrayBuffer }) | PendingError;

async function bytesOf(blob: Blob): Promise<ArrayBuffer> {
  if (typeof blob.arrayBuffer === "function") return blob.arrayBuffer();
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as ArrayBuffer);
    reader.onerror = () => reject(reader.error);
    reader.readAsArrayBuffer(blob);
  });
}

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, 1);
    req.onupgradeneeded = () => req.result.createObjectStore(STORE);
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function put(item: StoredItem): Promise<void> {
  const db = await open();
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction(STORE, "readwrite");
    tx.objectStore(STORE).put(item, KEY);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
  db.close();
}

export async function saveImage(img: Omit<PendingImage, "kind" | "savedAt">, now = Date.now()): Promise<void> {
  const { blob, ...rest } = img;
  await put({ kind: "image", ...rest, data: await bytesOf(blob), savedAt: now });
}

export const saveError = (message: string, now = Date.now()) => put({ kind: "error", message, savedAt: now });

/** Returns the pending item (if fresh) and removes it. Never throws: storage trouble just means "nothing pending". */
export async function takePending(now = Date.now()): Promise<Pending | null> {
  try {
    if (typeof indexedDB === "undefined") return null;
    const db = await open();
    const item = await new Promise<StoredItem | undefined>((resolve, reject) => {
      const tx = db.transaction(STORE, "readwrite");
      const store = tx.objectStore(STORE);
      const get = store.get(KEY);
      get.onsuccess = () => {
        store.delete(KEY);
        resolve(get.result as StoredItem | undefined);
      };
      get.onerror = () => reject(get.error);
    });
    db.close();
    if (!item || now - item.savedAt > MAX_AGE_MS) return null;
    if (item.kind === "error") return item;
    const { data, ...rest } = item;
    return { ...rest, blob: new Blob([data], { type: item.type }) };
  } catch {
    return null;
  }
}
