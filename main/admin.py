import os

from django import forms
from django.contrib import admin
from django.contrib.admin.widgets import AutocompleteSelect
from django.contrib.messages import constants as message_levels
from .models import *
from django.utils.html import format_html
from import_export import resources, fields
from import_export.admin import ExportMixin
# =========================
# Inlines
# =========================


class OrderMaterialInline(admin.TabularInline):
    model = OrderMaterial
    extra = 1
    # Arizadan material o'chirilganda ombor qoldig'i QAYTMAYDI (ataylab: admin tuzatish uchun, qoldiq va jurnalga tegmaydi)
    readonly_fields = ("price", "unit_name", "material_name", "material_code")
    # oddiy <select> hamma material va xodimni har qatorda yuklardi
    autocomplete_fields = ("material", "user")


class DeedConsentInline(admin.TabularInline):
    model = DeedConsent
    extra = 1
    autocomplete_fields = ("employee", "added_by")     # hamma xodimni har qatorda yuklamaslik uchun


class DeedFilesInline(admin.TabularInline):
    model = DeedFiles
    extra = 1
    readonly_fields = ("date_creat",)


class NoDeleteAdminMixin:
    """
    Tarixiy ma'lumot (tashkilot, hudud, bo'lim, maqsad) admin panelda faqat SUPERADMIN o'chiradi.
    Bog'lanishlar SET_NULL: o'chirilsa arizalar, xodimlar... o'chmaydi, lekin tashkiloti/hududi bo'sh qoladi.
    Maqsad (Goal) PROTECT: arizasi bor maqsadni Django o'zi o'chirtirmaydi.
    """

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


# =========================
# Simple models
# =========================

@admin.register(Organization)
class OrganizationAdmin(NoDeleteAdminMixin, admin.ModelAdmin):
    list_display = ("id", "inn", "name", "contract")
    search_fields = ("inn", "name", "contract")
    filter_horizontal = ("linked",)


@admin.register(Department)
class DepartmentAdmin(NoDeleteAdminMixin, admin.ModelAdmin):
    list_display = ("id", "code", "inn", "region", "name", "organization")
    list_filter = ("organization", "region")
    search_fields = ("name", "code", "inn", "organization__name")
    autocomplete_fields = ("organization",)


@admin.register(Directorate)
class DirectorateAdmin(admin.ModelAdmin):
    list_display = ("id", "code", "organization_name", "region_name", "department", "name")
    list_select_related = ("department__organization", "department__region")
    list_filter = ("department__organization", "department__region")        # "department" filtri hamma bo'limni yuklardi
    search_fields = ("name", "code", "department__name", "department__organization__name", "department__region__name")
    autocomplete_fields = ("department",)

    @admin.display(description="Tashkilot", ordering="department__organization__name")
    def organization_name(self, obj):
        return obj.department.organization if obj.department_id else None

    @admin.display(description="Hudud", ordering="department__region__name")
    def region_name(self, obj):
        return obj.department.region if obj.department_id else None


@admin.register(Division)
class DivisionAdmin(admin.ModelAdmin):
    list_display = ("id", "code", "organization_name", "region_name", "department_name", "directorate", "name")
    list_select_related = ("directorate__department__organization", "directorate__department__region")
    list_filter = ("directorate__department__organization", "directorate__department__region")    # "directorate" filtri hamma boshqarmani yuklardi
    search_fields = ("name", "code", "directorate__name", "directorate__department__name",
                     "directorate__department__organization__name", "directorate__department__region__name")
    autocomplete_fields = ("directorate",)

    @admin.display(description="Departament", ordering="directorate__department__name")
    def department_name(self, obj):
        return obj.directorate.department if obj.directorate_id else None

    @admin.display(description="Tashkilot", ordering="directorate__department__organization__name")
    def organization_name(self, obj):
        department = self.department_name(obj)
        return department.organization if department else None

    @admin.display(description="Hudud", ordering="directorate__department__region__name")
    def region_name(self, obj):
        department = self.department_name(obj)
        return department.region if department else None


class RankCodeInline(admin.TabularInline):
    model = RankCode
    extra = 0


@admin.register(Rank)
class RankAdmin(admin.ModelAdmin):
    list_display = ("id", "code", "name")
    search_fields = ("name", "code", "codes__code")
    inlines = [RankCodeInline]


