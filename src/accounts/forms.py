from django.contrib.auth.forms import AuthenticationForm


class SignInForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        username = self.fields["username"].widget.attrs
        username.pop("autofocus", None)
        username.update(
            {"autocorrect": "off", "spellcheck": "false", "enterkeyhint": "next"}
        )
        self.fields["password"].widget.attrs["enterkeyhint"] = "go"
