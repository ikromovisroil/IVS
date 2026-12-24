import base64
import json
from urllib.parse import urlencode
import logging
import secrets
import time
import requests
from django.contrib.auth.decorators import login_required
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login as auth_login
from django.contrib.auth import logout as auth_logout
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.cache import never_cache
from django.db import transaction, IntegrityError
from django.utils import timezone
from django.core.files.base import ContentFile
from .sso_utils import *
from .utils import *
from .html_pdf import *
from .models import *

logger = logging.getLogger(__name__)


# -----------------------
# 1) Login page
# -----------------------
def login_page(request):
    # Kirish sahifasi yangi interfeysda (React); @login_required qo'shgan ?next= saqlanadi (kirgach o'sha sahifaga qaytadi)
    nxt = request.GET.get("next", "")
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(f"{settings.SPA_URL}?{urlencode({'next': nxt})}")
    return redirect(settings.SPA_URL)


# -----------------------
# 2) Start flow
# -----------------------
@never_cache
def sso_start_login(request):
    # Login uchun umumiy SSO sahifa chiqadi
    request.session["SSO_FLOW"] = {"purpose": "login"}
    request.session.modified = True
    return redirect("sso_start")


@never_cache
@login_required
def sso_start_approve(request):
    """
    Approve uchun umumiy SSO sahifaga emas,
    to'g'ridan-to'g'ri E-IMZO sign endpointga yuboramiz.
    """
    pending = request.session.get("PENDING_APPROVE")
    if not pending:
        messages.info(request, "Tasdiqlash topilmadi")
        return redirect(request.META.get("HTTP_REFERER", "/"))

    role = pending.get("role")
    redirect_url = pending.get("redirect_url") or "/"

    # request.user login bo'lgan bo'lishi kerak
    req_emp = getattr(request.user, "employee", None)
    if not req_emp:
        messages.error(request, "Employee topilmadi")
        return redirect(redirect_url)

    # doc qiymatini aniq va tekshiriladigan qilib yasaymiz
    if role in ("sender", "receiver"):
        deed_id = pending.get("deed_id")
        if not deed_id:
            messages.error(request, "Deed topilmadi")
            return redirect(redirect_url)

        doc_value = f"deed-{deed_id}-{role}-{req_emp.id}"

    elif role == "consent":
        consent_id = pending.get("consent_id")
        if not consent_id:
            messages.error(request, "Consent topilmadi")
            return redirect(redirect_url)

        doc_value = f"consent-{consent_id}-{req_emp.id}"
    else:
        messages.error(request, "Noto‘g‘ri approve turi")
        return redirect(redirect_url)

    request.session["PENDING_EIMZO"] = {
        "doc": doc_value,
        "redirect_url": redirect_url,
        "ts": int(time.time()),
    }
    request.session.modified = True

    sign_url = build_eimzo_sign_url(request, doc_value)
    return redirect(sign_url)


# -----------------------
# 3) Login uchun PKCE + redirect page
# -----------------------
@never_cache
def sso_start(request):
    if not (settings.SSO_AUTH_URL and settings.SSO_CLIENT_ID):
        # .env da SSO_AUTH_URL / SSO_CLIENT_ID yo'q — "None" manziliga yuborib 404 bermaslik uchun
        return HttpResponse("SSO sozlanmagan: .env faylida SSO_AUTH_URL va SSO_CLIENT_ID ko'rsatilmagan.",
                            status=503, content_type="text/plain; charset=utf-8")
    return render(request, "users/sso.html", {
        "client_id": settings.SSO_CLIENT_ID,
        "sso_auth_url": settings.SSO_AUTH_URL,
        "redirect_uri": get_sso_redirect_uri(request),
    })


# -----------------------
# 4) Login callback page
# -----------------------
@never_cache
def sso_callback(request):
    return render(request, "users/callback.html", {
        "redirect_uri": get_sso_redirect_uri(request),
    })


