import logging
import re

import requests
from django import forms

from donations.utils import (
    create_payment_intent_from_products,
    retrive_price,
    OrderItem,
    get_payment_method,
)

from printful.models import AvailableShirt
from printful.printful import PrintfulAPIClient, PrintfulAPIError

logger = logging.getLogger(__name__)


class DonationForm(forms.Form):
    # Gifts of this amount or more (in cents) can include a thank you shirt
    SHIRT_MINIMUM_CENTS = 10000

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        client = PrintfulAPIClient()
        printful_countries = client.get_countries().get("result", [])
        countries = [(x.get("code"), x.get("name")) for x in printful_countries]
        # States per country code, for the countries where Printful needs one
        self.printful_states = {
            x.get("code"): x.get("states") or [] for x in printful_countries
        }
        shirt = AvailableShirt.objects.first()
        shirt_result = client.get_product_template(shirt.printful_id).get("result", {})
        self.shirt_template = shirt_result

        self.fields["delivery_country"].choices = countries
        self.fields["shirt_size"].choices = [(x, x) for x in shirt_result.get("sizes")]
        self.fields["shirt_color"].choices = [
            (x.get("color_codes")[0], x.get("color_name"))
            for x in shirt_result.get("colors")
        ]

        # Images for each color tile come from the shirt's color_images
        # blocks, matched to Printful's color by name (case and spacing ignored)
        images_by_color = {}
        for block in shirt.color_images or []:
            name = (block.value.get("color_name") or "").strip().casefold()
            images = [
                child.value for child in block.value.get("images") or [] if child.value
            ]
            if name and name not in images_by_color:
                images_by_color[name] = images
        # (value, label, list of images) for each color, used by the template
        self.shirt_color_options = [
            (value, label, images_by_color.get(label.strip().casefold(), []))
            for value, label in self.fields["shirt_color"].choices
        ]

    first_name = forms.CharField(max_length=120)
    last_name = forms.CharField(max_length=120)
    email = forms.EmailField(
        help_text="We'll send your receipt here.",
    )
    organization = forms.CharField(
        required=False,
    )
    giving_for_org = forms.BooleanField(
        label="Giving on behalf of an organization?",
        required=False,
    )
    subscribe_mailing = forms.BooleanField(
        label="Send me occassional updates about Boost.",
        required=False,
    )
    donor_opt_out = forms.BooleanField(
        label="Don't list my name publicly.",
        required=False,
    )
    price = forms.CharField()
    custom_amount = forms.IntegerField(
        min_value=10,
        required=False,
        widget=forms.TextInput(),
        label="Custom Amount",
        help_text="Donation amount in USD. Minimum $10.",
    )
    payment_method = forms.CharField()

    delivery_name = forms.CharField(required=False, label="Full name for delivery")
    delivery_country = forms.ChoiceField(required=False, label="Country")
    address_line_1 = forms.CharField(required=False, label="Address line 1")
    address_line_2 = forms.CharField(required=False, label="Address line 2 (optional)")
    city = forms.CharField(required=False, label="City")
    state = forms.CharField(required=False, label="State, province, or region")
    zip = forms.CharField(required=False, label="ZIP or postal code")
    phone = forms.CharField(
        required=False,
        label="Phone number (optional)",
        help_text="The carrier uses it for delivery outside the United States.",
    )
    shirt_size = forms.ChoiceField(required=False, label="Select your size")
    shirt_color = forms.ChoiceField(required=False)
    cover_shipping = forms.BooleanField(required=False)

    def clean(self):
        cleaned_data = super().clean()
        if self.errors:
            return cleaned_data

        price_id = cleaned_data.get("price")
        if not price_id:
            self.add_error("", forms.ValidationError("Price cannot be blank"))
            return cleaned_data

        price = retrive_price(price_id=price_id)
        custom_amount = cleaned_data.get("custom_amount")
        if price.custom_unit_amount and not custom_amount:
            self.add_error(
                "custom_amount",
                forms.ValidationError(
                    "When selecting other, you must enter an amount."
                ),
            )
        else:
            if (
                price.custom_unit_amount
                and price.custom_unit_amount.minimum
                and custom_amount * 100 < price.custom_unit_amount.minimum
            ):
                self.add_error(
                    "custom_amount",
                    forms.ValidationError("Selected price less than the minimum."),
                )

        if self.errors:
            return cleaned_data
        amount_cents = (
            custom_amount * 100 if price.custom_unit_amount else price.unit_amount
        )
        self._clean_shirt(cleaned_data, amount_cents)
        return cleaned_data

    SHIRT_SUPPLIER_UNAVAILABLE = (
        "We couldn't reach our shirt supplier to check your shipping details. "
        "Please try again in a moment, or complete your donation without a shirt."
    )

    # Postal code formats checked locally (Printful's check doesn't validate them)
    SHIRT_ZIP_PATTERNS = {
        "US": r"\d{5}(-\d{4})?",
        "CA": r"(?i)[A-Z]\d[A-Z] ?\d[A-Z]\d",
    }

    # Shipping fields Printful needs, with the error shown when one is blank
    SHIRT_REQUIRED_FIELDS = {
        "delivery_name": "Enter the name for delivery.",
        "delivery_country": "Choose a country.",
        "address_line_1": "Enter the street address.",
        "city": "Enter the city.",
        "zip": "Enter the ZIP or postal code.",
        "shirt_color": "Choose a shirt.",
        "shirt_size": "Choose a size.",
    }

    def _clean_shirt(self, data, amount_cents):
        """
        Check the thank you shirt details and set self.shirt_order.

        The page's script only sends the shipping fields when the donor asked
        for a shirt, so their presence means a shirt is wanted. In that case
        every field Printful needs must be valid, or the donation is refused
        (before the card is charged) with errors on the fields. Gifts under
        SHIRT_MINIMUM_CENTS and gifts for an organization never get a shirt.

        self.shirt_order is None, or a dict with recipient, template_id and
        variant_id for create_printful_shirt_order.
        """
        self.shirt_order = None
        self.shipping_cents = 0
        wants_shirt = "delivery_name" in self.data
        if (
            not wants_shirt
            or amount_cents < self.SHIRT_MINIMUM_CENTS
            or data.get("giving_for_org")
        ):
            return

        for name, message in self.SHIRT_REQUIRED_FIELDS.items():
            if not (data.get(name) or "").strip():
                self.add_error(name, message)

        # Printful needs a state code for some countries (US, CA, AU, ...).
        # Accept the code or the full name, in any case.
        country_code = data.get("delivery_country")
        states = self.printful_states.get(country_code) or []
        state = (data.get("state") or "").strip()
        state_code = None
        if states:
            wanted = state.casefold()
            state_code = next(
                (
                    x.get("code")
                    for x in states
                    if wanted
                    in (
                        (x.get("code") or "").casefold(),
                        (x.get("name") or "").casefold(),
                    )
                ),
                None,
            )
            if not state:
                self.add_error("state", "Enter the state, province, or region.")
            elif not state_code:
                self.add_error("state", "Enter a valid state, province, or region.")

        zip_pattern = self.SHIRT_ZIP_PATTERNS.get(country_code)
        zip_code = (data.get("zip") or "").strip()
        if zip_pattern and zip_code and not re.fullmatch(zip_pattern, zip_code):
            self.add_error("zip", "Enter a valid ZIP or postal code.")
        if self.errors:
            return

        recipient = {
            "name": data["delivery_name"].strip(),
            "address1": data["address_line_1"].strip(),
            "city": data["city"].strip(),
            "country_code": country_code,
            "zip": data["zip"].strip(),
            "email": data.get("email"),
        }
        if address2 := (data.get("address_line_2") or "").strip():
            recipient["address2"] = address2
        if phone := (data.get("phone") or "").strip():
            recipient["phone"] = phone
        if state_code:
            recipient["state_code"] = state_code
        elif state:
            recipient["state_name"] = state

        client = PrintfulAPIClient()
        template_id = self.shirt_template.get("id")
        try:
            variant_id = client.get_product_template_variant_id(
                self.shirt_template, data["shirt_size"], data["shirt_color"]
            )
            if not variant_id:
                self.add_error("shirt_size", "This size isn't available in that color.")
                return
            # Ask Printful to price the order: it rejects addresses it can't
            # ship to, and gives the shipping cost the donor may choose to cover
            costs = {}
            if client.store_id:
                estimate = client.estimate_order_costs(
                    recipient,
                    [
                        {
                            "variant_id": variant_id,
                            "product_template_id": template_id,
                            "quantity": 1,
                        }
                    ],
                )
                costs = estimate.get("result", {}).get("costs") or {}
            else:
                logger.warning(
                    "PRINTFUL_STORE_ID is not set; shirt address not verified"
                )
            if data.get("cover_shipping"):
                if costs.get("shipping") is None:
                    self.add_error(
                        "cover_shipping",
                        "We couldn't calculate shipping for this address. Please try "
                        "again in a moment, or uncheck this option.",
                    )
                    return
                self.shipping_cents = round(float(costs["shipping"]) * 100)
        except PrintfulAPIError as e:
            if 400 <= e.status_code < 500 and e.status_code != 429:
                self.add_error(
                    None,
                    f"We couldn't ship a shirt to this address: {e.message} "
                    "Please check your shipping details.",
                )
            else:
                logger.warning("Printful check failed for shirt order: %s", e)
                self.add_error(None, self.SHIRT_SUPPLIER_UNAVAILABLE)
            return
        except requests.RequestException as e:
            logger.warning("Printful unreachable for shirt order: %s", e)
            self.add_error(None, self.SHIRT_SUPPLIER_UNAVAILABLE)
            return

        self.shirt_order = {
            "recipient": recipient,
            "template_id": template_id,
            "variant_id": variant_id,
        }

    def save(self):
        data = self.cleaned_data
        payment_method = data.get("payment_method")
        price = retrive_price(data.get("price"))
        price_amount = (
            price.unit_amount
            if not price.custom_unit_amount
            else data.get("custom_amount") * 100
        )

        order_items = [
            OrderItem(
                price=price_amount,
                amount=1,
            )
        ]
        # The donor chose to cover the shirt's shipping (set during validation)
        shipping_cents = getattr(self, "shipping_cents", 0)
        if shipping_cents:
            order_items.append(OrderItem(price=shipping_cents, amount=1))

        payment_method_object = get_payment_method(payment_method)
        payment_intent = create_payment_intent_from_products(
            order_items=order_items,
            payment_method=payment_method,
            user_name=f"{data.get("first_name")} {data.get("last_name")}",
            user_email=data.get("email"),
        )
        return {
            **data,
            "payment_intent_status": payment_intent.status,
            "payment_intent_id": payment_intent.id,
            "amount": payment_intent.amount,
            "shipping_amount": shipping_cents,
            "card4": payment_method_object.card.last4,
            "card_brand": payment_method_object.card.display_brand,
        }
