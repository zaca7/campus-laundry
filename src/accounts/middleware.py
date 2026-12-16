from django.contrib.auth import BACKEND_SESSION_KEY


def migrate_login_backend_session(get_response):
    def middleware(request):
        # 新后端仍使用 ModelBackend 加载用户和验证原有的会话认证哈希。
        if request.session.get(BACKEND_SESSION_KEY) == "django.contrib.auth.backends.ModelBackend":
            request.session[BACKEND_SESSION_KEY] = "accounts.backends.LoginThrottleBackend"
        return get_response(request)

    return middleware