from .tasks import _resolve_position, cyrillic_to_latin


# -----------------------
# Umumiy: Gateway ma'lumotlaridan Employee yaratish
# (avval sso_exchange VA main/views.py:employe_create ichida
# so'zma-so'z takrorlangan edi - endi bitta joyda)
# -----------------------
def create_employee_from_gateway(pinfl, assigned_data, result):
    base_username = (
        f"{cyrillic_to_latin(result.get('surname', '').lower())}"
        f".{cyrillic_to_latin(result.get('name', '').lower())}"
    )

    user = None
    for counter in range(20):
        candidate = base_username if counter == 0 else f"{base_username}{counter}"
        try:
            sid = transaction.savepoint()
            user = User.objects.create_user(
                username=candidate,
                password=secrets.token_urlsafe(16),
            )
            transaction.savepoint_commit(sid)
            break
        except IntegrityError:
            transaction.savepoint_rollback(sid)
            continue

    if user is None:
        raise Exception("Username yaratib bo'lmadi (20 urinishdan keyin)")

    if not assigned_data["rank"] and assigned_data.get("_position_id"):
        assigned_data["rank"], _ = Rank.objects.get_or_create(
            code=assigned_data["_position_id"],
            defaults={
                "name": assigned_data["_position"] or f"Lavozim-{assigned_data['_position_id']}"
            },
        )

    employee = user.employee
    employee.pinfl = pinfl
    employee.first_name = cyrillic_to_latin((result.get("name") or "").strip())
    employee.last_name = cyrillic_to_latin((result.get("surname") or "").strip())
    employee.father_name = cyrillic_to_latin((result.get("partonimic") or "").strip())
    employee.organization = assigned_data["organization"]
    employee.department = assigned_data["department"]
    employee.directorate = assigned_data["directorate"]
    employee.division = assigned_data["division"]
    employee.rank = assigned_data["rank"]
    employee.save()

    return employee


