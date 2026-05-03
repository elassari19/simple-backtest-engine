"""Authentication and authorization module with Clerk JWT support."""

import os
from typing import Optional
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel


class User(BaseModel):
    """Authenticated user context."""

    id: UUID
    workspace_id: UUID
    email: str
    role: str = "user"


class AuthService:
    """JWT-based authentication using Clerk."""

    def __init__(self):
        self.clerk_secret_key = os.getenv("CLERK_SECRET_KEY", "")
        self.clerk_jwt_key = os.getenv("CLERK_JWT_KEY", "")
        self._public_key: Optional[str] = None

    async def get_current_user(self, request: Request) -> User:
        """Extract and validate JWT from request, return User context."""
        auth_header = request.headers.get("authorization", "")
        
        if not auth_header.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Missing or invalid token")
        
        token = auth_header.replace("Bearer ", "")
        
        try:
            payload = await self._verify_jwt(token)
        except Exception:
            raise HTTPException(status_code=401, detail="Invalid token")
        
        user_id = payload.get("sub")
        email = payload.get("email", payload.get("email_address", ""))
        
        workspace_id = payload.get("workspace_id")
        if workspace_id:
            workspace_id = UUID(workspace_id)
        else:
            workspace_id = UUID(int=0)
        
        role = payload.get("role", "user")
        
        return User(
            id=UUID(user_id) if user_id else UUID(int=0),
            workspace_id=workspace_id,
            email=email,
            role=role,
        )

    async def _verify_jwt(self, token: str) -> dict:
        """Verify JWT token against Clerk's public key."""
        import jwt
        
        if not self._public_key:
            await self._fetch_public_key()
        
        try:
            payload = jwt.decode(
                token,
                self._public_key,
                algorithms=["RS256"],
                audience=self.clerk_jwt_key,
            )
            return payload
        except jwt.InvalidTokenError:
            raise HTTPException(status_code=401, detail="Invalid token")

    async def _fetch_public_key(self) -> None:
        """Fetch Clerk's public key for JWT verification."""
        import requests
        
        if not self.clerk_secret_key:
            return
        
        try:
            response = requests.get(
                "https://api.clerk.com/v1/.well-known/jwks",
                headers={"Authorization": f"Bearer {self.clerk_secret_key}"},
                timeout=10,
            )
            if response.status_code == 200:
                jwks = response.json()
                jwks_key = jwks.get("keys", [])[0]
                self._public_key = self._construct_public_key(jwks_key)
        except Exception:
            pass

    def _construct_public_key(self, jwks_key: dict) -> str:
        """Construct PEM public key from JWKS key."""
        n = int(jwks_key["n"], 16)
        e = int(jwks_key["e"], 16)
        
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.backends import default_backend
        
        public_numbers = __import__("cryptography.hazmat.primitives.asymmetric.rsa").primitives.asymmetric.rsa.RSAPublicNumbers(e, n)
        public_key = public_numbers.public_key(default_backend())
        
        pem = public_key.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        
        return pem.decode()


def get_auth_service() -> AuthService:
    """Dependency to get auth service."""
    return AuthService()


async def get_current_user(
    auth_service: AuthService = Depends(get_auth_service),
) -> User:
    """Dependency to get current authenticated user."""
    return await auth_service.get_current_user(Request)


async def require_role(role: str) -> User:
    """Dependency to require specific role."""
    async def role_checker(user: User = Depends(get_current_user)) -> User:
        if user.role != role and user.role != "admin":
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return user
    return await role_checker()