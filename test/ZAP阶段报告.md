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

## 云端 HTTPS 入口被动复扫

2026-12-19 21:05–21:45（北京时间），对 ECS 实际入口上已部署的 `main@b084379` 做 ZAP 2.17.1 的 Safe 模式被动扫描，补上 #35 留下的两项：CSP 是否生效，`Server` 头是否仍暴露版本。#35 的红线是主动扫描只许指向本组 127.0.0.1，所以这一轮只把手工编写的请求经 ZAP 代理转发，由被动规则分析响应，没有使用爬虫、主动扫描或模糊测试。ZAP 以无界面守护进程运行，安装包 `ZAP_2.17.1_Core.zip` 的 SHA-256 与 GitHub 发布页的摘要一致。第一次试跑时守护进程处于默认的 standard 模式，发现后新建会话、切到 Safe 模式重跑了同一批请求，本节只采用 Safe 模式这一轮的结果。

**阶段结论。** 54 次应用请求，被动队列清零后共 **7 类告警、54 个实例**：高危 1 类 1 个、中危 1 类 2 个、低危 2 类 33 个、信息 3 类 18 个。12-11 报告的中危 10038 在业务页面已消除，只剩 `/admin/` 和 Django 默认 404 页两处。高危 20020 需要分两部分看：ZAP 列出的 29 个 CVE 在 Ubuntu 24.04 上已全部回移修复，不构成风险；但核对中发现主机没有安装 12-14 发布的两个后续安全修订，已登记 #68。#68 处置后，#35 才能按「高危清零或有书面理由」关闭。

### 覆盖范围

| 访问场景 | 实际结果 |
|---|---|
| 匿名 | `GET /login/` 200；`/`、`/devices/`、`/queue/notifications/` 302 到登录页；`GET /logout/` 405；不存在的路径 404；`/admin/` 302、`/admin/login/` 200；不存在的账号的失败登录 `POST /login/` 200 |
| 后勤 | 工作台、设备列表、新增设备、开放时间列表、两个房间的开放时间页、两台设备的审计页与排队页均 200；排队时限页 403；另两个角色入口 403 |
| 楼栋管理员 | 工作台、设备列表、授权楼栋设备的审计页、排队页、时限页和房间开放时间页 200；另一楼栋的设备与房间 403；新增设备、通知页、另两个角色入口 403 |
| 学生 | 工作台、设备列表、通知页 200；两台设备的排队页与审计页、新增设备、开放时间、另两个角色入口均 403 |

访问控制结果与 12-17 的基线复核一致。除失败登录外，没有经 ZAP 发送任何状态写操作。[脱敏证据 JSON](zap-https-b084379.json)记录 51 个「角色、方法、路径、状态码」组合的状态码、是否带 CSP 与 `Cache-Control`，21 个代表响应的响应头与 Cookie 属性，以及每条告警的规则编号、置信度、路径和角色。会话 ID、CSRF 令牌、口令和设备的真实 ID 均已排除，设备与房间用「A 楼、B 楼」代替。

### 响应头

| 响应类型 | CSP | HSTS | X-Content-Type-Options | X-Frame-Options | Referrer-Policy | Cache-Control |
|---|---|---|---|---|---|---|
| 登录页、失败登录、405（3 次） | 有 | 有 | 有 | 有 | 有 | `no-store` |
| 业务页 200、302、403（45 次） | 有 | 有 | 有 | 有 | 有 | 无 |
| 默认 404 页（1 次） | **无** | 有 | 有 | 有 | 有 | 无 |
| `/admin/`、`/admin/login/`（2 次） | **无** | 有 | 有 | 有 | 有 | `no-store` |

所有响应另带 `Cross-Origin-Opener-Policy: same-origin` 和 `Server: nginx/1.24.0 (Ubuntu)`；`Permissions-Policy` 未设置，与 12-11 相同。ZAP 之外用 curl 直连补查了默认 400 页（伪造 `Host` 头）：没有 CSP，也没有 `X-Frame-Options`。

### 告警统计