# -----------------------
# 5) sso_exchange Login
# -----------------------
@csrf_exempt
@never_cache
@require_POST
def sso_exchange(request):
    from .gateway import GatewayClient, GatewayError

    try:
        flow    = request.session.get("SSO_FLOW") or {}
        purpose = (flow.get("purpose") or "").strip()

        if purpose != "login":
            return JsonResponse(
                {"status": "error", "message": "Bu endpoint faqat login uchun", "redirect": "/sso/login/"},
                status=400
            )

        try:
            body = json.loads(request.body or "{}")
        except Exception:
            return JsonResponse(
                {"status": "error", "message": "JSON noto'g'ri", "redirect": "/sso/login/"},
                status=400
            )

        code          = (body.get("code")         or "").strip()
        code_verifier = (body.get("codeVerifier") or "").strip()
        redirect_uri  = (body.get("redirectUri")  or "").strip()

        if not code or not code_verifier or not redirect_uri:
            return JsonResponse(
                {"status": "error", "message": "SSO parametrlari to'liq emas", "redirect": "/sso/login/"},
                status=400
            )

        expected_redirect_uri = get_sso_redirect_uri(request)
        if redirect_uri != expected_redirect_uri:
            return JsonResponse(
                {"status": "error", "message": "redirect_uri mos emas", "redirect": "/sso/login/"},
                status=400
            )

        token_data = exchange_code_for_token(code, code_verifier, redirect_uri) or {}
        id_token   = token_data.get("id_token")
        if not id_token:
            raise PermissionDenied("id_token kelmadi")

        user_data = decode_jwt(id_token) or {}
        sso_pinfl = str(user_data.get("pinfl") or "").strip()
        if not sso_pinfl:
            raise PermissionDenied("SSO token ichida pinfl topilmadi")

        employee = Employee.objects.select_related(
            "user", "organization"
        ).filter(pinfl=sso_pinfl).first()

        # Mobil ilova kirishida Gateway ishlatilmaydi: faqat tizimda mavjud foydalanuvchi kira oladi.
        # Yangi xodim avval sayt orqali (Gateway bilan) yaratiladi.
        if (not employee or not employee.user) and request.session.get("MOBILE_LOGIN"):
            return JsonResponse(
                {
                    "status": "forbidden",
                    "message": "Siz tizimda ro'yxatda yo'qsiz",
                    "redirect": "/sso/login/",
                },
                status=403,
            )

        if not employee or not employee.user:

            try:
                gateway_data = GatewayClient.current_citizen(sso_pinfl)
            except GatewayError:
                logger.exception(
                    "Gateway bilan aloqa xatosi (pinfl=%s)", sso_pinfl
                )
                return JsonResponse(
                    {
                        "status": "error",
                        "message": "Tashqi tizim bilan aloqada vaqtinchalik xatolik. "
                                    "Birozdan keyin qayta urinib ko'ring.",
                        "redirect": "/sso/login/",
                    },
                    status=503,
                )

            result    = gateway_data.get("result") or {}
            positions = result.get("positions") or []

            if not positions:
                return JsonResponse(
                    {"status": "forbidden", "message": "Gatewayda ish joyi topilmadi", "redirect": "/sso/login/"},
                    status=403
                )

            assigned_data = _resolve_position(sso_pinfl, positions)

            if not assigned_data:
                logger.warning(
                    "PINFL %s uchun hech qaysi pozitsiyada tashkilot topilmadi. positions=%s",
                    sso_pinfl, positions
                )
                return JsonResponse(
                    {"status": "forbidden", "message": "Tizimda tashkilot topilmadi", "redirect": "/sso/login/"},
                    status=403
                )

            try:

                with transaction.atomic():
                    employee = create_employee_from_gateway(sso_pinfl, assigned_data, result)
            except Exception:

                logger.exception(
                    "Xodim yaratishda xatolik (pinfl=%s)", sso_pinfl
                )
                return JsonResponse(
                    {
                        "status": "error",
                        "message": "Foydalanuvchi yaratishda xatolik yuz berdi",
                        "redirect": "/sso/login/",
                    },
                    status=500,
                )

        if not employee or not employee.user:
            return JsonResponse(
                {"status": "error", "message": "Foydalanuvchi aniqlanmadi", "redirect": "/sso/login/"},
                status=500
            )

        if not employee.user.is_active:
            return JsonResponse(
                {"status": "forbidden", "message": "Foydalanuvchi bloklangan", "redirect": "/sso/login/"},
                status=403
            )

        sync_employee_from_claims(employee, user_data)

        mobile_login = request.session.get("MOBILE_LOGIN")
        request.mobile_login_flow = bool(mobile_login)
        auth_login(request, employee.user, backend="django.contrib.auth.backends.ModelBackend")
        request.session.pop("SSO_FLOW", None)
        # Android ilovadan boshlangan kirish: brauzerni ilovaga qaytaramiz (api/auth_views.py)
        if mobile_login:
            request.session["MOBILE_LOGIN"] = mobile_login
        request.session.modified = True
        if mobile_login:
            return JsonResponse({"status": "ok", "redirect": "/api/auth/mobile/complete/"}, status=200)
        return JsonResponse({"status": "ok", "redirect": settings.SPA_URL}, status=200)

    except PermissionDenied as e:
        return JsonResponse({"status": "error", "message": str(e), "redirect": "/sso/login/"}, status=403)
    except GatewayError:

        logger.exception("SSO Gateway xatosi")
        return JsonResponse(
            {
                "status": "error",
                "message": "Tashqi tizim bilan aloqada vaqtinchalik xatolik. "
                            "Birozdan keyin qayta urinib ko'ring.",
                "redirect": "/sso/login/",
            },
            status=503,
        )
    except Exception:
        logger.exception("SSO ERROR")
        return JsonResponse({"status": "error", "message": "Kirishda xatolik yuz berdi. Qaytadan urinib ko'ring.", "redirect": "/sso/login/"}, status=500)


