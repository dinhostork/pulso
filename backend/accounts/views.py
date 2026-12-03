"""Login, logout and current-user endpoints (issue #6, ADR-0009)."""

import logging
from time import monotonic

from rest_framework import status
from rest_framework.exceptions import Throttled
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView

from api.http import PrivateAPIView, bounded_json_body, validation_error

from .application import set_display_name
from .domain import InvalidDisplayName, normalize_display_name
from .serializers import (
    CurrentUserSerializer,
    LoginSerializer,
    LogoutSerializer,
    RefreshSerializer,
)


class LoginView(APIView):
    """Exchange a username/password for an access/refresh token pair."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LoginSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        refresh = RefreshToken.for_user(serializer.validated_data["user"])
        return Response(
            {"access": str(refresh.access_token), "refresh": str(refresh)},
            status=status.HTTP_200_OK,
        )


class LogoutView(APIView):
    """Blacklist a refresh token so it can no longer mint access tokens.

    Requires only the refresh token, not a valid access token: possession
    of the refresh token is itself sufficient authority to invalidate it,
    the same trust model /auth/refresh/ already relies on. See ADR-0009 for
    the resulting residual-validity window on the paired access token.
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            RefreshToken(serializer.validated_data["refresh"]).blacklist()
        except TokenError:
            return Response(
                {"detail": "Invalid or already invalidated refresh token."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(status=status.HTTP_205_RESET_CONTENT)


class RefreshView(TokenRefreshView):
    """SimpleJWT's refresh endpoint; a deleted account's token is a 401, not a 500."""

    serializer_class = RefreshSerializer


class ProfileWriteThrottle(ScopedRateThrottle):
    def allow_request(self, request, view):
        return request.method != "PATCH" or super().allow_request(request, view)


logger = logging.getLogger("pulso.accounts")


class CurrentUserView(PrivateAPIView):
    """Return the minimal identity of the authenticated account."""

    permission_classes = [IsAuthenticated]

    throttle_classes = [ProfileWriteThrottle]
    throttle_scope = "profile_writes"

    @staticmethod
    def _log_update(started_at, outcome):
        logger.info(
            "profile_update",
            extra={"outcome": outcome, "duration_ms": round((monotonic() - started_at) * 1000)},
        )

    def initial(self, request, *args, **kwargs):
        started_at = monotonic()
        try:
            super().initial(request, *args, **kwargs)
        except Throttled:
            self._log_update(started_at, "rate_limited")
            raise

    def get(self, request):
        return Response(CurrentUserSerializer(request.user).data)

    def patch(self, request):
        started_at = monotonic()
        body, error = bounded_json_body(request)
        if error is not None:
            self._log_update(started_at, "invalid")
            return error
        if set(body) != {"display_name"}:
            self._log_update(started_at, "invalid")
            return validation_error({"body": ["Expected exactly the display_name field."]})
        try:
            name = normalize_display_name(body["display_name"])
        except InvalidDisplayName as exc:
            self._log_update(started_at, "invalid")
            return validation_error({"display_name": [str(exc)]})
        account, changed = set_display_name(request.user, name)
        self._log_update(started_at, "updated" if changed else "unchanged")
        return Response(CurrentUserSerializer(account).data)
