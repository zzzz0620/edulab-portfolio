from django.db.models.signals import post_save
from django.dispatch import receiver
from django.contrib.auth.models import User
from .models import UserProfile


@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    """创建用户时自动生成 UserProfile"""
    if created:
        profile = UserProfile.objects.create(user=instance)
        # 超级用户自动设为管理员
        if instance.is_superuser:
            profile.role = 'admin'
            profile.is_approved = True
            profile.save()


@receiver(post_save, sender=User)
def save_user_profile(sender, instance, **kwargs):
    """每次保存用户时同步保存 UserProfile"""
    if hasattr(instance, 'userprofile'):
        instance.userprofile.save()
