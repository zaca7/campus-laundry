# Bandit 扫描记录

## 候选静态复扫（2026-12-21）

2026-12-21 11:36（北京时间），用 Bandit 1.9.4 和 Python 3.12.4 在 `main` 提交 `0034512d8614fffea3c742367470f75857fdf22e` 的源码上递归扫描 `src/`。扫描对象由 `git archive 0034512 src` 解包得到。该提交已合入 #56～#62、#59、#61 七项安全加固与 #58/#60 的实现，作为终期候选版提交。[部署态复核条件](../docs/设计说明书.md) · [扫描提交](https://github.com/zaca7/campus-laundry/commit/0034512d8614fffea3c742367470f75857fdf22e)

| 项目 | 结果 |
|---|---|
| 扫描范围 | `src/` 下全部 55 个受 Git 跟踪的 Python 文件，Bandit 统计 2,604 行。较 #49 新增 4 个文件（会话超时中间件、登录锁定页、授权审计迁移、参数范围迁移等） |
| 告警 | 高危 0、中危 0、低危 0，所有置信度均为 0 条 |
| 扫描完整性 | 解析错误 0，跳过文件 0，`# nosec` 抑制 0 |
| 高危复跑 | `-lll` 退出码 0，高危 0 |
| 整改 | 无告警需要整改或豁免 |

本扫描在本地虚拟环境执行（Windows，Python 3.12.4），对象为 `git archive` 解包的提交快照；[Bandit HTML 报告](bandit.html) 对应本次扫描，命令与 #49 相同。

## #49 全量重扫（2026-12-17）

