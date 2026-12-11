from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError
from django.utils import timezone

from .login_security import (
    lockout_state,
    record_login_attempt,
    source_ip_from_request,
)


class SignInForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        username = self.fields["username"].widget.attrs
        username.pop("autofocus", None)
        username.update(
            {"autocorrect": "off", "spellcheck": "false", "enterkeyhint": "next"}
        )
        self.fields["password"].widget.attrs["enterkeyhint"] = "go"

    def clean(self):
        # 字段级清洗已完成，这里先按账号节流：锁定期间不执行 authenticate，
        # 保证限制期内新建登录会话数为 0。被拦下的尝试留痕但不参与计数。
        username = self.cleaned_data.get("username") or ""
        locked, unlock_at = lockout_state(username)
        source_ip = source_ip_from_request(self.request)
        if locked:
            record_login_attempt(
                username, user=None, source_ip=source_ip,
                succeeded=False, locked_out=True,
            )
            deadline = timezone.localtime(unlock_at)
            raise forms.ValidationError(
                f"该账号连续登录失败次数过多，已被临时限制，请 {deadline:%H:%M} 后再试。"
            )

        try:
            cleaned_data = super().clean()
        except ValidationError:
            # authenticate 失败在此处抛出（无效凭据 / 账号停用），先留痕再抛出。
            attempt_user = self.cleaned_data.get("username")
            if attempt_user:
                record_login_attempt(
                    attempt_user,
                    user=getattr(self, "user_cache", None),
                    source_ip=source_ip,
                    succeeded=False,
                )
            raise

        attempt_user = cleaned_data.get("username")
        if attempt_user and cleaned_data.get("password"):
            user = getattr(self, "user_cache", None)
            record_login_attempt(
                attempt_user, user=user, source_ip=source_ip,
                succeeded=user is not None,
            )
        return cleaned_data
