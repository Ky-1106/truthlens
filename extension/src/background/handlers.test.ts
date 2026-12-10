import { describe, expect, it, vi } from "vitest";
import { handleMenuClick, MENU_ID, MENU_TITLE, registerMenu, type ChromeApi } from "./handlers";

function fakeApi(over: { permission?: boolean; openPopup?: () => Promise<void> } = {}) {
  const api = {
    contextMenus: {
      removeAll: vi.fn((cb: () => void) => cb()),
      create: vi.fn(),
    },
    permissions: { request: vi.fn(async () => over.permission ?? true) },
    action: { openPopup: vi.fn(over.openPopup ?? (async () => {})), setBadgeText: vi.fn(), setTitle: vi.fn() },
  };
  return api as unknown as typeof api & ChromeApi;
}

const png = () => ({ ok: true, status: 200, headers: new Headers({ "content-type": "image/png" }), blob: async () => new Blob(["x"]) }) as unknown as Response;
const store = () => ({ saveImage: vi.fn(async () => {}), saveError: vi.fn(async () => {}) });

describe("context menu", () => {
  it("registers one image-only entry, replacing any previous one", () => {
    const api = fakeApi();
    registerMenu(api);
    expect(api.contextMenus.removeAll).toHaveBeenCalledOnce();
    expect(api.contextMenus.create).toHaveBeenCalledWith({ id: MENU_ID, title: MENU_TITLE, contexts: ["image"] });
  });

  it("ignores clicks on other menu entries", async () => {
    const api = fakeApi();
    const s = store();
    const f = vi.fn();
    await handleMenuClick({ menuItemId: "other", srcUrl: "https://e.com/a.png" }, api, { fetchImpl: f, store: s });
    expect(f).not.toHaveBeenCalled();
    expect(api.action.openPopup).not.toHaveBeenCalled();
    expect(s.saveImage).not.toHaveBeenCalled();
  });

  it("queues the image for the popup and opens it, contacting only the image's own site", async () => {
    const api = fakeApi();
    const s = store();
    const f = vi.fn(async (_url: string, _init?: RequestInit) => png());
    await handleMenuClick({ menuItemId: MENU_ID, srcUrl: "https://e.com/a.png" }, api, { fetchImpl: f as unknown as typeof fetch, store: s });

    expect(api.permissions.request).toHaveBeenCalledWith({ origins: ["https://e.com/*"] });
    expect(s.saveImage).toHaveBeenCalledWith(expect.objectContaining({ name: "a.png", type: "image/png", sourceHost: "e.com" }));
    expect(api.action.openPopup).toHaveBeenCalledOnce();
    expect(f).toHaveBeenCalledOnce(); // exactly one request: the image itself, never the TruthLens backend
    expect(String(f.mock.calls[0][0])).toBe("https://e.com/a.png");
  });

  it("queues a readable error when permission is denied, and still opens the popup to show it", async () => {
    const api = fakeApi({ permission: false });
    const s = store();
    const f = vi.fn();
    await handleMenuClick({ menuItemId: MENU_ID, srcUrl: "https://e.com/a.png" }, api, { fetchImpl: f, store: s });
    expect(s.saveError).toHaveBeenCalledWith(expect.stringContaining("needs your permission"));
    expect(s.saveImage).not.toHaveBeenCalled();
    expect(f).not.toHaveBeenCalled();
    expect(api.action.openPopup).toHaveBeenCalledOnce();
  });

  it("reports a missing image address", async () => {
    const s = store();
    await handleMenuClick({ menuItemId: MENU_ID }, fakeApi(), { fetchImpl: vi.fn(), store: s });
    expect(s.saveError).toHaveBeenCalledWith(expect.stringContaining("No image address"));
  });

  it("falls back to a toolbar badge when the popup cannot be opened programmatically", async () => {
    const api = fakeApi({
      openPopup: async () => {
        throw new Error("no focused window");
      },
    });
    await handleMenuClick({ menuItemId: MENU_ID, srcUrl: "https://e.com/a.png" }, api, { fetchImpl: async () => png(), store: store() });
    expect(api.action.setBadgeText).toHaveBeenCalledWith({ text: "1" });
    expect(api.action.setTitle).toHaveBeenCalledWith({ title: expect.stringContaining("an image is ready") });
  });

  it("survives unexpected storage failures", async () => {
    const s = store();
    s.saveImage.mockRejectedValue(new Error("quota"));
    await expect(
      handleMenuClick({ menuItemId: MENU_ID, srcUrl: "https://e.com/a.png" }, fakeApi(), { fetchImpl: async () => png(), store: s }),
    ).resolves.toBeUndefined();
    expect(s.saveError).toHaveBeenCalledWith(expect.stringContaining("Something went wrong"));
  });
});
