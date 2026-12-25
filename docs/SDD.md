# 校园洗衣房软件设计说明书

## 1　引言

本设计承接 [SRS v2](SRS-v2.md)。原设计图以 `5bc59d1` 为基线；人工调队、台账与排队类图、入队补清与[威胁工作表](threat/README.md)已按当前实现 `f09b41e`（在 `61b6fe7` 基础上修正设备列表入队显示与调队目标筛选的容量口径，检修保位不再计入容量；含后勤账号管理新建、CSV 批量导入、按角色分组展示，营业时段仅后勤、调队仅楼栋管理员、5 秒静默轮询、预计占用下限 1 秒与 `inventory/0010`、账号管理导航调整与检修保位展示）复核（accounts 迁移 0001–0005；inventory 迁移 0001–0010；queues 0001–0005；queues 0005 仅更新队列动作枚举，新增 `finish-use`；inventory 0010 仅调整预计占用下限与两表检查约束；accounts 0005 仅移除 `AccountChange.action` 的 `reset-password` 选项）。

## 2　总体架构

### 2.1　架构说明

浏览器提交表单，Django 视图校验会话、表单与请求方法，业务服务在事务中检查对象权限和状态，通过 ORM 持久化。页面由 Django 模板渲染。图中虚线表示依赖或目标模块。

![组件与依赖](diagrams/components.svg)

**图 1　组件与依赖图**　本图规定 Django 工程中 accounts、inventory、queues 与 models/ORM 的依赖边界与单向依赖方向（表示 → 业务 → 数据）：全部数据访问集中于 models / Django ORM，业务组件不绕过 ORM 直连数据库；queues 依赖 inventory 的设备与时段数据，accounts 提供角色判定与会话安全。图源：[components.puml](diagrams/components.puml)。

设备列表页加载 `inventory/device-auto-refresh.js`：每 5 秒同源 GET 当前页并只替换「我的排队」与设备卡片两块（标签页隐藏时暂停，切回立即刷新；会话失效则停止并走原跳转；页面不显示轮询状态小字）。轮询只读，不产生业务写入；写操作仍须按钮 POST + CSRF。学生页另在响应中带未读计数与最新未读通知内容（隐藏数据节点），轮询发现未读增加或出现更新的未读通知时，在右下角弹出「新的站内通知」卡片（显示最新消息与未读条数，可关闭或跳转通知中心）；同一通知只弹一次。

### 2.2　技术栈

**技术栈**　Python 3.12、Django 5.2（Django 模板与原生 JavaScript）、MySQL 8.0（本地功能检查可用 SQLite）、Nginx、Gunicorn、systemd。本地使用 SQLite。华为云测试环境在同一台 ECS 上运行 Nginx、Gunicorn、Django 5.2 和 MySQL 8.0。Nginx 终止 HTTPS，MySQL 仅监听本机回环地址。[部署手册](部署手册.md)。

### 2.3　部署图草稿

![部署拓扑](diagrams/deployment.svg)

**图 2　部署拓扑图**　本图规定生产部署的通信协议与信任边界：公网仅开放 SSH（仅公钥）与 HTTPS 443；Nginx 终止 TLS 并覆写 Host、X-Forwarded-For 与 X-Forwarded-Proto；Gunicorn 以 `campus-laundry` 用户经 Unix socket 调用 Django（`settings_ecs`，`DEBUG=False`）；MySQL 仅监听本机回环边界，不对外暴露 3306；环境文件与证书位于 `/etc/campus-laundry` 且仅 root 可读；运维经 SSH 22 公钥进入，mysqldump 在 ECS 本机执行。图源：[deployment.puml](diagrams/deployment.puml)。

### 2.4　部署态安全复核记录

