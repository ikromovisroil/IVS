"""
Hujjatni imzolovchilarga yuborish (EDO kabi).

Kelishuvchilari bor dalolatnoma, svod, reestr va sarf material yaratilganda avval FAQAT kelishuvchilarga boradi
(`Deed.sender_sent = receiver_sent = False`): imzolovchilar (sender/receiver) uni ro'yxatlarida ko'rmaydi, ochib
bo'lmaydi va imzolay/rad eta olmaydi. Yaratuvchi har bir imzolovchiga ALOHIDA "Imzolashga yuborish" ni bosadi
(`send_to_sign(..., role)`) — shundan keyin hujjat o'sha imzolovchiga boradi va unga bildirishnoma ketadi.
Kelishuvchisiz hujjat va akt — darhol imzolovchilarga.
"""
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import Deed, DeedConsent

HOLD_STATUSES = ("document", "svod", "reestr", "service")
ROLES = ("sender", "receiver")

NOT_SENT_MESSAGE = "Hujjat hali imzolashga yuborilmagan"


class DeedFlowError(Exception):
    pass


def is_sent(deed, role):
    """Hujjat shu imzolovchiga (sender|receiver) yuborilganmi."""
    return bool(getattr(deed, f"{role}_sent"))


def hold_until_sent(deed):
    """Yaratilgan hujjat: kelishuvchisi bo'lsa imzolovchilarga yubormay turadi. Qaytaradi: imzolovchiga yuborildimi.
    Kelishuvchilar yozilgandan KEYIN, yaratish tranzaksiyasi ichida chaqiriladi."""
    if deed.status in HOLD_STATUSES and DeedConsent.objects.filter(deed_id=deed.pk).exists():
        Deed.objects.filter(pk=deed.pk).update(sender_sent=False, receiver_sent=False)
        deed.sender_sent = deed.receiver_sent = False
    return deed.sender_sent


def signer_q(employee_id):
    """Xodim imzolovchi sifatida ko'radigan hujjatlar (unga yuborilganlari)."""
    return Q(sender_id=employee_id, sender_sent=True) | Q(receiver_id=employee_id, receiver_sent=True)


def pending_sign_q(employee_id):
    """Xodim imzolashi kutilayotgan (unga yuborilgan, hali javob bermagan) hujjatlar."""
    return (Q(sender_id=employee_id, sender_sent=True, status_sender="viewed")
            | Q(receiver_id=employee_id, receiver_sent=True, status_receiver="viewed"))


def is_rejected(deed):
    if "rejected" in (deed.status_sender, deed.status_receiver):
        return True
    return DeedConsent.objects.filter(deed_id=deed.pk, status="rejected").exists()


def send_roles(deed, employee):
    """Yaratuvchi hali yubormagan imzolovchilar (holat oynasidagi qator tugmalari uchun)."""
    if not employee or deed.user_id != employee.id:
        return []
    return [r for r in ROLES if getattr(deed, f"{r}_id") and not is_sent(deed, r)]


def can_send_to_sign(deed, employee):
    return bool(send_roles(deed, employee))


def send_to_sign(deed_id, employee, role=None):
    """Yaratuvchi hujjatni imzolovchiga (role) yuboradi; role bo'lmasa — hali yuborilmagan hammasiga.
    Qaytaradi: yangilangan Deed."""
    if role is not None and role not in ROLES:
        raise DeedFlowError("Imzolovchi noto'g'ri ko'rsatilgan")
    with transaction.atomic():
        deed = Deed.objects.select_for_update(of=("self",)).get(pk=deed_id)
        if not employee or deed.user_id != employee.id:
            raise DeedFlowError("Hujjatni faqat yaratuvchi imzolashga yubora oladi")
        if role is not None and not getattr(deed, f"{role}_id"):
            raise DeedFlowError("Bu hujjatda bunday imzolovchi yo'q")
        roles = [role] if role is not None else [r for r in ROLES if getattr(deed, f"{r}_id")]
        roles = [r for r in roles if not is_sent(deed, r)]
        if not roles:
            raise DeedFlowError("Hujjat allaqachon imzolashga yuborilgan")
        if is_rejected(deed):
            raise DeedFlowError("Hujjat rad etilgan")
        now = timezone.now()
        fields = []
        for r in roles:
            setattr(deed, f"{r}_sent", True)
            setattr(deed, f"date_{r}_sent", now)
            fields += [f"{r}_sent", f"date_{r}_sent"]
        deed.save(update_fields=fields)
        transaction.on_commit(lambda: _after_send(deed, roles))
    return deed


def _after_send(deed, roles):
    import logging

    from .context_processors import invalidate_counts
    from .push_views import notify_deed_receiver, notify_deed_sender

    for r in roles:
        pk = getattr(deed, f"{r}_id")
        if pk:
            invalidate_counts(pk)
        try:
            (notify_deed_sender if r == "sender" else notify_deed_receiver)(deed)
        except Exception:
            logging.getLogger(__name__).exception("Hujjat #%s: imzolovchiga (%s) bildirishnoma yuborilmadi", deed.pk, r)
