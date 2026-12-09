from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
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
