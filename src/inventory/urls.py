from django.urls import path

from . import views

app_name = "inventory"

urlpatterns = [
    path("", views.device_list, name="device_list"),
    path("<uuid:device_id>/<slug:operation>/", views.device_operation, name="device_operation"),
]
