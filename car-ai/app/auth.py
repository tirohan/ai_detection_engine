import logging
from typing import Dict, Any, List
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from .utils.jwt import jwt_auth
from .config import settings

logger = logging.getLogger(__name__)

security = HTTPBearer()


async def verify_jwt_token(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> Dict[str, Any]:
    """
    Verify JWT token and return payload.
    
    Validates:
    - Token signature
    - Issuer (iss) 
    - Audience (aud)
    - Expiration (exp)
    - Not before (nbf)
    """
    try:
        token = credentials.credentials
        payload = await jwt_auth.verify_token(token)
        
        if payload is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token",
                headers={"WWW-Authenticate": "Bearer"},
            )
        
        return payload
        
    except Exception as e:
        logger.warning(f"Token verification failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
            headers={"WWW-Authenticate": "Bearer"},
        )


def require_scopes(required_scopes: List[str]):
    """
    Dependency factory for scope-based authorization.
    
    Args:
        required_scopes: List of required scopes
        
    Returns:
        FastAPI dependency function
    """
    async def check_scopes(
        token_data: Dict[str, Any] = Depends(verify_jwt_token)
    ) -> Dict[str, Any]:
        """Check if token has required scopes"""
        
        if not jwt_auth.verify_scopes(token_data, required_scopes):
            missing_scopes = set(required_scopes) - set(token_data.get("scopes", []))
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Insufficient permissions. Missing scopes: {list(missing_scopes)}",
            )
        
        return token_data
    
    return check_scopes