@admin.register(Region)
class RegionAdmin(NoDeleteAdminMixin, admin.ModelAdmin):
    list_display = ("id", "name")
    search_fields = ("name",)


@admin.register(Group)
class GroupAdmin(admin.ModelAdmin):
    list_display = ("id", "name")
    search_fields = ("name",)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "group", "contracts_list")
    list_filter = ("group",)
    search_fields = ("name", "group__name", "contracts__name")

    @admin.display(description="Shartnomalar")
    def contracts_list(self, obj):
        return ", ".join(c.name or str(c.id) for c in obj.contracts.all()) or "-"

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("group").prefetch_related("contracts")


@admin.register(Unit)
class UnitAdmin(admin.ModelAdmin):
    list_display = ("id", "name")
    search_fields = ("name",)


@admin.register(Goal)
class GoalAdmin(NoDeleteAdminMixin, admin.ModelAdmin):
    list_display = ("id", "name")
    search_fields = ("name",)
    autocomplete_fields = ("organization",)


@admin.register(StructureCategory)
class StructureCategoryAdmin(admin.ModelAdmin):
    list_display = ("id", "name")
    search_fields = ("name",)


@admin.register(Contract)
class ContractAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "unit", "price", "categories_list")
    search_fields = ("name", "unit", "categories__name")
    list_filter = ("unit",)
    filter_horizontal = ("categories",)

    @admin.display(description="Kategoriyalar")
    def categories_list(self, obj):
        return ", ".join(c.name for c in obj.categories.all()) or "-"

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("categories")


# =========================
# Employee
# =========================

class EmployeeResource(resources.ModelResource):
    last_name = fields.Field(attribute='last_name', column_name='Familya')
    first_name = fields.Field(attribute='first_name', column_name='Ism')
    father_name = fields.Field(attribute='father_name', column_name="Sharif")

    organization = fields.Field(column_name="Tashkilot")
    department = fields.Field(column_name="Bo'lim")
    directorate = fields.Field(column_name="Boshqarma")
    division = fields.Field(column_name="Bo'linma")
    rank = fields.Field(column_name="Unvon")
    region = fields.Field(column_name="Viloyat")

    class Meta:
        model = Employee
        fields = (
            "id", "last_name", "first_name", "father_name",
            "organization", "department", "directorate",
            "division", "rank", "region", "pinfl", "date_creat"
        )
        export_order = fields

    def dehydrate_organization(self, obj):
        return str(obj.organization) if obj.organization else ""

    def dehydrate_department(self, obj):
        return str(obj.department) if obj.department else ""

    def dehydrate_directorate(self, obj):
        return str(obj.directorate) if obj.directorate else ""

    def dehydrate_division(self, obj):
        return str(obj.division) if obj.division else ""

    def dehydrate_rank(self, obj):
        return str(obj.rank) if obj.rank else ""

    def dehydrate_region(self, obj):
        return str(obj.region) if obj.region else ""


@admin.register(Employee)
class EmployeeAdmin(ExportMixin, admin.ModelAdmin):
    resource_class = EmployeeResource
    list_select_related = ("user", "organization", "department", "directorate", "division", "rank", "region")
    list_per_page = 50
    show_full_result_count = False
    list_display = (
        "id", "full_name", "user", "organization", "department",
        "directorate", "division", "rank", "region", "pinfl", "date_creat"
    )
    # bo'lim/boshqarma/bo'lim-bo'limcha filtrlari yuzlab variantni har safar yuklardi: qidiruv va tashkilot/hudud/lavozim yetarli
    list_filter = ("organization", "rank", "region", "date_creat")
    search_fields = (
        "last_name", "first_name", "father_name",
        "user__username", "phone", "pinfl"
    )
    autocomplete_fields = (
        "user", "organization", "department", "directorate",
        "division", "rank", "region"
    )

    def get_export_queryset(self, request):
        # Filtrlangan (joriy sahifadagi) natijani export uchun olish
        cl = self.get_changelist_instance(request)
        return cl.get_queryset(request)



# =========================
# Technics / Structure / Material
# =========================

@admin.register(EmployeePosition)
class EmployeePositionAdmin(admin.ModelAdmin):
    """Lavozim tarixi o'zi yoziladi; eski yoki xato davrni shu yerda tuzatish mumkin."""
    list_display = ("id", "employee", "organization_name", "department_name", "rank_name", "date_from", "date_to")
    list_select_related = ("employee", "rank")
    list_filter = ("date_from",)
    search_fields = ("employee__last_name", "employee__first_name", "employee__father_name", "rank_name", "department_name")
    autocomplete_fields = ("employee", "organization", "region", "department", "directorate", "division", "rank")


