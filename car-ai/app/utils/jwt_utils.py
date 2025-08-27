from datetime import datetime, timedelta
from typing import Optional, Dict, Any
from jose import JWTError, jwt
from bson import ObjectId
from ..config import settings


def create_access_token(
    data: Dict[str, Any],
    expires_delta: Optional[timedelta] = None
) -> str:
    to_encode = data.copy()
    
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=settings.jwt_expires_min)
    
    to_encode.update({
        "exp": expire,
        "iss": settings.jwt_issuer,
        "iat": datetime.utcnow()
    })
    
    encoded_jwt = jwt.encode(
        to_encode,
        settings.jwt_secret,
        algorithm="HS256"
    )
    return encoded_jwt


def decode_access_token(token: str) -> Optional[Dict[str, Any]]:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=["HS256"],
            issuer=settings.jwt_issuer
        )
        return payload
    except JWTError:
        return None


def create_user_token(user_id: ObjectId, email: str) -> str:
    return create_access_token({
        "sub": str(user_id),
        "email": email,
        "type": "access"
    })


def get_user_id_from_token(token: str) -> Optional[str]:
    payload = decode_access_token(token)
    if payload:
        return payload.get("sub")
    return None