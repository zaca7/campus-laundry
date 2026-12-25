# 华为云 ECS 测试版部署

成文的部署手册（按模板 B.5：环境要求、安装步骤、配置清单、发布检查单、回滚方案、初始账号与口令策略）见 [docs/部署手册.md](../../docs/部署手册.md)；本文件保留首次部署与常规发布的完整命令序列，历次实测记录见同目录 `record-*.md`。

部署使用 Python 3.12、Django 5.2 和 MySQL 8.0。Nginx 在标准 HTTPS 端口 443 终止 TLS，通过 Unix socket 转发给 Gunicorn。systemd 定时器每分钟推进叫号、到期和停运清队。12-16 起 lab5 遗留站点与 80 端口配置已清除，该机目前只服务校园洗衣房。

## 准备候选版本

确认 ECS 有 MySQL 8.0、Nginx、systemd 和 Python 3.12。Python 3.12 的解释器用于创建测试版 venv（本机实测为系统 `/usr/bin/python3.12`；早期记录里的 `/srv/campus-laundry/python` 独立安装已不存在）。使用 pip 构建 mysqlclient 时还需要编译工具、`pkg-config` 和 MySQL 客户端开发库。

从要测试的提交生成并上传归档。以下以 `candidate.tar.gz` 为例，ECS 上以管理员身份执行安装。

```bash
git archive --format=tar.gz --output=candidate.tar.gz HEAD
git rev-parse HEAD
```

```bash
release_sha='填写候选提交的完整 SHA'
release_dir=/srv/campus-laundry/releases/$release_sha
archive=/tmp/candidate.tar.gz
python312=/usr/bin/python3.12   # 本机系统解释器；如另行安装在 /srv/campus-laundry/python 则改回该路径

id -u campus-laundry >/dev/null 2>&1 || useradd --system --no-create-home \
  --home-dir /srv/campus-laundry --shell /usr/sbin/nologin campus-laundry
install -d -m 0755 "$release_dir"
tar -xzf "$archive" -C "$release_dir"
"$python312" -m venv "$release_dir/.venv"
"$release_dir/.venv/bin/python" -m pip install -r "$release_dir/release/ecs/requirements.txt"
install -d -m 0755 -o campus-laundry -g www-data "$release_dir/staticfiles"
printf '%s\n' "$release_sha" > "$release_dir/REVISION"
```

## 首次创建测试库和环境配置

在现有 MySQL 实例内为本项目建独立库和本机用户。SQL 中的密码用独立随机值。在 `/etc/campus-laundry` 下按 `django.env.example` 建立仅 root 可读的 `django.env`。填写同一个数据库密码、独立随机的 `DJANGO_SECRET_KEY` 和实际入口域名或 IP。以后的发布复用该文件及测试库。

```sql
CREATE DATABASE campus_laundry CHARACTER SET utf8mb4;
CREATE USER 'campus_laundry'@'localhost' IDENTIFIED BY '<测试库随机密码>';
GRANT SELECT, INSERT, UPDATE, DELETE ON `campus\_laundry`.* TO 'campus_laundry'@'localhost';
GRANT CREATE, ALTER, DROP, INDEX, REFERENCES ON `campus\_laundry`.* TO 'campus_laundry'@'localhost';
```

```bash
install -d -m 0700 /etc/campus-laundry
test -e /etc/campus-laundry/django.env || \
  install -m 0600 "$release_dir/release/ecs/django.env.example" /etc/campus-laundry/django.env
chmod 0600 /etc/campus-laundry/django.env
```

填好配置后，使用与服务一致的环境执行迁移、静态文件收集和安全检查。后续发布如有迁移，先授予该库的建表权限，迁移成功后收回。

```bash
release_manage() {
  systemd-run --wait --pipe --collect --uid=campus-laundry --gid=www-data \
    --working-directory="$release_dir" \
    --property=EnvironmentFile=/etc/campus-laundry/django.env \
    "$release_dir/.venv/bin/python" src/manage.py "$@"
}
release_manage migrate --noinput
release_manage collectstatic --noinput
release_manage check --deploy --fail-level WARNING --database default
release_manage migrate --check
```

```sql
REVOKE CREATE, ALTER, DROP, INDEX, REFERENCES ON `campus\_laundry`.* FROM 'campus_laundry'@'localhost';
```

## 初始化验收数据

在独立测试库用以下脚本建立两栋楼、各一台设备和三个业务角色的账号。以额外学生账号复核排队顺延和并发。用 root 可读的 `/etc/campus-laundry/demo.env` 提供四个口令变量 `DEMO_LOGISTICS_PASSWORD`、`DEMO_MANAGER_PASSWORD`、`DEMO_STUDENT_PASSWORD`、`DEMO_STUDENT2_PASSWORD`（当前演示环境四个账号统一为同一演示口令，只存服务器）。脚本可重复执行并保留已存在账号的口令。

```bash
systemd-run --wait --pipe --collect --uid=campus-laundry --gid=www-data \
  --working-directory="$release_dir" \
  --property=EnvironmentFile=/etc/campus-laundry/django.env \
  --property=EnvironmentFile=/etc/campus-laundry/demo.env \
  "$release_dir/.venv/bin/python" src/manage.py shell \
  < "$release_dir/release/ecs/bootstrap_test_data.py"
```

验收使用 `logistics`、`manager`、`student1` 和 `student2`。楼栋管理员仅有 A 楼授权。

## 启动服务

将入口证书与私钥放入 `/etc/campus-laundry/tls`，根据实际域名或 IP 填写独立的 Nginx 站点配置。该 ECS 已放行入方向 TCP 443。若使用测试 CA，先在验收端信任它的公开证书。

```bash
install -m 0644 "$release_dir"/release/ecs/campus-laundry*.service /etc/systemd/system/
install -m 0644 "$release_dir"/release/ecs/campus-laundry-advance.timer /etc/systemd/system/
ln -sfnT "$release_dir" /srv/campus-laundry/current.next
mv -Tf /srv/campus-laundry/current.next /srv/campus-laundry/current

systemctl daemon-reload
systemctl enable campus-laundry.service
systemctl restart campus-laundry.service
systemctl enable --now campus-laundry-advance.timer
systemctl start campus-laundry-advance.service

# 把 nginx.conf.example 复制到 sites-available 后填写实际 server_name
ln -sfnT /etc/nginx/sites-available/campus-laundry /etc/nginx/sites-enabled/campus-laundry
nginx -t
systemctl reload nginx
```

## 验收和版本记录

- 记录 `REVISION`、Python/Django/MySQL 版本和实际配置下的 `check --deploy` 输出。
- 从另一台机器访问 HTTPS 登录页，确认样式加载，验证登录、设备页、入队和叫号。确认已有课程站点可访问。
- 检查 `systemctl is-active campus-laundry.service campus-laundry-advance.timer`。用 `journalctl -u campus-laundry-advance.service` 对照最近一轮处理。
- 向 D 交接候选提交、测试入口和验收账号。并发验收使用同版本 MySQL 的隔离测试库。
