from django.conf import settings
from django.contrib.auth.models import User
from .validators import *
from django.utils import timezone
import secrets
import string
import qrcode
from io import BytesIO
from django.core.files import File
from django.db import models, transaction
from django.urls import reverse
from core.device import DEVICE_CHOICES, current_device
from core.uploads import deed_path


# Organizator.
class Organization(models.Model):
    name = models.CharField(max_length=500)
    contract = models.CharField(max_length=200, null=True, blank=True)
    inn = models.CharField(max_length=20, null=True, blank=True)

    type = models.CharField(max_length=10, choices=[
        ("worker", "(xizmat ko'rsatuvchi)"),
        ("client", "Mijoz tashkilot"),
    ], default="client", db_index=True)

    linked = models.ManyToManyField(
        "self", blank=True, symmetrical=True, verbose_name="Bog'langan tashkilotlar",
        help_text="Aslida bitta tashkilot bo'lsa: akt, svod, reestr va hujjat formalarida ikkalasining xodimlari birga chiqadi",
    )

    def __str__(self):
        return f"{self.name}"

    @classmethod
    def group_ids(cls, org_id):
        """Tashkilot id'si va unga bog'langan tashkilotlar id'lari (o'zi birinchi). Id bo'lmasa — bo'sh ro'yxat."""
        try:
            org_id = int(org_id)
        except (TypeError, ValueError):
            return []
        return [org_id, *cls.objects.filter(linked__id=org_id).values_list("id", flat=True)]

    class Meta:
        db_table = 'organization'
        verbose_name = "Tashkilot"
        verbose_name_plural = "Tashkilotlar"
        permissions = [
            ("all_organization", "Barcha tashkilotni ko'rish"),
        ]


# viloyat.
class Region(models.Model):
    name = models.CharField(max_length=200)

    def __str__(self):
        return self.name

    class Meta:
        db_table = 'region'
        verbose_name = "Xudud"
        verbose_name_plural = "Xududlar"
        permissions = [
            ("all_region", "Barcha Xududlarni ko'rish"),
        ]


