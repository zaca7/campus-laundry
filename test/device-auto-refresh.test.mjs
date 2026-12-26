import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const script = readFileSync(
  new URL("../src/inventory/static/inventory/device-auto-refresh.js", import.meta.url),
  "utf8",
);

function createHarness(status) {
  const blocks = [
    { name: "filter", isFilter: true },
    { name: "current-queue", dataset: { autoRefresh: "current-queue" } },
    { name: "device-results", dataset: { autoRefresh: "device-results" } },
  ];
  for (const block of blocks) {
    block.removed = false;
    block.remove = () => {
      const index = blocks.indexOf(block);
      if (index >= 0) blocks.splice(index, 1);
      block.removed = true;
    };
  }
  const notice = { textContent: "", hidden: true };
  const requests = [];
  let intervalCallback = null;
  let intervalCleared = false;

  const document = {
    hidden: false,
    addEventListener() {},
    querySelector(selector) {
      if (selector === "[data-access-notice]") return notice;
      if (selector === "[data-auto-refresh]") {
        return blocks.find((block) => block.dataset?.autoRefresh) || null;
      }
      return null;
    },
    querySelectorAll(selector) {
      if (selector === ".inventory-filter, [data-auto-refresh]") return [...blocks];
      if (selector === "[data-auto-refresh]") {
        return blocks.filter((block) => block.dataset?.autoRefresh);
      }
      return [];
    },
  };
  const window = {
    location: {
      href: "https://example.test/devices/?building=2",
      pathname: "/devices/",
      reload() {
        throw new Error("unexpected reload");
      },
      assign() {
        throw new Error("unexpected assign");
      },
    },
  };
  const fetch = async (url, options) => {
    requests.push({ url, options });
    return {
      type: "basic",
      status,
      ok: status >= 200 && status < 300,
      url,
      text: async () => "",
    };
  };

  vm.runInNewContext(
    script,
    {
      URL,
      DOMParser: class {
        parseFromString() {
          throw new Error("not used in access status tests");
        }
      },
      clearInterval(id) {
        if (id === 1) intervalCleared = true;
      },
      console,
      document,
      fetch,
      setInterval(callback, delay) {
        assert.equal(delay, 5000);
        intervalCallback = callback;
        return 1;
      },
      window,
    },
    { filename: "device-auto-refresh.js" },
  );

  assert.equal(typeof intervalCallback, "function");
  return {
    blocks,
    notice,
    requests,
    refresh: intervalCallback,
    get intervalCleared() {
      return intervalCleared;
    },
  };
}

test("401 clears restricted blocks, shows login notice, and stops polling", async () => {
  const harness = createHarness(401);
  await harness.refresh();

  assert.deepEqual(harness.blocks, []);
  assert.match(harness.notice.textContent, /登录/);
  assert.equal(harness.notice.hidden, false);
  assert.equal(harness.intervalCleared, true);

  await harness.refresh();
  assert.equal(harness.requests.length, 1);
});

test("403 clears restricted blocks, shows permission notice, and stops polling", async () => {
  const harness = createHarness(403);
  await harness.refresh();

  assert.deepEqual(harness.blocks, []);
  assert.match(harness.notice.textContent, /权限/);
  assert.equal(harness.notice.hidden, false);
  assert.equal(harness.intervalCleared, true);

  await harness.refresh();
  assert.equal(harness.requests.length, 1);
});

test("transient failures keep restricted blocks and retry on the next poll", async () => {
  const harness = createHarness(503);
  await harness.refresh();

  assert.equal(harness.blocks.length, 3);
  assert.equal(harness.notice.hidden, true);
  assert.equal(harness.notice.textContent, "");
  assert.equal(harness.intervalCleared, false);

  await harness.refresh();
  assert.equal(harness.requests.length, 2);
});
