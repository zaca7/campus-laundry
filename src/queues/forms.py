from django import forms


class TransferForm(forms.Form):
    target_device = forms.UUIDField()