@admin.register(TechnicsHolder)
class TechnicsHolderAdmin(admin.ModelAdmin):
    list_display = ("id", "technics", "employee_name", "place_name", "assigned_by", "date_from", "date_to")
    list_select_related = ("technics", "assigned_by")
    list_filter = ("date_from",)
    search_fields = ("technics__name", "technics__inventory", "technics__serial", "employee_name")
    autocomplete_fields = ("technics", "employee", "department", "directorate", "division", "assigned_by")


@admin.register(Technics)
class TechnicsAdmin(admin.ModelAdmin):
    list_select_related = ("group", "category", "employee")
    list_per_page = 50
    show_full_result_count = False
    list_display = (
        "id", "group", "category", "employee", "status",
        "name", "inventory", "serial", "is_active", "date_creat"
    )
    list_filter = ("group", "category", "organization", "region", "status", "is_active")
    search_fields = (
        "name", "inventory", "serial", "mac", "ip", 'year',
        "employee__last_name", "employee__first_name"
    )
    autocomplete_fields = (
        "group", "category", "organization", "department",
        "directorate", "division", "employee"
    )
    readonly_fields = ("qr_code", "date_creat", "date_edit")


@admin.register(Structure)
class StructureAdmin(admin.ModelAdmin):
    list_select_related = ("technics", "category")
    list_per_page = 50
    show_full_result_count = False
    list_display = (
        "id", "technics", "category", "name", "status",
        "inventory", "serial", "price", "year", "is_active", "date_creat"
    )
    list_filter = ("organization", "region", "category", "status", "is_active")
    search_fields = (
        "name", "inventory", "serial"
    )
    autocomplete_fields = ("category", "organization", "technics")


@admin.register(MaterialCategory)
class MaterialCategoryAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "parent", "organization")
    list_select_related = ("parent__parent", "organization")
    list_filter = ("organization",)
    search_fields = ("name", "organization__name")
    autocomplete_fields = ("organization",)
    raw_id_fields = ("parent",)


class CategoryListFilter(admin.RelatedFieldListFilter):
    """Kategoriya nomi "ota / ichki" ko'rinishida: otasi har biri uchun alohida so'ralmaydi."""

    def field_choices(self, field, request, model_admin):
        return [(c.pk, str(c)) for c in MaterialCategory.objects.select_related("parent").order_by("name")]


@admin.register(Material)
class MaterialAdmin(admin.ModelAdmin):
    list_display = (
        "id", "employee", "category", "name", "unit",
        "number", "code", "price", "year", "is_active", "date_creat", "date_edit"
    )
    list_filter = ("organization", ("category", CategoryListFilter), "unit", "is_active", "date_creat")
    list_select_related = ("employee", "category__parent", "unit")
    list_per_page = 50
    show_full_result_count = False
    search_fields = (
        "name", "code",
        "employee__last_name", "employee__first_name"
    )
    autocomplete_fields = ("employee", "unit", "organization", "category")


@admin.register(MaterialUser)
class MaterialUserAdmin(admin.ModelAdmin):
    list_display = ("id", "sender", "receivers_list")
    autocomplete_fields = ("sender", "receiver")

    @admin.display(description="Qabul qiluvchilar")
    def receivers_list(self, obj):
        return ", ".join(str(e) for e in obj.receiver.all()) or "-"

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("sender").prefetch_related("receiver")


# =========================
# Order
# =========================

