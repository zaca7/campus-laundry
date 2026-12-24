// 设备列表页每 10 秒同源查询当前页，只替换状态区块（排队面板与设备卡片），不提交任何变更。
const refreshIntervalMs = 10000;
const statusLabel = document.querySelector("[data-auto-refresh-status]");
const notificationSource = document.querySelector("[data-notification-source]");
const notificationPopup = document.querySelector("[data-notification-popup]");
const notificationMessage = document.querySelector("[data-notification-popup-message]");
const notificationCount = document.querySelector("[data-notification-popup-count]");
const notificationClose = document.querySelector("[data-notification-popup-close]");

let timer = null;
let busy = false;
let stopped = false;
let lastUnreadCount = notificationSource ? Number(notificationSource.dataset.unreadCount || "0") : 0;
let seenNotificationId = notificationSource ? Number(notificationSource.dataset.latestId || "0") : 0;

function showNotificationPopup(count, message) {
  if (!notificationPopup) return;
  if (notificationMessage) notificationMessage.textContent = message || "你有新的站内通知。";
  if (notificationCount) notificationCount.textContent = `${count} 条未读`;
  notificationPopup.hidden = false;
}

function checkNewNotification(page) {
  const source = page.querySelector("[data-notification-source]");
  if (!source) return;
  const count = Number(source.dataset.unreadCount || "0");
  const latestId = Number(source.dataset.latestId || "0");
  const isNew = count > lastUnreadCount || (latestId > seenNotificationId && count > 0);
  if (latestId > seenNotificationId) seenNotificationId = latestId;
  lastUnreadCount = count;
  if (isNew) showNotificationPopup(count, source.dataset.latestMessage || "");
}

if (notificationClose) {
  notificationClose.addEventListener("click", () => {
    if (notificationPopup) notificationPopup.hidden = true;
  });
}

function formatTime(date) {
  return date.toLocaleTimeString("zh-CN", { hour12: false });
}

function setStatus(text) {
  if (!statusLabel) return;
  statusLabel.hidden = false;
  statusLabel.textContent = text;
}

function stopPolling() {
  if (timer !== null) {
    clearInterval(timer);
    timer = null;
  }
}

function normalizedHtml(element) {
  // 每次渲染的 CSRF 隐藏令牌随机变化，比较内容前统一成占位符，避免状态没变也整体替换 DOM。
  return element.outerHTML.replace(
    /(name="csrfmiddlewaretoken" value=")[^"]*(")/g,
    "$1TOKEN$2",
  );
}

function startPolling() {
  if (timer === null && !stopped) {
    timer = setInterval(refreshStatus, refreshIntervalMs);
  }
}

async function refreshStatus() {
  if (busy || stopped || document.hidden) return;
  if (!document.querySelector("[data-auto-refresh]")) return;
  busy = true;
  try {
    const response = await fetch(window.location.href, {
      credentials: "same-origin",
      cache: "no-store",
      redirect: "manual",
      headers: { "X-Requested-With": "auto-refresh" },
    });
    if (response.type === "opaqueredirect" || response.status === 0) {
      // 会话到期被重定向到登录页（通常是 302）：停止轮询并由浏览器走原跳转，
      // 这样每个标签页只对 /login/ 发一次请求，不额外消耗登录限速额度。
      stopped = true;
      stopPolling();
      window.location.reload();
      return;
    }
    if (response.status === 401 || response.status === 403) {
      stopped = true;
      stopPolling();
      setStatus("自动更新已停止，请刷新页面重新登录。");
      return;
    }
    if (!response.ok) {
      setStatus("自动更新暂时失败，稍后重试。");
      return;
    }
    if (response.url && new URL(response.url).pathname !== window.location.pathname) {
      stopped = true;
      stopPolling();
      window.location.assign(response.url);
      return;
    }
    const page = new DOMParser().parseFromString(await response.text(), "text/html");
    checkNewNotification(page);
    let changed = false;
    for (const current of document.querySelectorAll("[data-auto-refresh]")) {
      const next = page.querySelector(
        `[data-auto-refresh="${current.dataset.autoRefresh}"]`,
      );
      if (next && normalizedHtml(current) !== normalizedHtml(next)) {
        current.replaceWith(document.importNode(next, true));
        changed = true;
      }
    }
    setStatus(`${changed ? "状态已更新" : "已自动检查状态"} ${formatTime(new Date())}`);
  } catch (error) {
    setStatus("自动更新暂时失败，稍后重试。");
  } finally {
    busy = false;
  }
}

if (document.querySelector("[data-auto-refresh]")) {
  setStatus("状态每 10 秒自动更新");
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      stopPolling();
    } else {
      startPolling();
      refreshStatus();
    }
  });
  startPolling();
}
