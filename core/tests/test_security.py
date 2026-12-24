"""Xavfsizlik: parol terish bloki, PDF tashqi manzillari, fayl havolalari, sessiya va statik kesh."""
import re
import tempfile
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings

from core.login_guard import MAX_FAILURES
from core.middlewares.session_refresh import REFRESH_EVERY
from core.uploads import chat_path, deed_path
from main.html_pdf import _local_asset

ADMIN = "/ivc_service_admin_panel/"


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])     # test tezligi uchun
class LoginGuardTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = get_user_model().objects.create_superuser("boss", "b@b.uz", "To'g'ri-parol-1")

    def _admin(self, password, username="boss", **extra):
        r = self.client.post(f"{ADMIN}login/", {"username": username, "password": password}, **extra)
        ok = r.status_code == 302
        self.client.logout()
        return ok

    def _token(self, password):
        return self.client.post("/api/v1/token/", {"username": "boss", "password": password}, content_type="application/json").status_code

    def test_blocked_everywhere_after_many_failures(self):
        for i in range(MAX_FAILURES):
            self.assertFalse(self._admin("xato", HTTP_X_FORWARDED_FOR=f"10.0.0.{i}"))   # IP almashtirish yordam bermaydi
        self.assertFalse(self._admin("To'g'ri-parol-1"))
        self.assertFalse(self._admin("To'g'ri-parol-1", username="BOSS"))
        self.assertEqual(self._token("To'g'ri-parol-1"), 401)

    def test_api_failures_block_admin_too(self):
        with mock.patch("api.auth_views.LoginThrottle.allow_request", return_value=True):
            for _ in range(MAX_FAILURES):
                self.assertEqual(self._token("xato"), 401)
        self.assertFalse(self._admin("To'g'ri-parol-1"))

    def test_few_mistakes_and_other_users_are_not_blocked(self):
        get_user_model().objects.create_superuser("boshqa", "c@c.uz", "Parol-boshqa-1")
        for _ in range(MAX_FAILURES - 1):
            self._admin("xato")
        self.assertTrue(self._admin("To'g'ri-parol-1"))       # muvaffaqiyatli kirish hisobni nolga tushiradi
        for _ in range(MAX_FAILURES):
            self._admin("xato")
        self.assertTrue(self._admin("Parol-boshqa-1", username="boshqa"))

    def test_attempts_during_block_do_not_extend_it(self):
        for _ in range(MAX_FAILURES):
            self._admin("xato")
        with mock.patch("core.login_guard.cache.incr") as incr, mock.patch("core.login_guard.cache.set") as put:
            self._admin("xato")
        incr.assert_not_called()
        put.assert_not_called()


class SessionRefreshTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_superuser("s", "s@s.uz", "x"))
        self.url = f"{ADMIN}password_change/"

    def _writes(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as ctx:
            self.assertEqual(self.client.get(self.url).status_code, 200)
        return [q for q in ctx if re.match(r"(UPDATE|INSERT).*django_session", q["sql"])]

    def test_session_is_written_once_per_interval(self):
        self.assertTrue(self._writes())
        self.assertFalse(self._writes())
        session = self.client.session
        before = session.get_expiry_date()
        session["_refreshed"] -= REFRESH_EVERY
        session.save()
        self.assertTrue(self._writes())                        # faol foydalanuvchining muddati uzayadi
        self.assertGreaterEqual(self.client.session.get_expiry_date(), before)

    def test_guest_gets_no_session(self):
        self.client.logout()
        r = self.client.get("/api/v1/spa/auth/config/")
        self.assertNotIn(settings.SESSION_COOKIE_NAME, r.cookies)


class PdfAssetTests(SimpleTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root / "media").mkdir()
        (self.root / "media" / "a b.png").write_bytes(b"x")
        (self.root / "sir.txt").write_text("sir")
        ctx = override_settings(MEDIA_ROOT=self.root / "media", SITE_BASE_URL="https://sayt.uz")
        ctx.enable()
        self.addCleanup(ctx.disable)

    def test_only_own_files(self):
        self.assertEqual(_local_asset("https://sayt.uz/media/a%20b.png"), self.root / "media" / "a b.png")
        for url in ("http://127.0.0.1:6379/", "http://169.254.169.254/latest/", "https://boshqa.uz/media/a%20b.png",
                    "file:///etc/passwd", "https://sayt.uz/media/../sir.txt", "https://sayt.uz/media/%2e%2e/sir.txt",
                    "https://sayt.uz/api/v1/me/", "https://sayt.uz@boshqa.uz/media/a%20b.png", "https://sayt.uz/media/yoq.png"):
            self.assertIsNone(_local_asset(url), url)

    def test_pdf_never_opens_network(self):
        try:
            from main.html_pdf import _html_to_pdf_bytes_weasyprint
            import weasyprint  # noqa: F401
        except OSError:
            self.skipTest("Bu kompyuterda WeasyPrint kutubxonalari (GTK) yo'q")
        with mock.patch("socket.socket.connect", side_effect=AssertionError("tarmoqqa chiqdi")) as connect:
            pdf = _html_to_pdf_bytes_weasyprint('<p>Matn</p><img src="http://127.0.0.1:1/a.png">', "Portrait")
        self.assertTrue(pdf.startswith(b"%PDF"))
        connect.assert_not_called()


class UploadPathTests(SimpleTestCase):
    def test_links_cannot_be_guessed_but_names_stay(self):
        for make in (deed_path, chat_path):
            a, b = make(None, "pasport.pdf"), make(None, "pasport.pdf")
            self.assertNotEqual(a, b)
            self.assertTrue(a.endswith("/pasport.pdf"))


class StaticCacheTests(SimpleTestCase):
    def test_only_hashed_files_are_cached_for_long(self):
        test = re.compile(settings.WHITENOISE_IMMUTABLE_FILE_TEST).search
        self.assertTrue(test("/static/spa/assets/index-B3xK_9aQ.js"))
        for path in ("/static/spa/sw.js", "/static/spa/index.html", "/static/css/theme.css", "/static/spa/assets/logo.svg"):
            self.assertFalse(test(path), path)
