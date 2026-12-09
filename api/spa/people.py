"""
"Xodimlar", "Profil", "Hujjatlar" va "Bildirishnomalar" bo'limlari (frontend/src/pages/people) uchun qo'shimcha endpointlar.

Mavjud /api/v1/ yetarli bo'lgan joyda (xodimlar ro'yxati/CRUD/ruxsatlar, tuzilma, lavozimlar, bildirishnomalar,
xodimlar eksporti) shu endpointlar ishlatiladi. Bu yerda faqat yetishmaganlari:

  GET  profile/                          — joriy foydalanuvchi profili (main/views.py: profil)
  POST employees/gateway-create/         — PINFL bo'yicha Gateway orqali xodim qo'shish (main/views.py: employe_create)
  GET  files/filters/                    — "Hujjatlar" sahifasi filtrlari: barcha tashkilot va hududlar (files)
  GET  files/                            — "Hujjatlar" qidiruvi (main/views.py: files)
  POST files/<id>/toggle-user-edit/      — yaratuvchiga tahrirlash ruxsati (main/ajax_views.py: toggle_user_edit)
  GET  files/<id>/attachments/           — ilovalarni yuklab olish (main/views.py: deed_attachments)
  GET  structure/                        — "Xodimlar" ostidagi tuzilma daraxti: departament → boshqarma → bo'lim, xodimlar soni bilan

Yozish amallari eski Django view'larini to'g'ridan-to'g'ri chaqiradi (`_call_legacy`): ruxsat va biznes-mantiq
bitta joyda qoladi, view'ning `messages` xabari JSON javobga aylantiriladi.
"""
import copy
import json
import logging

from django.contrib import messages as dj_messages
from django.contrib.messages.storage.base import BaseStorage
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.db.models import Count, Prefetch, Q
from django.http import HttpResponseRedirect, QueryDict
from django.urls import path
from django.utils.datastructures import MultiValueDict
from rest_framework import permissions
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from main.models import Deed, DeedConsent, Department, Directorate, Division, Employee

from ..deed_scope import allowed_organizations, allowed_regions, scope_deeds
from ..pagination import StandardResultsPagination

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- yordamchilar

class _MemoryMessages(BaseStorage):
    """Eski view'ning messages.success/info xabarlarini sessiyaga emas, xotiraga yozadi."""

    def _get(self, *args, **kwargs):
        return [], True

    def _store(self, messages, response, *args, **kwargs):
        return []


def _call_legacy(request, view, data=None, method="POST", **kwargs):
    """
    Eski (sayt) view'ini DRF so'rovi bilan chaqiradi. CSRF DRF SessionAuthentication'da tekshirilgan.
    Qaytaradi: (javob, [(daraja, matn), ...]).
    """
    req = copy.copy(request._request)
    req.method = method
    post = QueryDict(mutable=True)
    for key, value in (data or {}).items():
        if isinstance(value, (list, tuple)):
            post.setlist(key, [str(v) for v in value])
        elif value is not None:
            post[key] = str(value)
    req._post = post
    req._files = MultiValueDict()
    req.csrf_processing_done = True
    req.user = request.user   # JWT bilan kirilganda ham
    req.META = {**req.META}
    req.META.pop("HTTP_REFERER", None)
    storage = _MemoryMessages(req)
    req._messages = storage
    response = view(req, **kwargs)
    return response, [(m.level, str(m.message)) for m in storage._queued_messages]


def _messages_response(msgs, ok_status=200):
    """success → ok_status, aks holda (info/xato) → 400."""
    if not msgs:
        return Response({"detail": "Amal bajarilmadi."}, status=400)
    level, text = msgs[-1]
    return Response({"detail": text}, status=ok_status if level == dj_messages.SUCCESS else 400)


def _employee(request):
    employee = getattr(request.user, "employee", None)
    if not employee:
        raise PermissionDenied("Employee yo'q")
    return employee


def _name(obj):
    return getattr(obj, "name", None) if obj else None


def _dt(value):
    return value.isoformat() if value else None


# --------------------------------------------------------------------------- profil

