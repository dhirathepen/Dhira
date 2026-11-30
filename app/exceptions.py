class HttpError(Exception):
    def __init__(self, status: int, message: str, fields: dict[str, str] | None = None):
        super().__init__(message)
        self.status = status
        self.fields = fields or {}


class ValidationError(HttpError):
    def __init__(self, message: str, fields: dict[str, str]):
        super().__init__(400, message, fields)
