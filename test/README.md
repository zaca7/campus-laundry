# 测试资料

在这里维护测试计划、验收用例、自动化测试和测试报告。

- [《测试计划》与首批用例矩阵](测试计划.md)
- [全量验收矩阵](全量验收矩阵.md)
- [《测试报告》](测试报告.md)
- [排队验收与设备输入回归记录](排队验收记录.md)
- [设备模型验收记录](设备模型验收记录.md)
- [中期交流测试素材](中期交流测试素材.md)
- [测试报告与 51 条用例执行进度](中期测试报告.md)
- [ZAP 阶段报告与整改说明](ZAP阶段报告.md)
- [Bandit 扫描记录](bandit.md)
- [ECS HTTPS 应用层回归（#48）](test_ecs_https.py)
- [ECS 部署态安全基线复核记录](../release/ecs/record-2026-12-17.md)
- [ECS main 部署与云上全量复测记录](../release/ecs/record-2026-12-20.md)
- [ECS 安全加固批部署记录（含 Nginx 加固与 128 条复测）](../release/ecs/record-2026-12-21.md)
- [ECS 12-24 十批发布与云上复测记录](../release/ecs/record-2026-12-24.md)
- [ECS 12-25 快速发布与统一验证记录](../release/ecs/record-2026-12-25.md)

## 登录验收记录

2026-12-07 在提交 `31ab7a6` 上使用 SQLite 测试数据库执行 [#6](https://github.com/zaca7/campus-laundry/issues/6) 的登录基线验证。
`python src/manage.py test` 共执行 7 条，通过 7 条。`python src/manage.py check` 无问题。

| 用例 | 本次覆盖 |
|---|---|
| F-01 | 后勤、楼栋管理员和学生登录成功并进入对应工作台 |
| F-02 | 退出后原会话失效 |
| S-01 | 未登录访问业务入口时跳转登录页 |
| S-07（登出入口） | 登出要求 POST 和有效的 CSRF 校验 |
| SEC-REQ-03（角色入口） | 入口按账号所属业务角色授权，缺少角色或拥有多个业务角色的账号被拒绝 |

## ECS HTTPS 应用层回归

在仓库根目录沿用本地测试环境，执行 `python src/manage.py test --pattern=test_ecs_https.py`。这 6 条测试读取 `config.settings_ecs` 的 HTTP 配置，使用虚构域名与 Django 测试数据库，不需要 ECS 凭据。保持默认测试 settings，避免切到运行库。

| 关联 | 回归内容 |
|---|---|
| #48、S-15 | 拒绝 DEBUG 和空白或宽泛的主机列表。HTTP 保留查询串跳转，代理标记为 HTTPS 后不循环跳转，响应含 HSTS |
| #57、#69、S-15 | Django 拒绝未授权 Host，默认错误页和下线的管理入口返回预期状态及安全头 |
| #56、#58、S-01、S-08 | 成功和失败登录均记录代理传入的来源。连续五次失败后正确口令也不能创建会话 |
| #61、F-01、F-02、S-10 | 校验独立 Cookie 名称、Secure、会话 HttpOnly 与 SameSite、CSRF、两小时期限、已登录页面缓存控制及退出失效 |

测试客户端直接向 Django 传递代理头。#48 云上验收仍需核对 Nginx 是否覆写来源、实际 TLS 协议、版本隐藏、登录限速、静态资源和主机状态。应用层的 404 断言仅适用于 Django 生成的响应。
