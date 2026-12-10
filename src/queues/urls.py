from django.urls import path

from . import views

app_name = "queues"

urlpatterns = [
    path("devices/<uuid:device_id>/join/", views.join, name="join"),
    path("notifications/", views.notifications, name="notifications"),
    path("<uuid:entry_id>/cancel/", views.cancel, name="cancel"),
    path("<uuid:entry_id>/confirm/", views.confirm, name="confirm"),
]
