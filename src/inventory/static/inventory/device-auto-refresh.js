// 设备列表页每 5 秒同源查询当前页，只替换状态区块（排队面板与设备卡片），不提交任何变更。
const refreshIntervalMs = 5000;
const notificationSource = document.querySelector("[data-notification-source]");
const notificationPopup = document.querySelector("[data-notification-popup]");
const notificationMessage = document.querySelector("[data-notification-popup-message]");
const notificationCount = document.querySelector("[data-notification-popup-count]");
const notificationClose = document.querySelector("[data-notification-popup-close]");
const accessNotice = document.querySelector("[data-access-notice]");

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

function stopPolling() {
  if (timer !== null) {
    clearInterval(timer);
    timer = null;
  }
}

function clearRestrictedContent() {
  for (const block of document.querySelectorAll(".inventory-filter, [data-auto-refresh]")) {
    block.remove();
  }
}

function showAccessNotice(message) {
  if (!accessNotice) return;
  accessNotice.textContent = message;
  accessNotice.hidden = false;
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
      // 权限或会话失效后不得继续展示旧筛选、队列与设备操作表单。
      clearRestrictedContent();
      showAccessNotice(
        response.status === 403
          ? "当前查看权限已变更，请返回工作台重新选择设备。"
          : "登录状态已失效，请重新登录。",
      );
      return;
    }
    if (!response.ok) {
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
    for (const current of document.querySelectorAll("[data-auto-refresh]")) {
      const next = page.querySelector(
        `[data-auto-refresh="${current.dataset.autoRefresh}"]`,
      );
      if (next && normalizedHtml(current) !== normalizedHtml(next)) {
        current.replaceWith(document.importNode(next, true));
      }
    }
  } catch (error) {
  } finally {
    busy = false;
  }
}

if (document.querySelector("[data-auto-refresh]")) {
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
