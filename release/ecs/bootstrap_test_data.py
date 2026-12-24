"""Use from manage.py shell to provision the isolated ECS test database."""

from inventory.demo_data import seed_demo_layout

seed_demo_layout("ecs", {
    "logistics": "logistics",
    "manager": "manager",
    "student": "student1",
    "student2": "student2",
})
