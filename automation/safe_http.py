"""HTTPS-only GitHub transport with explicit artifact redirect credential isolation."""
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


def _validate(url, artifact_redirect=False):
    parts = urlsplit(url)
    host = (parts.hostname or '').lower()
    allowed = host == 'api.github.com'
    if artifact_redirect:
        allowed |= any(host.endswith(suffix) for suffix in
                       ('.blob.core.windows.net', '.actions.githubusercontent.com', '.s3.amazonaws.com'))
    if (parts.scheme != 'https' or not allowed or parts.username is not None
            or parts.password is not None or parts.port not in (None, 443) or parts.fragment):
        raise ValueError('Only approved HTTPS GitHub endpoints are permitted')


class ArtifactRedirectHandler(HTTPRedirectHandler):
    def __init__(self, allow_artifact=False):
        self.allow_artifact = allow_artifact

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not self.allow_artifact:
            raise ValueError('GitHub REST redirects require explicit review')
        _validate(newurl, artifact_redirect=True)
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is not None:
            # A signed storage URL needs no GitHub bearer token, even on a same-host hop.
            names = set(redirected.headers) | set(redirected.unredirected_hdrs)
            for name in names:
                if name.lower() in ('authorization', 'cookie', 'cookie2', 'proxy-authorization'):
                    redirected.remove_header(name)
        return redirected


def open_api(request, timeout=30):
    if isinstance(request, str):
        request = Request(request)
    _validate(request.full_url)
    return build_opener(ArtifactRedirectHandler()).open(request, timeout=timeout)


def open_artifact(request, timeout=30):
    if isinstance(request, str):
        request = Request(request)
    _validate(request.full_url)
    return build_opener(ArtifactRedirectHandler(allow_artifact=True)).open(request, timeout=timeout)
