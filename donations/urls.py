from django.urls import path

from donations.views import DonationThankYouView, ShippingEstimateView

urlpatterns = [
    path(
        "shipping-estimate/",
        ShippingEstimateView.as_view(),
        name="shipping_estimate",
    ),
    path("<uuid:slug>/", DonationThankYouView.as_view(), name="thank_you"),
]
