import { saveError, saveImage } from "../services/pendingImage";
import { prepareImage, type FetchDeps } from "./imageFetch";

export const MENU_ID = "truthlens-analyse-image";
export const MENU_TITLE = "Analyse with TruthLens";

/** The slice of the chrome.* API this worker uses, so tests can supply a fake. */
export interface ChromeApi {
  contextMenus: {
    removeAll: (callback: () => void) => void;
    create: (props: { id: string; title: string; contexts: string[] }) => void;
  };
  permissions: { request: (permissions: { origins: string[] }) => Promise<boolean> };
  action: {
    openPopup: () => Promise<void>;
    setBadgeText: (details: { text: string }) => void;
    setTitle: (details: { title: string }) => void;
  };
}

export interface Store {
  saveImage: typeof saveImage;
  saveError: typeof saveError;
}

export function registerMenu(api: ChromeApi): void {
  // removeAll first: onInstalled also fires on updates, and duplicate ids would throw.
  api.contextMenus.removeAll(() => {
    api.contextMenus.create({ id: MENU_ID, title: MENU_TITLE, contexts: ["image"] });
  });
}

/**
 * The user chose "Analyse with TruthLens" on an image. We fetch it in the browser and queue it for the popup. Nothing is sent to
 * the TruthLens backend: the user still has to review the image, give consent and press Analyse (FR-02).
 */
export async function handleMenuClick(
  info: { menuItemId: string | number; srcUrl?: string },
  api: ChromeApi,
  deps: { fetchImpl: typeof fetch; store?: Store } = { fetchImpl: fetch },
): Promise<void> {
  if (info.menuItemId !== MENU_ID) return;
  const store = deps.store ?? { saveImage, saveError };
  const fetchDeps: FetchDeps = {
    fetchImpl: deps.fetchImpl,
    // Called first thing inside prepareImage so the permission prompt still counts as a response to the user's click.
    requestOrigin: (pattern) => api.permissions.request({ origins: [pattern] }),
  };

  try {
    if (!info.srcUrl) {
      await store.saveError("No image address was provided by the page.");
    } else {
      const result = await prepareImage(info.srcUrl, fetchDeps);
      if (result.ok) {
        await store.saveImage({ name: result.name, type: result.type, blob: result.blob, sourceHost: result.sourceHost });
      } else {
        await store.saveError(result.message);
      }
    }
  } catch {
    await store.saveError("Something went wrong while reading the image. Save it and upload it from the popup.");
  }

  try {
    await api.action.openPopup();
  } catch {
    // Some browsers/situations cannot open the popup programmatically: leave a visible hint on the toolbar icon instead.
    api.action.setBadgeText({ text: "1" });
    api.action.setTitle({ title: "TruthLens: an image is ready. Click to review and analyse it." });
  }
}
