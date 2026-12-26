import csv
import io

from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError

from .roles import Role

CSV_HEADER = ["username", "role", "password"]
MAX_IMPORT_BYTES = 64 * 1024
MAX_IMPORT_ROWS = 50

_ROLE_ALIASES = {
    "manager": Role.BUILDING_MANAGER,
    Role.BUILDING_MANAGER.value: Role.BUILDING_MANAGER,
    Role.BUILDING_MANAGER.label: Role.BUILDING_MANAGER,
    "student": Role.STUDENT,
    Role.STUDENT.value: Role.STUDENT,
    Role.STUDENT.label: Role.STUDENT,
}
ROLE_ALIASES = {key.casefold(): value for key, value in _ROLE_ALIASES.items()}


def parse_account_csv(uploaded_file):
    """解析后勤上传的账号 CSV，返回待创建账号列表；任一行有错则整批拒绝。"""
    if uploaded_file.size is not None and uploaded_file.size > MAX_IMPORT_BYTES:
        raise ValidationError(f"CSV 文件不能超过 {MAX_IMPORT_BYTES // 1024} KB。")
    raw = uploaded_file.read()
    if not raw.strip():
        raise ValidationError("CSV 文件为空。")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValidationError("CSV 文件需使用 UTF-8 编码。") from error

    user_model = get_user_model()
    username_field = user_model._meta.get_field("username")
    rows = []
    errors = []
    batch_usernames = set()
    data_rows = 0

    reader = csv.reader(io.StringIO(text), strict=True)
    line = 1
    try:
        header = next(reader, None)
        if header is None:
            raise ValidationError("CSV 文件为空。")
        if [column.strip().lower() for column in header] != CSV_HEADER:
            raise ValidationError("CSV 首行必须是 username,role,password。")
        while True:
            # 未闭合的引号可能跨越多行，解析前记录起始行。
            line = reader.line_num + 1
            raw_row = next(reader, None)
            if raw_row is None:
                break
            if not any(cell.strip() for cell in raw_row):
                continue
            data_rows += 1
            if data_rows > MAX_IMPORT_ROWS:
                errors.append(f"单次最多导入 {MAX_IMPORT_ROWS} 个账号。")
                break
            if len(raw_row) != 3:
                errors.append(f"第 {line} 行：必须正好有 3 列（username,role,password）。")
                continue

            row_errors = []
            raw_username = raw_row[0].strip()
            try:
                username = username_field.clean(raw_username, None)
            except ValidationError as error:
                username = raw_username
                row_errors.extend(error.messages)

            if username:
                folded = username.casefold()
                if folded in batch_usernames:
                    row_errors.append("用户名在文件中重复。")
                else:
                    batch_usernames.add(folded)
                if user_model.objects.filter(username__iexact=username).exists():
                    row_errors.append("该用户名已被使用。")
            elif not raw_username:
                # username_field.clean 对空串已给出必填提示，避免重复追加。
                pass

            role = ROLE_ALIASES.get(raw_row[1].strip().casefold())
            if role is None:
                row_errors.append("角色只能填 manager 或 student。")

            password = raw_row[2]
            if not password:
                row_errors.append("初始口令不能为空。")
            else:
                candidate = user_model(username=username)
                try:
                    password_validation.validate_password(password, user=candidate)
                except ValidationError as error:
                    row_errors.extend(error.messages)

            if row_errors:
                errors.append(f"第 {line} 行：" + "；".join(row_errors))
            else:
                rows.append({
                    "username": username,
                    "role": role.value,
                    "password": password,
                })
    except csv.Error as error:
        raise ValidationError(f"第 {line} 行：CSV 格式有误，请检查引号与换行。") from error

    if errors:
        raise ValidationError(errors)
    if not rows:
        raise ValidationError("CSV 文件中没有可导入的账号。")
    return rows
