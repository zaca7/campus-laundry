from django import forms
from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError
from django.utils import timezone

from .login_security import (
    lockout_state,
    record_login_attempt,
    source_ip_from_request,
)
from .roles import Role

ACCOUNT_FORM_HINT = "至少 8 位，不能是纯数字、常见口令或与用户名相似。"


class AccountCreateForm(forms.Form):
    username = forms.CharField(
        label="用户名",
        max_length=150,
        widget=forms.TextInput(
            attrs={"autocomplete": "off", "autocapitalize": "none", "spellcheck": "false"}
        ),
    )
    role = forms.ChoiceField(
        label="角色",
        choices=[
            (Role.BUILDING_MANAGER.value, Role.BUILDING_MANAGER.label),
            (Role.STUDENT.value, Role.STUDENT.label),
        ],
    )
    password1 = forms.CharField(
        label="初始口令",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text=ACCOUNT_FORM_HINT,
    )
    password2 = forms.CharField(
        label="确认初始口令",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        get_user_model()._meta.get_field("username").run_validators(username)
        if get_user_model().objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("该用户名已被使用。")
        return username

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get("password1")
        password2 = cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            self.add_error("password2", "两次输入的口令不一致。")
        elif password1:
            candidate = get_user_model()(username=cleaned_data.get("username") or "")
            try:
                password_validation.validate_password(password1, user=candidate)
            except ValidationError as error:
                self.add_error("password1", error)
        return cleaned_data


class AccountPasswordResetForm(forms.Form):
    new_password1 = forms.CharField(
        label="新初始口令",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text=ACCOUNT_FORM_HINT,
    )
    new_password2 = forms.CharField(
        label="确认新初始口令",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def __init__(self, account, *args, **kwargs):
        self.account = account
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get("new_password1")
        password2 = cleaned_data.get("new_password2")
        if password1 and password2 and password1 != password2:
            self.add_error("new_password2", "两次输入的口令不一致。")
        elif password1:
            try:
                password_validation.validate_password(password1, user=self.account)
            except ValidationError as error:
                self.add_error("new_password1", error)
        return cleaned_data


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