# -----------------------
# 6) E-IMZO return (approve uchun)
# -----------------------
@never_cache
@login_required
def eimzo_return(request):
    pending       = request.session.get("PENDING_APPROVE")
    pending_eimzo = request.session.get("PENDING_EIMZO")

    def clear_session():
        request.session.pop("PENDING_APPROVE", None)
        request.session.pop("PENDING_EIMZO", None)
        request.session.pop("SSO_FLOW", None)
        request.session.modified = True

    try:
        if not pending or not pending_eimzo:
            messages.info(request, "Imzolash sessiyasi topilmadi")
            return redirect("/")

        returned_doc = (request.GET.get("doc") or "").strip()
        sent_doc     = (pending_eimzo.get("doc") or "").strip()

        # Provayder aslida qaysi parametrlarni qaytarishini bilish uchun (imzo tekshiruvini qo'shish uchun kerak)
        logger.info("E-IMZO return: user=%s params=%s", request.user.pk, sorted(request.GET.keys()))

        # Imzolash sessiyasi eskirgan bo'lsa (uzoq vaqt oldin boshlangan) — qabul qilinmaydi
        started = int(pending_eimzo.get("ts") or 0)
        if not started or time.time() - started > getattr(settings, "EIMZO_PENDING_TTL", 900):
            messages.info(request, "Imzolash muddati tugagan. Qaytadan urinib ko'ring")
            return redirect(pending_eimzo.get("redirect_url") or "/")

        # EIMZO_REQUIRE_DOC=1 bo'lsa provayder `doc` ni qaytarishi shart (to'g'ridan-to'g'ri ochib o'tib bo'lmaydi)
        if getattr(settings, "EIMZO_REQUIRE_DOC", False) and not returned_doc:
            messages.info(request, "Imzo tasdig'i kelmadi")
            return redirect(pending_eimzo.get("redirect_url") or "/")

        if returned_doc and sent_doc and not secrets.compare_digest(returned_doc, sent_doc):
            messages.info(request, "Imzolash hujjati mos emas")
            return redirect(pending_eimzo.get("redirect_url") or "/")

        role         = pending.get("role")
        message      = (pending.get("message") or "").strip()
        redirect_url = pending.get("redirect_url") or "/"

        req_emp = getattr(request.user, "employee", None)
        if not req_emp:
            messages.info(request, "Employee yo'q")
            return redirect(redirect_url)

        # ---- sender/receiver approve ----
        if role in ("sender", "receiver"):
            deed_id = pending.get("deed_id")
            if not deed_id:
                raise PermissionDenied("Deed yo'q")

            approver_name = getattr(req_emp, "full_name", None) or str(req_emp)

            with transaction.atomic():
                deed = get_object_or_404(Deed.objects.select_for_update(), pk=int(deed_id))

                if role == "sender" and deed.sender_id != req_emp.id:
                    raise PermissionDenied("Sender emassiz")
                if role == "receiver" and deed.receiver_id != req_emp.id:
                    raise PermissionDenied("Receiver emassiz")
                if not getattr(deed, f"{role}_sent"):
                    raise PermissionDenied("Hujjat hali imzolashga yuborilmagan")

                now = timezone.now()

                if role == "sender":
                    if deed.status_sender != "approved":
                        deed.status_sender  = "approved"
                        deed.message_sender = message or ""
                        deed.date_sender    = now
                        deed.sign_method_sender = "eri"
                        deed.save(update_fields=["status_sender", "message_sender", "date_sender", "sign_method_sender"])
                else:
                    if deed.status_receiver != "approved":
                        deed.status_receiver  = "approved"
                        deed.message_receiver = message or ""
                        deed.date_receiver    = now
                        deed.sign_method_receiver = "eri"
                        deed.save(update_fields=["status_receiver", "message_receiver", "date_receiver", "sign_method_receiver"])

                is_final = (
                    (deed.receiver_id is None and deed.status_sender == "approved")
                    or (
                        deed.receiver_id is not None
                        and deed.status_sender == "approved"
                        and deed.status_receiver == "approved"
                    )
                )
                deed_pk = deed.pk

            if is_final:
                try:
                    deed      = Deed.objects.get(pk=deed_pk)
                    pdf_bytes = deed_to_pdf_bytes(deed)

                    if deed.file:
                        deed.file.delete(save=False)

                    pdf_name = f"akt_{timezone.now().strftime('%Y%m%d')}_{secrets.token_urlsafe(6)}.pdf"
                    deed.file.save(pdf_name, ContentFile(pdf_bytes), save=True)

                    sign_pdf_inplace(
                        pdf_path=deed.file.path,
                        request=request,
                        approver_name=approver_name,
                        deed_id=deed.pk,
                    )
                    messages.success(request, "Hujjat muvaffaqiyatli imzolandi")

                except HtmlPdfError as e:
                    messages.info(request, f"PDF yaratilmadi: {e}")
                    return redirect(redirect_url)
                except TimeoutError as e:
                    messages.info(request, str(e))
                    return redirect(redirect_url)
                except Exception:
                    logger.exception("PDF rebuild/sign error")
                    messages.info(request, "PDF imzolashda xatolik")
                    return redirect(redirect_url)

            clear_session()
            return redirect(redirect_url)

        # ---- consent approve ----
        if role == "consent":
            consent_id = pending.get("consent_id")
            if not consent_id:
                raise PermissionDenied("consent_id yo'q")

            consent = get_object_or_404(
                DeedConsent.objects.select_related("employee__user"),
                pk=int(consent_id)
            )

            if consent.employee.user_id != request.user.id:
                raise PermissionDenied("Ruxsat yo'q")

            if consent.status != "approved":
                consent.status  = "approved"
                consent.message = message or ""
                consent.save(update_fields=["status", "message", "date_edit"])

            clear_session()
            messages.success(request, "Kelishuv muvaffaqiyatli tasdiqlandi")
            return redirect(redirect_url)

        raise PermissionDenied("Noto'g'ri pending turi")

    except PermissionDenied as e:
        messages.info(request, str(e))
        return redirect("/")
    except Exception:
        logger.exception("E-IMZO RETURN ERROR")
        messages.info(request, "Imzolashda xatolik yuz berdi. Qaytadan urinib ko'ring.")
        return redirect("/")
    finally:
        clear_session()


