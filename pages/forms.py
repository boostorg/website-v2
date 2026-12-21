from django import forms

from donations.utils import (
    create_payment_intent_from_products,
    retrive_price,
    OrderItem,
    get_payment_method,
)

from printful.models import AvailableShirt
from printful.printful import PrintfulAPIClient


class DonationForm(forms.Form):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        client = PrintfulAPIClient()
        countries = [
            (x.get("code"), x.get("name"))
            for x in client.get_countries().get("result", [])
        ]
        shirt = AvailableShirt.objects.first()
        shirt_result = client.get_product_template(shirt.printful_id).get("result", {})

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
        return cleaned_data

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
            "card4": payment_method_object.card.last4,
            "card_brand": payment_method_object.card.display_brand,
        }
