from fastapi import HTTPException, Depends, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from bson import ObjectId, errors as bson_errors
from typing import Optional
from .utils.jwt_utils import decode_access_token
from .models.users import UserModel
from .deps import get_database


security = HTTPBearer()


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db = Depends(get_database)
) -> dict:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    
    if not credentials or not credentials.credentials:
        raise credentials_exception
    
    payload = decode_access_token(credentials.credentials)
    if payload is None:
        raise credentials_exception
    
    user_id = payload.get("sub")
    if user_id is None:
        raise credentials_exception
    
    try:
        user_object_id = ObjectId(user_id)
    except (bson_errors.InvalidId, TypeError):
        raise credentials_exception
    
    # For externally managed JWT tokens, we'll validate the token structure
    # but not require user lookup in our database
    email = payload.get("email")
    if not email:
        raise credentials_exception
    
    # Return minimal user info from JWT payload
    user = {
        "_id": user_object_id,
        "email": email,
        "is_active": True
    }
    
    return user


async def get_current_user_id(current_user: dict = Depends(get_current_user)) -> ObjectId:
    return current_user["_id"]