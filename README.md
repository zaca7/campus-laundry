# 校园洗衣房运营与排队系统

NIS3368《安全开发模型及安全编程》小组项目。系统以后勤、楼栋管理员、学生三类角色覆盖设备台账、现场状态、排队叫号、使用到期、检修保位、人工调队、站内通知与操作审计。

- **技术栈**：Python 3.12、Django 5.2、MySQL 8.0（本地默认 SQLite）、Nginx、Gunicorn、systemd。
- **课程演示环境**：[https://116.63.14.96/](https://116.63.14.96/)（自签测试证书）。
- **演示口令**：不写入仓库；线上口令由组内按[部署手册](docs/部署手册.md)约定获取。

## 本地启动

在仓库根目录用 PowerShell 执行以下命令。使用 Python 3.12，默认数据库为 SQLite。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:DJANGO_SECRET_KEY = & .\.venv\Scripts\python.exe -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
$env:DJANGO_DEBUG = '1'
.\.venv\Scripts\python.exe .\src\manage.py migrate
.\.venv\Scripts\python.exe .\src\manage.py runserver
```

打开 `http://127.0.0.1:8000/`，未登录时会进入登录页。新开 PowerShell 时，在当前会话重新设置 `DJANGO_SECRET_KEY` 与 `DJANGO_DEBUG` 后再启动。部署环境使用独立的持久密钥，并按实际域名配置 `DJANGO_ALLOWED_HOSTS`，多个主机名用逗号分隔。

本项目不开放 Django `/admin/`。业务账号通过下述 `seed_demo` 初始化，或由后勤在系统「账号管理」页新建、批量导入；不要使用 `createsuperuser` 代替业务角色配置。

## 初始化本地演示数据

完成迁移并按本地启动步骤配置 Django 环境变量后，设置 `DEMO_LOGISTICS_PASSWORD`、`DEMO_MANAGER_PASSWORD`、`DEMO_STUDENT_PASSWORD` 和 `DEMO_STUDENT2_PASSWORD`，再执行：

```powershell
.\.venv\Scripts\python.exe .\src\manage.py seed_demo
```

命令创建两个楼栋、各一间洗衣房和一台设备。登录账号为 `demo_logistics`、`demo_manager`、`demo_student`、`demo_student2`，对应上述口令。管理员仅获 A 楼授权，两名学生已有排队记录。重复运行保留已有账号口令和排队进度。

## 排队定时推进

使用相同 Django 配置和数据库，每分钟运行 `python src/manage.py advance_queues`，处理叫号、过号、使用到期、检修保位到期和停运清队。本地演示可在第二个终端手动运行同一命令。

## 自动化测试

```powershell
.\.venv\Scripts\python.exe .\src\manage.py test
```

本地 SQLite 用于功能、权限和页面回归，依赖数据库行锁的并发用例按设计跳过；并发结论以部署同型 MySQL 隔离测试库结果为准。测试环境、逐项结果及 Bandit/ZAP 证据见[测试报告](test/测试报告.md)。

## 文档与交付入口

| 内容 | 入口 |
|---|---|
| 项目章程 | [docs/项目章程.md](docs/项目章程.md) |
| 需求规格说明书 | [docs/需求规格说明书.md](docs/需求规格说明书.md) |
| 设计说明书与数据字典 | [docs/设计说明书.md](docs/设计说明书.md) · [docs/设备模型数据字典.md](docs/设备模型数据字典.md) |
| 权限与状态转换 | [docs/设备权限与状态转换.md](docs/设备权限与状态转换.md) |
| 威胁建模报告与工作表 | [docs/threat/威胁建模报告.md](docs/threat/威胁建模报告.md) · [docs/threat/threats.csv](docs/threat/threats.csv) |
| 测试计划、报告与验收矩阵 | [test/测试计划.md](test/测试计划.md) · [test/测试报告.md](test/测试报告.md) · [test/全量验收矩阵.md](test/全量验收矩阵.md) |
| 部署手册与发布检查 | [docs/部署手册.md](docs/部署手册.md) · [release/ecs/发布检查记录.md](release/ecs/发布检查记录.md) |
| 终期汇报 | [release/终期汇报/终期汇报PPT_v1.pptx](release/终期汇报/终期汇报PPT_v1.pptx) |

## 项目目录

- `docs/`：课程要求的交付文档、PlantUML 图源、图表和检查截图。
- `src/`：Django 源码、迁移、模板与静态资源。
- `test/`：自动化测试、测试计划/报告、验收矩阵及扫描证据。
- `release/ecs/`：部署命令、配置样例、初始化脚本和发布检查记录。
- `release/终期汇报/`：终期汇报 PPT 成品。
- `tools/`：威胁候选生成等辅助工具。
