import hashlib

from django.core.cache import cache
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST
from django.views.generic import View
from django.views.generic.detail import DetailView

from donations.models import CharitableDonation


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


@method_decorator(require_POST, name="dispatch")
class ShippingEstimateView(View):
    """Quote the thank you shirt's shipping for the address on the donation page.

    POST the page's shipping fields (with the CSRF token); returns
    {"shipping_cents": 535, "shipping": "$5.35"}, or {"errors": {...}} with a
    4xx/503. The quote comes from the same check the donation runs, so it's
    what "cover shipping" adds to the charge. POST keeps the address out of
    URLs and logs. Quotes are cached for an hour by country, state, ZIP and
    shirt, since that's all the price depends on.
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

        status, payload = DonationForm().quote_shipping(request.POST)
        if status == 200:
            cache.set(cache_key, payload, self.CACHE_SECONDS)
        return JsonResponse(payload, status=status)
