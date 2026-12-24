# 威胁建模报告

[一层 DFD 源码](dfd-level1.puml) · [脚本生成的 183 条候选](threats-candidates.csv) · **[10 条评审结论及验证状态](threats.csv)**

![浏览器、服务端与数据存储之间的数据流。人工调队见 P9](dfd-level1.png)

## 人工调队如何核对

后勤可跨楼调队。楼栋管理员必须同时拥有调出和调入设备所在楼栋的授权。P9 在同一事务中改动排队记录、写入一条调队审计并通知被调队的学生。调出和调入两端可查到同一次操作。

| 数据流 | 服务端控制 | 威胁与验收 |
|---|---|---|
| 后勤、楼栋管理员 → P9，D2 → P9 | POST 和 CSRF 校验。核对角色与两端权限，越权返回 403，记录和设备不变，审计数不增 | T-02、T-08 · S-09 |
| D3 ↔ P9 | 锁学生和两台设备，先处理到期记录。仅将仍处于 WAITING 的记录移到另一台符合条件的设备队尾，复核时段和容量 | T-07、T-10 · F-29～31、C-03 |
| P9 → P8 → D5 | 保存操作者、时间、排队记录和原／目标设备。未获授权一端的设备名在审计页隐藏 | T-06、T-02 · F-29、S-09 |
| P9 → P7 → D4 | 通知绑定调队操作，向本人展示原设备、目标设备和新排位 | T-09 · F-29、F-25 |

[调队入口](../../src/queues/views.py) · [调队事务与通知](../../src/queues/services.py) · [设备审计](../../src/inventory/views.py) · [调队测试](../../test/test_queue_transfer.py) · [权限与状态转换](../设备权限与状态转换.md)

## 图与模型核对

| DFD 元素 | 对应数据与边界 |
|---|---|
| 外部实体 | [用例图](../diagrams/use-cases.svg)中的学生、楼栋管理员、后勤。学生只操作本人资格。 |
| P1 / D1 | Django User、Group、Session。角色由服务端判定，会话按登录时刻到期。LoginAttempt 区分认证结果、触发锁定和锁定期拦截，人工解锁在原事件记录后勤与时间。[登录时序](../diagrams/login-sequence.svg) |
| P2、P5、P6 / D2 | Campus、Building、LaundryRoom、Device、BuildingManagerAssignment、DeviceDefaults。新登记设备沿用全局默认参数。 |
| P3、P4、P9 / D3 | QueueEntry 记录学生、设备和当前资格，服务在锁内复核状态和期限。 |
| P7 / D4 | QueueNotification 关联排队操作，QueueNotificationReceipt 保存首次已读时间。 |
| P8 / D5 | DeviceOperation、QueueOperation 记录设备与排队动作。RoomHoursChange、DeviceDefaultsChange 记录时段与默认参数变更。ManagerAssignmentChange 记录楼栋授权，仅后勤可查。SiteLedgerChange 存场地快照，管理员按当前授权分别查看改前、改后两侧。 |

[设备类图](../diagrams/inventory-models.svg) · [排队类图](../diagrams/queue-model.svg) · [数据字典](../设备模型数据字典.md) · [模块设计](../SDD.md)

## 候选分诊与验证范围

3 个外部实体、9 个加工、5 个存储、36 条数据流生成 **183 条候选**。新增 P9 展开 6 条，7 条相关数据流展开 21 条，共增加 27 条。裁去缺少独立业务场景的通用描述，身份仿冒并入 T-01，权限、请求、容量、时段和通知复用上表条目。T-06 补充调出与调入两端的审计依据。保留 T-01～T-10，覆盖 STRIDE 六类。

按控制生效前的影响与发生机会评级。身份冒用、越权、他人信息泄露或重复取得使用权列高，单队列受阻、操作无法追溯等列中。历史 TH-01～05 与 T-01～05 对应。

**越权示例**　M-02 → T-02 → SEC-REQ-03 → `operate_device` / `transfer_queue` → F-05、S-02、S-09。核对响应和数据库回读结果。[设备权限服务](../../src/inventory/services.py) · [需求追踪](../SRS-v2.md)

## 验证版本与范围

- **12 月 24 日 `7031bcd`**　[全量回归](../../test/全量验收矩阵.md)共 148 条，本地 SQLite 通过 141 条、跳过 7 条行锁用例。云上隔离 MySQL 8.0.46 通过 148 条、0 跳过，含会话到期重登与退出后叫号资格回归（T-01、T-10）及全角色全页面渲染回归（含楼栋新建/编辑页 500 修复后的渲染校验）。部署范围为楼栋表单修复与 nginx.conf http 级 TLS 收敛，见[部署记录](../../release/ecs/record-2026-12-24.md)。
- **12 月 21 日晚 `28d4f62`**　[台账与安全回归](../../test/全量验收矩阵.md)共 144 条，本地 SQLite 通过 137 条、跳过 7 条行锁用例。云上隔离 MySQL 8.0.46 通过 144 条、0 跳过，含台账并发快照链（T-06）与换楼后的授权隔离（T-02）。[被动复扫](../../test/ZAP阶段报告.md)覆盖的页面无高危或中危告警。
- **12 月 21 日白天 `49c8121`**　登录与会话、授权审计、参数范围等回归在本地 SQLite 通过 122 条、跳过 6 条，云上隔离 MySQL 通过 128 条、0 跳过。实际入口抽验和两次发布的范围见[部署记录](../../release/ecs/record-2026-12-21.md)与 [SDD](../SDD.md#部署态安全复核记录)。
- **12 月 20 日部署 `12ec6b4`**　[F-22 跨设备入队与对向换排](../../test/test_queue_notifications.py)对应 P3、T-10。本地 SQLite 发现 118 条，112 条通过，6 条跳过。云上隔离 MySQL 8.0.46 通过 118 条，0 条跳过，见 [#19](https://github.com/zaca7/campus-laundry/issues/19)和[部署记录](../../release/ecs/record-2026-12-20.md)。
- **历史部署版本 `b084379`**　12 月 17 日的 93 条测试全部通过，该版本已被 `12ec6b4` 取代。F-22 补充项、F-32、F-34 和 S-10～S-15 的原有范围已于 12 月 20 日复测，12 月 17 日证据见[云上复核记录](../../release/ecs/record-2026-12-17.md)。
