from fastapi import Request
from fastapi.responses import JSONResponse


class APIError(Exception):
    """Error with a stable machine-readable code (docs/API_CONTRACTS.md)."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


async def api_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, APIError)
    return JSONResponse(status_code=exc.status, content={"error": {"code": exc.code, "message": exc.message}})