class ProfileView(APIView):
    """Joriy foydalanuvchi profili: saytdagi "Profil" sahifasidagi ma'lumotlar."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        e = _employee(request)
        return Response({
            "id": e.id,
            "username": request.user.username,
            "full_name": e.full_name,
            "last_name": e.last_name,
            "first_name": e.first_name,
            "father_name": e.father_name,
            "rank_name": _name(e.rank),
            "organization_name": _name(e.organization),
            "organization_type": e.organization.type if e.organization_id else None,
            "department_name": _name(e.department),
            "directorate_name": _name(e.directorate),
            "division_name": _name(e.division),
            "region_name": _name(e.region),
            "phone": e.phone,
            "email": request.user.email or None,
            "pinfl": e.pinfl,
            "date_joined": _dt(request.user.date_joined),
            "last_login": _dt(request.user.last_login),
        })


# --------------------------------------------------------------------------- xodim qo'shish (Gateway)

class EmployeeGatewayCreateView(APIView):
    """PINFL bo'yicha Gateway'dan F.I.O va ish joyini olib xodim yaratadi ('add_employee'; qoidalar employe_create da)."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        from main.views import employe_create

        pinfl = str(request.data.get("pinfl") or "").strip()
        try:
            _, msgs = _call_legacy(request, employe_create, {"pinfl": pinfl})
        except DjangoPermissionDenied:
            raise
        except Exception:  # noqa: BLE001 — Gateway sozlanmagan/ishlamayotgan bo'lsa (masalan, GATEWAY_BASE_URL yo'q)
            logger.exception("Gateway orqali xodim qo'shishda xatolik (pinfl=%s)", pinfl)
            return Response({"detail": "Tashqi tizim (Gateway) bilan aloqada xatolik yuz berdi. "
                                       "Birozdan keyin qayta urinib ko'ring."}, status=502)
        return _messages_response(msgs, ok_status=201)


# --------------------------------------------------------------------------- hujjatlar

DEED_STATUSES = dict(Deed._meta.get_field("status").choices)


def _person(emp):
    if not emp:
        return None
    return {
        "id": emp.id,
        "full_name": emp.full_name,
        "organization_name": _name(emp.organization),
        "rank_name": _name(emp.rank),
    }


def _overall(d):
    """Saytdagi "Holati" ustuni: rad etilgan / tasdiqlangan / kutilmoqda."""
    if d.receiver_id:
        if "rejected" in (d.status_sender, d.status_receiver):
            return "rejected"
        if d.status_sender == "approved" and d.status_receiver == "approved":
            return "approved"
        return "pending"
    if d.status_sender == "rejected":
        return "rejected"
    if d.status_sender == "approved":
        return "approved"
    return "pending"


def _deed_json(d):
    try:
        file_url = d.file.url if d.file else None
    except ValueError:
        file_url = None
    return {
        "id": d.id,
        "code": d.code,
        "status": d.status,
        "status_display": DEED_STATUSES.get(d.status, d.status),
        "organization_name": _name(d.organization),
        # Hudud filtri (user_region) bilan bir xil: yaratilgan paytdagi hudud; eski yozuvlarda — muallifning hozirgi hududi
        "region_name": _name(d.user_region) if d.user_region_id else (_name(d.user.region) if d.user_id else None),
        "date_creat": _dt(d.date_creat),
        "file_url": file_url,
        "attachments_count": len(d.deedfiles_set.all()),
        "user_edit": d.user_edit,
        "overall": _overall(d),
        "user": _person(d.user),
        "message_user": d.message_user,
        "sender": _person(d.sender),
        "status_sender": d.status_sender,
        "date_sender": _dt(d.date_sender),
        "message_sender": d.message_sender,
        "receiver": _person(d.receiver),
        "status_receiver": d.status_receiver if d.receiver_id else None,
        "date_receiver": _dt(d.date_receiver),
        "message_receiver": d.message_receiver,
        "consents": [
            {
                "id": c.id,
                "employee": _person(c.employee),
                "status": c.status,
                "date_edit": _dt(c.date_edit) if c.status in ("approved", "rejected") else None,
                "message": c.message,
            }
            for c in d.deedconsent_set.all()
        ],
    }


