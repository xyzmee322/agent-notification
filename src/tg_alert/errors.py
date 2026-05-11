class PublicError(Exception):
    """Ошибка с безопасным текстом для клиента."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


class RateLimitExceeded(PublicError):
    """Превышен лимит запросов."""

    def __init__(self) -> None:
        super().__init__(429, "Слишком много запросов. Повторите позже")
