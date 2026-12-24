"""
Parolni ketma-ket terib topishdan himoya: bitta login uchun WINDOW ichida MAX_FAILURES marta xato parol kiritilsa,
shu login bilan PAROL orqali kirish WINDOW tugaguncha yopiladi (admin panel, /api/token/ va parolli kirish — hammasi).

IP emas, login sanaladi: X-Forwarded-For ni mijoz o'zi yozishi mumkin. SSO orqali kirish parol ishlatmaydi — ta'sir qilmaydi.
"""
import hashlib

from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.dispatch import receiver

MAX_FAILURES = 15
WINDOW = 15 * 60


def _key(username):
    return "login_fail:" + hashlib.sha256(str(username).strip().lower().encode()).hexdigest()


def is_locked(username):
    return bool(username) and (cache.get(_key(username)) or 0) >= MAX_FAILURES


class LoginGuardBackend:
    """AUTHENTICATION_BACKENDS da birinchi turadi: bloklangan login uchun parol umuman tekshirilmaydi, qolganini keyingi backend hal qiladi."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if is_locked(username):
            raise PermissionDenied
        return None


@receiver(user_login_failed)
def count_failure(sender, credentials, **kwargs):
    username = credentials.get("username")
    if not username or is_locked(username):      # blok paytidagi urinishlar muddatni uzaytirmaydi
        return
    key = _key(username)
    if not cache.add(key, 1, WINDOW):
        try:
            cache.incr(key)
        except ValueError:                       # muddati shu onda tugadi
            cache.set(key, 1, WINDOW)


@receiver(user_logged_in)
def reset_failures(sender, user, **kwargs):
    cache.delete(_key(user.get_username()))
