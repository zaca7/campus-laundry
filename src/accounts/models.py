from django.conf import settings
from django.db import models


class LoginFailureState(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, primary_key=True)
    failure_count = models.PositiveIntegerField(default=0)
    locked_until = models.DateTimeField(null=True)