class SnapshotAdminMixin:
    """
    "Surat" maydonlari (modelda editable=False FK: o'sha paytdagi tashkilot, bo'lim, lavozim...) odatda o'zi yoziladi.
    Admin ularni ko'radi va kerak bo'lsa tuzatadi (masalan xodim ko'chganidan keyin aniqlab bo'lmagan eski yozuv).
    Forma maydonlari alohida e'lon qilinadi (qidiruvli ro'yxat), saqlash save_model da.
    """
    snapshot_fields = ()

    def get_exclude(self, request, obj=None):
        return tuple(super().get_exclude(request, obj) or ()) + tuple(self.snapshot_fields)

    def get_form(self, request, obj=None, **kwargs):
        model, names = self.model, self.snapshot_fields

        def __init__(form_self, *args, **kw):
            base.__init__(form_self, *args, **kw)
            if form_self.instance and form_self.instance.pk:
                for name in names:
                    form_self.fields[name].initial = getattr(form_self.instance, f"{name}_id")

        attrs = {"__init__": __init__}
        for name in names:
            field = model._meta.get_field(name)
            attrs[name] = forms.ModelChoiceField(
                field.related_model._default_manager.all(), required=False,
                label=field.verbose_name.replace("_", " ").capitalize(),
                widget=AutocompleteSelect(field, self.admin_site),
            )
        base = self.form
        kwargs["form"] = type(f"{model.__name__}SnapshotForm", (base,), attrs)
        return super().get_form(request, obj, **kwargs)

    def save_model(self, request, obj, form, change):
        for name in self.snapshot_fields:
            if name in form.cleaned_data:
                value = form.cleaned_data[name]
                setattr(obj, f"{name}_id", value.pk if value else None)
        super().save_model(request, obj, form, change)


@admin.register(Order)
class OrderAdmin(SnapshotAdminMixin, admin.ModelAdmin):
    """Arizani admin o'chira oladi (django 'delete_order' ruxsati bilan; superadmin — doim). Materiallari ham o'chadi,
    lekin ombor qoldig'i QAYTMAYDI (OrderMaterial dagidek: admin tuzatish uchun). Bog'langan hujjatlar o'chmaydi."""
    # Arizaning "surati" (yuboruvchining ariza paytidagi joyi, lavozimi; bajaruvchi hududi, lavozimi). Odatda ariza
    # yaratilganda o'zi yoziladi; yuboruvchida hudud/bo'lim biriktirilmagan bo'lsa bo'sh qoladi va ariza hech kimga
    # ko'rinmaydi. Admin shuni shu yerdan tuzatadi.
    snapshot_fields = ("sender_organization", "sender_region", "sender_department", "sender_directorate",
                       "sender_division", "sender_rank", "receiver_region", "receiver_rank")

    def get_queryset(self, request):
        # Ro'yxatda biriktirilgan materiallar ID lari ko'rsatiladi: har bir qator uchun alohida so'rov ketmasligi uchun
        return super().get_queryset(request).prefetch_related("materials")

    @admin.display(description="Materiallar (ID)")
    def material_ids(self, obj):
        ids = [str(om.material_id) for om in obj.materials.all() if om.material_id]
        return ", ".join(ids) if ids else "-"
    list_display = (
        "id", "sender_region", "sender", "receiver", "user",
        "colored_status", "material_ids", "rating", "device_type", "date_creat"
    )
    list_filter = (
        "sender_organization", "sender_region", "status", "goal", "device_type", "date_creat"
    )
    list_select_related = ("sender_region", "sender", "receiver", "user")
    list_per_page = 50
    show_full_result_count = False
    search_fields = (
        "id",
        "user__last_name", "user__first_name",
        "sender__last_name", "sender__first_name",
        "receiver__last_name", "receiver__first_name"
    )
    autocomplete_fields = ("sender", "receiver", "user", "technics", "goal")
    inlines = [OrderMaterialInline]
    readonly_fields = (
        "date_creat", "date_edit", "date_process", "date_finished",
        "date_approved", "date_accepted", "date_canceled", "date_rejected", "device_type",
    )

    def _warn_given_materials(self, request, order_ids):
        given = OrderMaterial.objects.filter(order_id__in=order_ids, given__gt=0).count()
        if given:
            self.message_user(
                request,
                f"Diqqat: berilgan {given} ta material ombor qoldig'iga qaytarilmadi (admin o'chirishi qoldiqqa tegmaydi).",
                message_levels.WARNING,
            )

    def delete_model(self, request, obj):
        self._warn_given_materials(request, [obj.pk])
        super().delete_model(request, obj)

    def delete_queryset(self, request, queryset):
        self._warn_given_materials(request, list(queryset.values_list("pk", flat=True)))
        super().delete_queryset(request, queryset)

    STATUS_COLORS = {
        "viewed": "#ffc107",     # sariq — yangi
        "process": "#e67e22",    # to'q sariq — jarayonda
        "finished": "#3498db",   # moviy-yashil — tayyorlandi
        "approved": "#2ecc71",   # yashil — tasdiqlandi
        "accepted": "#28a745",   # to'q yashil — qabul qilindi (yakuniy)
        "canceled": "#6c757d",   # kulrang — bekor qilindi
        "rejected": "#dc3545",   # qizil — rad etildi
    }

    def colored_status(self, obj):
        color = self.STATUS_COLORS.get(obj.status, "#999")
        label = obj.get_status_display()
        return format_html(
            '<span style="background-color:{}; color:#fff; padding:3px 10px; '
            'border-radius:10px; font-weight:bold; font-size:12px;">{}</span>',
            color, label
        )
    colored_status.short_description = "Holati"
    colored_status.admin_order_field = "status"


