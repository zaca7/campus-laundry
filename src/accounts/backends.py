import logging
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.db import transaction
from django.utils import timezone

from .models import LoginFailureState


logger = logging.getLogger(__name__)


class LoginThrottleBackend(ModelBackend):
    @transaction.atomic
    def authenticate(self, request, username=None, password=None, **kwargs):
        users = get_user_model()
        if username is None:
            username = kwargs.get(users.USERNAME_FIELD)
        if username is None or password is None:
            return None

        try:
            user = users._default_manager.select_for_update().get(**{users.USERNAME_FIELD: username})
        except users.DoesNotExist:
            # 与 Django 默认认证后端一致，对不存在的账号也运行密码哈希。
            users().set_password(password)
            return None

        state = LoginFailureState.objects.filter(user=user).first()
        now = timezone.now()
        if state and state.locked_until and now < state.locked_until:
            users().set_password(password)
            return None

        if user.check_password(password) and self.user_can_authenticate(user):
            if state:
                state.delete()
            return user

        if state is None:
            state = LoginFailureState(user=user)
        elif state.locked_until is not None:
            state.failure_count = 0
            state.locked_until = None
        state.failure_count += 1
        if state.failure_count >= settings.LOGIN_MAX_FAILURES:
            state.locked_until = now + timedelta(seconds=settings.LOGIN_LOCKOUT_SECONDS)
            transaction.on_commit(lambda: logger.warning(
                "Login temporarily locked for user_id=%s until %s", user.pk, state.locked_until.isoformat()
            ))
        state.save()
        return None
