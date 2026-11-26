"""Fachliche Fehler. Die API-Schicht übersetzt sie in HTTP-Statuscodes."""


class DomainError(Exception):
    status_code = 400

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotFoundError(DomainError):
    status_code = 404


class ConflictError(DomainError):
    status_code = 409


class RuleViolationError(DomainError):
    status_code = 422


class AuthenticationError(DomainError):
    status_code = 401


class AccessDeniedError(DomainError):
    status_code = 403


class DirectoryUnavailableError(DomainError):
    status_code = 503