| 风险等级 | 告警类型数 | 告警实例数 |
|---|---:|---:|
| 高 | 1 | 1 |
| 中 | 1 | 2 |
| 低 | 2 | 33 |
| 信息 | 3 | 18 |
| 合计 | 7 | 54 |

### 逐项研判与处置

| 规则及等级 | 证据与研判 | 处置与复测 |
|---|---|---|
| 20020 · 高危（低置信）· nginx 版本存在已知漏洞 | 按 `Server` 头的版本号列出 29 个 CVE。逐个查 Ubuntu 安全公告，29 个在 24.04 上都是 `released`，修复版本都不高于已安装的 `1.24.0-2ubuntu7.21`，**ZAP 列出的清单不构成风险**。核对时发现 `noble-security` 的 `7.22`、`7.23` 修复的 6 个 CVE 没有安装，其中 CVE-2026-141128 的前提（TLS）在本部署成立；全系统还有 216 个安全来源的包待更新，自动安全更新未生效 | 真实问题，登记 #68，需部署负责人安装更新并开启自动安全更新。更新后版本号不变，本告警仍会出现，届时按「Ubuntu 已回移，已安装全部已发布修复」书面说明。配合 #62 的 `server_tokens off` 消除版本暴露 |
| 10038 · 中危 · 缺少 CSP | 2 个实例：Django 默认 404 页和 `/admin/login/`。登录页、三类角色的业务页和 302、403、405 响应都已带 CSP，12-11 报告的 4 个页面全部消除 | 404、400 页登记 #69（低：静态页面，没有可利用的注入点）；`/admin/` 见 #57 |
| 10010 · 低危 · Cookie 缺少 HttpOnly | 11 个实例，全部是 `campus_laundry_csrftoken`。会话 Cookie 带 `HttpOnly`、`Secure`、`SameSite=Lax`，与 12-17 的记录一致 | Django 的默认策略（`CSRF_COOKIE_HTTPONLY=False`），建议书面接受，见 #61 |
| 10036 · 低危 · Server 头暴露版本 | 22 个实例，覆盖全部响应类型，值为 `nginx/1.24.0 (Ubuntu)`；全局 `server_tokens off` 仍是注释 | 仍存在，处置见 #62 |
| 10015 · 信息 · Cache-control 需复查 | 14 个实例，对应全部 14 个返回 200 的已登录页面地址，这些响应没有 `Cache-Control`。规则的判定条件是 HTTPS 下的文本响应缺少 `no-store`、`no-cache` 或 `must-revalidate`，302 和错误页不在范围内 | 与 #61（已登录页面没有 `Cache-Control`）是同一件事，等 #61 的处置结论 |
| 10031 · 信息 · HTML 属性中含用户输入 | 2 个实例：登录失败页把提交的用户名回显到 `<input>` 的 `value` 属性。按 #35 的判据做了复现：用含 `"`、`>` 和加粗标记的字符串作为用户名提交一次失败登录，响应里该字符串被完整转义为 `zap31&quot;&gt;&lt;b zap31&gt;x&lt;/b&gt;`，没有进入属性外的上下文 | 误报。模板自动转义生效，不需要整改 |
| 10109 · 信息 · 现代 Web 应用 | 2 个实例，登录页的 GET 与 POST | 归档为覆盖记录 |

### 2026-12-21 整改跟踪

