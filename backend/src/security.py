# src/security.py
import os
from typing import Optional
from fastapi import Header, HTTPException, status

API_KEY = os.getenv("API_KEY", "change_me")

def api_key_guard(x_api_key: Optional[str] = Header(default=None)) -> bool:
    """
    Simple API key guard for edge calls.
    Usage (dependency):
      @router.get(..., dependencies=[Depends(api_key_guard)])
    """
    if not x_api_key or x_api_key != API_KEY:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key",
        )
    return True

# Opcionalmente exportamos explícito
__all__ = ["api_key_guard"]

