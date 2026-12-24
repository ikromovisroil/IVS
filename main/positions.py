"""
Kim, qachon, qayerda va qaysi lavozimda ishlagani (EmployeePosition) hamda texnika qachon kimda bo'lgani (TechnicsHolder).

Yozish: Employee/Technics saqlanganda yoki .update() qilinganda o'zi yoziladi (main/models.py) — alohida chaqirish shart emas.
O'qish: PositionBook — xodimning ISTALGAN sanadagi tashkiloti, departamenti, boshqarmasi, bo'limi va lavozimi. Xodim keyin
ko'chgan yoki o'chirilgan bo'lsa ham o'sha paytdagi joyi chiqadi. Ariza/hujjatda "surat" maydoni bo'lsa — surat ustun.
"""
from django.db import transaction
from django.utils import timezone

FIELDS = ("organization", "region", "department", "directorate", "division", "rank")
PLACE_FIELDS = ("department", "directorate", "division")
HOLDER_FIELDS = ("employee", *PLACE_FIELDS)
_CHUNK = 500


def touches(fields, names):
    """`names` (update() kalitlari yoki update_fields) ichida `fields` dan biri bormi ("rank" ham, "rank_id" ham)."""
    return any(n.removesuffix("_id") in fields for n in names)


def _chunks(ids):
    ids = sorted({i for i in ids if i})
    for i in range(0, len(ids), _CHUNK):
        yield ids[i:i + _CHUNK]


def sync_positions(employee_ids, at=None):
    """Xodimlarning hozirgi joyini tarix bilan solishtiradi: o'zgargan bo'lsa eski davr yopiladi, yangisi ochiladi."""
    from .models import Employee, EmployeePosition

    for ids in _chunks(employee_ids):
        with transaction.atomic():
            # Xodim qatori qulflanadi: bir vaqtdagi ikki saqlash ikkita ochiq davr yaratmaydi
            employees = list(Employee._base_manager.select_for_update(of=("self",)).filter(pk__in=ids).order_by("pk")
                             .select_related(*FIELDS))
            now = at or timezone.now()
            opened = {p.employee_id: p for p in EmployeePosition.objects.filter(employee_id__in=ids, date_to__isnull=True)}
            create = []
            for e in employees:
                values = {f"{f}_id": getattr(e, f"{f}_id") for f in FIELDS}
                names = {f"{f}_name": getattr(e, f).name if values[f"{f}_id"] else "" for f in FIELDS}
                row = opened.get(e.pk)
                if row:
                    same_ids = all(getattr(row, k) == v for k, v in values.items())
                    same_names = all(getattr(row, k) == v for k, v in names.items())
                    if same_ids and same_names:
                        continue
                    # Bo'lim nomi o'zgargan (id o'sha) yoki takror yozuvlar birlashtirilgan (nomi o'sha) — ko'chish emas
                    renamed = same_ids and all(names[f"{f}_name"] or not getattr(row, f"{f}_name") for f in FIELDS)
                    if same_names or renamed:
                        EmployeePosition.objects.filter(pk=row.pk).update(**values, **names)
                        continue
                    EmployeePosition.objects.filter(pk=row.pk).update(date_to=now)
                if any(values.values()):
                    create.append(EmployeePosition(employee_id=e.pk, date_from=now, **values, **names))
            EmployeePosition.objects.bulk_create(create)


def sync_holders(technics_ids, at=None):
    """Texnika kimda: xodim (yoki xodimsiz bo'lsa bo'lim) o'zgarganda eski davr yopiladi, yangisi ochiladi."""
    from core.request_context import get_current_employee
    from .models import Technics, TechnicsHolder

    def key(obj):
        return ("e", obj.employee_id) if obj.employee_id else ("p", *(getattr(obj, f"{f}_id") for f in PLACE_FIELDS))

    for ids in _chunks(technics_ids):
        with transaction.atomic():
            rows = list(Technics._base_manager.select_for_update(of=("self",)).filter(pk__in=ids).order_by("pk")
                        .select_related(*HOLDER_FIELDS))
            now = at or timezone.now()
            actor = get_current_employee()
            opened = {h.technics_id: h for h in TechnicsHolder.objects.filter(technics_id__in=ids, date_to__isnull=True)}
            create = []
            for tex in rows:
                row = opened.get(tex.pk)
                if row and key(row) == key(tex):
                    continue
                if row:
                    TechnicsHolder.objects.filter(pk=row.pk).update(date_to=now)
                if tex.employee_id or any(getattr(tex, f"{f}_id") for f in PLACE_FIELDS):
                    create.append(TechnicsHolder(
                        technics_id=tex.pk, date_from=now, assigned_by_id=actor.pk if actor else None,
                        employee_id=tex.employee_id, employee_name=tex.employee.full_name if tex.employee_id else "",
                        **{f"{f}_id": getattr(tex, f"{f}_id") for f in PLACE_FIELDS},
                        place_name=" / ".join(getattr(tex, f).name for f in PLACE_FIELDS if getattr(tex, f"{f}_id")),
                    ))
            TechnicsHolder.objects.bulk_create(create)