class FilesFiltersView(APIView):
    """"Hujjatlar" sahifasi filtrlari: xodimga ruxsat etilgan tashkilot va hududlar (api/deed_scope.py)."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        _employee(request)
        return Response({
            "organizations": list(allowed_organizations(request.user).order_by("id").values("id", "name")),
            "regions": list(allowed_regions(request.user).order_by("id").values("id", "name")),
            "statuses": [{"value": k, "label": v} for k, v in DEED_STATUSES.items()],
        })


class FilesView(APIView):
    """
    "Hujjatlar" qidiruvi: xodim profili bo'lgan har kim, lekin faqat imzolovchisi yoki kelishuvchisi o'z tashkilotidan
    bo'lgan hujjatlar (`all_organization` bo'lsa hammasi — api/deed_scope.py); hech bir filtr berilmasa bo'sh ro'yxat. Filtrlar: name (F.I.O / kod / ariza raqami), organization, region, status (hujjat turi),
    overall (holati: approved | rejected | pending), date1, date2.
    """

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        _employee(request)
        p = request.query_params
        name = (p.get("name") or "").strip()[:120]
        date1 = (p.get("date1") or "").strip()
        date2 = (p.get("date2") or "").strip()
        status = (p.get("status") or "").strip()
        region_id = (p.get("region") or "").strip()
        org_id = (p.get("organization") or "").strip()
        overall = (p.get("overall") or "").strip()
        if overall not in ("approved", "rejected", "pending"):
            overall = ""

        qs = Deed.objects.none()
        if name or date1 or date2 or status or region_id or org_id or overall:
            qs = (
                Deed.objects.distinct()
                .select_related(
                    "organization", "user", "user__region", "user__organization", "user__rank", "user_region",
                    "sender", "sender__organization", "sender__rank",
                    "receiver", "receiver__organization", "receiver__rank",
                )
                .prefetch_related(
                    Prefetch("deedconsent_set", queryset=DeedConsent.objects.select_related(
                        "employee", "employee__organization", "employee__rank").order_by("id")),
                    "deedfiles_set",
                )
                .order_by("-id")
            )
            qs = scope_deeds(qs, request.user)
            if name:
                person = Q()
                for term in name.split():
                    person &= (
                        Q(sender__last_name__icontains=term) | Q(sender__first_name__icontains=term)
                        | Q(sender__father_name__icontains=term)
                        | Q(receiver__last_name__icontains=term) | Q(receiver__first_name__icontains=term)
                        | Q(receiver__father_name__icontains=term)
                        | Q(user__last_name__icontains=term) | Q(user__first_name__icontains=term)
                        | Q(user__father_name__icontains=term)
                    )
                flt = Q(code__icontains=name) | person
                flt |= Q(orders__id=int(name)) if name.isdigit() else Q(orders__id__icontains=name)
                qs = qs.filter(flt)
            if org_id:
                qs = qs.filter(organization_id=int(org_id) if org_id.isdigit() else None)
            if region_id:
                qs = qs.filter(user_region_id=int(region_id) if region_id.isdigit() else None)
            if status:
                qs = qs.filter(status=status)
            if overall:
                # _overall() bilan bir xil qoida
                rejected = Q(status_sender="rejected") | Q(receiver__isnull=False, status_receiver="rejected")
                approved = (
                    Q(receiver__isnull=True, status_sender="approved")
                    | Q(receiver__isnull=False, status_sender="approved", status_receiver="approved")
                )
                if overall == "rejected":
                    qs = qs.filter(rejected)
                elif overall == "approved":
                    qs = qs.exclude(rejected).filter(approved)
                else:
                    qs = qs.exclude(rejected).exclude(approved)
            for value, lookup in ((date1, "date_creat__date__gte"), (date2, "date_creat__date__lte")):
                if value:
                    try:
                        qs = qs.filter(**{lookup: value})
                    except Exception:  # noqa: BLE001 — noto'g'ri sana — saytdagidek e'tiborsiz
                        pass

        paginator = StandardResultsPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response([_deed_json(d) for d in page])


class FileToggleUserEditView(APIView):
    """Yaratuvchiga hujjatni tahrirlash ruxsatini yoqish/o'chirish ('change_deed'; saytdagi toggle_user_edit)."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        from main.ajax_views import toggle_user_edit

        response, _ = _call_legacy(request, toggle_user_edit, {}, deed_id=pk)
        data = json.loads(response.content or b"{}")
        return Response(data, status=response.status_code)