def exchange_code_for_token(code: str, code_verifier: str, redirect_uri: str) -> dict:
    auth = base64.b64encode(
        f"{settings.SSO_CLIENT_ID}:{settings.SSO_CLIENT_SECRET}".encode()
    ).decode()

    data = {
        "grant_type":    "authorization_code",
        "code":          code,
        "code_verifier": code_verifier,
        "redirect_uri":  redirect_uri,
    }

    try:
        r = requests.post(
            settings.SSO_TOKEN_URL,
            data=data,
            headers={
                "Authorization": f"Basic {auth}",
                "Content-Type":  "application/x-www-form-urlencoded",
            },
            timeout=20,
        )
    except requests.exceptions.RequestException:
        logger.exception("SSO token serveriga ulanib bo'lmadi")
        raise PermissionDenied("SSO serveriga ulanib bo'lmadi. Birozdan keyin qayta urinib ko'ring.")

    if r.status_code != 200:
        logger.error("SSO token olinmadi: %s %s", r.status_code, r.text[:200])
        raise PermissionDenied("SSO kirishni tasdiqlamadi. Qaytadan urinib ko'ring.")

    try:
        return r.json()
    except ValueError:
        raise PermissionDenied("SSO javob JSON emas")


@never_cache
@login_required
def logout(request):
    auth_logout(request)
    return redirect("/sso/login/")