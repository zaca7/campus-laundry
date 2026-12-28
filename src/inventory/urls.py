from django.urls import path

from . import views

app_name = "inventory"

urlpatterns = [
    path("", views.device_list, name="device_list"),
    path("usage/", views.usage_log, name="usage_log"),
    path("new/", views.device_create, name="device_create"),
    path("defaults/", views.device_defaults, name="device_defaults"),
    path("managers/", views.manager_assignments, name="manager_assignments"),
    path("ledger/", views.site_ledger, name="site_ledger"),
    path("ledger/history/", views.site_ledger_history, name="site_ledger_history"),
    path("ledger/<slug:kind>/new/", views.site_entry_form, name="site_entry_new"),
    path(
        "ledger/<slug:kind>/<uuid:entry_id>/edit/",
        views.site_entry_form,
        name="site_entry_edit",
    ),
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
