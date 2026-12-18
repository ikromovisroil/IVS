"""
Hujjatni imzolovchilarga yuborish (EDO kabi).

Kelishuvchilari bor dalolatnoma, svod, reestr va sarf material yaratilganda avval FAQAT kelishuvchilarga boradi
(`Deed.sent_to_sign = False`): imzolovchilar (sender/receiver) uni ro'yxatlarida ko'rmaydi, ochib bo'lmaydi va
imzolay/rad eta olmaydi. Yaratuvchi istalgan paytda "Imzolashga yuborish" ni bosadi (`send_to_sign`) — shundan keyin
hujjat imzolovchilarga boradi va ularga bildirishnoma ketadi. Kelishuvchisiz hujjat va akt — darhol imzolovchiga.
"""
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import Deed, DeedConsent

HOLD_STATUSES = ("document", "svod", "reestr", "service")

NOT_SENT_MESSAGE = "Hujjat hali imzolashga yuborilmagan"


class DeedFlowError(Exception):
    pass


def hold_until_sent(deed):
    """Yaratilgan hujjat: kelishuvchisi bo'lsa imzolovchilarga yubormay turadi. Qaytaradi: imzolovchiga yuborildimi.
    Kelishuvchilar yozilgandan KEYIN, yaratish tranzaksiyasi ichida chaqiriladi."""
    if deed.status in HOLD_STATUSES and DeedConsent.objects.filter(deed_id=deed.pk).exists():
        Deed.objects.filter(pk=deed.pk).update(sent_to_sign=False)
        deed.sent_to_sign = False
    return deed.sent_to_sign


def signer_q(employee_id):
    """Xodim imzolovchi sifatida ko'radigan hujjatlar (yuborilganlari)."""
    return Q(sent_to_sign=True) & (Q(sender_id=employee_id) | Q(receiver_id=employee_id))


def is_rejected(deed):
    if "rejected" in (deed.status_sender, deed.status_receiver):
        return True
    return DeedConsent.objects.filter(deed_id=deed.pk, status="rejected").exists()


def can_send_to_sign(deed, employee):
    return bool(employee and deed.user_id == employee.id and not deed.sent_to_sign)


def send_to_sign(deed_id, employee):
    """Yaratuvchi hujjatni imzolovchilarga yuboradi. Qaytaradi: yangilangan Deed."""
    with transaction.atomic():
        deed = Deed.objects.select_for_update(of=("self",)).get(pk=deed_id)
        if not employee or deed.user_id != employee.id:
            raise DeedFlowError("Hujjatni faqat yaratuvchi imzolashga yubora oladi")
        if deed.sent_to_sign:
            raise DeedFlowError("Hujjat allaqachon imzolashga yuborilgan")
        if is_rejected(deed):
            raise DeedFlowError("Hujjat rad etilgan")
        deed.sent_to_sign = True
        deed.date_sent_sign = timezone.now()
        deed.save(update_fields=["sent_to_sign", "date_sent_sign"])
        transaction.on_commit(lambda: _after_send(deed))
    return deed


def _after_send(deed):
    from .context_processors import invalidate_counts
    from .push_views import notify_deed_sender

    for pk in (deed.sender_id, deed.receiver_id):
        if pk:
            invalidate_counts(pk)
    try:
        notify_deed_sender(deed)
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Hujjat #%s: imzolovchiga bildirishnoma yuborilmadi", deed.pk)
