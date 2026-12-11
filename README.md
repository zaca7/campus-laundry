# 校园洗衣房运营与排队系统

安全开发课程小组项目。首版目标是后勤配置楼栋洗衣设备，学生查看设备并排队。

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

首次配置本地账号时，在同一 PowerShell 会话执行 `.\.venv\Scripts\python.exe .\src\manage.py createsuperuser` 建立 Django 后台管理员。然后通过 `/admin/` 创建业务账号并为每个账号选一个业务组。迁移已创建 `logistics`（后勤）、`building_manager`（楼栋管理员）和 `student`（学生）。业务角色和 Django 后台权限独立配置。

## 排队定时推进

应用迁移后，在使用相同 Django 配置和数据库的定时任务中每分钟运行 `python src/manage.py advance_queues`，处理叫号、过号、使用到期、检修保位到期和停运清队。本地演示可在第二个终端手动运行同一命令。

后勤和楼栋管理员可从洗衣设备页进入「设置洗衣房营业时段」，为有权管理的洗衣房填写开放、关门时间或选择全天开放。保存后立即应用到该洗衣房的设备。

## 项目目录

- `docs/` 存放项目章程、需求和设计说明。
- `src/` 存放 Django 源码。
- `test/` 存放自动化测试和验收资料。
- `release/` 存放部署说明与版本记录。
