class BarofitAPIError(Exception):
    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        endpoint: str | None = None,
    ):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.endpoint = endpoint


class BarofitAuthenticationError(BarofitAPIError):
    pass


class BarofitPermissionError(BarofitAPIError):
    pass


class BarofitNotFoundError(BarofitAPIError):
    pass


class BarofitConnectionError(BarofitAPIError):
    pass


class BarofitResponseError(BarofitAPIError):
    pass
