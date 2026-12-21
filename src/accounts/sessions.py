from time import time

from django.conf import settings
from django.contrib.auth import logout
from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver


@receiver(user_logged_in)
def remember_login_time(sender, request, **kwargs):
    request.session["logged_in_at"] = time()


def absolute_session_timeout(get_response):
    def middleware(request):
        if request.user.is_authenticated:
            started = request.session.get("logged_in_at")
            if started is None or time() - started >= settings.SESSION_COOKIE_AGE:
                # 旧会话没有可信起点。清除身份后由各入口执行原有登录检查。
                logout(request)
            else:
                request.authenticated_at_entry = True
        return get_response(request)

    return middleware
