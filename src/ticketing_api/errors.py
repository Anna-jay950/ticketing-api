import secrets
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from ticketing_api.logging_setup import logger


def error_reply(status: int, message: str, **extra):
    return JSONResponse(
        status_code=status,
        content={"error": {"status": status, "message": message, **extra}},
    )


def add_error_handlers(app):
    @app.exception_handler(StarletteHTTPException)
    def refused(request, exc):
        logger.warning(
            "request_refused",
            extra={
                "details": {
                    "path": request.url.path,
                    "status": exc.status_code,
                    "message": exc.detail,
                }
            },
        )
        return error_reply(exc.status_code, exc.detail)

    @app.exception_handler(RequestValidationError)
    def bad_input(request, exc):
        problems = [
            {"loc": list(err["loc"]), "msg": err["msg"]}
            for err in exc.errors()
        ]
        logger.warning(
            "validation_failed",
            extra={
                "details": {
                    "path": request.url.path,
                    "status": 422,
                    "problems": problems,
                }
            },
        )
        return error_reply(422, "Invalid request", problems=problems)

    @app.exception_handler(Exception)
    def crashed(request, exc):
        error_id = secrets.token_hex(4)
        logger.error(
            "unexpected_error",
            exc_info=exc,
            extra={
                "details": {
                    "path": request.url.path,
                    "error_id": error_id,
                }
            },
        )
        return error_reply(500, "Something went wrong", error_id=error_id)