@admin.register(OrderMaterial)
class OrderMaterialAdmin(admin.ModelAdmin):
    """Arizaga biriktirilgan material: o'chirsa bo'ladi, lekin ombor qoldig'i qaytmaydi (django 'delete_ordermaterial' ruxsati bilan)."""
    list_select_related = ("order", "user", "material")
    list_per_page = 50
    show_full_result_count = False
    list_display = ("id", "order", "user", "material", "number", "given")
    search_fields = (
        "order__id", "user__first_name",
        "user__last_name", "user__father_name"
    )
    autocomplete_fields = ("order", "material", "user")


@admin.register(OrderGoal)
class OrderGoalAdmin(admin.ModelAdmin):
    list_display = ("id", "employee", "goals_list")
    list_filter = ("goal",)
    search_fields = (
        "employee__last_name", "employee__first_name",
        "goal__name"
    )
    autocomplete_fields = ("employee", "goal")

    @admin.display(description="Maqsadlar")
    def goals_list(self, obj):
        return ", ".join(g.name for g in obj.goal.all()) or "-"

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("employee").prefetch_related("goal")


# =========================
# Deed
# =========================

@admin.register(Deed)
class DeedAdmin(SnapshotAdminMixin, admin.ModelAdmin):
    # Imzolovchi va vakilning hujjat paytidagi tashkiloti/lavozimi (imzolovchi almashtirilsa o'zi yangilanadi)
    snapshot_fields = ("sender_organization", "sender_rank", "receiver_organization", "receiver_rank")
    list_select_related = ("organization", "sender", "receiver", "user", "user__region")
    list_per_page = 50
    show_full_result_count = False
    list_display = (
        "id", "organization", "user__region", "code", "sender", "receiver", "user",
        "colored_status_sender", "colored_status_receiver", "status", "orders_list",
        "device_type", "date_creat"
    )
    list_filter = (
        "status_sender", "status_receiver", "status", "device_type", "date_creat"
    )
    search_fields = (
        "code", "body", "message_sender", "message_receiver", "message_user",
        "sender__last_name", "sender__first_name",
        "receiver__last_name", "receiver__first_name",
        "user__last_name", "user__first_name",
        "orders__id",
    )
    autocomplete_fields = ("sender", "receiver", "user", "orders", "organization")      # filter_horizontal barcha arizalarni yuklardi
    readonly_fields = ("code", "date_creat", "date_edit", "device_type")
    inlines = [DeedConsentInline, DeedFilesInline]

    STATUS_COLORS = {
        "viewed": "#ffc107",     # sariq
        "approved": "#28a745",   # yashil
        "rejected": "#dc3545",   # qizil
    }

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("orders")

    def orders_list(self, obj):
        ids = [o.id for o in obj.orders.all()]     # prefetch_related("orders") dan: har qator uchun alohida so'rov yo'q
        return ", ".join(str(i) for i in ids) if ids else "—"
    orders_list.short_description = "Arizalar"

    def _status_badge(self, status):
        color = self.STATUS_COLORS.get(status, "#999")
        label = dict(Deed._meta.get_field("status_sender").choices).get(status, status)
        return format_html(
            '<span style="background-color:{}; color:#fff; padding:3px 10px; '
            'border-radius:10px; font-weight:bold; font-size:12px;">{}</span>',
            color, label
        )

    def colored_status_sender(self, obj):
        return self._status_badge(obj.status_sender)
    colored_status_sender.short_description = "status sender"
    colored_status_sender.admin_order_field = "status_sender"

    def colored_status_receiver(self, obj):
        return self._status_badge(obj.status_receiver)
    colored_status_receiver.short_description = "status receiver"
    colored_status_receiver.admin_order_field = "status_receiver"