class PositionBook:
    """
    Bir nechta xodimning lavozim tarixi (bitta so'rov bilan). Ro'yxat sahifalarida `preload` — sahifadagi hamma xodimlar.
    `at()` natijasi: {"organization": nomi | None, "region", "department", "directorate", "division", "rank"}.
    """

    def __init__(self, employee_ids=()):
        self._rows = {}
        self.preload(employee_ids)

    def preload(self, employee_ids):
        from .models import EmployeePosition

        ids = {i for i in employee_ids if i} - self._rows.keys()
        if not ids:
            return self
        for i in ids:
            self._rows[i] = []
        for row in EmployeePosition.objects.filter(employee_id__in=ids).select_related(*FIELDS).order_by("date_from", "id"):
            self._rows[row.employee_id].append(row)
        return self

    def _find(self, employee_id, when):
        """`when` dagi davr. Tarix boshlanishidan oldingi sana uchun — eng birinchi ma'lum davr."""
        self.preload([employee_id])
        rows = self._rows.get(employee_id) or []
        found = None
        for row in rows:
            if when is not None and row.date_from > when:
                break
            found = row
        return found or (rows[0] if rows else None)

    def at(self, employee_id, when, **known):
        """
        known — yozuvning o'zida saqlangan surat id'lari (organization=..., department=...): tarixdagi davr ularga zid
        bo'lsa ishlatilmaydi (boshqa joyning departamenti bu tashkilotga yopishib qolmasin).
        """
        row = self._find(employee_id, when) if employee_id else None
        if row and any(v and getattr(row, f"{k}_id") and getattr(row, f"{k}_id") != v for k, v in known.items()):
            row = None
        return {f: row.name_of(f) if row else None for f in FIELDS}


def _overlay(place, **snapshot):
    """Yozuvdagi surat (bo'sh bo'lmaganlari) tarixdan ustun."""
    for field, obj in snapshot.items():
        if obj is not None:
            place[field] = obj.name
    return place


def order_place(order, role, book):
    """Ariza muallifi (sender), bajaruvchisi (receiver) yoki tasdiqlagan xodim (user) ning o'sha paytdagi joyi."""
    if role == "sender":
        parts = ("organization", "department", "directorate", "division")
        place = book.at(order.sender_id, order.date_creat, **{f: getattr(order, f"sender_{f}_id") for f in parts})
        return _overlay(place, **{f: getattr(order, f"sender_{f}") for f in FIELDS})
    if role == "receiver":
        when = order.date_process or order.date_finished or order.date_creat
        return _overlay(book.at(order.receiver_id, when, region=order.receiver_region_id),
                        region=order.receiver_region, rank=order.receiver_rank)
    return book.at(order.user_id, order.date_approved or order.date_rejected or order.date_creat)


def deed_place(deed, role, book):
    """Hujjat yaratuvchisi (user), imzolovchisi (sender) yoki ikkinchi imzolovchisi (receiver) ning o'sha paytdagi joyi."""
    if role == "user":
        return _overlay(book.at(deed.user_id, deed.date_creat, region=deed.user_region_id), region=deed.user_region)
    org_id = getattr(deed, f"{role}_organization_id")
    place = book.at(getattr(deed, f"{role}_id"), deed.date_creat, organization=org_id)
    return _overlay(place, organization=getattr(deed, f"{role}_organization"), rank=getattr(deed, f"{role}_rank"))


def consent_place(consent, book):
    place = book.at(consent.employee_id, consent.date_creat, organization=consent.organization_id)
    return _overlay(place, organization=consent.organization, rank=consent.rank)


def movement_places(mv, book):
    """(kimdan, kimga) — material harakati paytidagi joylari."""
    user = book.at(mv.user_id, mv.date_creat, organization=mv.user_organization_id, region=mv.user_region_id)
    return (_overlay(user, organization=mv.user_organization, region=mv.user_region), book.at(mv.employee_id, mv.date_creat))


def place_text(place):
    """Departament / boshqarma / bo'lim — bitta qatorda (bo'sh bo'lsa None)."""
    return " / ".join(place[f] for f in PLACE_FIELDS if place.get(f)) or None


def person_at(employee, place):
    """API javobi: xodim va uning o'sha paytdagi joyi."""
    if not employee:
        return None
    return {"id": employee.id, "full_name": employee.full_name, "organization_name": place["organization"],
            "place_name": place_text(place), "rank_name": place["rank"], "region_name": place["region"]}


def deeds_book(deeds):
    """Sahifadagi hujjatlarning barcha ishtirokchilari uchun bitta PositionBook (deedconsent_set prefetch qilingan bo'lsin)."""
    ids = set()
    for d in deeds:
        ids.update((d.user_id, d.sender_id, d.receiver_id), (c.employee_id for c in d.deedconsent_set.all()))
    return PositionBook(ids)
