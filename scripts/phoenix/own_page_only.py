"""Keeps other web pages away from the trace viewer, and the viewer on this Mac.

The viewer holds the text of your chats and asks for no password. Phoenix
loads the class here, which the start script names in a setting.
"""

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response

# The names a browser on this Mac reaches the viewer by.
_THIS_MAC = frozenset({"127.0.0.1", "localhost"})
# The viewer's page may load and ask only the viewer itself, and no other
# page may show it in a frame. The viewer shows a message's Markdown, so
# without this a picture named in a web page the agent read would be asked
# for at another host, with any text of the chat in its address. The page
# has scripts and styles written into it, and makes workers and pictures
# from its own data, so those stay allowed.
_POLICY = (
    "default-src 'self' 'unsafe-inline' 'unsafe-eval' data: blob:;"
    " object-src 'none'; base-uri 'self'; form-action 'self';"
    " frame-ancestors 'none'"
)


class OwnPageOnly(BaseHTTPMiddleware):
    """Answers only requests made to this Mac by name, and limits the page.

    A web site can have its own name lead to 127.0.0.1. Your browser then
    takes the viewer for a part of that site and lets the site read it. The
    request still carries the site's name, so it is refused here.
    """

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        """Refuse a request made to another name, or answer it with the policy."""
        # The header itself, because `request.url` takes the server's own
        # address in place of a name it cannot parse.
        if request.headers.get("host", "").partition(":")[0] not in _THIS_MAC:
            return PlainTextResponse("This viewer answers only on this Mac.", 403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = _POLICY
        return response
