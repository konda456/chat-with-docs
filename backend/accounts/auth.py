from rest_framework.authentication import SessionAuthentication


class SessionAuth(SessionAuthentication):
    """Same as DRF's SessionAuthentication, but unauthenticated requests get 401 (not 403),
    so the frontend can tell "not logged in" apart from "forbidden"."""

    def authenticate_header(self, request):
        return "Session"
