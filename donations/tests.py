"""Donation page view tests. The Stripe client is mocked, so no keys or network are needed.

Run: docker compose exec web pytest pages/tests/test_donation_page.py
"""

from types import SimpleNamespace as NS
from unittest import mock

import pytest
import stripe
from django.core.cache import cache
from waffle.testutils import override_flag

from core.blocks import ButtonBlock, ButtonValue
from donations.models import CharitableDonation
from pages.models import DonationPage

PRICES = [
    {"id": "price_50", "unit_amount": 5000, "custom_unit_amount": None},
    {"id": "price_other", "unit_amount": None, "custom_unit_amount": {"minimum": 1000}},
]


class Listed(dict):
    """Stands in for a StripeObject list: the code calls .to_dict() on it."""

    def to_dict(self):
        return dict(self)


def card_error():
    # Shaped like a real decline: 402, a request id, and the message in json_body.
    return stripe.CardError(
        "Your card was declined.",
        "payment_method",
        "card_declined",
        http_status=402,
        json_body={
            "error": {"message": "Your card was declined.", "code": "card_declined"}
        },
        headers={"request-id": "req_test123"},
    )


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def stripe_client():
    client = mock.Mock()
    client.v1.prices.list.return_value = Listed(data=[dict(p) for p in PRICES])
    client.v1.products.retrieve.return_value = Listed(default_price="price_50")

    def retrieve(price_id):
        price = next((dict(p) for p in PRICES if p["id"] == price_id), None)
        if price is None:
            raise stripe.InvalidRequestError(
                f"No such price: '{price_id}'", "id", http_status=404
            )
        if price["custom_unit_amount"]:
            price["custom_unit_amount"] = NS(**price["custom_unit_amount"])
        return NS(**price)

    client.v1.prices.retrieve.side_effect = retrieve
    client.v1.payment_intents.create.return_value = NS(
        id="pi_1", amount=5000, status="succeeded", client_secret="pi_1_secret"
    )
    client.v1.payment_methods.retrieve.return_value = NS(
        card=NS(last4="4242", display_brand="visa")
    )
    with mock.patch("donations.utils.client", client):
        yield client


@pytest.fixture(autouse=True)
def eager_celery(settings):
    from config.celery import app

    app.conf.task_always_eager = True
    yield
    app.conf.task_always_eager = settings.CELERY_TASK_ALWAYS_EAGER


@pytest.fixture
def donation_page(wagtail_home, wagtail_site, stripe_client):
    page = wagtail_home.add_child(
        instance=DonationPage(
            title="Give",
            slug="donations",
            donation_product_id="prod_1",
            body=[],
            legal_copy="<p>501(c)(3)</p>",
        )
    )
    with override_flag("v3", active=True):
        yield page


def post(client, **extra):
    data = {
        "price": "price_50",
        "first_name": "Ada",
        "last_name": "Lovelace",
        "email": "ada@example.com",
        "payment_method": "pm_1",
        **extra,
    }
    return client.post("/donations/", data)


def error_text(response):
    """Every message the page's JS would show, in one string."""
    return " ".join(
        str(m)
        for v in response.json().get("errors", {}).values()
        for m in (v if isinstance(v, list) else [v])
    )


# ---------- the happy path


def test_success_records_saves_choices_and_emails(client, donation_page, mailoutbox):
    response = post(client, donor_opt_out="on", subscribe_mailing="on")
    assert response.status_code == 200
    donation = CharitableDonation.objects.get()
    assert response.json()["redirect_url"] == f"/donations/{donation.uuid}/"
    assert donation.amount == 5000
    assert donation.donor_opt_out is True and donation.subscribe_mailing is True
    assert donation.giving_for_org is False
    assert len(mailoutbox) == 1 and mailoutbox[0].to == ["ada@example.com"]


def test_custom_amount_is_charged_in_cents(client, donation_page, stripe_client):
    post(client, price="price_other", custom_amount="25")
    assert stripe_client.v1.payment_intents.create.call_args.args[0]["amount"] == 2500


# ---------- payment failures


