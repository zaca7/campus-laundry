from django.db import migrations


def create_role_groups(apps, schema_editor):
    group = apps.get_model("auth", "Group")
    groups = group.objects.using(schema_editor.connection.alias)
    for name in ("logistics", "building_manager", "student"):
        groups.get_or_create(name=name)


class Migration(migrations.Migration):
    dependencies = [
        ("auth", "0012_alter_user_first_name_max_length"),
    ]

    # 组可能已有用户或权限，回滚应用迁移时保留其成员关系。
    operations = [
        migrations.RunPython(create_role_groups, migrations.RunPython.noop),
    ]
