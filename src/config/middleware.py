BUSINESS_APPS = {"accounts", "inventory", "queues"}
BUSINESS_CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)


def business_content_security_policy(get_response):
    def middleware(request):
        response = get_response(request)
        match = request.resolver_match
        if (
            match is not None
            and match.app_name in BUSINESS_APPS
            and response.get("Content-Type", "").startswith("text/html")
        ):
            response.setdefault("Content-Security-Policy", BUSINESS_CONTENT_SECURITY_POLICY)
        return response

    return middleware