@admin.register(DeedFiles)
class DeedFilesAdmin(admin.ModelAdmin):
    list_display = ("id", "deed", "file_link", "file_type", "date_creat")
    list_filter = ("date_creat",)
    search_fields = ("deed__code", "file")
    autocomplete_fields = ("deed",)
    readonly_fields = ("date_creat", "date_edit")
    list_select_related = ("deed",)

    def file_link(self, obj):
        if not obj.file:
            return "—"
        return format_html(
            '<a href="{}" target="_blank" rel="noopener">{}</a>',
            obj.file.url, os.path.basename(obj.file.name)
        )
    file_link.short_description = "Fayl"

    def file_type(self, obj):
        ext = os.path.splitext(obj.file.name)[1].lstrip(".").upper() if obj.file else ""
        return ext or "—"
    file_type.short_description = "Turi"


@admin.register(DeedConsent)
class DeedConsentAdmin(SnapshotAdminMixin, admin.ModelAdmin):
    snapshot_fields = ("organization", "rank")     # kelishuvchining qo'shilgan paytdagi tashkiloti/lavozimi
    list_select_related = ("deed", "employee")
    list_per_page = 50
    show_full_result_count = False
    list_display = ("id", "deed", "employee", "colored_status", "date_creat")
    list_filter = ("status", "date_creat")
    search_fields = (
        "deed__code", "message",
        "employee__last_name", "employee__first_name"
    )
    autocomplete_fields = ("deed", "employee", "added_by")

    STATUS_COLORS = {
        "viewed": "#ffc107",  # sariq
        "approved": "#28a745",  # yashil
        "rejected": "#dc3545",  # qizil
    }

    def colored_status(self, obj):
        color = self.STATUS_COLORS.get(obj.status, "#999")
        label = obj.get_status_display()
        return format_html(
            '<span style="background-color:{}; color:#fff; padding:3px 10px; '
            'border-radius:10px; font-weight:bold; font-size:12px;">{}</span>',
            color, label
        )

    colored_status.short_description = "Holati"
    colored_status.admin_order_field = "status"


# =========================
# Liable
# =========================

@admin.register(Liable)
class LiableAdmin(admin.ModelAdmin):
    list_display = ("id", "employee", "categories_list", "contracts_list")
    list_filter = ("categorys", "contracts")
    search_fields = (
        "employee__last_name", "employee__first_name",
        "contracts__name", "categorys__name"
    )
    autocomplete_fields = ("employee", "contracts", "categorys")

    @admin.display(description="Kategoriyalar")
    def categories_list(self, obj):
        return ", ".join(c.name for c in obj.categorys.all()) or "-"

    @admin.display(description="Shartnomalar")
    def contracts_list(self, obj):
        return ", ".join(c.name or str(c.id) for c in obj.contracts.all()) or "-"

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("employee").prefetch_related("contracts", "categorys")


@admin.register(MaterialEmployee)
class MaterialEmployeeAdmin(admin.ModelAdmin):
    list_display = ("id", "employee", "categories_list")
    list_filter = (("category", CategoryListFilter),)
    search_fields = (
        "employee__last_name", "employee__first_name",
        "category__name",
    )
    autocomplete_fields = ("employee", "category")

    @admin.display(description="Kategoriyalar")
    def categories_list(self, obj):
        return ", ".join(c.name for c in obj.category.all()) or "-"

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("employee").prefetch_related("category")


@admin.register(MaterialMovement)
class MaterialMovementAdmin(admin.ModelAdmin):
    """Material harakati admin panelda o'chiriladi (huquq bo'yicha: superuser yoki 'delete_materialmovement').
    Diqqat: o'chirish ombor qoldig'ini qaytarmaydi, faqat kirim-chiqim jurnalidan yozuvni olib tashlaydi."""

    list_display = [
        'id',
        'status',
        'material',
        'material__id',
        'user',
        'employee',
        'income',
        'outcome',
        'date_creat',
    ]
    list_filter = ['status', 'date_creat']
    list_select_related = ('material', 'user', 'employee')
    list_per_page = 50
    show_full_result_count = False
    autocomplete_fields = ('material', 'user', 'employee')
    search_fields = [
        'material__name',
        'user__last_name',
        'user__first_name',
        'employee__last_name',
        'employee__first_name',
    ]