# 校园洗衣房软件设计说明书

## 1　引言

本设计承接 [SRS v2](SRS-v2.md)。原设计图以 `5bc59d1` 为基线。人工调队、台账与排队类图及[威胁工作表](threat/README.md)按 `d3c7678` 核对。

## 2　总体架构

浏览器提交表单，Django 视图校验会话、表单与请求方法，业务服务在事务中检查对象权限和状态，通过 ORM 持久化。页面由 Django 模板渲染。图中虚线表示依赖或目标模块。

![组件与依赖](diagrams/components.svg)

![目标部署拓扑](diagrams/deployment.svg)

本地为 SQLite。目标部署为华为云 HTTPS 入口、Django 5.2 应用及私网 MySQL 8.0，实际拓扑、Cookie 安全标志和生产配置由 #18 验证。[组件图源](diagrams/components.puml) · [部署图源](diagrams/deployment.puml)

## 3　数据设计

园区 → 楼栋 → 洗衣房 → 设备逐级归属。楼栋绑定限定管理员的操作范围，设备动作与运营时段修改分别写入 DeviceOperation 和 RoomHoursChange，全局默认排队参数修改写入 DeviceDefaultsChange。[台账类图](diagrams/inventory-models.svg) · [设备与排队字段字典](设备模型数据字典.md)

![排队记录、操作、通知与已读回执](diagrams/queue-model.svg)

QueueEntry 的两个唯一键分别约束学生有效名额和设备使用资格。叫号以 `call_id` 区分轮次，以 `confirm_by` 判断到期。QueueOperation 记录状态转换，每次操作最多生成一条通知，每条通知最多一条已读回执。调队操作另存原设备与目标设备，记录本身的创建时间不变。[排队类图源](diagrams/queue-model.puml) · [模型](../src/queues/models.py)

口令由 Django 存储为带盐哈希，应用密钥取自环境，页面只向本人展示排队和通知详情。设备审计仅留业务所需人员标识、目标、时刻和前后状态。

## 4　模块与接口

| 模块 | 入口、职责与当前边界 |
|---|---|
| 账号 | `accounts:login/logout` 建立或注销会话。角色入口通过 `get_role` 判定，恰有一个业务角色才可进入相应工作台。[路由](../src/accounts/urls.py) · [角色](../src/accounts/roles.py) |
| 设备 | `inventory:device_list` 按角色筛选。`device_operation` 通过 `operate_device` 锁设备、核验楼栋、改变状态并写审计。后勤通过 `device_create` 登记设备并写审计（新设备沿用全局默认排队参数），通过 `device_defaults` 维护全局默认值，通过 `manager_assignments` 绑定或解除楼栋管理员。本楼管理员通过 `queue_timing` 调整单机四项参数。[视图](../src/inventory/views.py) · [服务](../src/inventory/services.py) |
| 排队 | `queues:join/cancel` 接收 POST。入队先锁学生再锁在线设备，重查有效记录、队长、设备状态与营业时段后写 WAITING。取消仅处理本人 WAITING。`queues:transfer` 供后勤与楼栋管理员把等待中的记录排到目标设备队尾：先锁学生，再按主键顺序锁两台设备，核验两端的楼栋授权，结算到期记录后按入队条件复核目标，同事务写入调队操作与通知。[路由](../src/queues/urls.py) · [服务](../src/queues/services.py) |
| 调度与通知 | `queues` 处理叫号、确认、检修、腾空、尾窗和关门清队。通知按排队操作去重，通过记录归属限定读者。[服务](../src/queues/services.py) · [视图](../src/queues/views.py) |
| 审计 | 设备动作与 DeviceOperation 同事务。`inventory:device_audit` 按授权展示设备或队列日志，`inventory:device_queue` 列出设备的等待记录与可调入的设备。调队后记录归目标设备所有，调出方的队列日志仍可查到该次调队；管理员看不到未授权楼栋的设备名称。[数据模型](../src/inventory/models.py) |

![登录成功与失败时序](diagrams/login-sequence.svg)

![到号确认的目标时序](diagrams/confirm-sequence.svg)

确认时同一事务锁定设备及当次资格，复核对象归属、当前状态和服务器截止时刻，提交后反馈结果。重复确认最多一次生效，提交失败时回滚。[登录图源](diagrams/login-sequence.puml) · [确认图源](diagrams/confirm-sequence.puml)

## 5　安全设计

| 威胁 | 控制与验收焦点 |
|---|---|
| T-01 身份冒用 | Django 会话、哈希认证、统一失败提示，配置读环境。同账号连续 5 次失败暂停登录 10 分钟，尝试按账号与来源地址留痕。 |
| T-02、03、09 越权或错投 | 服务器核对角色、楼栋、记录所有者。通知目标按收件人写入与读取。跨楼操作须同时断言 403 和目标数据无变化。调队须同时持有调出与调入两端设备的楼栋授权。 |
| T-04、08 非法输入或非本人发起的写入 | 类型与地点校验、ORM 参数绑定、模板自动转义。写入要求 POST、CSRF 和对象授权。 |
| T-05、07、10 过期、超员或关门竞争 | 事务锁定设备并重查状态、期限、容量。互斥及最后一个名额使用独立 MySQL 连接验收。 |
| T-06 否认关键操作 | 成功变更与审计同时提交。日志仅记业务标识、动作及结果，查询受角色和楼栋范围限制。人工调队记录操作者、学生记录及原设备与目标设备，调出与调入双方的设备审计均可查。 |

每条风险的 DFD 元素、具体文件或配置、测试编号及完成状态见[威胁工作表](threat/threats.csv)。

## 6　错误处理与日志

未登录进入业务页跳转登录；管理越权返回 403，本人范围内找不到待取消记录返回 404。设备筛选格式错误返回 400。队满、停运、重复入队、调队目标不合条件或当前状态不支持操作时，现有页面重定向并提示原因，原状态保留。服务端异常对用户显示通用提示；生产环境须关闭 DEBUG，登录失败及业务异常日志须脱敏。部署配置检查随 #18 归档。[中期测试证据](../test/中期测试报告.md)