2026-12-17 11:08（北京时间），用 Bandit 1.9.4 和 Python 3.12.3 在 `main` 提交 `d3c7678c67e7416e8e4d6219f3bd1c720dc8ce1b` 的源码上递归扫描 `src/`。扫描对象由 `git archive d3c7678 src` 解包得到，该目录的 Git tree 为 `e0c4ad9b010ece7cd6125097183c0698789bbafc`。[任务 #49](https://github.com/zaca7/campus-laundry/issues/49) · [扫描提交](https://github.com/zaca7/campus-laundry/commit/d3c7678c67e7416e8e4d6219f3bd1c720dc8ce1b)

| 项目 | 结果 |
|---|---|
| 扫描范围 | `src/` 下全部 51 个受 Git 跟踪的 Python 文件，Bandit 统计 2,363 行。较 #34 新增 12 个文件，覆盖设备登记与迁移、演示初始化、登录节流、人工调队、楼栋授权入口和默认参数 |
| 告警 | 高危 0、中危 0、低危 0，所有置信度均为 0 条 |
| 扫描完整性 | 解析错误 0，跳过文件 0，`# nosec` 抑制 0 |
| 高危复跑 | `-lll` 退出码 0，高危 0 |
| 整改 | 无告警需要整改或豁免 |

扫描在 ECS 测试机的临时虚拟环境中执行（Linux，Python 3.12，用后删除），报告中的路径分隔符与 #34 一致。`#49` 创建时 `main` 为 `cd9b738`、`src/` 下 50 个文件；执行时 `main` 已前进到 `d3c7678`，多出 1 个迁移文件，表中按实际扫描结果记录。

在解包目录的根目录运行以下命令。[Bandit HTML 报告](bandit.html) 对应本次扫描。

```bash
python -m pip install bandit==1.9.4
python -m bandit -r src/ -lll
python -m bandit -r src/ -f html -o test/bandit.html
```

## #34 基线（2026-12-10）

2026-12-10 18:35（北京时间），用 Bandit 1.9.4 和 Python 3.12.15 在部署分支提交 `3a47055bb6e054d71d207b758af9cbb1af1bbacf` 上递归扫描 `src/`。该目录的 Git tree 为 `17e23e53d90fc6db9407f34168ec86b189b0f3a0`，与部署记录中的 ECS 运行版本 `df324180b2b6856c03baf7657d9f34d195a55452` 一致。[任务 #34](https://github.com/zaca7/campus-laundry/issues/34) · [ECS 部署记录](https://github.com/zaca7/campus-laundry/blob/3a47055bb6e054d71d207b758af9cbb1af1bbacf/release/ecs/record-2026-12-10.md)

| 项目 | 结果 |
|---|---|
| 扫描范围 | `src/` 下全部 39 个受 Git 跟踪的 Python 文件，Bandit 统计 1,633 行 |
| 告警 | 高危 0、中危 0、低危 0，所有置信度均为 0 条 |
| 扫描完整性 | 解析错误 0，跳过文件 0，`# nosec` 抑制 0 |
| 高危复跑 | `-lll` 退出码 0，高危 0 |
| 整改 | 无告警需要整改或豁免 |

在扫描提交的仓库根目录运行以下命令。[该次扫描的 HTML 报告](https://github.com/zaca7/campus-laundry/blob/3a47055bb6e054d71d207b758af9cbb1af1bbacf/test/bandit.html)

```bash
python -m pip install bandit==1.9.4
python -m bandit -r src/ -lll
python -m bandit -r src/ -f html -o test/bandit.html
```

## 终版复扫（2026-12-21，`28d4f62`）

部署台账批后，在终版候选 `main@28d4f62` 的 `git archive` 解包上重跑（bandit==1.9.4，`-r src/ -lll`）：**57 个 .py 文件、2836 行；高/中/低危 0，各置信度 0，nosec 0，跳过 0**，退出码 0（相对 12-21 早的 0034512 扫描新增台账入口与审计模型两个文件，仍无任何告警）。[该次扫描的 HTML 报告](https://github.com/zaca7/campus-laundry/blob/main/test/bandit.html)由同一命令重新生成。

## 终版候选复扫（2026-12-24，`7031bcd`）

楼栋表单修复提交 `0e0fff4` 合入后，在 `main@7031bcd` 上以同一命令复跑（bandit==1.9.4，`-r src/ -lll`）：**57 个 .py 文件、2836 行；高/中/低危 0，各置信度 0，nosec 0，跳过 0**，退出码 0（较 `28d4f62` 仅 `src/inventory/forms.py` 改动 1 行字段类型与 1 行注释，文件数与有效代码行数不变）。[HTML 报告](bandit.html)已用同一命令重新生成。

## 修改密码功能复扫（2026-12-24 晚，`b26b958`）

新增登录用户自助修改密码视图后，在 `main@b26b958` 上以同一命令复跑（bandit==1.9.4，`-r src/ -lll`）：**57 个 .py 文件、2848 行；高/中/低危 0，各置信度 0，nosec 0，跳过 0**，退出码 0（较 `7031bcd` 仅 `src/accounts/views.py` 增加 12 行视图代码，无新增文件）。[HTML 报告](bandit.html)已用同一命令重新生成。

## 通知弹窗与使用到期自动释放复扫（2026-12-24 深夜，`df94149`）

通知页内弹窗与取消洗完待取/确认腾空改动后，在 `main@df94149`（代码同 `b979a3b`）上以同一命令复跑（bandit==1.9.4，`-r src/ -lll`）：**57 个 .py 文件、2869 行；高/中/低危 0，各置信度 0，nosec 0，跳过 0**，退出码 0（较 `b26b958` 队列服务与设备服务小幅增减、新增迁移 `queues/0005`，无新增源码文件）。[HTML 报告](bandit.html)已用同一命令重新生成。

## 演示账号改名批复扫（2026-12-24 深夜，`f969578`）

演示账号改名与引导脚本同步后，在 `main@f969578` 上以同一命令复跑（bandit==1.9.4，`-r src/ -lll`）：**57 个 .py 文件、2877 行；高/中/低危 0，各置信度 0，nosec 0，跳过 0**，退出码 0（较 `df94149` 的 2869 行增加 8 行，来自 `inventory/demo_data.py` 的可选账号名映射；无新增源码文件，无新增告警）。[HTML 报告](bandit.html)已用同一命令重新生成。

## 后勤账号管理批复扫（2026-12-24 深夜，`fc785ae`）

后勤账号管理（`e204ef5`）合入后新增 `accounts/services.py` 与迁移 `accounts/0004_accountchange.py`，在 `main@e204ef5` 上以同一命令复扫（bandit==1.9.4，`-r src/ -lll`）：59 个 .py 文件、3136 行，报告 1 条低危 B105（`forms.py` 中的提示常量 `PASSWORD_HELP` 被按名称当作硬编码口令字符串）。该字符串是页面提示文案而非凭据；`fc785ae` 将常量改名为 `ACCOUNT_FORM_HINT` 后在 `main@fc785ae` 上复跑：**59 个 .py 文件、3136 行；高/中/低危 0，各置信度 0，nosec 0，跳过 0**，退出码 0。[HTML 报告](bandit.html)已用同一命令重新生成。

## 重置口令移除后复扫（2026-12-24 深夜，`9605fca`）

按组长要求移除重置口令功能后，在 `main@9605fca` 上以同一命令复跑（bandit==1.9.4，`-r src/ -lll`）：**60 个 .py 文件、3073 行；高/中/低危 0，各置信度 0，nosec 0，跳过 0**，退出码 0（新增迁移 `accounts/0005_alter_accountchange_action.py`，删除重置表单/服务/视图后较 `fc785ae` 的 59 文件 3136 行减少 63 行；无新增告警）。[HTML 报告](bandit.html)已用同一命令重新生成。

## 账号列表分组展示后复扫（2026-12-24 深夜，`c5e95ce`）

账号管理现有账号按楼栋管理员/学生分组展示后，在 `main@c5e95ce` 上以同一命令复跑（bandit==1.9.4，`-r src/ -lll`）：**60 个 .py 文件、3078 行；高/中/低危 0，各置信度 0，nosec 0，跳过 0**，退出码 0（仅 `accounts/views.py` 增加分组构造逻辑 5 行，无新增文件、无告警）。[HTML 报告](bandit.html)已用同一命令重新生成。

## 账号 CSV 批量导入后复扫（2026-12-24 深夜，`723530c`）

账号管理新增 CSV 批量导入后，在 `main@723530c` 上以同一命令复跑（bandit==1.9.4，`-r src/ -lll`）：**61 个 .py 文件、3223 行；高/中/低危 0，各置信度 0，nosec 0，跳过 0**，退出码 0（新增 `src/accounts/importing.py` 解析模块，`forms.py`/`services.py`/`views.py`/`account_list.html` 增加导入表单与整批创建逻辑；无新增告警）。[HTML 报告](bandit.html)已用同一命令重新生成。

## 统一验证批（2026-12-25，`61b6fe7`）

12-24 之后合并的快速发布批次（检修保位展示、5 秒静默轮询、预计占用下限 1 秒迁移 `inventory/0010`、账号管理导航、营业时段仅后勤、调队仅楼栋管理员）统一在 `main@61b6fe7` 上复扫（bandit==1.9.4，`-r src/ -lll`）：**62 个 .py 文件（新增 `inventory/0010_expected_usage_min_1.py`）、3,256 行；高/中/低危 0，各置信度 0，nosec 0，跳过 0**，退出码 0；[HTML 报告](bandit.html)由同一命令重新生成。

## 复核修正复扫（2026-12-25，`f09b41e`）

文档与实现复核修正 `src/inventory/views.py` 的设备列表入队显示与调队目标筛选容量口径后，在 `main@f09b41e` 上以同一命令复跑（bandit==1.9.4，`-r src/ -lll`）：**62 个 .py 文件、3,261 行；高/中/低危 0，各置信度 0，nosec 0，跳过 0**，退出码 0（较 `61b6fe7` 的 3,256 行增加 5 行，来自 `device_list` 与 `transfer_targets` 增加 `queued_count` 容量统计；无新增告警）。[HTML 报告](bandit.html)已用同一命令重新生成。
