from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import User


class BootstrapAuthenticationForm(AuthenticationForm):
    """登录表单"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name in self.fields:
            self.fields[field_name].widget.attrs.update({
                'class': 'form-control',
            })
        self.fields['username'].label = '用户名'
        self.fields['username'].widget.attrs['placeholder'] = '请输入用户名'
        self.fields['password'].label = '密码'
        self.fields['password'].widget.attrs['placeholder'] = '请输入密码'

    error_messages = {
        'invalid_login': '用户名或密码错误，请重新输入~',
        'inactive': '该账号已被禁用',
    }


class BootstrapUserCreationForm(UserCreationForm):
    """注册表单 - 包含角色选择"""
    ROLE_CHOICES = [
        ('student', '📖 学生'),
        ('teacher', '🏫 老师'),
    ]
    role = forms.ChoiceField(
        choices=ROLE_CHOICES,
        label='注册身份',
        initial='student',
        widget=forms.Select(attrs={'class': 'form-control'}),
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ['username', 'password1', 'password2', 'role']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name in self.fields:
            self.fields[field_name].widget.attrs.update({
                'class': 'form-control',
            })
            # 清除英文帮助文本（role 没有 help_text）
            if hasattr(self.fields[field_name], 'help_text'):
                self.fields[field_name].help_text = None

        self.fields['username'].label = '用户名'
        self.fields['username'].widget.attrs['placeholder'] = '请输入用户名'
        self.fields['password1'].label = '密码'
        self.fields['password1'].widget.attrs['placeholder'] = '请输入密码'
        self.fields['password2'].label = '确认密码'
        self.fields['password2'].widget.attrs['placeholder'] = '请再次输入密码'

    error_messages = {
        'password_mismatch': '两次输入的密码不一致，请重新输入~',
    }
