"""Donation page view tests. The Stripe and Printful clients are mocked, so no keys or
network are needed.

Run: docker compose exec web pytest donations/tests/test_donations.py
"""

from uuid import uuid4
from types import SimpleNamespace as NS
from unittest import mock

import pytest
import stripe
from django.core.cache import cache
from waffle.testutils import override_flag

from core.blocks import ButtonBlock, LinkValue
from donations.models import CharitableDonation
from pages.models import DonationPage
from printful.models import AvailableShirt
from printful.printful import PrintfulAPIError

PRICES = [
    {"id": "price_50", "unit_amount": 5000, "custom_unit_amount": None},
    {"id": "price_other", "unit_amount": None, "custom_unit_amount": {"minimum": 1000}},
    {"id": "price_100", "unit_amount": 10000, "custom_unit_amount": None},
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
    # Echo the amount charged, like Stripe does
    client.v1.payment_intents.create.side_effect = lambda params: NS(
        id="pi_1",
        amount=params["amount"],
        status="succeeded",
        client_secret="pi_1_secret",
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


SHIRT_TEMPLATE = {
    "id": 112129652,
    "product_id": 71,
    "sizes": ["S", "M", "L"],
    "colors": [
        {"color_name": "Black Heather", "color_codes": ["#0b0b0b"]},
        {"color_name": "White", "color_codes": ["#ffffff"]},
    ],
}
VARIANTS = {("S", "#0b0b0b"): 8923, ("M", "#0b0b0b"): 8924, ("L", "#ffffff"): 4013}


@pytest.fixture
def printful_client():
    """One mocked PrintfulAPIClient for the form and the order task."""
    client = mock.Mock()
    client.store_id = 1
    client.get_countries.return_value = {
        "result": [
            {
                "code": "US",
                "name": "United States",
                "states": [{"code": "TX", "name": "Texas"}],
            },
            {
                "code": "CA",
                "name": "Canada",
                "states": [{"code": "ON", "name": "Ontario"}],
            },
            {"code": "GB", "name": "Germany", "states": None},
        ]
    }
    client.get_product_template.return_value = {"result": SHIRT_TEMPLATE}
    client.get_product_template_variant_id.side_effect = (
        lambda template, size, color: VARIANTS.get((size, color))
    )
    client.estimate_order_costs.return_value = {
        "result": {"costs": {"subtotal": 16.91, "shipping": 5.35, "total": 31.14}}
    }
    client.create_order.return_value = {"result": {"id": 123}}
    with (
        mock.patch("pages.forms.PrintfulAPIClient", return_value=client),
        mock.patch("printful.printful.PrintfulAPIClient", return_value=client),
    ):
        yield client


@pytest.fixture
def donation_page(wagtail_home, wagtail_site, stripe_client, printful_client, user):
    AvailableShirt.objects.create(name="Boost shirt", printful_id="112129652")
    page = wagtail_home.add_child(
        instance=DonationPage(
            title="Give",
            slug="donations",
            donation_product_id="prod_1",
            header_text="Your gift keeps Boost free.",
            legal_copy="<p>501(c)(3)</p>",
            testimonial_quote="Boost runs everywhere.",
            testimonial_user=user,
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
    assert donation.gift_amount == 5000 and donation.shirt_value == 0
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
    stripe_client.v1.payment_intents.create.side_effect = lambda params: NS(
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


# ---------- thank you shirt

SHIPPING = {
    "delivery_name": "Ada Lovelace",
    "delivery_country": "US",
    "address_line_1": "1 Main St",
    "address_line_2": "",
    "city": "Austin",
    "state": "TX",
    "zip": "78701",
    "phone": "",
    "shirt_size": "M",
    "shirt_color": "#0b0b0b",
}


def post_shirt(client, **extra):
    return post(client, **{"price": "price_100", **SHIPPING, **extra})


def charged(stripe_client):
    return stripe_client.v1.payment_intents.create.call_args.args[0]["amount"]


def test_shirt_order_is_created_after_payment(
    client, donation_page, stripe_client, printful_client
):
    response = post_shirt(client)
    assert response.status_code == 200
    donation = CharitableDonation.objects.get()
    # Charged the full gift; recorded as the deductible part (less the $25 shirt)
    assert charged(stripe_client) == 10000 and donation.amount == 7500
    assert donation.gift_amount == 10000 and donation.shirt_value == 2500
    kwargs = printful_client.create_order.call_args.kwargs
    assert kwargs["external_id"] == donation.uuid.hex
    assert kwargs["items"] == [
        {"variant_id": 8924, "product_template_id": 112129652, "quantity": 1}
    ]
    assert kwargs["recipient"]["state_code"] == "TX"
    assert kwargs["recipient"]["name"] == "Ada Lovelace"


@pytest.mark.parametrize("debug, confirmed", [(False, False), (True, True)])
def test_shirt_order_is_confirmed_only_when_printful_confirm_is_off(
    client, donation_page, printful_client, settings, debug, confirmed
):
    # Confirming sends the order for fulfillment and charges the Printful account
    settings.PRINTFUL_CONFIRM_ORDERS = debug
    assert post_shirt(client).status_code == 200
    assert printful_client.create_order.call_args.kwargs["confirm"] is confirmed


def test_covered_shipping_is_charged_but_not_recorded_as_gift(
    client, donation_page, stripe_client, mailoutbox
):
    response = post_shirt(client, cover_shipping="on")
    assert response.status_code == 200
    assert charged(stripe_client) == 10535
    donation = CharitableDonation.objects.get()
    assert donation.amount == 7500  # $100 gift less the $25 shirt; no shipping
    assert donation.gift_amount == 10000 and donation.shirt_value == 2500
    assert "Gift amount: $100.00" in mailoutbox[0].body


def test_shirt_receipt_discloses_the_shirt_and_deductible_amount(
    client, donation_page, mailoutbox
):
    post_shirt(client)
    email = mailoutbox[0]
    html = email.alternatives[0][0]
    for body in (email.body, html):
        assert "Your $100.00 gift funds" in body
        assert "Gift amount: $100.00" in body
        assert "Thank you shirt, estimated value: $25.00" in body
        assert "Tax-deductible amount: $75.00" in body
        assert "estimated fair market value of $25.00" in body
        assert "No goods or services" not in body


def test_receipt_without_a_shirt_is_unchanged(client, donation_page, mailoutbox):
    post(client, price="price_100")
    donation = CharitableDonation.objects.get()
    assert donation.amount == donation.gift_amount == 10000
    assert donation.shirt_value == 0
    email = mailoutbox[0]
    html = email.alternatives[0][0]
    for body in (email.body, html):
        assert "Gift amount: $100.00" in body
        assert "No goods or services were provided" in body
        assert "Thank you shirt" not in body and "Tax-deductible amount" not in body


def test_unconfirmed_shirt_gift_records_the_full_amount(
    client, donation_page, stripe_client
):
    # Only a completed payment accepts the shirt
    stripe_client.v1.payment_intents.create.side_effect = lambda params: NS(
        id="pi_3", amount=10000, status="processing", client_secret="pi_3_secret"
    )
    post_shirt(client)
    donation = CharitableDonation.objects.get()
    assert donation.amount == donation.gift_amount == 10000
    assert donation.shirt_value == 0


def test_no_shipping_fields_means_no_shirt(client, donation_page, printful_client):
    response = post(client, price="price_100")
    assert response.status_code == 200
    printful_client.create_order.assert_not_called()


def test_gift_under_100_ignores_shirt_fields(
    client, donation_page, stripe_client, printful_client
):
    response = post_shirt(client, price="price_50", cover_shipping="on")
    assert response.status_code == 200
    assert charged(stripe_client) == 5000
    printful_client.create_order.assert_not_called()


def test_organization_gift_ignores_shirt_fields(
    client, donation_page, stripe_client, printful_client
):
    response = post_shirt(client, giving_for_org="on", organization="Acme")
    assert response.status_code == 200
    assert charged(stripe_client) == 10000
    printful_client.create_order.assert_not_called()


def test_missing_shipping_fields_refuse_the_donation(
    client, donation_page, stripe_client, printful_client
):
    response = post_shirt(client, zip="", shirt_size="", shirt_color="")
    assert response.status_code == 400
    errors = response.json()["errors"]
    assert errors["zip"] == ["Enter the ZIP or postal code."]
    assert errors["shirt_size"] == ["Choose a size."]
    assert errors["shirt_color"] == ["Choose a shirt."]
    stripe_client.v1.payment_intents.create.assert_not_called()
    assert not CharitableDonation.objects.exists()
    printful_client.create_order.assert_not_called()


@pytest.mark.parametrize(
    "field, value, message",
    [
        ("state", "", "Choose a state."),
        ("state", "XX", "Choose a state in United States."),
        # a state from another country, and a full name instead of the code
        ("state", "ON", "Choose a state in United States."),
        ("state", "Texas", "Choose a state in United States."),
        ("zip", "ABCDE", "Enter a valid ZIP or postal code."),
        ("shirt_size", "L", "This size isn't available in that color."),
    ],
)
def test_incorrect_shipping_details_refuse_the_donation(
    client, donation_page, stripe_client, field, value, message
):
    response = post_shirt(client, **{field: value})
    assert response.status_code == 400
    assert response.json()["errors"][field] == [message]
    stripe_client.v1.payment_intents.create.assert_not_called()


def test_state_dropdown_options_are_given_per_country(client, donation_page):
    response = client.get("/donations/")
    options = response.context["donation_form"].state_options
    assert options == {"US": [["TX", "Texas"]], "CA": [["ON", "Ontario"]]}
    assert b'id="donation-state-options"' in response.content


def test_province_error_wording_outside_the_us(client, donation_page):
    response = post_shirt(client, delivery_country="CA", state="TX", zip="K1A 0B1")
    assert response.status_code == 400
    assert response.json()["errors"]["state"] == [
        "Choose a province or territory in Canada."
    ]


def test_state_code_in_another_case_is_accepted(client, donation_page, printful_client):
    response = post_shirt(client, delivery_country="CA", state="on", zip="K1A 0B1")
    assert response.status_code == 200
    assert (
        printful_client.create_order.call_args.kwargs["recipient"]["state_code"] == "ON"
    )


def test_country_without_states_takes_free_text_region(
    client, donation_page, printful_client
):
    response = post_shirt(client, delivery_country="GB", state="London", zip="SW1A 1AA")
    print(response.json())
    assert response.status_code == 200
    recipient = printful_client.create_order.call_args.kwargs["recipient"]
    assert recipient["country_code"] == "GB" and recipient["state_name"] == "London"


def test_address_printful_cannot_ship_to_refuses_the_donation(
    client, donation_page, stripe_client, printful_client
):
    printful_client.estimate_order_costs.side_effect = PrintfulAPIError(
        400, "Recipient: Shipping address state and ZIP code don't match."
    )
    response = post_shirt(client)
    assert response.status_code == 400
    assert "state and ZIP code don't match" in error_text(response)
    stripe_client.v1.payment_intents.create.assert_not_called()


def test_printful_outage_refuses_the_shirt_donation(
    client, donation_page, stripe_client, printful_client
):
    printful_client.estimate_order_costs.side_effect = PrintfulAPIError(503, "down")
    response = post_shirt(client)
    assert response.status_code == 400
    assert "couldn't reach our shirt supplier" in error_text(response)
    stripe_client.v1.payment_intents.create.assert_not_called()


def test_cover_shipping_without_a_quote_refuses_the_donation(
    client, donation_page, stripe_client, printful_client
):
    printful_client.estimate_order_costs.return_value = {"result": {"costs": {}}}
    response = post_shirt(client, cover_shipping="on")
    assert response.status_code == 400
    assert (
        "couldn't calculate shipping" in response.json()["errors"]["cover_shipping"][0]
    )
    stripe_client.v1.payment_intents.create.assert_not_called()


@pytest.mark.parametrize("cover_shipping", [{}, {"cover_shipping": "on"}])
def test_shirt_is_refused_when_the_address_cant_be_verified(
    client, donation_page, stripe_client, printful_client, cover_shipping
):
    printful_client.store_id = None  # no store: Printful can't check the address
    response = post_shirt(client, **cover_shipping)
    assert response.status_code == 400
    assert (
        "couldn't reach our shirt supplier" in response.json()["errors"]["__all__"][0]
    )
    printful_client.estimate_order_costs.assert_not_called()
    stripe_client.v1.payment_intents.create.assert_not_called()
    assert not CharitableDonation.objects.exists()


def test_shipping_quote_without_a_store_is_unavailable(
    client, donation_page, printful_client
):
    printful_client.store_id = None
    assert quote(client).status_code == 503


def test_unconfirmed_payment_places_no_shirt_order(
    client, donation_page, stripe_client, printful_client
):
    stripe_client.v1.payment_intents.create.side_effect = lambda params: NS(
        id="pi_2", amount=10000, status="requires_action", client_secret="pi_2_secret"
    )
    post_shirt(client)
    printful_client.create_order.assert_not_called()


def test_created_shirt_order_is_recorded(client, donation_page, printful_client):
    printful_client.create_order.return_value = {"result": {"id": 9876}}
    post_shirt(client)
    donation = CharitableDonation.objects.get()
    assert donation.shirt_order_status == "created"
    assert donation.printful_order_id == "9876"
    assert donation.shirt_order["variant_id"] == 8924
    assert donation.shirt_order["recipient"]["zip"] == "78701"


def test_donation_without_a_shirt_has_no_shirt_order(client, donation_page):
    post(client, price="price_100")
    donation = CharitableDonation.objects.get()
    assert donation.shirt_order_status == "" and donation.shirt_order is None


def test_rejected_printful_order_keeps_the_donation_and_records_it(
    client, donation_page, printful_client
):
    # The card is already charged by then, so the donation stays
    printful_client.create_order.side_effect = PrintfulAPIError(400, "Bad order")
    response = post_shirt(client)
    assert response.status_code == 200
    donation = CharitableDonation.objects.get()
    assert donation.shirt_order_status == "failed"
    assert "Bad order" in donation.shirt_order_error
    assert printful_client.create_order.call_count == 1  # rejections aren't retried


def test_rejected_printful_order_fails_the_task(printful_client):
    from pages.tasks import PrintfulOrderFailed, create_printful_shirt_order

    printful_client.create_order.side_effect = PrintfulAPIError(400, "Bad order")
    result = create_printful_shirt_order.apply(
        kwargs=dict(external_id=uuid4().hex, recipient={}, template_id=1, variant_id=2)
    )
    assert result.failed() and isinstance(result.result, PrintfulOrderFailed)


def test_shirt_order_is_marked_failed_when_retries_run_out(
    client, donation_page, printful_client
):
    printful_client.create_order.side_effect = PrintfulAPIError(503, "Down")
    post_shirt(client)
    donation = CharitableDonation.objects.get()
    assert printful_client.create_order.call_count == 6  # first try + 5 retries
    assert donation.shirt_order_status == "failed"
    assert "Gave up after 5 retries" in donation.shirt_order_error


def test_failed_shirt_order_can_be_retried(client, donation_page, printful_client):
    printful_client.create_order.side_effect = PrintfulAPIError(400, "Bad order")
    post_shirt(client)
    donation = CharitableDonation.objects.get()

    printful_client.create_order.side_effect = None
    printful_client.create_order.return_value = {"result": {"id": 555}}
    donation.retry_shirt_order()
    donation.refresh_from_db()
    assert donation.shirt_order_status == "created"
    assert donation.printful_order_id == "555" and donation.shirt_order_error == ""
    kwargs = printful_client.create_order.call_args.kwargs
    assert kwargs["external_id"] == donation.uuid.hex
    assert kwargs["recipient"]["zip"] == "78701"


# ---------- shipping quote endpoint

QUOTE_ADDRESS = {
    "delivery_country": "US",
    "address_line_1": "1 Main St",
    "city": "Austin",
    "state": "TX",
    "zip": "78701",
}


def quote(client, remote_addr="127.0.0.1", **extra):
    return client.post(
        "/donations/shipping-estimate/",
        {**QUOTE_ADDRESS, **extra},
        REMOTE_ADDR=remote_addr,
    )


def test_shipping_quote_for_a_complete_address(client, donation_page, printful_client):
    response = quote(client, shirt_size="M", shirt_color="#0b0b0b")
    assert response.status_code == 200
    assert response.json() == {"shipping_cents": 535, "shipping": "$5.35"}
    recipient, items = printful_client.estimate_order_costs.call_args.args
    assert recipient["state_code"] == "TX" and recipient["zip"] == "78701"
    assert items[0]["variant_id"] == 8924


def test_shipping_quote_without_a_shirt_uses_the_first_size_and_color(
    client, donation_page, printful_client
):
    assert quote(client).status_code == 200
    items = printful_client.estimate_order_costs.call_args.args[1]
    assert items[0]["variant_id"] == 8923  # S, Black Heather


def test_shipping_quote_matches_the_covered_shipping_charge(
    client, donation_page, stripe_client
):
    quoted = quote(client, shirt_size="M", shirt_color="#0b0b0b").json()
    post_shirt(client, cover_shipping="on")
    assert charged(stripe_client) == 10000 + quoted["shipping_cents"]


def test_shipping_quote_needs_the_address(client, donation_page, printful_client):
    response = quote(client, city="", zip="")
    assert response.status_code == 400
    assert response.json()["errors"] == {
        "city": "Enter the city.",
        "zip": "Enter the ZIP or postal code.",
    }
    printful_client.estimate_order_costs.assert_not_called()


def test_shipping_quote_checks_the_state(client, donation_page):
    response = quote(client, state="ON")
    assert response.status_code == 400
    assert response.json()["errors"]["state"] == "Choose a state in United States."


def test_shipping_quote_for_an_address_printful_refuses(
    client, donation_page, printful_client
):
    printful_client.estimate_order_costs.side_effect = PrintfulAPIError(
        400, "Recipient: Shipping address state and ZIP code don't match."
    )
    response = quote(client)
    assert response.status_code == 400
    assert "don't match" in response.json()["errors"]["__all__"]


def test_shipping_quote_when_printful_is_down(client, donation_page, printful_client):
    printful_client.estimate_order_costs.side_effect = PrintfulAPIError(503, "down")
    assert quote(client).status_code == 503


def test_shipping_quotes_are_cached(client, donation_page, printful_client):
    quote(client)
    quote(client, address_line_1="2 Other St")  # same country, state and ZIP
    assert printful_client.estimate_order_costs.call_count == 1


@pytest.fixture
def low_quote_limits():
    with (
        mock.patch("donations.views.SHIPPING_ESTIMATE_CLIENT_LIMIT", 2),
        mock.patch("donations.views.SHIPPING_ESTIMATE_GLOBAL_LIMIT", 3),
    ):
        yield


def test_shipping_quotes_are_limited_per_visitor(
    client, donation_page, printful_client, low_quote_limits
):
    assert quote(client, zip="78701").status_code == 200
    assert quote(client, zip="78702").status_code == 200
    response = quote(client, zip="78703")
    assert response.status_code == 429
    assert response["Retry-After"] == "600"
    assert "Too many shipping quotes" in response.json()["errors"]["__all__"]
    assert printful_client.estimate_order_costs.call_count == 2
    # another visitor still gets quotes
    assert quote(client, zip="78704", remote_addr="203.0.113.9").status_code == 200


def test_shipping_quotes_are_limited_site_wide(client, donation_page, low_quote_limits):
    for i, address in enumerate(["203.0.113.1", "203.0.113.2", "203.0.113.3"]):
        assert quote(client, zip=f"7870{i}", remote_addr=address).status_code == 200
    response = quote(client, zip="78709", remote_addr="203.0.113.4")
    assert response.status_code == 429


def test_cached_quotes_do_not_count_against_the_limit(
    client, donation_page, low_quote_limits
):
    for _ in range(5):
        assert quote(client).status_code == 200


def test_shipping_quote_limit_fails_open_without_redis(client, donation_page):
    with mock.patch("donations.views.cache.incr", side_effect=ConnectionError):
        assert quote(client).status_code == 200


def test_shipping_quote_is_post_only(client, donation_page):
    assert client.get("/donations/shipping-estimate/").status_code == 405


# ---------- buttons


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
    assert LinkValue(ButtonBlock(), value).url() == expected
