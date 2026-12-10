# Bandit 扫描记录（#34）

2026-12-10 18:35（北京时间），用 Bandit 1.9.4 和 Python 3.12.15 在部署分支提交 `3a47055bb6e054d71d207b758af9cbb1af1bbacf` 上递归扫描 `src/`。该目录的 Git tree 为 `17e23e53d90fc6db9407f34168ec86b189b0f3a0`，与部署记录中的 ECS 运行版本 `df324180b2b6856c03baf7657d9f34d195a55452` 一致。[任务 #34](https://github.com/zaca7/campus-laundry/issues/34) · [ECS 部署记录](https://github.com/zaca7/campus-laundry/blob/3a47055bb6e054d71d207b758af9cbb1af1bbacf/release/ecs/record-2026-12-10.md)

| 项目 | 结果 |
|---|---|
| 扫描范围 | `src/` 下全部 39 个受 Git 跟踪的 Python 文件，Bandit 统计 1,633 行 |
| 告警 | 高危 0、中危 0、低危 0，所有置信度均为 0 条 |
| 扫描完整性 | 解析错误 0，跳过文件 0，`# nosec` 抑制 0 |
| 高危复跑 | `-lll` 退出码 0，高危 0 |
| 整改 | 无告警需要整改或豁免 |

在扫描提交的仓库根目录运行以下命令。[Bandit HTML 报告](bandit.html)

```bash
python -m pip install bandit==1.9.4
python -m bandit -r src/ -lll
python -m bandit -r src/ -f html -o test/bandit.html
```
