from django.urls import path

from . import views

app_name = "inventory"

urlpatterns = [
    path("", views.device_list, name="device_list"),
    path("new/", views.device_create, name="device_create"),
    path("rooms/hours/", views.room_hours_list, name="room_hours_list"),
    path("rooms/<uuid:room_id>/hours/", views.room_hours, name="room_hours"),
    path("<uuid:device_id>/audit/", views.device_audit, name="device_audit"),
    path("<uuid:device_id>/queue/", views.device_queue, name="device_queue"),
    path("<uuid:device_id>/queue/<uuid:entry_id>/move/", views.device_queue_move, name="device_queue_move"),
    path("<uuid:device_id>/queue-timing/", views.queue_timing, name="queue_timing"),
    path("<uuid:device_id>/<slug:operation>/", views.device_operation, name="device_operation"),
]