- 组长在 [#35](https://github.com/zaca7/campus-laundry/issues/35) 确认，20020 所列 29 个 CVE 已由发行版回移修复。另行核实的补丁缺口 #68 已于 12 月 20 日修复。安装 279 个更新包后待更新数为 0，Nginx 升至 1.24.0-2ubuntu7.23，自动安全更新已启用。[系统更新与重启记录](../release/ecs/record-2026-12-20.md)
- [PR #76](https://github.com/zaca7/campus-laundry/pull/76) 覆盖 10038 和 10036 相关改动，[PR #78](https://github.com/zaca7/campus-laundry/pull/78) 补充缓存控制。部署后按 #48 核验并被动复扫。本次更新依据已有证据，未新增扫描。

这一轮没有做主动扫描。#35 步骤 2 的「Attack」仍然只允许在本组的 127.0.0.1 上执行，不在本次范围内。

### 2026-12-21 晚候选版被动复扫（28d4f62，组长执行）

当晚部署 `main@28d4f62`（含 #53 台账入口与 PR #86 行锁增强）后，由组长在本机以 ZAP 2.17.1 headless（被动模式）对 `https://116.63.14.96` 复扫。覆盖登录页、登录失败页（POST，探测用户名 `zap-probe`）、根域、设备页重定向、默认 404、`/admin/` 拦截页与静态资源。归档告警 JSON 见 [zap-https-28d4f62.json](zap-https-28d4f62.json)。

| 对比项 | 12-19 复扫（b084379） | 本次复扫（28d4f62） |
|---|---|---|
| 高危 20020（版本/补丁） | 1 类 | 0（服务端已升级，`server_tokens off`） |
| 中危 10038（缺 CSP） | `/admin/` 与默认错误页 | **0**（业务页与 Django 错误页带 CSP；`/admin/` 由 Nginx 拦截返回 404，本轮补齐 CSP/XFO/HSTS 后归零） |
| 低危 | 10036（Server 版本头）、10010（csrftoken 无 HttpOnly） | 10010 ×2（Django 默认，#61 已书面接受）；复扫中新见 10035/10021 挂在静态资源，同日补头后归零 |
| 信息级 | 10015 ×14、10031 ×2、10109 ×2 | 10031 ×1（沿用此前转义复核结论）、10109 ×2、10111 ×2、10112 ×2 |

**结论：中高危清零，#35 的关闭条件达成。** 扫描期间产生的 `zap-probe` 失败尝试已从 `LoginAttempt` 删除；未做主动扫描。

### 12 月 19 日三角色扫描的会话与数据清理

- 扫描用的是三类演示账号。结束后已通过应用的退出入口作废这三个会话，旧 Cookie 重放返回 302；探测中的失败登录留下的 3 条 `LoginAttempt` 记录已删除（用户名 `zap-probe` 和一个标记串，都不是真实账号）。三个扫描账号的正常登录记录属于正常留痕，保留。
- ZAP 的 Home 目录、API 密钥与原始报文只存在于验证端的临时目录，验证结束后删除。本记录不含口令、会话令牌和验证端的公网地址。

## 三轮被动扫描统计复核

2026-12-26 在 `6692dca` 上离线核对归档。按每轮的规则编号去重统计类型，按 `instances` 累加实例，未提供该字段时每条计 1 个。风险等级各列均为实例数。

| 日期与证据 | 明细条数 | 规则类型数 | 高危 | 中危 | 低危 | 信息 | 实例合计 |
|---|---:|---:|---:|---:|---:|---:|---:|
| [12-11](zap-stage-0ee0c35.json) | 20 | 6 | 0 | 4 | 9 | 7 | 20 |
| [12-19](zap-https-b084379.json) | 53 | 7 | 1 | 2 | 33 | 18 | 54 |
| [12-21](zap-https-28d4f62.json) | 9 | 5 | 0 | 0 | 2 | 7 | 9 |

12 月 21 日归档中，`summary.informational` 为 5，`alerts` 中标为信息级的记录有 7 条。上表按可逐条核对的明细统计，保留原始摘要。10010 的两个实例均为低危，未重复计入信息级。三轮采集的页面和角色不同，不能仅用实例总数变化判断整改效果。

最后一轮针对 `28d4f62`。自助改密和后勤账号管理在此后上线，见[测试报告 §4.3](测试报告.md)。本次仅复核已有文件，未向部署环境发送请求。

在仓库根目录运行以下 Python 代码可复算各轮的明细条数、类型数、实例总数及风险和规则分布。

```python
import json
from collections import Counter
from pathlib import Path

for path in sorted(Path("test").glob("zap-*.json")):
    alerts = json.loads(path.read_text(encoding="utf-8"))["alerts"]
    rules = Counter()
    risks = Counter()
    for alert in alerts:
        rule = alert.get("rule_id") or alert["pluginId"]
        n = alert.get("instances", 1)
        rules[str(rule)] += n
        risks[alert["risk"]] += n
    print(path.name, len(alerts), len(rules), sum(rules.values()), dict(risks), dict(rules))
```
