from django.urls import path

from site_ledger import views as ledger

from . import views

app_name = "inventory"

urlpatterns = [
    path("", views.device_list, name="device_list"),
    path("sites/", ledger.sites, name="sites"),
    path("sites/history/", ledger.history, name="site_history"),
    path("sites/<str:kind>/new/", ledger.site_form, name="site_create"),
    path("sites/<str:kind>/<uuid:pk>/", ledger.site_form, name="site_edit"),
    path("new/", views.device_create, name="device_create"),
    path("defaults/", views.device_defaults, name="device_defaults"),
    path("managers/", views.manager_assignments, name="manager_assignments"),
    path(
        "managers/<int:assignment_id>/remove/",
        views.manager_assignment_remove,
        name="manager_assignment_remove",
    ),
    path("rooms/hours/", views.room_hours_list, name="room_hours_list"),
    path("rooms/<uuid:room_id>/hours/", views.room_hours, name="room_hours"),
    path("<uuid:device_id>/audit/", views.device_audit, name="device_audit"),
    path("<uuid:device_id>/queue/", views.device_queue, name="device_queue"),
    path("<uuid:device_id>/queue-timing/", views.queue_timing, name="queue_timing"),
    path("<uuid:device_id>/<slug:operation>/", views.device_operation, name="device_operation"),
]
