# Bandit 扫描记录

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
