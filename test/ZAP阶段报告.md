# 校园洗衣房 ZAP 阶段报告与整改说明

2026-12-11 11:36（北京时间），关联 [#35 动态检查](https://github.com/zaca7/campus-laundry/issues/35)。使用 ZAP 2.17.1 的 Safe 模式，在隔离的本地 Docker 网络中检查 [PR #39](https://github.com/zaca7/campus-laundry/pull/39) 的候选提交 `0ee0c35`。应用使用 Python 3.12.16、Django 5.2.19、临时 SQLite 数据库和虚构学生账号，`DEBUG=0`。本地 Django 通过 HTTP 提供服务。

**阶段结论。** ZAP 在本次流量中报告了 **6 类告警、20 个实例**，其中高危 0 类、中危 1 类、低危 2 类、信息 3 类。中危为四个页面缺少 CSP 响应头，待在发布候选的实际 HTTPS 响应上复查。尚无整改复测结果。

## 覆盖范围

| 访问场景 | 实际结果 |
|---|---|
| 匿名访问设备列表 `GET /devices/` | 302，跳转登录页 |
| 匿名打开登录页 `GET /login/` | 200 |
| 虚构学生正常登录 `POST /login/` | 302，建立学生会话 |
| 登录后访问学生工作台、设备列表和通知页 | `GET /student/`、`GET /devices/`、`GET /queue/notifications/` 均为 200 |

共 6 次应用请求，采集完成时被动队列为 0。报告范围限于上述普通访问。管理员与后勤入口、业务写操作、主动测试和云端 HTTPS 验收仍待覆盖。跨楼栋权限、队列并发等业务安全结果见 [#19](https://github.com/zaca7/campus-laundry/pull/40)。[ZAP 被动分析说明](https://www.zaproxy.org/docs/desktop/addons/passive-scanner/)

## 告警统计

| 风险等级 | 告警类型数 | 告警实例数 |
|---|---:|---:|
| 高 | 0 | 0 |
| 中 | 1 | 4 |
| 低 | 2 | 9 |
| 信息 | 3 | 7 |
| 合计 | 6 | 20 |

[脱敏证据 JSON](zap-stage-0ee0c35.json)保留 ZAP 返回的规则编号、置信度、受影响路径和方法，以及对应访问的状态码、相关响应头和 Cookie 属性。Cookie 值、口令、令牌和请求正文均已排除。

## 逐项研判与整改

| 规则及等级 | 证据与研判 | 处置与复测 |
|---|---|---|
| 10038 · 中危 · 缺少 CSP | 登录、学生工作台、设备列表和通知页的 200 响应均缺少 `Content-Security-Policy`。已确认本地响应缺少该防护头 | 在发布候选的 HTTPS 响应上复查。如果仍缺失，由开发侧补策略，并复测四个页面及所需资源。修复 PR、复测版本与结论待记录。[ZAP 规则说明](https://www.zaproxy.org/docs/alerts/10038-1/) |
| 10010 · 低危 · Cookie 缺少 HttpOnly | 四个实例对应 `csrftoken`。登录响应中的 `sessionid` 已有 `HttpOnly`。Django 对 CSRF Cookie 使用默认策略，观察结果与该策略一致 | 记录 Cookie 类型和对应证据。候选版复查会话 Cookie 的 `HttpOnly`、`Secure` 和 `SameSite` 属性，以部署证据为准。[Django CSRF_COOKIE_HTTPONLY](https://docs.djangoproject.com/en/5.2/ref/settings/#csrf-cookie-httponly) |
| 10036 · 低危 · Server 头暴露版本 | 本地响应头可见 Django 开发服务及 Python 版本，本地现象已确认 | 在候选版外部 HTTPS 入口复查响应头。如能看到后端版本，由部署侧减少版本披露后复测 |
| 10109、10111、10112 · 信息 | ZAP 识别到现代 Web 页面、登录请求和会话相关响应，共 7 个实例 | 归档为覆盖记录，无整改项 |

本地 HTTP 响应中未观察到 HSTS 和 Secure Cookie。[ECS 部署记录](https://github.com/zaca7/campus-laundry/blob/0ee0c35c5fac19e77c220c6053c6eab8252db077/release/ecs/record-2026-12-10.md)记载其运行版本 `df32418` 验证过 HSTS 与 Secure Cookie。上述部署记录与本轮六次本地访问分别归档。#35 的完整验收结论仍待补齐。

## CSP 整改回归

应用中间件为账号、设备及排队模块的 HTML 响应设置 CSP。策略允许同源脚本和样式，以及登录页所用的 `data:` 图片。表单提交限同源，禁止页面被框架嵌入，禁用插件及 `base` URL 重定义。

[Django 回归测试](test_content_security_policy.py)覆盖登录、学生工作台、设备列表和通知页，核对四个页面的状态码及安全响应头。ECS 实际入口部署后仍需核对 CSP 和 Server 响应头。
