"""Limits on what a request may carry, and what an error may say back."""

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

# Far more than any form or device report needs. Without a limit, someone who
# isn't even signed in could fill the server's memory with one request.
MAX_BODY_BYTES = 2 * 1024 * 1024
# A backup is a whole database. backup_api.py checks who sends it, has its own
# limit, and writes it to disk as it arrives.
OWN_LIMIT = {"/backups/restore"}

# app.serve sets this on each request: the pages and the API have one address.
ONE_ADDRESS = "security_hub.one_address"


class BodyLimit:
    """Read a request's body up to the limit, then hand it on. 413 for more, before anything looks at it."""

    def __init__(self, app, max_bytes: int = MAX_BODY_BYTES):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        # The path without the "/api" that app.serve puts in front of it.
        if scope["type"] != "http" or scope["path"].removeprefix(scope.get("root_path", "")) in OWN_LIMIT:
            return await self.app(scope, receive, send)

        declared = next((value for name, value in scope["headers"] if name == b"content-length"), b"")
        messages, size = [], int(declared) if declared.isdigit() else 0
        if size <= self.max_bytes:
            size = 0
            while True:
                message = await receive()
                messages.append(message)
                size += len(message.get("body", b""))
                if size > self.max_bytes or not message.get("more_body"):
                    break
        if size > self.max_bytes:
            response = JSONResponse({"detail": "That's too much to send at once."}, status_code=413, headers={"Connection": "close"})
            return await response(scope, receive, send)

        async def replay():
            return messages.pop(0) if messages else await receive()

        await self.app(scope, replay, send)


class DevelopmentCORS(CORSMiddleware):
    """Lets the development page (npm run dev, on its own port) use the API.

    Off under app.serve. There the pages come from the same address, so trusting
    localhost:5173 would only let whatever else runs there read someone's data.
    """

    async def __call__(self, scope, receive, send):
        await (self.app if scope.get(ONE_ADDRESS) else super().__call__)(scope, receive, send)


async def say_what_was_wrong(_request: Request, error: RequestValidationError) -> JSONResponse:
    """FastAPI's usual answer, without repeating what was sent: it can be a password, or huge."""
    problems = [{key: value for key, value in problem.items() if key in ("type", "loc", "msg")} for problem in error.errors()]
    return JSONResponse({"detail": problems}, status_code=422)
