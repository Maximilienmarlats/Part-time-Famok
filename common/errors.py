class DomainError(Exception):
    def __init__(self, status: int, detail: str, headers: dict[str, str] | None = None):
        self.status = status
        self.detail = detail
        self.headers = headers
        super().__init__(detail)


def require(value, label: str):
    if value is None:
        raise DomainError(404, f"{label} introuvable")
    return value