class FileAttachmentsView(APIView):
    """Hujjat ilovalari: bitta bo'lsa o'zi, bir nechta bo'lsa ZIP (saytdagi deed_attachments)."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        from main.views import deed_attachments

        if not scope_deeds(Deed.objects.filter(pk=pk), request.user).exists():
            return Response({"detail": "Ilova fayllar topilmadi"}, status=404)
        response, msgs = _call_legacy(request, deed_attachments, method="GET", pk=pk)
        if isinstance(response, HttpResponseRedirect):
            return Response({"detail": msgs[-1][1] if msgs else "Ilova fayllar topilmadi"}, status=404)
        return response


class StructureView(APIView):
    """
    Tuzilma daraxti: departament -> boshqarma -> bo'lim, har birida FAOL xodimlar soni.
    Doira EmployeeViewSet bilan bir xil: 'all_organization' bo'lmasa faqat o'z tashkiloti, 'all_region' bo'lmasa
    faqat o'z hududi. Huquq — 'view_employee'. 'all_organization' egasi tashkilotni `?organization=` bilan tanlaydi
    (tanlanmasa daraxt bo'sh va needs_organization=true), hududni `?region=` bilan cheklash mumkin.
    Javob tekis ro'yxat: har tugunda key/parent (daraxtni frontend quradi).
    """

    permission_classes = [permissions.IsAuthenticated]

    @staticmethod
    def _int(value):
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    def get(self, request):
        user = request.user
        if not user.has_perm("main.view_employee"):
            raise PermissionDenied("Sizga ruxsat yo'q")
        employee = getattr(user, "employee", None)

        if user.is_superuser or user.has_perm("main.all_organization"):
            org_id = self._int(request.query_params.get("organization"))
        else:
            org_id = employee.organization_id if employee else None
            if not org_id:
                return Response({"needs_organization": False, "results": []})
        if not org_id:
            return Response({"needs_organization": True, "results": []})

        if user.is_superuser or user.has_perm("main.all_region"):
            region_id = self._int(request.query_params.get("region"))
        else:
            region_id = employee.region_id if employee else None
            if not region_id:
                return Response({"needs_organization": False, "results": []})

        deps = Department.objects.filter(organization_id=org_id)
        people = Employee.objects.filter(user__is_active=True, organization_id=org_id)
        if region_id:
            deps = deps.filter(region_id=region_id)
            people = people.filter(region_id=region_id)

        def counts(field):
            return {r[field]: r["n"] for r in people.exclude(**{f"{field}__isnull": True}).values(field).annotate(n=Count("id"))}

        dep_n, dir_n, div_n = counts("department_id"), counts("directorate_id"), counts("division_id")
        dep_ids = list(deps.values_list("id", flat=True))
        dirs = Directorate.objects.filter(department_id__in=dep_ids)
        divs = Division.objects.filter(directorate__department_id__in=dep_ids)

        out = [
            {"key": f"d{d.id}", "level": "department", "id": d.id, "parent": None, "name": d.name, "employees": dep_n.get(d.id, 0)}
            for d in deps.order_by("name", "id")
        ]
        out += [
            {"key": f"r{r.id}", "level": "directorate", "id": r.id, "parent": f"d{r.department_id}", "name": r.name,
             "employees": dir_n.get(r.id, 0)}
            for r in dirs.order_by("name", "id")
        ]
        out += [
            {"key": f"v{v.id}", "level": "division", "id": v.id, "parent": f"r{v.directorate_id}", "name": v.name,
             "employees": div_n.get(v.id, 0)}
            for v in divs.order_by("name", "id")
        ]
        return Response({"needs_organization": False, "results": out})


urlpatterns = [
    path("profile/", ProfileView.as_view(), name="spa_people_profile"),
    path("employees/gateway-create/", EmployeeGatewayCreateView.as_view(), name="spa_people_gateway_create"),
    path("structure/", StructureView.as_view(), name="spa_people_structure"),
    path("files/filters/", FilesFiltersView.as_view(), name="spa_people_files_filters"),
    path("files/", FilesView.as_view(), name="spa_people_files"),
    path("files/<int:pk>/toggle-user-edit/", FileToggleUserEditView.as_view(), name="spa_people_file_toggle"),
    path("files/<int:pk>/attachments/", FileAttachmentsView.as_view(), name="spa_people_file_attachments"),
]
