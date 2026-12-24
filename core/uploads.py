"""Yuklangan fayl yo'li: /media/ ochiq, shuning uchun havolani taxmin qilib bo'lmasligi kerak (fayl nomi o'zgarmaydi)."""
import secrets

from django.utils import timezone


def deed_path(instance, filename):
    return f"deed/{secrets.token_urlsafe(12)}/{filename}"


def chat_path(instance, filename):
    return f"chat/{timezone.now():%Y/%m}/{secrets.token_urlsafe(12)}/{filename}"
