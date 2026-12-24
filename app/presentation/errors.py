from fastapi import HTTPException
from fastapi.exception_handlers import http_exception_handler

from app.application import errors

STATUS = {
    errors.InvalidInputError: 422,
    errors.MissingError: 404,
    errors.ConflictError: 409,
    errors.DeniedError: 403,
    errors.UnauthorizedError: 401,
    errors.UnavailableError: 503,
    errors.RateLimitError: 429,
    errors.UnsupportedMediaError: 415,
    errors.TooLargeError: 413,
}


def as_http(error):
    retry = getattr(error, "retry_after", None)
    headers = {"Retry-After": str(retry)} if retry else None
    return HTTPException(STATUS[type(error)], str(error) or None, headers=headers)


async def application_error(request, error):
    return await http_exception_handler(request, as_http(error))
