# Bandit 扫描记录

## 扫描对象与命令

- **日期**：2026-12-25。
- **代码对象**：终期验收代码 `f09b41e`，扫描 `src/`。
- **工具**：Bandit 1.9.4。
- **原始报告**：[Bandit HTML](bandit.html)。

```bash
python -m bandit -r src/ -f html -o test/bandit.html
python -m bandit -r src/ -lll
```

## 结果

| 项目 | 结果 |
|---|---|
| 扫描范围 | 62 个 Python 文件，3,261 行 |
| 高、中、低危告警 | 均为 0 |
| 各置信度告警 | 均为 0 |
| `# nosec` 抑制 | 0 |
| 跳过文件或解析错误 | 0 |
| 高危检查退出码 | 0 |

本次扫描没有需要整改或豁免的告警。HTML 报告保留代码行数与空问题列表；自动化测试及部署态安全检查结果见[测试报告](测试报告.md)。
