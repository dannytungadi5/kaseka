"""Talking to Box through the Sprites connector gateway.

The gateway holds the token. The Sprite holds a connection id, which is not a
secret, and sends no Authorization header. Everything here is one HTTP call with
retry and backoff, because a demo that dies on an expired token is a demo that
never happened.
"""
import json
import secrets
import time
import urllib.error
import urllib.request

RETRY_STATUS = {429, 500, 502, 503, 504}


class BoxError(RuntimeError):
    """Anything the connector did not do."""


class ReconnectRequired(BoxError):
    """The grant lapsed or the token was rejected. The case page shows a reconnect state."""


class PermissionDenied(BoxError):
    """The grant exists but does not cover this call. Not retryable, not fatal to the case."""


class NotFound(BoxError):
    """The path is not there. For the upload host this is the answer to check 2."""


def multipart(attributes, filename, content, content_type="text/plain"):
    boundary = "kaseka" + secrets.token_hex(12)
    head = (
        '--%s\r\nContent-Disposition: form-data; name="attributes"\r\n\r\n%s\r\n'
        '--%s\r\nContent-Disposition: form-data; name="file"; filename="%s"\r\n'
        "Content-Type: %s\r\n\r\n"
    ) % (boundary, json.dumps(attributes), boundary, filename, content_type)
    tail = "\r\n--%s--\r\n" % boundary
    body = head.encode("utf-8") + content + tail.encode("utf-8")
    return body, "multipart/form-data; boundary=%s" % boundary


class GatewayClient:
    def __init__(self, base, connection_id, upload_prefix="", timeout=25, attempts=3, backoff=0.4, sleep=time.sleep):
        self.base = base.rstrip("/")
        self.connection_id = connection_id
        self.upload_prefix = (upload_prefix or "").strip("/")
        self.timeout = timeout
        self.attempts = max(1, int(attempts))
        self.backoff = backoff
        self.sleep = sleep
        self.calls = []

    def url(self, path, upload=False):
        root = "%s/box/%s" % (self.base, self.connection_id)
        if upload and self.upload_prefix:
            return "%s/%s/%s" % (root, self.upload_prefix, path.lstrip("/"))
        return "%s/%s" % (root, path.lstrip("/"))

    def request(self, method, path, upload=False, data=None, headers=None, expect=(200,)):
        url = self.url(path, upload=upload)
        last = None
        for attempt in range(self.attempts):
            request = urllib.request.Request(url, data=data, method=method)
            for key, value in (headers or {}).items():
                request.add_header(key, value)
            started = time.time()
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    body = response.read()
                    self.calls.append(
                        {"method": method, "path": path, "upload": upload, "status": response.status,
                         "ms": int((time.time() - started) * 1000), "attempt": attempt + 1}
                    )
                    return response.status, body
            except urllib.error.HTTPError as error:
                body = error.read()
                self.calls.append(
                    {"method": method, "path": path, "upload": upload, "status": error.code,
                     "ms": int((time.time() - started) * 1000), "attempt": attempt + 1}
                )
                last = (error.code, body)
                if error.code in RETRY_STATUS and attempt < self.attempts - 1:
                    self.sleep(self.backoff * (2 ** attempt))
                    continue
                break
            except urllib.error.URLError as error:
                last = (0, str(error).encode())
                if attempt < self.attempts - 1:
                    self.sleep(self.backoff * (2 ** attempt))
                    continue
                break
        status, body = last or (0, b"")
        snippet = body[:300].decode("utf-8", "replace")
        if status == 401:
            raise ReconnectRequired("Box rejected the token (401). Reconnect the connector. %s" % snippet)
        if status == 403:
            raise PermissionDenied("Box refused this path (403). %s" % snippet)
        if status == 404:
            raise NotFound("Not there (404): %s" % path)
        raise BoxError("Box call failed (%s) on %s %s: %s" % (status, method, path, snippet))
