"""Firebase authentication integration points and role-based access helpers."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from fastapi import Depends, Header, Request, WebSocket

from cedalion.core.config import Settings
from cedalion.core.exceptions import AuthenticationError, AuthorizationError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AuthContext:
    """Authenticated caller identity and role context."""

    uid: str
    role: str
    auth_mode: str
    authenticated: bool
    email: str | None = None


class FirebaseAuthVerifier:
    """Wrapper around firebase_admin.auth supporting disabled/optional/required modes."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._initialized = False

    def initialize(self) -> bool:
        """Initialize Firebase Admin SDK when credentials or project ID are configured."""
        if self._settings.auth_mode == "disabled":
            return False

        try:
            import firebase_admin
            from firebase_admin import credentials

            if firebase_admin._apps:
                self._initialized = True
                return True

            if self._settings.firebase_credentials_path:
                cred_path = Path(self._settings.firebase_credentials_path)
                if not cred_path.exists():
                    logger.warning("Firebase credentials file not found at %s", cred_path)
                    return False
                cred = credentials.Certificate(str(cred_path))
                firebase_admin.initialize_app(cred)
                self._initialized = True
                return True

            if self._settings.firebase_project_id:
                firebase_admin.initialize_app(
                    options={"projectId": self._settings.firebase_project_id}
                )
                self._initialized = True
                return True
        except Exception as exc:
            logger.warning("Firebase Admin initialization failed: %s", type(exc).__name__)
        return False

    @property
    def is_initialized(self) -> bool:
        return self._initialized

    def verify_bearer_token(self, authorization: str | None) -> AuthContext:
        """Verify an HTTP/WS Bearer token according to configured auth_mode."""
        mode = self._settings.auth_mode

        if mode == "disabled":
            return AuthContext(
                uid="local-dev-user",
                role="dev_bypass",
                auth_mode="disabled",
                authenticated=False,
            )

        if not authorization:
            if mode == "optional":
                return AuthContext(
                    uid="anonymous",
                    role="guest",
                    auth_mode="optional",
                    authenticated=False,
                )
            raise AuthenticationError("Missing Authorization Bearer token.")

        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            raise AuthenticationError("Authorization header must use Bearer scheme.")

        raw_token = token.strip()
        supabase_configured = bool(
            self._settings.supabase_jwt_secret
            or (self._settings.supabase_url and self._settings.supabase_anon_key)
        )

        if not self._initialized:
            self.initialize()

        if self._initialized:
            try:
                from firebase_admin import auth as firebase_auth

                decoded = firebase_auth.verify_id_token(raw_token)
                role = str(decoded.get("role") or decoded.get("cedalion_role") or "patient")
                return AuthContext(
                    uid=str(decoded["uid"]),
                    role=role,
                    auth_mode=mode,
                    authenticated=True,
                    email=decoded.get("email"),
                )
            except Exception as exc:
                if not supabase_configured:
                    logger.warning("Token verification failed: %s", type(exc).__name__)
                    raise AuthenticationError("Invalid or expired Firebase ID token.") from exc

        if supabase_configured:
            return self._verify_supabase_token(raw_token, mode)

        raise AuthenticationError("No authentication provider is initialized on server.")

    @staticmethod
    def _extract_supabase_role(claims: dict) -> str:
        user_meta = claims.get("user_metadata") if isinstance(claims.get("user_metadata"), dict) else {}
        app_meta = claims.get("app_metadata") if isinstance(claims.get("app_metadata"), dict) else {}
        candidate = (
            claims.get("cedalion_role")
            or user_meta.get("role")
            or app_meta.get("role")
            or claims.get("role")
        )
        if candidate in {"doctor", "patient", "admin"}:
            return str(candidate)
        return "patient"

    def _verify_supabase_token(self, token: str, mode: str) -> AuthContext:
        """Verify a Supabase JWT locally (HS256 secret) or via Supabase Auth API."""
        if self._settings.supabase_jwt_secret:
            try:
                import jwt

                decoded = jwt.decode(
                    token,
                    self._settings.supabase_jwt_secret,
                    algorithms=["HS256"],
                    options={"verify_aud": False},
                )
                uid = str(decoded.get("sub") or "")
                if not uid:
                    raise AuthenticationError("Supabase JWT missing 'sub' claim.")
                return AuthContext(
                    uid=uid,
                    role=self._extract_supabase_role(decoded),
                    auth_mode=mode,
                    authenticated=True,
                    email=decoded.get("email"),
                )
            except AuthenticationError:
                raise
            except Exception as exc:
                logger.warning("Supabase JWT verification failed: %s", type(exc).__name__)
                raise AuthenticationError("Invalid or expired Supabase bearer token.") from exc

        if self._settings.supabase_url and self._settings.supabase_anon_key:
            try:
                import httpx

                resp = httpx.get(
                    f"{self._settings.supabase_url.rstrip('/')}/auth/v1/user",
                    headers={
                        "Authorization": f"Bearer {token}",
                        "apikey": self._settings.supabase_anon_key,
                    },
                    timeout=5.0,
                )
                if resp.status_code != 200:
                    raise AuthenticationError("Supabase Auth rejected bearer token.")
                user_json = resp.json()
                uid = str(user_json.get("id") or "")
                if not uid:
                    raise AuthenticationError("Supabase user payload missing 'id'.")
                return AuthContext(
                    uid=uid,
                    role=self._extract_supabase_role(user_json),
                    auth_mode=mode,
                    authenticated=True,
                    email=user_json.get("email"),
                )
            except AuthenticationError:
                raise
            except Exception as exc:
                logger.warning("Supabase Auth lookup failed: %s", type(exc).__name__)
                raise AuthenticationError("Unable to validate Supabase bearer token.") from exc

        raise AuthenticationError("Supabase authentication is not configured.")


def get_auth_verifier(request: Request) -> FirebaseAuthVerifier:
    """FastAPI dependency returning the app container's FirebaseAuthVerifier."""
    return request.app.state.container.auth_verifier


def get_current_user(
    authorization: str | None = Header(default=None),
    verifier: FirebaseAuthVerifier = Depends(get_auth_verifier),
) -> AuthContext:
    """FastAPI dependency resolving the current authenticated user."""
    return verifier.verify_bearer_token(authorization)


def require_roles(*allowed_roles: str) -> Callable[[AuthContext], AuthContext]:
    """Role enforcement dependency; allows dev_bypass only when auth_mode is disabled."""

    def _checker(user: AuthContext = Depends(get_current_user)) -> AuthContext:
        if user.auth_mode == "disabled":
            return user
        if user.role not in allowed_roles:
            raise AuthorizationError(
                f"Role '{user.role}' is not permitted for this operation.",
                details={"allowed_roles": list(allowed_roles)},
            )
        return user

    return _checker


def authenticate_websocket(websocket: WebSocket, settings: Settings) -> AuthContext:
    """Authenticate a WebSocket connection via Authorization header or `token` query param."""
    verifier = getattr(getattr(websocket.app.state, "container", None), "auth_verifier", None)
    if verifier is None:
        verifier = FirebaseAuthVerifier(settings)
    auth_header = websocket.headers.get("authorization")
    if not auth_header:
        token_param = websocket.query_params.get("token")
        if token_param:
            auth_header = f"Bearer {token_param}"
    return verifier.verify_bearer_token(auth_header)
