"""Errors the service layer raises. Routes turn them into messages or JSON."""


class AppError(Exception):
    status = 400

    def __init__(self, message: str, field: str | None = None):
        super().__init__(message)
        self.message = message
        self.field = field


class ValidationError(AppError):
    status = 400


class PermissionDenied(AppError):
    status = 403


class NotFound(AppError):
    status = 404


class NotLoggedIn(AppError):
    status = 401