# Departament.
class Department(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    region = models.ForeignKey(Region, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    code = models.CharField(max_length=20, null=True, blank=True)
    inn = models.CharField(max_length=20, null=True, blank=True)
    name = models.CharField(max_length=1000)

    def __str__(self):
        return self.name

    class Meta:
        db_table = 'department'
        verbose_name = "Departament"
        verbose_name_plural = "Departamentlar"


# Boshqarma.
class Directorate(models.Model):
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    code = models.CharField(max_length=20, null=True, blank=True)
    name = models.CharField(max_length=1000)

    def __str__(self):
        return self.name

    class Meta:
        db_table = 'directorate'
        verbose_name = "Boshqarma"
        verbose_name_plural = "Boshqarmalar"


# Bo'lim.
class Division(models.Model):
    directorate = models.ForeignKey(Directorate, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    code = models.CharField(max_length=20, null=True, blank=True)
    name = models.CharField(max_length=1000)

    def __str__(self):
        return self.name

    class Meta:
        db_table = 'division'
        verbose_name = "Bo'lim"
        verbose_name_plural = "Bo'limlar"


# Lavozim.
class Rank(models.Model):
    code = models.CharField(max_length=20, null=True, blank=True)
    name = models.CharField(max_length=1000)

    def __str__(self):
        return self.name

    class Meta:
        db_table = 'rank'
        verbose_name = "Lavozim"
        verbose_name_plural = "Lavozim"


class RankCode(models.Model):
    """
    Tashqi tizim lavozim kodlari (position_id). Bir xil nomli lavozim ko'p kod bilan kelishi mumkin (har shtat birligi
    alohida ID), ularning hammasi bitta `Rank` ga bog'lanadi. Sinxronizatsiya kod bo'yicha shu yerdan qidiradi.
    """
    code = models.CharField(max_length=20, unique=True)
    rank = models.ForeignKey(Rank, on_delete=models.CASCADE, related_name="codes")

    def __str__(self):
        return f"{self.code} -> {self.rank_id}"

    class Meta:
        db_table = 'rank_code'
        verbose_name = "Lavozim kodi"
        verbose_name_plural = "Lavozim kodlari"


_PATRONYMIC_SUFFIXES = {"o'g'li", "o‘g‘li", "oʻgʻli", "o`g`li", "ogli", "qizi"}


def normalize_person_name(value):
    """F.I.Sh: har bir so'zning 1-harfi katta, qolgani kichik
    ("IKROMOV isroil" -> "Ikromov Isroil"). "o'g'li"/"qizi" kabi
    qo'shimchalar kichik harfda qoladi."""
    if not value:
        return value

    def _word(w):
        lw = w.lower()
        if lw in _PATRONYMIC_SUFFIXES:
            return lw
        return "-".join(p[:1].upper() + p[1:] for p in lw.split("-"))

    return " ".join(_word(w) for w in value.split())


class EmployeeQuerySet(models.QuerySet):
    """update()/bulk_update() save() ni chaqirmaydi — joyi yoki lavozimi o'zgarsa tarix shu yerda yoziladi."""

    def update(self, **kwargs):
        from .positions import FIELDS, sync_positions, touches
        if not touches(FIELDS, kwargs):
            return super().update(**kwargs)
        with transaction.atomic():
            ids = list(self.values_list("pk", flat=True))
            updated = super().update(**kwargs)
            sync_positions(ids)
        return updated


# Xodim.
class Employee(models.Model):
    objects = EmployeeQuerySet.as_manager()

    user = models.OneToOneField(User, on_delete=models.CASCADE, null=False, blank=True, related_name='employee', db_index=True)
    last_name = models.CharField(max_length=100, null=True, blank=True)
    first_name = models.CharField(max_length=100, null=True, blank=True)
    father_name = models.CharField(max_length=100, null=True, blank=True)
    organization = models.ForeignKey(Organization, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    directorate = models.ForeignKey(Directorate, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    division = models.ForeignKey(Division, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    rank = models.ForeignKey(Rank, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    region = models.ForeignKey(Region, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    phone = models.CharField(max_length=50, null=True, blank=True)
    # OneID (id_token) dan har kirishda yangilanadi; API'da ko'rsatilmaydi (shaxsiy ma'lumot)
    sso_phone = models.CharField(max_length=50, null=True, blank=True)
    pinfl = models.CharField(max_length=14, null=True, blank=True, db_index=True)
    passport = models.CharField(max_length=9, null=True, blank=True, db_index=True)
    birth_date = models.DateField(null=True, blank=True)

    telegram_chat = models.BigIntegerField(
        null=True, blank=True, unique=True, db_index=True,
        verbose_name="Telegram chat ID",
    )
    date_creat = models.DateTimeField(auto_now_add=True)
    date_edit = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):

        self.last_name = normalize_person_name(self.last_name)
        self.first_name = normalize_person_name(self.first_name)
        self.father_name = normalize_person_name(self.father_name)

        if self.division and self.division.directorate:
            self.directorate = self.division.directorate

        if self.directorate and self.directorate.department:
            self.department = self.directorate.department

        if self.department and self.department.organization:
            self.organization = self.department.organization

            old_dep_id = None
            if self.pk:
                old_dep_id = (
                    Employee.objects.filter(pk=self.pk)
                    .values_list("department_id", flat=True)
                    .first()
                )
            # Hudud bo'limdan olinadi: bo'lim o'zgarganda yoki xodimning hududi bo'sh bo'lsa.
            # Bo'limning hududi yo'q bo'lsa — xodimga tanlangan hudud saqlanib qoladi
            if self.department.region_id and (
                not self.pk or old_dep_id != self.department_id or not self.region_id
            ):
                self.region = self.department.region

        super().save(*args, **kwargs)

        from .positions import FIELDS, sync_positions, touches
        update_fields = kwargs.get("update_fields")
        if update_fields is None or touches(FIELDS, update_fields):
            sync_positions([self.pk])       # lavozim tarixi (EmployeePosition)

    def __str__(self):
        parts = [self.last_name, self.first_name, self.father_name]
        return " ".join(p for p in parts if p) or f"Xodim #{self.pk}"

    @property
    def can_make_document(self):
        """Dalolatnoma (Document) uchun kamida bitta shartnoma biriktirilgan bo'lishi kerak."""
        return Liable.contracts.through.objects.filter(liable__employee=self).exists()

    @property
    def full_name(self):
        parts = [self.last_name, self.first_name, self.father_name]
        return " ".join(p for p in parts if p) or self.user.username

    class Meta:
        db_table = 'employee'
        verbose_name = "Xodim"
        verbose_name_plural = "Xodimlar"
        permissions = [
            ("boss_employee", "Departamentiga tegishli texnikalarni ko'rish"),
            ("shop_employee", "Materialga javobgar shaxs"),
            ("status_employee", "Statistikani ko'rish"),
            ("permission_employee", "Xodimlarga ruxsatlarni berish"),
            ("report_employee", "Hisobotlarni ko'rish"),
        ]


class Group(models.Model):
    name = models.CharField(max_length=200)

    def __str__(self):
        return self.name

    class Meta:
        db_table = 'group'
        verbose_name = "Uskuna turi"
        verbose_name_plural = "Uskuna turlari"


class Category(models.Model):
    group = models.ForeignKey(Group, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    name = models.CharField(max_length=200)

    def __str__(self):
        return self.name

    class Meta:
        db_table = 'category'
        verbose_name = "Uskuna kategoriyasi"
        verbose_name_plural = "Uskuna kategoriyalari"


class Contract(models.Model):
    name = models.CharField(max_length=200, null=True, blank=True)
    unit = models.CharField(max_length=100, null=True, blank=True)
    price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    categories = models.ManyToManyField(
        Category, blank=True, related_name="contracts", verbose_name="Kategoriyalar"
    )

    def __str__(self):
        return self.name or f"Shartnoma {self.pk}"

    class Meta:
        db_table = 'contract'
        verbose_name = "Shartnoma"
        verbose_name_plural = "Shartnomalar"


class EmployeePosition(models.Model):
    """
    Xodimning lavozim tarixi: qachondan qachongacha qaysi tashkilot, departament, boshqarma, bo'lim va lavozimda ishlagan.
    O'zi yoziladi (main/positions.py). Nomlar matn sifatida ham saqlanadi: bo'lim keyin o'chirilsa ham tarixda qoladi.
    """
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="positions", verbose_name="Xodim")
    organization = models.ForeignKey(Organization, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="Tashkilot")
    region = models.ForeignKey(Region, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="Hudud")
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="Departament")
    directorate = models.ForeignKey(Directorate, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="Boshqarma")
    division = models.ForeignKey(Division, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="Bo'lim")
    rank = models.ForeignKey(Rank, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="Lavozim")
    organization_name = models.TextField(blank=True, default="", editable=False)
    region_name = models.TextField(blank=True, default="", editable=False)
    department_name = models.TextField(blank=True, default="", editable=False)
    directorate_name = models.TextField(blank=True, default="", editable=False)
    division_name = models.TextField(blank=True, default="", editable=False)
    rank_name = models.TextField(blank=True, default="", editable=False)
    date_from = models.DateTimeField("Qachondan")
    date_to = models.DateTimeField("Qachongacha", null=True, blank=True, help_text="Bo'sh — hozir ham shu lavozimda")

    def name_of(self, field):
        obj = getattr(self, field) if getattr(self, f"{field}_id") else None
        return (obj.name if obj else getattr(self, f"{field}_name")) or None

    def save(self, *args, **kwargs):
        for field in ("organization", "region", "department", "directorate", "division", "rank"):
            if getattr(self, f"{field}_id"):
                setattr(self, f"{field}_name", getattr(self, field).name or "")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.employee} — {self.name_of('rank') or 'lavozimsiz'}"

    class Meta:
        db_table = "employee_position"
        verbose_name = "Lavozim tarixi"
        verbose_name_plural = "Lavozimlar tarixi"
        ordering = ["-date_from", "-id"]
        indexes = [models.Index(fields=["employee", "date_from"], name="emp_position_when_idx")]
        constraints = [models.UniqueConstraint(fields=["employee"], condition=models.Q(date_to__isnull=True), name="emp_position_one_open")]


class TechnicsQuerySet(models.QuerySet):
    """update() save() ni chaqirmaydi — egasi o'zgarsa tarix shu yerda yoziladi."""

    def update(self, **kwargs):
        from .positions import HOLDER_FIELDS, sync_holders, touches
        if not touches(HOLDER_FIELDS, kwargs):
            return super().update(**kwargs)
        with transaction.atomic():
            ids = list(self.values_list("pk", flat=True))
            updated = super().update(**kwargs)
            sync_holders(ids)
        return updated


class Technics(models.Model):
    objects = TechnicsQuerySet.as_manager()

    group = models.ForeignKey(Group, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    region = models.ForeignKey(Region, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    organization = models.ForeignKey(Organization, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    directorate = models.ForeignKey(Directorate, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    division = models.ForeignKey(Division, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    employee = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    status = models.CharField(max_length=20, choices=[
        ('free', "Bo'sh"),
        ('active', 'Aktiv'),
        ('repair', 'Ta’mirda'),
        ('defect', 'Yaroqsiz')
    ], default='free', db_index=True)
    name = models.CharField(max_length=100)
    parametr = models.CharField(max_length=100, null=True, blank=True)
    inventory = models.CharField(max_length=50, null=True, blank=True)
    serial = models.CharField(max_length=50, null=True, blank=True)
    mac = models.CharField(max_length=50, null=True, blank=True)
    ip = models.CharField(max_length=50, null=True, blank=True)
    price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    year = models.CharField(max_length=50, null=True, blank=True)
    address = models.CharField(max_length=100, null=True, blank=True)
    is_active = models.BooleanField(default=True)
    is_online = models.BooleanField(default=False)
    qr_code = models.ImageField(upload_to='qk/', blank=True, null=True)
    date_creat = models.DateTimeField(auto_now_add=True)
    date_edit = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("technics_detail", args=[self.pk])

    def get_qr_data(self):
        # Domen .env dagi SITE_BASE_URL dan olinadi (kodda qattiq yozilmaydi): domen almashsa QR ham to'g'ri bo'ladi
        return f"{settings.SITE_BASE_URL.rstrip('/')}{self.get_absolute_url()}"

    def generate_qr_code(self, save=True):
        qr_data = self.get_qr_data()

        qr = qrcode.QRCode(
            version=1,
            box_size=10,
            border=4,
        )
        qr.add_data(qr_data)
        qr.make(fit=True)

        img = qr.make_image(fill_color="black", back_color="white")

        buffer = BytesIO()
        img.save(buffer, format="PNG")

        if self.qr_code:
            self.qr_code.delete(save=False)   # eski rasm o'chadi (aks holda Django nomga tasodifiy qo'shimcha qo'shib, chiqindi qoldiradi)
        file_name = f"technics_{self.pk}.png"
        self.qr_code.save(file_name, File(buffer), save=False)
        buffer.close()

        if save:
            super().save(update_fields=["qr_code"])

    def save(self, *args, **kwargs):
        is_new = self.pk is None

        if not self.serial or not self.serial.strip():
            self.serial = "B/N"

        if self.employee:
            self.organization_id = self.employee.organization_id
            self.department_id = self.employee.department_id
            self.directorate_id = self.employee.directorate_id
            self.division_id = self.employee.division_id


        super().save(*args, **kwargs)

        from .positions import HOLDER_FIELDS, sync_holders, touches
        update_fields = kwargs.get("update_fields")
        if update_fields is None or touches(HOLDER_FIELDS, update_fields):
            sync_holders([self.pk])         # kimda bo'lgani tarixi (TechnicsHolder)

        if is_new and not self.qr_code:
            self.generate_qr_code(save=True)

    class Meta:
        db_table = 'technics'
        verbose_name = "Uskuna"
        verbose_name_plural = "Uskunalar"


class TechnicsHolder(models.Model):
    """Texnika qachondan qachongacha kimda (yoki qaysi bo'limda) bo'lgani. O'zi yoziladi (main/positions.py)."""
    technics = models.ForeignKey(Technics, on_delete=models.CASCADE, related_name="holders", verbose_name="Uskuna")
    employee = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="Xodim")
    employee_name = models.CharField(max_length=310, blank=True, default="", editable=False)
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="Departament")
    directorate = models.ForeignKey(Directorate, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="Boshqarma")
    division = models.ForeignKey(Division, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="Bo'lim")
    place_name = models.TextField(blank=True, default="", editable=False)
    assigned_by = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="Kim biriktirgan")
    date_from = models.DateTimeField("Qachondan", null=True, blank=True, help_text="Bo'sh — tarix yuritilishidan oldin biriktirilgan")
    date_to = models.DateTimeField("Qachongacha", null=True, blank=True, help_text="Bo'sh — hozir ham shu yerda")

    def __str__(self):
        return f"{self.technics} — {self.employee_name or self.place_name}"

    class Meta:
        db_table = "technics_holder"
        verbose_name = "Texnika egasi tarixi"
        verbose_name_plural = "Texnika egalari tarixi"
        ordering = ["-id"]
        constraints = [models.UniqueConstraint(fields=["technics"], condition=models.Q(date_to__isnull=True), name="technics_holder_one_open")]


class StructureCategory(models.Model):
    name = models.CharField(max_length=200)

    def __str__(self):
        return self.name

    class Meta:
        db_table = 'structurecategory'
        verbose_name = "Qurulma kategoriyasi"
        verbose_name_plural = "Qurulma kategoriyalari"


class Structure(models.Model):
    category = models.ForeignKey(StructureCategory, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    organization = models.ForeignKey(Organization, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    region = models.ForeignKey(Region, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    technics = models.ForeignKey(Technics, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    status = models.CharField(max_length=20, choices=[
        ('free', "Bo'sh"),
        ('active', 'Aktiv'),
        ('repair', 'Ta’mirda'),
        ('defect', 'Yaroqsiz')
    ], default='free', db_index=True)
    name = models.CharField(max_length=100)
    parametr = models.CharField(max_length=100, null=True, blank=True)
    inventory = models.CharField(max_length=50, null=True, blank=True)
    serial = models.CharField(max_length=50, null=True, blank=True)
    price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    year = models.CharField(max_length=50, null=True, blank=True)
    is_active = models.BooleanField(default=True)
    date_creat = models.DateTimeField(auto_now_add=True)
    date_edit = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if self.status not in ('repair', 'defect'):
            self.status = 'active' if self.technics_id else 'free'
        super().save(*args, **kwargs)

    class Meta:
        db_table = 'structure'
        verbose_name = "Qurulma"
        verbose_name_plural = "Qurulmalar"


class Unit(models.Model):
    name = models.CharField(max_length=200)

    def __str__(self):
        return self.name

    class Meta:
        db_table = 'unit'
        verbose_name = "Material birligi"
        verbose_name_plural = "Material birliglari"


class MaterialCategory(models.Model):
    """Material kategoriyasi. `parent` — ichki kategoriya uchun (daraxt, ko'pi bilan MAX_DEPTH daraja)."""
    MAX_DEPTH = 3

    organization = models.ForeignKey(Organization, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    # PROTECT: ichki kategoriyasi bor kategoriyani o'chirib bo'lmaydi (materiallar kategoriyasiz qolib ketmasin)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    name = models.CharField(max_length=200)

    def __str__(self):
        return f"{self.parent.name} / {self.name}" if self.parent_id else self.name

    def _ancestor_ids(self):
        """Ota, bobo, ... (yaqinidan uzog'iga)."""
        chain, cur = [], self.parent
        while cur is not None and cur.pk not in chain and len(chain) <= self.MAX_DEPTH + 1:
            chain.append(cur.pk)
            cur = cur.parent
        return chain

    def _height_below(self):
        """Shu kategoriya ostidagi darajalar soni (bolasi yo'q — 0)."""
        height, frontier = 0, {self.pk} if self.pk else set()
        while frontier:
            frontier = set(MaterialCategory.objects.filter(parent_id__in=frontier).values_list("id", flat=True))
            if frontier:
                height += 1
            if height > self.MAX_DEPTH:
                break
        return height

    def clean(self):
        from django.core.exceptions import ValidationError
        if not self.parent_id:
            return
        chain = self._ancestor_ids()
        if self.pk and (self.pk == self.parent_id or self.pk in chain):
            raise ValidationError({"parent": "Kategoriya o'zining ichki kategoriyasi ichiga o'tmaydi"})
        if len(chain) + 1 + self._height_below() > self.MAX_DEPTH:
            raise ValidationError({"parent": f"Ichma-ich kategoriyalar ko'pi bilan {self.MAX_DEPTH} daraja bo'lishi mumkin"})
        if self.organization_id != self.parent.organization_id:
            raise ValidationError({"parent": "Ota kategoriya shu tashkilotniki bo'lishi kerak"})

    @staticmethod
    def subtree_ids(ids):
        """Berilgan kategoriyalar va ularning barcha ichki (avlod) kategoriyalari."""
        result = set(ids)
        frontier = set(ids)
        while frontier:
            frontier = set(MaterialCategory.objects.filter(parent_id__in=frontier).values_list("id", flat=True)) - result
            result |= frontier
        return result

    @staticmethod
    def allowed_ids(employee):
        """Xodimga ruxsat etilgan kategoriyalar: belgilanganlar + ularning barcha ichki kategoriyalari (ota berilsa, bolalari ham)."""
        direct = set(
            MaterialEmployee.category.through.objects.filter(materialemployee__employee=employee)
            .values_list("materialcategory_id", flat=True)
        )
        return MaterialCategory.subtree_ids(direct) if direct else direct

    @staticmethod
    def tree_for(employee):
        """
        "Katalog" menyusi: xodimga ruxsat etilgan kategoriyalar daraxti (ichma-ich).
        [{"id", "name", "selectable", "children": [...]}]; ota o'zi ruxsat etilmagan bo'lsa ham (faqat ichkisi
        berilgan) sarlavha sifatida chiqadi, lekin `selectable` False.
        """
        allowed = MaterialCategory.allowed_ids(employee)
        if not allowed:
            return []
        by_id = {c.id: c for c in MaterialCategory.objects.order_by("name", "id")}
        visible = set()
        for cid in allowed:
            cur = by_id.get(cid)
            while cur is not None and cur.id not in visible:
                visible.add(cur.id)
                cur = by_id.get(cur.parent_id)
        kids = {}
        for c in by_id.values():
            if c.id in visible and c.parent_id in by_id:
                kids.setdefault(c.parent_id, []).append(c)

        def node(c):
            return {"id": c.id, "name": c.name, "selectable": c.id in allowed, "children": [node(k) for k in kids.get(c.id, [])]}

        return [node(c) for c in by_id.values() if c.id in visible and c.parent_id not in by_id]

    class Meta:
        db_table = 'materialcategory'
        verbose_name = "Material kategoriyasi"
        verbose_name_plural = "Material kategoriyalari"


class Material(models.Model):
    category = models.ForeignKey(MaterialCategory, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    organization = models.ForeignKey(Organization, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, null=True, blank=True, db_index=True)
    unit = models.ForeignKey(Unit, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    name = models.CharField(max_length=300)
    number = models.PositiveIntegerField(default=1)
    code = models.CharField(max_length=20, null=True, blank=True)
    price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    year = models.CharField(max_length=50, null=True, blank=True)
    is_active = models.BooleanField(default=True)
    image = models.ImageField(upload_to='material/', null=True, blank=True)
    date_creat = models.DateTimeField(auto_now_add=True)
    date_edit = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    class Meta:
        db_table = 'material'
        verbose_name = "Material"
        verbose_name_plural = "Materiallar"
        permissions = [
            ("all_material_employee", "Barcha xodimlarni ko'rish"),
            ("material_service", "Material sarflash"),
        ]


class MaterialEmployee(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    category = models.ManyToManyField(MaterialCategory, blank=True)

    def __str__(self):
        return f"{self.employee}"

    class Meta:
        db_table = 'materialemployee'
        verbose_name = "Material Category Employee"
        verbose_name_plural = "Material Category Employee"


class Goal(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    name = models.CharField(max_length=200)

    def __str__(self):
        return self.name

    class Meta:
        db_table = 'goal'
        verbose_name = "Ariza kategoriyasi"
        verbose_name_plural = "Ariza kategoriyalari"


class Order(models.Model):
    goal = models.ForeignKey(Goal, on_delete=models.PROTECT, null=True, blank=True, db_index=True)

    sender = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='order_sender', null=True, blank=True, db_index=True)
    message_sender = models.TextField(null=True, blank=True)
    technics = models.ForeignKey(Technics, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    rating = models.PositiveIntegerField(null=True, blank=True)

    receiver = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='order_receiver', null=True, blank=True, db_index=True)
    message_receiver = models.TextField(null=True, blank=True)

    user = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='order_user', null=True, blank=True, db_index=True)
    message_user = models.TextField(null=True, blank=True)

    status = models.CharField(max_length=20, choices=[
        ('viewed', 'Yangi'),
        ('process', 'Jarayonda'),
        ('finished', 'Tayyorlandi'),
        ('approved', 'Tasdiqlandi'),
        ('accepted', 'Qabul qilindi'),
        ('canceled', 'Bekor qilindi'),
        ('rejected', 'Rad etildi'),
    ], default='viewed', db_index=True)
    receiver_seen = models.BooleanField(default=False)
    sender_seen = models.BooleanField(default=False)
    user_seen = models.BooleanField(default=False)

    # "Surat" (snapshot): ariza yaratilgan paytdagi yuboruvchining joyi va qabul qilingan paytdagi bajaruvchining hududi.
    # Xodim keyin boshqa tashkilotga/hududga ko'chsa yoki ketsa ham hisobotlar (Akt, Svod, Reestr) o'zgarmaydi.
    sender_organization = models.ForeignKey(Organization, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', db_index=True, editable=False)
    sender_region = models.ForeignKey(Region, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', db_index=True, editable=False)
    sender_department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', db_index=True, editable=False)
    receiver_region = models.ForeignKey(Region, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', db_index=True, editable=False)
    # Yuboruvchining o'sha paytdagi boshqarmasi, bo'limi, lavozimi va bajaruvchining lavozimi (yuqoridagi surat bilan birga)
    sender_directorate = models.ForeignKey(Directorate, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', editable=False)
    sender_division = models.ForeignKey(Division, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', editable=False)
    sender_rank = models.ForeignKey(Rank, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', editable=False)
    receiver_rank = models.ForeignKey(Rank, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', editable=False)

    date_creat = models.DateTimeField(auto_now_add=True)
    date_edit = models.DateTimeField(auto_now=True)
    # Ariza qaysi qurilmadan yaratilgan (core/device.py); bo'sh — aniqlanmagan yoki bu maydondan oldingi yozuv
    device_type = models.CharField("Qurilma", max_length=10, choices=DEVICE_CHOICES, blank=True, default="", db_index=True, editable=False)

    date_process = models.DateTimeField(null=True, blank=True)
    date_finished = models.DateTimeField(null=True, blank=True)
    date_approved = models.DateTimeField(null=True, blank=True)
    date_accepted = models.DateTimeField(null=True, blank=True)
    date_canceled = models.DateTimeField(null=True, blank=True)
    date_rejected = models.DateTimeField(null=True, blank=True)

    def save(self, *args, **kwargs):
        update_fields = kwargs.get("update_fields", None)

        if not self.pk and not self.device_type:
            self.device_type = current_device()[0]

        now = timezone.now()

        status_date_map = {
            "process": "date_process",
            "finished": "date_finished",
            "approved": "date_approved",
            "accepted": "date_accepted",
            "canceled": "date_canceled",
            "rejected": "date_rejected",
        }

        old = Order.objects.filter(pk=self.pk).values("status", "receiver_id").first() if self.pk else None

        date_field = status_date_map.get(self.status)
        if date_field:
            # Sana faqat holat HAQIQATAN o'zgarganda (yoki hali bo'sh bo'lsa) yoziladi. Aks holda yakunlangan arizani
            # qayta saqlash (masalan material qo'shish) sanani siljitib, arizani boshqa oy hisobotiga o'tkazib yuborardi.
            changed = True
            if old is not None:
                changed = old["status"] != self.status or getattr(self, date_field) is None
            if changed:
                setattr(self, date_field, now)
                if update_fields is not None and date_field not in update_fields:
                    update_fields.append(date_field)

        # Surat: yuboruvchi joyi yaratilganda, bajaruvchi hududi qabul qilinganda bir marta yoziladi.
        # Eski (surati to'liq bo'lmagan) arizani qayta saqlaganda bo'sh joylar xodimning HOZIRGI ma'lumoti bilan
        # to'ldirilmaydi: u boshqa joyga ko'chgan bo'lishi mumkin.
        snapshot = []
        if self.sender_id and not self.has_sender_snapshot:
            sender = self.sender
            self.sender_organization_id = sender.organization_id
            self.sender_region_id = sender.region_id
            self.sender_department_id = sender.department_id
            self.sender_directorate_id = sender.directorate_id
            self.sender_division_id = sender.division_id
            self.sender_rank_id = sender.rank_id
            snapshot += ["sender_organization", "sender_region", "sender_department",
                         "sender_directorate", "sender_division", "sender_rank"]
        receiver_changed = old is not None and old["receiver_id"] != self.receiver_id
        if self.receiver_id and not self.receiver_region_id:
            self.receiver_region_id = self.receiver.region_id
            self.receiver_rank_id = self.receiver.rank_id
            snapshot += ["receiver_region", "receiver_rank"]
        elif self.receiver_id and receiver_changed:
            # Boshqa bajaruvchiga o'tkazildi: lavozim yangi bajaruvchiniki
            self.receiver_rank_id = self.receiver.rank_id
            snapshot.append("receiver_rank")
        if snapshot and update_fields:
            update_fields.extend(f for f in snapshot if f not in update_fields)

        super().save(*args, **kwargs)

    # ── Ariza paytidagi ma'lumot: surat bo'lsa — surat (bo'sh joyi ham bo'sh qoladi, xodim ko'chgan bo'lishi
    # mumkin), surat umuman bo'lmasa (juda eski yozuv) — xodimning hozirgi ma'lumoti ──
    @property
    def has_sender_snapshot(self):
        return bool(self.sender_organization_id or self.sender_region_id or self.sender_department_id)

    def _sender_at(self, field):
        if self.has_sender_snapshot:
            return getattr(self, f"sender_{field}")
        return getattr(self.sender, field) if self.sender_id else None

    @property
    def sender_organization_at(self):
        return self._sender_at("organization")

    @property
    def sender_department_at(self):
        return self._sender_at("department")

    @property
    def sender_directorate_at(self):
        return self._sender_at("directorate")

    @property
    def sender_division_at(self):
        return self._sender_at("division")

    @property
    def sender_rank_at(self):
        return self._sender_at("rank")

    @property
    def receiver_rank_at(self):
        if self.receiver_region_id:
            return self.receiver_rank
        return self.receiver.rank if self.receiver_id else None

    @property
    def materials_all(self):
        """
        Arizaga biriktirilgan materiallar. Ro'yxat sahifalarida `prefetch_related("materials")` qilingan bo'lsa,
        oldindan yuklangan natija ishlatiladi (har ariza uchun alohida so'rov yuborilmaydi: N+1 ga qarshi).
        """
        if "materials" in getattr(self, "_prefetched_objects_cache", {}):
            return self.materials.all()
        return self.materials.select_related('material').all()

    def __str__(self):
        return f" # {self.id}"

    class Meta:
        db_table = 'order'
        verbose_name = "Ariza"
        verbose_name_plural = "Arizalar"
        permissions = [
            ("confirm_order", "Arizani tasdiqlash"),
        ]


def order_sender_rank_name(prefix="order__"):
    """So'rovlar uchun Order.sender_rank_at.name ning SQL ifodasi (`prefix` — Order gacha bo'lgan yo'l)."""
    p = prefix
    has_snapshot = (models.Q(**{f"{p}sender_organization__isnull": False}) | models.Q(**{f"{p}sender_region__isnull": False})
                    | models.Q(**{f"{p}sender_department__isnull": False}))
    return models.Case(models.When(has_snapshot, then=models.F(f"{p}sender_rank__name")),
                       default=models.F(f"{p}sender__rank__name"), output_field=models.CharField())


def order_receiver_rank_name(prefix="order__"):
    """So'rovlar uchun Order.receiver_rank_at.name ning SQL ifodasi."""
    p = prefix
    return models.Case(models.When(models.Q(**{f"{p}receiver_region__isnull": False}), then=models.F(f"{p}receiver_rank__name")),
                       default=models.F(f"{p}receiver__rank__name"), output_field=models.CharField())


class SnapshotQuerySet(models.QuerySet):
    """bulk_create save() ni chaqirmaydi — "surat" (narx, nom, birlik, kod) shu yerda ham to'ldiriladi."""

    def bulk_create(self, objs, *args, **kwargs):
        objs = list(objs)
        for obj in objs:
            obj.fill_snapshot()
        return super().bulk_create(objs, *args, **kwargs)


class MaterialSnapshotMixin:
    """
    Material ma'lumotining O'SHA PAYTDAGI surati. Material narxi/nomi/birligi keyin o'zgarsa ham, o'tgan
    hisobotlar (Svod, Reestr, Akt, Sarf) o'zgarmaydi. `material` o'zgarmaydi, faqat qiymatlar nusxalanadi.
    """
    SNAPSHOT_FIELDS = ["price", "unit_name", "material_name", "material_code"]

    def fill_snapshot(self, force=False):
        material = self.material if self.material_id else None
        if material is None:
            return []
        changed = []
        if force or self.price is None:
            self.price = material.price if material.price is not None else 0
            changed.append("price")
        if force or not self.unit_name:
            self.unit_name = (material.unit.name if material.unit_id else "") or ""
            changed.append("unit_name")
        if force or not self.material_name:
            self.material_name = material.name or ""
            changed.append("material_name")
        if force or not self.material_code:
            self.material_code = material.code or ""
            changed.append("material_code")
        return changed

    @property
    def unit_price(self):
        """O'sha paytdagi narx (surat bo'lmasa — materialning hozirgi narxi)."""
        if self.price is not None:
            return self.price
        return (self.material.price if self.material_id and self.material.price is not None else 0)

    @property
    def display_name(self):
        return self.material_name or (self.material.name if self.material_id else "")

    @property
    def display_unit(self):
        if self.unit_name:
            return self.unit_name
        return self.material.unit.name if self.material_id and self.material.unit_id else ""

    @property
    def display_code(self):
        return self.material_code or (self.material.code if self.material_id and self.material.code else "")


class OrderMaterial(MaterialSnapshotMixin, models.Model):
    objects = SnapshotQuerySet.as_manager()

    order = models.ForeignKey(Order, on_delete=models.CASCADE, null=True, blank=True, related_name="materials", db_index=True)
    user = models.ForeignKey(Employee, on_delete=models.SET_NULL, related_name='ordermaterial_user', null=True, blank=True, db_index=True)
    material = models.ForeignKey(Material, on_delete=models.PROTECT, null=True, blank=True, db_index=True)
    number = models.PositiveIntegerField(default=1)
    given = models.PositiveIntegerField(null=True, blank=True)

    # Material "surati" (berilgan paytdagi narx, birlik, nom, kod) — keyin o'zgarmaydi
    price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, editable=False)
    unit_name = models.CharField(max_length=200, blank=True, default="", editable=False)
    material_name = models.CharField(max_length=300, blank=True, default="", editable=False)
    material_code = models.CharField(max_length=20, blank=True, default="", editable=False)

    def save(self, *args, **kwargs):
        filled = self.fill_snapshot() if not self.pk else []
        update_fields = kwargs.get("update_fields")
        if filled and update_fields is not None:
            kwargs["update_fields"] = list(update_fields) + [f for f in filled if f not in update_fields]
        super().save(*args, **kwargs)

    @property
    def given_summa(self):
        qty = self.given if self.given is not None else self.number
        return qty * self.unit_price

    def __str__(self):
        return f"{self.order} → {self.material} x {self.number}"

    class Meta:
        db_table = 'ordermaterial'
        verbose_name = "Ariza materiali"
        verbose_name_plural = "Arizalar materiallari"


class OrderGoal(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    goal = models.ManyToManyField(Goal, blank=True)

    def __str__(self):
        return f"{self.employee}"

    class Meta:
        db_table = 'OrderGoal'
        verbose_name = "xodimlar ariza kategoriyasi"
        verbose_name_plural = "xodimlar ariza kategoriyasi"


class MaterialUser(models.Model):
    sender = models.ForeignKey(Employee, on_delete=models.SET_NULL, related_name='sender', null=True, blank=True, db_index=True)
    receiver = models.ManyToManyField(Employee, blank=True)

    def __str__(self):
        return f"{self.sender}"

    class Meta:
        db_table = 'materialuser'
        verbose_name = "Material user"
        verbose_name_plural = "Material userlar"



class Deed(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.SET_NULL,null=True,blank=True,db_index=True)

    sender = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='deed_sender', null=True, blank=True ,db_index=True)
    message_sender = models.TextField(null=True, blank=True)
    status_sender = models.CharField(max_length=20, choices=[
        ('viewed', 'Kutulmoqda'),
        ('approved', 'Tasdiqlandi'),
        ('rejected', 'Rad etildi'),
    ], default='viewed', db_index=True)
    date_sender = models.DateTimeField(null=True, blank=True)

    receiver = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='deed_receiver', null=True, blank=True, db_index=True)
    message_receiver = models.TextField(null=True, blank=True)
    status_receiver = models.CharField(max_length=20, choices=[
        ('viewed', 'Kutulmoqda'),
        ('approved', 'Tasdiqlandi'),
        ('rejected', 'Rad etildi'),
    ], default='viewed', db_index=True)
    date_receiver = models.DateTimeField(null=True, blank=True)

    # Imzolovchi qaysi usulda tasdiqlagan (PDF dagi yozuv uchun). Bo'sh — bu maydondan oldingi imzolar (E-IMZO).
    SIGN_METHODS = [('eri', 'ERI'), ('faceid', 'Face ID')]
    sign_method_sender = models.CharField(max_length=10, choices=SIGN_METHODS, blank=True, default="", editable=False)
    sign_method_receiver = models.CharField(max_length=10, choices=SIGN_METHODS, blank=True, default="", editable=False)

    # Yaratuvchi belgilasa, imzolovchi (sender/receiver) ham kelishuvchi qo'sha oladi
    sender_can_add_consent = models.BooleanField(default=False)
    receiver_can_add_consent = models.BooleanField(default=False)

    # EDO kabi: kelishuvchilari bor dalolatnoma/svod/reestr/sarf material avval faqat kelishuvchilarga boradi.
    # Yaratuvchi har bir imzolovchiga (sender, receiver) alohida "Imzolashga yuborish" ni bosmaguncha o'sha imzolovchi
    # hujjatni ko'rmaydi va imzolay olmaydi (main/deed_flow.py). Eski hujjatlar va kelishuvchisiz hujjatlar — True.
    sender_sent = models.BooleanField(default=True, db_index=True)
    date_sender_sent = models.DateTimeField(null=True, blank=True)
    receiver_sent = models.BooleanField(default=True, db_index=True)
    date_receiver_sent = models.DateTimeField(null=True, blank=True)

    user = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='deed_user', null=True, blank=True, db_index=True)
    user_edit = models.BooleanField(default=True)
    message_user = models.TextField(null=True, blank=True)
    body = models.TextField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=[
        ('document', 'Dalolatnoma'),
        ('svod', 'Yakuniy hisobot'),
        ('reestr', 'Reestr'),
        ('act', 'Akt'),
        ('petition', 'Talabnoma'),
        ('service', 'Sarf material'),
    ], default='act', db_index=True)

    file = models.FileField(upload_to=deed_path, validators=[validate_file_extension])
    code = models.CharField(max_length=10, null=True, blank=True, unique=True, db_index=True)
    orders = models.ManyToManyField(Order, related_name='deeds', blank=True)

    date_creat = models.DateTimeField(auto_now_add=True)
    date_edit = models.DateTimeField(auto_now=True)
    # Hujjat qaysi qurilmadan yaratilgan (core/device.py); bo'sh — aniqlanmagan yoki bu maydondan oldingi yozuv
    device_type = models.CharField("Qurilma", max_length=10, choices=DEVICE_CHOICES, blank=True, default="", db_index=True, editable=False)

    # "Surat": hujjat yaratilgan paytdagi hudud (yaratuvchi, bo'lmasa imzolovchi hududi). Xodim keyin ko'chsa ham
    # hujjatlar qidiruvidagi hudud filtri o'zgarmaydi. (Tashkilot `organization` maydonida allaqachon saqlanadi.)
    user_region = models.ForeignKey(Region, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', db_index=True, editable=False)
    # "Surat": imzolovchi va tashkilot vakilining hujjatga biriktirilgan paytdagi tashkiloti va lavozimi.
    # Xodim keyin boshqa tashkilotga ko'chsa ham hujjat va hujjatlar qidiruvi eski tashkilot bo'yicha qoladi.
    sender_organization = models.ForeignKey(Organization, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', db_index=True, editable=False)
    sender_rank = models.ForeignKey(Rank, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', editable=False)
    receiver_organization = models.ForeignKey(Organization, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', db_index=True, editable=False)
    receiver_rank = models.ForeignKey(Rank, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', editable=False)

    def generate_code(self):
        chars = string.ascii_uppercase + string.digits
        return ''.join(secrets.choice(chars) for _ in range(10))     # QR kod orqali ochiladigan manzil: taxmin qilib bo'lmasligi kerak

    def save(self, *args, **kwargs):
        old = Deed.objects.filter(pk=self.pk).only("file", "sender_id", "receiver_id").first() if self.pk else None
        if old and self.file and old.file and old.file != self.file:
            old.file.delete(save=False)

        # Imzolovchi/vakil yangi biriktirilganda yoki almashtirilganda uning hozirgi tashkiloti va lavozimi yoziladi
        update_fields = kwargs.get("update_fields")
        filled = []
        for role in ("sender", "receiver"):
            if update_fields is not None and role not in update_fields:
                continue
            emp_id = getattr(self, f"{role}_id")
            if old is not None and getattr(old, f"{role}_id") == emp_id:
                continue
            if old is None and getattr(self, f"{role}_organization_id"):
                continue    # yaratuvchi suratni o'zi bergan (masalan arizadagi surat)
            emp = getattr(self, role) if emp_id else None
            setattr(self, f"{role}_organization_id", emp.organization_id if emp else None)
            setattr(self, f"{role}_rank_id", emp.rank_id if emp else None)
            filled += [f"{role}_organization", f"{role}_rank"]
        if filled and update_fields is not None:
            kwargs["update_fields"] = list(update_fields) + [f for f in filled if f not in update_fields]

        if not self.code:
            while True:
                new_code = self.generate_code()
                if not Deed.objects.filter(code=new_code).exists():
                    self.code = new_code
                    break

        if not self.pk and not self.device_type:
            self.device_type = current_device()[0]

        if not self.pk and not self.user_region_id:
            creator = self.user or self.sender
            if creator is not None:
                self.user_region_id = creator.region_id

        super().save(*args, **kwargs)

    @property
    def sent_to_sign(self):
        """Barcha imzolovchilarga yuborilganmi."""
        return self.sender_sent and (not self.receiver_id or self.receiver_sent)

    # Hujjat paytidagi tashkilot/lavozim: surat bo'lsa — surat, bo'lmasa (eski, aniqlab bo'lmagan yozuv) — hozirgisi
    def _party_at(self, role, field):
        if getattr(self, f"{role}_organization_id"):
            return getattr(self, f"{role}_{field}")
        emp = getattr(self, role) if getattr(self, f"{role}_id") else None
        return getattr(emp, field) if emp else None

    @property
    def sender_organization_at(self):
        return self._party_at("sender", "organization")

    @property
    def sender_rank_at(self):
        return self._party_at("sender", "rank")

    @property
    def receiver_organization_at(self):
        return self._party_at("receiver", "organization")

    @property
    def receiver_rank_at(self):
        return self._party_at("receiver", "rank")

    def __str__(self):
        return f"Dalolatnoma {self.code}"

    class Meta:
        db_table = 'deed'
        verbose_name = "Xujat"
        verbose_name_plural = "Xujatlar"


class DeedFiles(models.Model):
    deed = models.ForeignKey(Deed, on_delete=models.CASCADE, null=True,blank=True,db_index=True)
    file = models.FileField(upload_to=deed_path, validators=[validate_attachment_extension])
    date_creat = models.DateTimeField(auto_now_add=True)
    date_edit = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'deedfiles'
        verbose_name = "Xujat ilovasi"
        verbose_name_plural = "Xujatlar ilovasi"


def fill_consent_snapshots(consents):
    """Kelishuvchining qo'shilgan paytdagi tashkiloti va lavozimi (bitta so'rov bilan)."""
    need = [c for c in consents if c.employee_id and not c.organization_id and not c.rank_id]
    if not need:
        return
    data = {
        pk: (org_id, rank_id)
        for pk, org_id, rank_id in Employee.objects.filter(id__in={c.employee_id for c in need})
        .values_list("id", "organization_id", "rank_id")
    }
    for c in need:
        c.organization_id, c.rank_id = data.get(c.employee_id, (None, None))


class DeedConsentQuerySet(models.QuerySet):
    """bulk_create save() ni chaqirmaydi — kelishuvchi surati shu yerda ham to'ldiriladi."""

    def bulk_create(self, objs, *args, **kwargs):
        objs = list(objs)
        fill_consent_snapshots(objs)
        return super().bulk_create(objs, *args, **kwargs)


class DeedConsent(models.Model):
    objects = DeedConsentQuerySet.as_manager()

    deed = models.ForeignKey(Deed, on_delete=models.CASCADE, db_index=True)
    employee = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    message = models.TextField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=[
        ('viewed', 'Kutilmoqda'),
        ('approved', 'Tasdiqlandi'),
        ('rejected', 'Rad etildi'),
    ], default='viewed', db_index=True)
    # Kim qo'shgan (holat oynasidagi "Kelishuvchi qo'shish"): o'zi qo'shgan, hali javob bermagan kelishuvchini o'chira oladi.
    # Bo'sh — hujjat yaratilganda yoki tahrirlanganda yaratuvchi qo'shgan (yaratuvchi esa hammasini o'chira oladi).
    added_by = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    # "Surat": kelishuvchining qo'shilgan paytdagi tashkiloti va lavozimi (keyin ko'chsa ham hujjatda eskisi qoladi)
    organization = models.ForeignKey(Organization, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', db_index=True, editable=False)
    rank = models.ForeignKey(Rank, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', editable=False)
    date_creat = models.DateTimeField(auto_now_add=True)
    date_edit = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if not self.pk:
            fill_consent_snapshots([self])
        super().save(*args, **kwargs)

    @property
    def organization_at(self):
        if self.organization_id:
            return self.organization
        return self.employee.organization if self.employee_id else None

    @property
    def rank_at(self):
        if self.organization_id:
            return self.rank
        return self.employee.rank if self.employee_id else None

    def __str__(self):
        return f"Kelishuvchi #{self.id} → {self.employee}"

    class Meta:
        db_table = 'deedconsent'
        verbose_name = "Xujat kelishuvchisi"
        verbose_name_plural = "Xujat kelishuvchilari"


class Liable(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True, db_index=True)
    categorys = models.ManyToManyField(Category, blank=True)
    contracts = models.ManyToManyField(Contract, blank=True)

    def __str__(self):
        return f"{self.employee}"

    class Meta:
        db_table = 'Liable'
        verbose_name = "xodimlar kategoriyasi"
        verbose_name_plural = "xodimlar kategoriyasi"


class MaterialMovement(MaterialSnapshotMixin, models.Model):
    objects = SnapshotQuerySet.as_manager()

    STATUS_CHOICES = [
        ('created', "Qo'shildi"),
        ('edited', 'Taxrirlandi'),
        ('deleted', "O'chirildi"),
        ('assigned', 'Biriktirildi'),
        ('order', "Ariza orqali berildi"),
        ('service', "Xizmat ko‘rsatildi"),
    ]
    user = models.ForeignKey(Employee, on_delete=models.PROTECT, null=True, blank=True, db_index=True, related_name='movement_created')
    material = models.ForeignKey(Material, on_delete=models.PROTECT, null=True, blank=True, db_index=True)
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, null=True, blank=True, db_index=True, related_name='movement_received')
    income = models.PositiveIntegerField(null=True, blank=True)
    outcome = models.PositiveIntegerField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='created', db_index=True)
    body = models.TextField(null=True, blank=True)
    date_creat = models.DateTimeField(auto_now_add=True)

    # "Surat": harakat yozilgan paytdagi material qiymatlari va javobgar (user) ning tashkiloti/hududi.
    # Javobgar keyin ko'chsa ham sarf hisobotlari o'zgarmaydi.
    price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, editable=False)
    unit_name = models.CharField(max_length=200, blank=True, default="", editable=False)
    material_name = models.CharField(max_length=300, blank=True, default="", editable=False)
    material_code = models.CharField(max_length=20, blank=True, default="", editable=False)
    user_organization = models.ForeignKey(Organization, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', editable=False)
    user_region = models.ForeignKey(Region, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', db_index=True, editable=False)

    def fill_snapshot(self, force=False):
        changed = super().fill_snapshot(force)
        if self.user_id and (force or not (self.user_organization_id or self.user_region_id)):
            user = self.user
            self.user_organization_id = user.organization_id
            self.user_region_id = user.region_id
            changed += ["user_organization", "user_region"]
        return changed

    def save(self, *args, **kwargs):
        filled = self.fill_snapshot() if not self.pk else []
        update_fields = kwargs.get("update_fields")
        if filled and update_fields is not None:
            kwargs["update_fields"] = list(update_fields) + [f for f in filled if f not in update_fields]
        super().save(*args, **kwargs)

    @property
    def status_label(self):
        """Foydalanuvchiga ko'rinadigan holat: ariza bo'yicha kirim — material omborga qaytgani ("berildi" emas)."""
        if self.status == "order" and self.income:
            return "Omborga qaytarildi"
        return self.get_status_display()

    def __str__(self):
        return f"{self.status_label} | {self.material} | {self.employee}"

    class Meta:
        db_table = 'material_movement'
        verbose_name = "Material harakati"
        verbose_name_plural = "Material harakatlari"
        ordering = ['-date_creat']


class FaceIDSession(models.Model):
    """Hujjatni FaceID bilan tasdiqlash sessiyasi. Yuz rasmi saqlanmaydi, faqat natija (o'xshashlik, tirikligi)."""
    STATUS_CHOICES = [
        ('pending', 'Kutilmoqda'),
        ('processing', 'Ishlanmoqda'),
        ('approved', 'Tasdiqlandi'),
        ('failed', "O'tmadi"),
        ('expired', "Muddati tugadi"),
    ]

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='faceid_sessions', db_index=True)
    deed = models.ForeignKey(Deed, on_delete=models.CASCADE, related_name='faceid_sessions', db_index=True)
    role = models.CharField(max_length=10, choices=[('sender', 'Imzolovchi'), ('receiver', 'Qabul qiluvchi')])
    message = models.TextField(blank=True, default='')
    session_id = models.CharField(max_length=64, unique=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default='pending', db_index=True)
    failure_reason = models.CharField(max_length=50, blank=True, default='')
    similarity = models.FloatField(null=True, blank=True)
    liveness_score = models.FloatField(null=True, blank=True)
    expires_at = models.DateTimeField()
    date_creat = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"FaceID {self.session_id[:8]} | {self.employee} | {self.get_status_display()}"

    class Meta:
        db_table = 'faceid_session'
        verbose_name = "FaceID sessiyasi"
        verbose_name_plural = "FaceID sessiyalari"
        ordering = ['-date_creat']