[#48 复核结论](https://github.com/zaca7/campus-laundry/issues/48#issuecomment-7911440092)依据 [12 月 20 日维护记录](../release/ecs/record-2026-12-20.md)、[12 月 21 日两次部署记录](../release/ecs/record-2026-12-21.md)与 [12 月 24 日修复发布记录](../release/ecs/record-2026-12-24.md)。下表区分应用测试、实际 HTTPS 响应与代理配置。

| 项目 | 设计与变更 | 已归档证据 |
|---|---|---|
| 主机与 SSH（#55、#68） | 仅公钥登录，更新系统并启用自动安全更新 | [公钥登录复测](https://github.com/zaca7/campus-laundry/issues/55#issuecomment-7869499635)通过。12 月 20 日重启后复核了 HTTPS、应用与推进定时器 |
| 来源与限速（#56、#62） | 入口覆写 `X-Forwarded-For`。应用取最右地址，缺失时用 `REMOTE_ADDR`。登录入口按 IP 每分钟 10 次，突发 5 | `49c8121` 线上审计记录真实出口地址，12 次连续请求中 6 次返回 429。响应头隐藏版本号。12-24 已将 `/etc/nginx/nginx.conf` http 级 `ssl_protocols` 原位改为 TLSv1.2 TLSv1.3 并 reload，`nginx -T` 两处声明一致；外部 TLS 1.1 客户端报 no protocols available，TLS 1.2 握手正常（[12-24 记录](../release/ecs/record-2026-12-24.md)） |
| 管理入口（#57） | [Django 移除管理路由](../src/config/urls.py)，代理拦截 `/admin/` | `49c8121` 线上 `/admin/`、`/admin/login/` 均为 404。`28d4f62` 发布当晚，Nginx 为拦截页补齐 CSP、X-Frame-Options 和 HSTS |
| 默认错误页（#69、S-15） | [最外层中间件](../src/config/middleware.py)为未匹配路由的 HTML 400、404 补业务 CSP 和 `X-Frame-Options: DENY`，保留已有头 | `49c8121` 线上抽验默认 404。非法 Host 的 400 与默认 404 另有[应用层断言](../test/test_content_security_policy.py) |

[#35 被动复扫](../test/ZAP阶段报告.md)在 `28d4f62` 的覆盖范围内记录高危 0、中危 0。静态资源响应头当晚已补齐。CSRF Cookie 缺少 HttpOnly 的低危告警按[部署手册 §4.5](部署手册.md)记录为已接受。

## 3　数据设计

### 3.1　类图与数据字典

园区 → 楼栋 → 洗衣房 → 设备逐级归属。楼栋绑定限定管理员的操作范围，设备动作与运营时段修改分别写入 DeviceOperation 和 RoomHoursChange，全局默认排队参数修改写入 DeviceDefaultsChange。字段级定义见[设备与排队模型数据字典](设备模型数据字典.md)：inventory 11 表 89 字段、queues 4 表 28 字段，共 15 表 117 字段；敏感字段保护策略见 §3.2。

![设备台账与操作记录类图](diagrams/inventory-models.svg)

**图 3　设备台账与操作记录类图**　本图规定 inventory 的 11 个模型、外键关系、组合唯一键与审计快照字段，类属性与 `Device.change_status` 方法可映射到 `src/inventory/models.py`；旧/新楼栋索引用于台账按楼栋隔离可见。[类图源](diagrams/inventory-models.puml) · [设备与排队字段字典](设备模型数据字典.md)

![排队记录、操作、通知与已读回执](diagrams/queue-model.svg)

**图 4　排队记录、操作、通知与已读回执类图**　本图规定 queues 的对象关系与唯一约束基础：QueueEntry 的两个唯一键分别约束学生有效名额和设备使用资格，叫号以 `call_id` 区分轮次、以 `confirm_by` 判断到期；QueueOperation 记录状态转换，每次操作最多生成一条通知，每条通知最多一条已读回执；QueueNotification 的 `for_student`/`unread_count` 查询方法与调队原/目标设备字段映射到 `src/queues/models.py`，记录本身的创建时间不变。[排队类图源](diagrams/queue-model.puml) · [模型](../src/queues/models.py)

### 3.2　敏感字段保护策略

口令由 Django 存储为带盐哈希，应用密钥取自环境，页面只向本人展示排队和通知详情。Django User/Group 绑定唯一业务角色；`AccountChange` 记录后勤新建楼栋管理员/学生账号的操作者、目标、动作、角色与时刻，不保存口令或哈希（[迁移 0004](../src/accounts/migrations/0004_accountchange.py)、[0005](../src/accounts/migrations/0005_alter_accountchange_action.py)）。设备审计仅留业务所需人员标识、目标、时刻和前后状态。

| 数据或凭据 | 保护策略 |
|---|---|
| 登录口令 | 带盐 PBKDF2 哈希；页面不回显口令或哈希；`AccountChange` 不保存口令；演示口令只存服务器 `demo.env`（0600，不进仓库与日志） |
| 会话与请求 | 登录轮换会话键、绝对 2 小时到期；写操作 POST + CSRF；已登录业务响应 `Cache-Control: no-store` |
| 排队与通知 | 学生只能读取/取消/确认本人记录与通知；管理视图按角色和楼栋过滤；跨楼调队审计隐藏未授权端设备名 |
| 审计快照 | `DeviceOperation`、`QueueOperation`、`RoomHoursChange`、`DeviceDefaultsChange`、`ManagerAssignmentChange`、`SiteLedgerChange`、`AccountChange` 仅记录业务标识、动作、时刻与前后值/快照，不记录口令或会话令牌 |
| 部署凭据 | `DJANGO_SECRET_KEY`、数据库口令存 `/etc/campus-laundry/django.env`（0600 root）或环境变量；MySQL 应用账号仅业务库 DML；迁移 DDL 临时授予并收回 |

## 4　模块设计

各模块职责、入口接口与边界如下；登录/改密/账号管理与会话到期、到号确认的关键时序图见图 5、图 6。

| 模块 | 职责、接口与当前边界 |
|---|---|
| 账号 | `accounts:login/logout` 建立或注销会话。`accounts:password_change` 供已登录用户凭旧密码修改本人密码（当前会话保留、其他会话失效）；页面标题为「账号管理」、区块为「修改密码」，楼栋管理员/学生从工作台「账号管理」进入，后勤从账号管理页顶部「修改密码」进入。`accounts:account_list` 仅后勤可用：新建楼栋管理员或学生账号，或上传 CSV 批量导入（整批校验失败不写入），逐账号写 `AccountChange` 审计（不含口令）；页面顶部提供返回后勤工作台、修改密码、登录锁定入口，登录锁定页返回账号管理。后勤工作台仅保留「查看洗衣设备」「账号管理」，楼栋管理员/学生工作台为「查看洗衣设备」「账号管理」（学生另有站内通知）。[路由](../src/accounts/urls.py) · [视图](../src/accounts/views.py) · [服务](../src/accounts/services.py) · [角色](../src/accounts/roles.py) |
| 场地台账 | 后勤通过 `inventory:site_ledger` 查看台账，`site_entry_new`、`site_entry_edit` 接收建改表单。`site_ledger_history` 按当前授权展示历史。[路由](../src/inventory/urls.py) · [视图](../src/inventory/views.py) |
| 设备 | `inventory:device_list` 按角色筛选，每 5 秒静默轮询刷新。`device_operation` 通过 `operate_device` 锁设备、核验楼栋、改变状态并写审计。后勤通过 `device_create` 登记设备并写审计（新设备沿用全局默认排队参数），通过 `device_defaults` 维护全局默认值，通过 `manager_assignments` 绑定或解除楼栋管理员，并独占 `room_hours_list`/`room_hours` 查看与修改营业时段（楼栋管理员无入口且访问返回 403，时段变更写 `RoomHoursChange`；设备页导航后勤六项为新增设备、默认参数、楼栋授权、场地台账、台账历史、设置洗衣房营业时段，楼栋管理员仅台账历史）。本楼管理员通过 `queue_timing` 调整单机四项参数；预计占用 `expected_usage_seconds` 有效范围为 1–7200 秒（`inventory/0010`），其余参数范围不变。[视图](../src/inventory/views.py) · [服务](../src/inventory/services.py) |
| 排队 | `queues:join/cancel` 接收 POST。入队按下述顺序处理。取消仅处理本人 WAITING。`queues:transfer` 仅由楼栋管理员把等待中的记录排到目标设备队尾：先锁学生，再按主键顺序锁两台设备，核验调出与调入两端均在授权楼栋内（同一管理员获授权多栋楼时可跨楼），结算到期记录后按入队条件复核目标，同事务写入调队操作与通知；后勤与学生无调队写权限。后勤与楼栋管理员均可查看排队页，但只有楼栋管理员获得可调入设备与调队表单，后勤页只读。[路由](../src/queues/urls.py) · [服务](../src/queues/services.py) |
| 调度与通知 | `queues` 处理叫号、确认、使用到期、检修、尾窗和关门清队。使用中记录达到 `use_until` 后由系统自动结束（设备与排队各留 `finish-use` 记录）、通知本人取衣并直接回到空闲，随后按条件推进下一位；不再有洗完待取状态和管理员确认腾空动作。通知按排队操作去重，通过记录归属限定读者。[服务](../src/queues/services.py) · [视图](../src/queues/views.py) |
| 审计 | 设备动作与 DeviceOperation 同事务。`inventory:device_audit` 按授权展示设备或队列日志，`inventory:device_queue` 列出设备的等待、已叫号与检修保位记录（「排队与保位」人数仅作展示，不占容量；设备卡片「排队人数」同样含保位展示，但入队资格与调队目标筛选按等待+已叫号人数）；楼栋管理员页显示可调入设备与调队表单，后勤页只读且不显示表单。调队后记录归目标设备所有，调出方的队列日志仍可查到该次调队；管理员看不到未授权楼栋的设备名称。[数据模型](../src/inventory/models.py) |

**入队前补做停运清队（[#71](https://github.com/zaca7/campus-laundry/issues/71)，F-22）**　`join_queue` 在同一事务中执行以下步骤。

1. 先锁学生，查找其等待或已叫号记录所在的设备。将原设备和目标设备去重，按主键顺序加锁。目标不存在或已下线时返回 404。
2. 若两台设备不同，先对原设备执行 `clear_closed_queue`。目标设备统一由 `_settle_waiting_queue` 补清并处理过号。仅取消停运时应清的候排记录，保留停运后恢复或调入的记录。
3. 重查个人名额及目标时段、状态和容量。符合条件才新建 WAITING 记录，叫号由后续调度推进。[回归用例](../test/test_queue_notifications.py)

**登录、账号管理与会话（`49c8121`；改密 `b26b958`、账号管理 `e204ef5`，FR-01、T-01）**

![登录锁定、后勤解锁、改密、账号管理与会话到期](diagrams/login-sequence.svg)

**图 5　登录、解锁、改密、账号管理与会话时序图**　本图规定请求校验与会话中间件、账号视图/表单、认证服务与数据库之间的安全顺序：先校验 CSRF、锁定状态与凭据，数据库访问均经 ORM 参数化查询/写入，再轮换会话键；改密复核旧密码并失效其他会话；账号管理仅后勤可创建或导入；每次请求按绝对 2 小时检查登录起点并附加 no-store。图源：[login-sequence.puml](diagrams/login-sequence.puml)。

- **按账号锁定**　[登录表单](../src/accounts/forms.py)在认证前查[有效锁定](../src/accounts/login_security.py)。连续第 5 次失败标记 `triggers_lock`。锁定有效期内（最长 600 秒）拦截尝试并标记 `locked_out`，不校验凭据、不延时。登录成功或解锁后重新计数。组长已在 #58 接受同一账号可能反复被锁的风险。#62 按来源 IP 限速，实测见[部署态安全复核记录](#部署态安全复核记录)。
- **后勤解锁**　仅后勤可从账号管理页顶部「登录锁定」进入 `accounts:login_locks` 查看当前锁定和近 24 小时触发事件，页面返回账号管理。`accounts:unlock` 要求 POST 和 CSRF，只更新指定且仍有效的 [LoginAttempt](../src/accounts/models.py)，在该账号事件上写入 `unlocked_by`、`unlocked_at`。重复提交不影响下一次锁定。[视图](../src/accounts/views.py) · [迁移 0003](../src/accounts/migrations/0003_login_lock_events.py)
- **绝对时限**　[会话中间件](../src/accounts/sessions.py)按登录信号写入的 `logged_in_at` 计时，访问不续期。起点缺失或已满 7200 秒时先注销，再由视图鉴权。到期或退出不改变排队资格和期限。请求进入时身份有效且命中 accounts、inventory、queues 路由的响应均加 `Cache-Control: no-store`。
- **本人改密**　[PasswordChangeView](../src/accounts/views.py) 在已登录、POST 与 CSRF 校验后由 [PasswordChangeForm](../src/accounts/forms.py) 复核旧密码并跑四项密码强度校验；成功后写入口令哈希、轮换当前会话键使其他已登录会话失效，再重定向工作台并提示。页面标题为「账号管理」、区块为「修改密码」：楼栋管理员和学生从工作台「账号管理」进入，后勤从账号管理页顶部「修改密码」进入。Nginx 对 `/password/change/` 复用 `la_login` 限速区（10 次/分钟、突发 5）。[页面](../src/accounts/templates/accounts/password_change.html) · [测试](../test/test_password_change.py)
- **账号管理**　仅后勤在 `accounts:account_list` 新建楼栋管理员或学生账号，或上传 UTF-8 CSV 批量导入。单条表单校验用户名唯一（忽略大小写）与四项密码强度；批量导入（[解析](../src/accounts/importing.py)）要求首行 `username,role,password`，角色可填 `manager`/`student` 或对应中文名/`building_manager`，单文件不超过 64 KB、单次最多 50 行，先全量校验用户名、文件内及库内重名（忽略大小写）、角色与口令强度，任一行有错则整批拒绝并提示行号，全部通过后才在同一事务内逐个创建账号与审计。[服务](../src/accounts/services.py)在事务内创建用户并绑定唯一角色组（禁止后勤、staff 与超级用户），并写入 [AccountChange](../src/accounts/models.py)（不存口令）；批量导入任一创建失败整批回滚。非后勤 403，写操作须 POST + CSRF；现有账号按楼栋管理员、学生分组展示；无网页重置口令、停用或删除入口。[视图](../src/accounts/views.py) · [迁移 0004](../src/accounts/migrations/0004_accountchange.py) / [0005](../src/accounts/migrations/0005_alter_accountchange_action.py) · [测试](../test/test_account_management.py)

![到号确认的目标时序](diagrams/confirm-sequence.svg)

**图 6　到号确认时序图**　本图规定确认事务的锁与复核顺序：在单次数据库事务内经 ORM 锁定设备与当次资格，复核本人、当前状态和服务器截止时刻后写入使用权、设备状态与审计；过期、重试或资格无效时保留原结果，提交失败回滚。图源：[confirm-sequence.puml](diagrams/confirm-sequence.puml)。

### 场地台账审计（已实现，#53）

**12 月 21 日设计变更**　按 [#53 决议](https://github.com/zaca7/campus-laundry/issues/53)，在 inventory 内以 `SiteLedgerChange` 单表保存快照（[迁移 0009](../src/inventory/migrations/0009_siteledgerchange.py)）。沿用 #82 的设计，分别核对变更前后两侧的楼栋授权。[#86](https://github.com/zaca7/campus-laundry/pull/86) 补充编辑行锁。

| 场景 | 规则（FR-02、FR-09，SEC-REQ-03、07、11，T-02、06、08） |
|---|---|
| 新增或编辑 | 仅后勤可建改，无删除入口。编辑时 [save_ledger_entry](../src/inventory/services.py) 先锁定目标行，再读取改前快照并校验表单。实际变更与审计同事务提交，审计失败整体回滚。未变化、校验失败或越权均不写入。 |
| 追溯 | 保存操作者、服务端时间、动作、对象类别与 UUID，以及代码、名称、直接上级 UUID 的改前/改后快照；另存改前/改后所属楼栋索引列，用于按楼栋过滤。新增时改前为空，园区无上级。修改营业时段仍由 `RoomHoursChange` 记录。 |
| 查询 | 后勤在「台账历史」页查全部；学生不可查（403）。楼栋管理员仅见涉及已授权楼栋的条目，改前/改后按授权侧逐一脱敏。 |

**验收与回归**　按 [#53 复测记录](https://github.com/zaca7/campus-laundry/issues/53#issuecomment-7911434979)，`28d4f62` 在云上隔离 MySQL 通过[台账回归](../test/test_site_ledger.py)，并发编辑同一园区时，第二条记录的改前快照等于第一条的改后快照。`7031bcd` 修复了楼栋新建/编辑页的园区下拉字段类型（`0e0fff4`），并补充三类表单页与全角色全页面渲染回归；12-24 云上 148 条复测通过（[12-24 记录](../release/ecs/record-2026-12-24.md)）。

- F-35：后勤依次新增园区、楼栋和洗衣房各留一条 `create` 审计，编辑留快照；代码违反[对应层级唯一约束](设备模型数据字典.md)被表单拒绝且不落审计；审计写入失败时回读台账原值和审计条数均不变。
- S-16：未登录 GET 跳转、已登录非后勤访问台账页或提交变更返回 403、GET 不写入（安全基线 S-10/S-13 路由清单覆盖）。
- S-17　洗衣房由 A 楼移至 B 楼后，原楼栋授权绑定不变。仅获 A 楼授权者失去该房设备的管理权，只见改前快照。授权改为仅 B 楼后只见改后快照，撤销全部授权后整条不可见。园区级条目仅后勤可见。

## 5　安全设计

| 威胁 | 控制与验收焦点 |
|---|---|
| T-01 身份冒用 | 哈希认证、统一失败提示、轮换会话键，配置读环境。按账号和来源留痕，核对锁定、后勤解锁权限、会话失效与禁止缓存（F-01、F-02、S-01、S-08、S-10、S-14）。 |
| T-02、03、09 越权或错投 | 服务器核对角色、楼栋、记录所有者。通知目标按收件人写入与读取。跨楼操作须同时断言 403 和目标数据无变化。调队仅楼栋管理员可执行且须同时持有调出与调入两端设备的楼栋授权，后勤无调队写权限；营业时段管理仅后勤可用。 |
| T-04、08 非法输入或非本人发起的写入 | 类型与地点校验、ORM 参数绑定、模板自动转义。写入要求 POST、CSRF 和对象授权。 |
| T-05、07、10 过期、超员或关门竞争 | 事务锁定设备并重查状态、期限、容量。互斥及最后一个名额使用独立 MySQL 连接验收。 |
| T-06 否认关键操作 | 成功变更与审计同时提交。日志仅记业务标识、动作及结果，查询受角色和楼栋范围限制。人工调队仅楼栋管理员可执行，记录操作者、学生记录及原设备与目标设备，调出与调入双方的设备审计均可查；后勤可只读查看审计。 |

按课程设计框架的五类对策归纳如下，编号互指[威胁工作表](threat/threats.csv)与 SRS 安全需求：

| 对策类别 | 设计与代码落点 | 验证 |
|---|---|---|
| 会话管理 | 登录轮换会话键；登录信号记起点、中间件按绝对 2 小时到期注销（#61）；已登录业务响应 `no-store`；改密后旧会话失效 | S-14、[会话测试](../test/test_absolute_session.py) |
| RBAC 与对象级权限 | 角色（后勤/楼栋管理员/学生）由服务端判定；楼栋管理员按绑定楼栋过滤，调队仅楼栋管理员可执行且须两端授权，后勤无调队写权限；营业时段查看与修改仅后勤可用（管理员无入口且 403）；学生仅本人记录；台账建改仅后勤，台账历史按楼栋隔离可见且逐侧脱敏（#53）；账号管理页仅后勤可用，只能新建或 CSV 批量导入楼栋管理员/学生账号，批量导入同样仅限后勤且全量校验失败不写入（F-36） | S-02/S-03/S-13、S-17、F-35、F-36 |
| 输入输出处理 | 查询全走 ORM 绑定；模板自动转义 + 严格 CSP 中间件（最外层，含 400/404 兜底）；台账审计以 JSON 快照存储而非拼接 | S-05/S-06/S-12、[CSP 回归](../test/test_content_security_policy.py) |
| CSRF 策略 | 全部状态变更要求 POST + CSRF；安全基线自动发现未登记路由 | S-07/S-10 |
| 配置管理 | `DJANGO_SECRET_KEY`、数据库口令、`ALLOWED_HOSTS` 全走环境（`settings_ecs` 强制 DEBUG=0 且 Hosts 非空非通配）；数据库账号最小 DML、迁移 DDL 临时授/收；部署态基线见[部署手册](部署手册.md) §4.5 | `check --deploy` 0 告警、12-17/12-21/12-24 基线复核 |

每条风险的 DFD 元素、具体文件或配置、测试编号及完成状态见[威胁工作表](threat/threats.csv)。

## 6　错误处理与日志设计

### 6.1　错误处理

未登录进入业务页跳转登录；管理越权及非后勤访问账号管理返回 403，本人范围内找不到待取消记录返回 404。设备筛选格式错误返回 400，不存在或未授权的楼栋/洗衣房 UUID 返回 403，且均不返回设备数据。队满、停运、重复入队、调队目标不合条件或当前状态不支持操作时，页面重定向并提示原因。入队被拒时不新增排队记录，已完成的停运清队和过号处理仍生效。账号批量导入任一行校验失败时返回行号错误并整批不写入，不创建任何账号或审计。服务端异常对用户显示通用提示；生产环境关闭 DEBUG，不向页面返回堆栈或 SQL 细节。

### 6.2　日志设计

业务审计由 `DeviceOperation`、`QueueOperation`、`RoomHoursChange`、`DeviceDefaultsChange`、`ManagerAssignmentChange`、`SiteLedgerChange`、`AccountChange` 等表与业务变更同事务持久化，记录操作者、对象/设备、动作、时刻及前后状态或快照；`LoginAttempt` 记录登录成功/失败与锁定事件，均不保存明文口令或会话令牌。应用日志经 systemd journal 收集，Nginx 访问/错误日志记录入口请求；发布与冒烟检查以 journal 无 500/Traceback 为通过条件。部署检查结果见[发布记录](../release/ecs/record-2026-12-25.md)与[12-24 记录](../release/ecs/record-2026-12-24.md)。
