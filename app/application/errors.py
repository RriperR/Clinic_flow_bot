"""Application failures. Transports choose how to report them."""


class ApplicationError(Exception):
    pass


class InvalidInputError(ApplicationError):
    pass


class MissingError(ApplicationError):
    pass


class ConflictError(ApplicationError):
    pass


class DeniedError(ApplicationError):
    pass


class UnauthorizedError(ApplicationError):
    pass


class UnavailableError(ApplicationError):
    pass


class RateLimitError(ApplicationError):
    def __init__(self, retry_after=None):
        super().__init__()
        self.retry_after = retry_after


class UnsupportedMediaError(ApplicationError):
    pass


class TooLargeError(ApplicationError):
    pass
