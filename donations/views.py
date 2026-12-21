import hashlib

import structlog
from django.core.cache import cache
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST
from django.views.generic import View
from django.views.generic.detail import DetailView

from donations.models import CharitableDonation
from feedback.identity import submitter_key

logger = structlog.get_logger()


class DonationThankYouView(DetailView):
    template_name = "v3/donation_thank_you.html"
    model = CharitableDonation
    slug_field = "uuid"


@method_decorator(ensure_csrf_cookie, name="dispatch")
class GetTokenView(View):
    """Hands the widget a CSRF token, and the cookie that pairs with it.

    The widget renders on every page, so a token in its markup would set a cookie
    on every page and make each one uncacheable for that visitor. Instead, the form
    ships without one and picks it up here when somebody opens the panel. This is the
    point at which they were going to stop being served from cache anyway.
    """

    def get(self, request):
        return JsonResponse({"token": get_token(request)})


SHIPPING_ESTIMATE_THROTTLE_MESSAGE = (
    "Too many shipping quotes right now. Please wait a few minutes and try again."
)
# Per visitor: a donor entering one address needs a handful of quotes
SHIPPING_ESTIMATE_CLIENT_LIMIT = 20
SHIPPING_ESTIMATE_CLIENT_WINDOW = 10 * 60  # seconds
# Everyone together: protects the Printful quota that real orders also use
SHIPPING_ESTIMATE_GLOBAL_LIMIT = 300
SHIPPING_ESTIMATE_GLOBAL_WINDOW = 60 * 60  # seconds


def shipping_estimate_rate_limited(request):
    """Count a fresh shipping quote against its visitor and against the site.

    Visitors are keyed like feedback submitters: members by account, everyone
    else by the address the CDN or server reports (never X-Forwarded-For, which
    the caller controls). Fails open, like the feedback limit: if Redis is
    down, quoting matters more than counting.
    """
    try:
        # The visitor first, so requests already refused don't use up the
        # site-wide allowance for everyone else
        counters = []
        if identifier := submitter_key(request):
            counters.append(
                (
                    f"shipping_estimate_rate:{identifier}",
                    SHIPPING_ESTIMATE_CLIENT_LIMIT,
                    SHIPPING_ESTIMATE_CLIENT_WINDOW,
                )
            )
        counters.append(
            (
                "shipping_estimate_rate:all",
                SHIPPING_ESTIMATE_GLOBAL_LIMIT,
                SHIPPING_ESTIMATE_GLOBAL_WINDOW,
            )
        )
        for key, limit, window in counters:
            cache.add(key, 0, timeout=window)
            if cache.incr(key) > limit:
                logger.warning("Shipping estimate rate limit reached", counter=key)
                return True
        return False
    except Exception:
        logger.warning(
            "Shipping estimate rate limit unavailable; allowing", exc_info=True
        )
        return False


@method_decorator(require_POST, name="dispatch")
class ShippingEstimateView(View):
    """Quote the thank you shirt's shipping for the address on the donation page.

    POST the page's shipping fields (with the CSRF token); returns
    {"shipping_cents": 535, "shipping": "$5.35"}, or {"errors": {...}} with a
    4xx/503. The quote comes from the same check the donation runs, so it's
    what "cover shipping" adds to the charge. POST keeps the address out of
    URLs and logs. Quotes are cached for an hour by country, state, ZIP and
    shirt, since that's all the price depends on. Fresh quotes are rate
    limited (429 with Retry-After) per visitor and site-wide.
    """

    CACHE_SECONDS = 60 * 60

    def post(self, request):
        from pages.forms import DonationForm

        key_parts = [
            (request.POST.get(name) or "").strip().upper()
            for name in (
                "delivery_country",
                "state",
                "zip",
                "shirt_size",
                "shirt_color",
            )
        ]
        cache_key = (
            "shipping-estimate-"
            + hashlib.sha256("|".join(key_parts).encode()).hexdigest()
        )
        if cached := cache.get(cache_key):
            return JsonResponse(cached)

        # Only fresh quotes count: each one costs several Printful API calls
        if shipping_estimate_rate_limited(request):
            response = JsonResponse(
                {"errors": {"__all__": SHIPPING_ESTIMATE_THROTTLE_MESSAGE}}, status=429
            )
            response["Retry-After"] = str(SHIPPING_ESTIMATE_CLIENT_WINDOW)
            return response

        status, payload = DonationForm().quote_shipping(request.POST)
        if status == 200:
            cache.set(cache_key, payload, self.CACHE_SECONDS)
        return JsonResponse(payload, status=status)
