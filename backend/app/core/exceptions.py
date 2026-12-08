"""Application-level exception hierarchy."""

from fastapi import HTTPException


class AppError(Exception):
    pass


class NotFoundError(AppError):
    def __init__(self, resource: str, identifier: str | int) -> None:
        self.resource, self.identifier = resource, identifier
        super().__init__(f"{resource} not found: {identifier}")


class ValidationError(AppError):
    pass


class ConflictError(AppError):
    pass


def not_found_response(resource: str, identifier: str | int) -> HTTPException:
    return HTTPException(404, f"{resource} not found: {identifier}")


def conflict_response(detail: str) -> HTTPException:
    return HTTPException(409, detail)
