import time

REFRESH_EVERY = 5 * 60      # soniya
_STAMP = "_refreshed"


class SessionRefreshMiddleware:
    """
    Faol foydalanuvchining sessiyasi uzayib boradi, lekin bazaga HAR so'rovda emas, 5 daqiqada bir marta yoziladi
    (avvalgi SESSION_SAVE_EVERY_REQUEST: har bir API so'rovi — bazaga ortiqcha yozuv, parallel so'rovlar bir-birining
    sessiyasini ustidan yozib yuborishi ham mumkin edi).
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        session = getattr(request, "session", None)
        # Faqat kirgan foydalanuvchi: mehmon uchun yangi sessiya ochilmaydi, JWT so'rovda sessiya umuman o'qilmaydi
        if session is not None and session.session_key and "_auth_user_id" in session:
            now = int(time.time())
            if now - session.get(_STAMP, 0) >= REFRESH_EVERY:
                session[_STAMP] = now
        return response
