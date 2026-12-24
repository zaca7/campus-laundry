import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { runInNewContext } from "node:vm";

const script = readFileSync(
  new URL("../src/inventory/static/inventory/device-auto-refresh.js", import.meta.url),
  "utf8",
);

function pollingPage(status) {
  const label = {};
  const blocks = new Set([".inventory-filter", "[data-auto-refresh]"]);
  let poll;
  let requests = 0;
  let show;
  runInNewContext(script, {
    document: {
      querySelector: selector => selector === "[data-auto-refresh-status]" ? label : blocks.size,
      querySelectorAll: selectors => selectors.split(",").map(s => s.trim())
        .filter(s => blocks.has(s)).map(s => ({ remove: () => blocks.delete(s) })),
      addEventListener: (_, handler) => { show = handler; },
    },
    window: { location: { href: "https://example.test/devices/?building=A" } },
    fetch: async () => {
      requests++;
      return { status, ok: false };
    },
    setInterval: handler => { poll = handler; return 1; },
    clearInterval: () => { poll = null; },
  });
  return { label, blocks, show, get poll() { return poll; }, get requests() { return requests; } };
}

for (const status of [401, 403]) {
  test(`收到 ${status} 后清除旧筛选和设备，切回页面也不再轮询`, async () => {
    const page = pollingPage(status);
    await page.poll();
    assert.equal(page.blocks.size, 0);
    assert.match(page.label.textContent, status === 403 ? /权限/ : /登录/);
    page.show();
    assert.equal(page.poll, null);
    assert.equal(page.requests, 1);
  });
}

test("服务器临时失败保留内容并继续重试", async () => {
  const page = pollingPage(503);
  await page.poll();
  assert.equal(page.blocks.size, 2);
  assert.match(page.label.textContent, /重试/);
  await page.poll();
  assert.equal(page.requests, 2);
});
