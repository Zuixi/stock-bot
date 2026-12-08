"""Core utilities for Auth Service."""

from fastapi import HTTPException


def http_error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})
