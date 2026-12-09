# 校园洗衣房软件设计说明书

## 1　引言

本设计承接 [SRS v2](SRS-v2.md)。实现对照基线为 `5bc59d1`。入队和设备操作可从现有服务核对；下文标为“目标”的流程供实现与验收评审。

## 2　总体架构

浏览器提交表单，Django 视图校验会话、表单与请求方法，业务服务在事务中检查对象权限和状态，通过 ORM 持久化。页面由 Django 模板渲染。图中虚线表示依赖或目标模块。

![组件与依赖](diagrams/components.svg)

![目标部署拓扑](diagrams/deployment.svg)

本地为 SQLite。目标部署为华为云 HTTPS 入口、Django 5.2 应用及私网 MySQL 8.0，实际拓扑、Cookie 安全标志和生产配置由 #18 验证。[组件图源](diagrams/components.puml) · [部署图源](diagrams/deployment.puml)

## 3　数据设计

园区 → 楼栋 → 洗衣房 → 设备逐级归属。管理员授权连接账号与楼栋，设备操作记录连接操作者与设备。[六表类图](diagrams/inventory-models.svg) · [设备字段字典](设备模型数据字典.md) · [权限与状态转换](设备权限与状态转换.md)

![排队记录与用户、设备的关系](diagrams/queue-model.svg)

| QueueEntry 字段 | 当前定义与约束 |
|---|---|
| id | UUID 主键，自动生成 |
| student / device | 分别引用登录账号和设备，均为必填，删除受 PROTECT 保护 |
| state | 最长 16 字符，默认 WAITING。有效态 WAITING、CALLED、IN_USE、HELD，终态 CANCELLED、COMPLETED、EXPIRED、FAULT_TERMINATED |
| active_student_id | 持久化生成列。有效态取学生键，终态为 NULL。唯一约束 `uq_queue_active_student` 保证每人全局最多一条有效记录 |
| queued_at / created_at / updated_at | 入队排序时刻、创建时刻、最近保存时刻。等待记录按 queued_at、id 排序，已到号者在前 |

数据库以 `ck_queue_state` 限定状态值，以 `ix_queue_device_rank` 支持设备内排序。到号期限、检修剩余时间、同设备唯一保留资格及通知收件人仍需随 #9、#14 设计迁移。个人排队唯一键只约束学生维度。[排队类图源](diagrams/queue-model.puml) · [模型](../src/queues/models.py) · [初始迁移](../src/queues/migrations/0001_initial.py)

口令由 Django 存储为带盐哈希，应用密钥取自环境，页面只向本人展示排队和通知详情。设备审计仅留业务所需人员标识、目标、时刻和前后状态。

## 4　模块与接口

| 模块 | 入口、职责与当前边界 |
|---|---|
| 账号 | `accounts:login/logout` 建立或注销会话。角色入口通过 `get_role` 判定，恰有一个业务角色才可进入相应工作台。[路由](../src/accounts/urls.py) · [角色](../src/accounts/roles.py) |
| 设备 | `inventory:device_list` 按角色筛选。`device_operation` 通过 `operate_device` 锁设备、核验楼栋、改变状态并写审计。建改台账、绑定授权与人工调队按 SRS 验收。[视图](../src/inventory/views.py) · [服务](../src/inventory/services.py) |
| 排队 | `queues:join/cancel` 接收 POST。入队先锁学生再锁在线设备，重查有效记录、队长、设备状态与营业时段后写 WAITING。取消仅处理本人 WAITING。[路由](../src/queues/urls.py) · [服务](../src/queues/services.py) |
| 调度与通知（目标） | #14 在事务内完成分配、过号、确认、故障与腾空。#11 处理尾窗和关门清队。#9 以业务事件和收件人去重，提交成功后可见，读取及已读标记按本人过滤。 |
| 审计 | 设备动作与 DeviceOperation 同事务。目标查询按后勤全园区、管理员本楼过滤；调队等新增写入亦须与变更同事务。[数据模型](../src/inventory/models.py) |

![登录成功与失败时序](diagrams/login-sequence.svg)

![到号确认的目标时序](diagrams/confirm-sequence.svg)

确认时同一事务锁定设备及当次资格，复核对象归属、当前状态和服务器截止时刻，提交后反馈结果。重复确认最多一次生效，提交失败时回滚。[登录图源](diagrams/login-sequence.puml) · [确认图源](diagrams/confirm-sequence.puml)

## 5　安全设计

| 威胁 | 控制与验收焦点 |
|---|---|
| T-01 身份冒用 | Django 会话、哈希认证、统一失败提示，配置读环境。连续失败限流与脱敏留痕待补。 |
| T-02、03、09 越权或错投 | 服务器核对角色、楼栋、记录所有者。通知目标按收件人写入与读取。跨楼操作须同时断言 403 和目标数据无变化。 |
| T-04、08 非法输入或非本人发起的写入 | 类型与地点校验、ORM 参数绑定、模板自动转义。写入要求 POST、CSRF 和对象授权。 |
| T-05、07、10 过期、超员或关门竞争 | 事务锁定设备并重查状态、期限、容量。互斥及最后一个名额使用独立 MySQL 连接验收。 |
| T-06 否认关键操作 | 成功变更与审计同时提交。日志仅记业务标识、动作及结果，查询受角色和楼栋范围限制。 |

每条风险的 DFD 元素、具体文件或配置、测试编号及完成状态见[威胁工作表](threat/threats.csv)。

## 6　错误处理与日志

未登录进入业务页跳转登录；管理越权返回 403，本人范围内找不到待取消记录返回 404。设备筛选格式错误返回 400。队满、停运、重复入队或当前状态不支持操作时，现有页面重定向并提示原因，原状态保留。服务端异常对用户显示通用提示；生产环境须关闭 DEBUG，登录失败及业务异常日志须脱敏。部署配置检查随 #18 归档。[中期测试证据](../test/中期测试报告.md)