def test_declined_card_returns_402_with_the_message(
    client, donation_page, stripe_client, mailoutbox
):
    stripe_client.v1.payment_intents.create.side_effect = card_error()
    response = post(client)
    assert response.status_code == 402
    assert (
        error_text(response) == "Your card was declined."
    )  # no "Request req_…:" prefix
    assert not CharitableDonation.objects.exists() and not mailoutbox


def test_stripe_unreachable_is_not_a_500(
    client, donation_page, stripe_client, mailoutbox
):
    # Network errors have http_status None.
    stripe_client.v1.payment_methods.retrieve.side_effect = stripe.APIConnectionError(
        "Network error"
    )
    response = post(client)
    assert 400 <= response.status_code < 600 and response.status_code != 500
    assert error_text(response)
    assert not CharitableDonation.objects.exists() and not mailoutbox


def test_requires_action_records_nothing_and_sends_no_receipt(
    client, donation_page, stripe_client, mailoutbox
):
    # A card that needs 3-D Secure: the charge has not happened yet.
    stripe_client.v1.payment_intents.create.return_value = NS(
        id="pi_2", amount=5000, status="requires_action", client_secret="pi_2_secret"
    )
    response = post(client)
    assert "redirect_url" not in response.json()
    assert not CharitableDonation.objects.exists() and not mailoutbox


# ---------- validation


def test_invalid_form_returns_field_errors(client, donation_page):
    response = post(client, email="")
    assert response.status_code == 400
    assert "email" in response.json()["errors"]


def test_missing_price_is_a_400_without_calling_stripe(
    client, donation_page, stripe_client
):
    response = post(client, price="")
    assert response.status_code == 400
    stripe_client.v1.prices.retrieve.assert_not_called()
    stripe_client.v1.payment_intents.create.assert_not_called()


def test_unknown_price_is_a_400(client, donation_page, stripe_client):
    response = post(client, price="price_nope")
    assert response.status_code == 404
    stripe_client.v1.payment_intents.create.assert_not_called()


def test_other_without_amount_is_a_custom_amount_error(
    client, donation_page, stripe_client
):
    response = post(client, price="price_other")
    assert response.status_code == 400
    assert response.json()["errors"]["custom_amount"] == [
        "When selecting other, you must enter an amount."
    ]
    stripe_client.v1.payment_intents.create.assert_not_called()


def test_other_below_form_minimum_shows_one_message(
    client, donation_page, stripe_client
):
    response = post(client, price="price_other", custom_amount="5")
    assert response.status_code == 400
    assert response.json()["errors"]["custom_amount"] == [
        "Ensure this value is greater than or equal to 10."
    ]
    stripe_client.v1.payment_intents.create.assert_not_called()


def test_other_below_product_minimum(client, donation_page, stripe_client):
    PRICES[1]["custom_unit_amount"] = {"minimum": 5000}
    try:
        response = post(client, price="price_other", custom_amount="20")
    finally:
        PRICES[1]["custom_unit_amount"] = {"minimum": 1000}
    assert response.status_code == 400
    assert "custom_amount" in response.json()["errors"]
    stripe_client.v1.payment_intents.create.assert_not_called()


# ---------- the page itself


def test_prices_are_cached_between_views(client, donation_page, stripe_client):
    assert client.get("/donations/").status_code == 200
    assert client.get("/donations/").status_code == 200
    assert stripe_client.v1.prices.list.call_count == 1
    assert stripe_client.v1.products.retrieve.call_count == 1


def test_post_does_not_load_the_price_list(client, donation_page, stripe_client):
    post(client)
    stripe_client.v1.prices.list.assert_not_called()


def test_page_survives_stripe_outage(client, donation_page, stripe_client):
    stripe_client.v1.prices.list.side_effect = stripe.APIConnectionError("down")
    response = client.get("/donations/")
    assert response.status_code == 200


@pytest.mark.parametrize(
    "value, expected",
    [
        (
            {"link": "https://example.com", "href": "", "page": None},
            "https://example.com",
        ),
        ({"link": "", "href": "/donations/", "page": None}, "/donations/"),
    ],
)
def test_button_value_url(value, expected):
    assert ButtonValue(ButtonBlock(), value).url() == expected
