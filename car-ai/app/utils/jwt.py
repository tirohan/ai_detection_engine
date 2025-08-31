import asyncio
import httpx
import jwt
import logging
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from pydantic import BaseModel
import json

from ..config import settings

logger = logging.getLogger(__name__)


class JWK(BaseModel):
    """JSON Web Key model"""
    kty: str
    use: Optional[str] = None
    key_ops: Optional[List[str]] = None
    alg: Optional[str] = None
    kid: Optional[str] = None
    x5c: Optional[List[str]] = None
    x5t: Optional[str] = None
    n: Optional[str] = None
    e: Optional[str] = None


class JWKSResponse(BaseModel):
    """JWKS response model"""
    keys: List[JWK]


class JWKSCache:
    """In-memory cache for JWKS keys with rotation support"""
    
    def __init__(self):
        self._keys: Dict[str, Any] = {}
        self._last_fetch: Optional[datetime] = None
        self._cache_duration = timedelta(hours=1)  # Cache for 1 hour
        self._client = httpx.AsyncClient(timeout=30.0)
        self._lock = asyncio.Lock()
    
    async def get_key(self, kid: str) -> Optional[Any]:
        """Get signing key by key ID"""
        async with self._lock:
            # Check if we need to refresh the cache
            if (not self._last_fetch or 
                datetime.utcnow() - self._last_fetch > self._cache_duration or
                kid not in self._keys):
                await self._fetch_keys()
            
            return self._keys.get(kid)
    
    async def _fetch_keys(self) -> None:
        """Fetch keys from JWKS endpoint"""
        if not settings.jwt_jwks_url:
            return
        
        try:
            response = await self._client.get(settings.jwt_jwks_url)
            response.raise_for_status()
            
            jwks_data = response.json()
            jwks = JWKSResponse(**jwks_data)
            
            # Convert JWK to RSA public keys
            new_keys = {}
            for jwk_data in jwks.keys:
                if jwk_data.kty == "RSA" and jwk_data.kid:
                    try:
                        # Convert JWK to RSA public key
                        key = jwt.algorithms.RSAAlgorithm.from_jwk(json.dumps(jwk_data.dict()))
                        new_keys[jwk_data.kid] = key
                    except Exception as e:
                        logger.warning(f"Failed to convert JWK {jwk_data.kid}: {e}")
            
            self._keys = new_keys
            self._last_fetch = datetime.utcnow()
            logger.info(f"Loaded {len(new_keys)} keys from JWKS endpoint")
            
        except Exception as e:
            logger.error(f"Failed to fetch JWKS: {e}")
            # Keep existing keys on failure
    
    async def close(self) -> None:
        """Close HTTP client"""
        await self._client.aclose()


class JWTAuth:
    """JWT authentication handler with JWKS and HMAC support"""
    
    def __init__(self):
        self.jwks_cache = JWKSCache() if settings.jwt_jwks_url else None
    
    async def verify_token(self, token: str) -> Optional[Dict[str, Any]]:
        """Verify JWT token and return payload"""
        try:
            # First, decode without verification to get the header
            unverified_header = jwt.get_unverified_header(token)
            
            if self.jwks_cache:
                # JWKS mode - use public key cryptography
                kid = unverified_header.get("kid")
                if not kid:
                    logger.warning("JWT token missing 'kid' header")
                    return None
                
                key = await self.jwks_cache.get_key(kid)
                if not key:
                    logger.warning(f"No key found for kid: {kid}")
                    return None
                
                algorithm = unverified_header.get("alg", "RS256")
                
            else:
                # HMAC mode - use shared secret
                if not settings.jwt_secret:
                    logger.error("No JWT secret configured")
                    return None
                
                key = settings.jwt_secret
                algorithm = "HS256"
            
            # Verify the token
            payload = jwt.decode(
                token,
                key,
                algorithms=[algorithm],
                audience=settings.jwt_audience,
                issuer=settings.jwt_issuer,
                options={
                    "verify_exp": True,
                    "verify_iat": True,
                    "verify_nbf": True,
                    "verify_aud": True,
                    "verify_iss": True,
                }
            )
            
            return payload
            
        except jwt.ExpiredSignatureError:
            logger.warning("JWT token expired")
            return None
        except jwt.InvalidAudienceError:
            logger.warning(f"JWT token invalid audience. Expected: {settings.jwt_audience}")
            return None
        except jwt.InvalidIssuerError:
            logger.warning(f"JWT token invalid issuer. Expected: {settings.jwt_issuer}")
            return None
        except jwt.InvalidTokenError as e:
            logger.warning(f"JWT token invalid: {e}")
            return None
        except Exception as e:
            logger.error(f"Unexpected error verifying JWT: {e}")
            return None
    
    def verify_scopes(self, payload: Dict[str, Any], required_scopes: List[str]) -> bool:
        """Verify that the token has the required scopes"""
        token_scopes = payload.get("scopes", [])
        if isinstance(token_scopes, str):
            token_scopes = token_scopes.split()
        
        return all(scope in token_scopes for scope in required_scopes)
    
    async def close(self) -> None:
        """Close resources"""
        if self.jwks_cache:
            await self.jwks_cache.close()


# Global JWT auth instance
jwt_auth = JWTAuth()


def create_dev_token(
    user_id: str,
    email: str,
    scopes: Optional[List[str]] = None
) -> str:
    """Create a development token (HMAC mode only)"""
    if not settings.jwt_secret:
        raise ValueError("JWT_SECRET required for development tokens")
    
    if scopes is None:
        scopes = ["inspections:read", "inspections:write"]
    
    now = datetime.utcnow()
    payload = {
        "sub": user_id,
        "email": email,
        "scopes": scopes,
        "iat": now,
        "exp": now + timedelta(hours=24),
        "nbf": now,
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
    }
    
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


async def shutdown_jwt_auth() -> None:
    """Shutdown JWT auth resources"""
    await jwt_auth.close()