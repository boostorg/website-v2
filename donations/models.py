from uuid import uuid4
from django.db import models

from wagtail.snippets.models import register_snippet
from wagtail.admin.panels import FieldPanel
from wagtail.snippets.views.snippets import SnippetViewSet


@register_snippet
class CharitableDonation(models.Model):
    created_at = models.DateTimeField(auto_now_add=True, editable=False)
    donation_name = models.CharField(max_length=255, editable=False)
    email = models.EmailField(editable=False)
    amount = models.PositiveIntegerField(
        editable=False,
        help_text="Tax-deductible amount in cents: the gift less the shirt's value.",
    )
    gift_amount = models.PositiveIntegerField(
        editable=False,
        help_text="Full gift in cents, before the shirt's value. Covered shipping "
        "is not included.",
    )
    shirt_value = models.PositiveIntegerField(
        default=0,
        editable=False,
        help_text="Estimated value in cents of the thank you shirt the donor "
        "accepted; 0 without a shirt.",
    )
    shipping_amount = models.PositiveIntegerField(
        default=0,
        editable=False,
        help_text="Estimated value in cents of the shipping for the shirt. 0 is no shirt accepted.",
    )
    stripe_payment_id = models.CharField(max_length=255, editable=False)
    corporation_name = models.CharField(
        max_length=255, editable=False, blank=True, default=""
    )
    uuid = models.UUIDField(default=uuid4)
    giving_for_org = models.BooleanField(
        default=False, help_text="Donated on behalf of a organization"
    )
    subscribe_mailing = models.BooleanField(
        default=False,
    )
    donor_opt_out = models.BooleanField(
        default=False, help_text="Do not display this donation publicly."
    )

    class ShirtOrderStatus(models.TextChoices):
        NONE = "", "No shirt"
        PENDING = "pending", "Pending"
        CREATED = "created", "Created"
        FAILED = "failed", "Failed"

    shirt_order_status = models.CharField(
        max_length=16,
        choices=ShirtOrderStatus.choices,
        default=ShirtOrderStatus.NONE,
        blank=True,
        editable=False,
    )
    shirt_order = models.JSONField(
        null=True,
        blank=True,
        editable=False,
        help_text="The Printful order details (recipient, template and variant), "
        "kept so a failed order can be sent again.",
    )
    printful_order_id = models.CharField(
        max_length=64, blank=True, default="", editable=False
    )
    shirt_order_error = models.TextField(
        blank=True,
        default="",
        editable=False,
        help_text="Why Printful didn't take the shirt order, when it failed.",
    )

    def retry_shirt_order(self):
        """Send a failed shirt order to Printful again (from a shell)."""
        from pages.tasks import create_printful_shirt_order

        if self.shirt_order_status != self.ShirtOrderStatus.FAILED:
            raise ValueError("Only a failed shirt order can be retried.")
        CharitableDonation.objects.filter(pk=self.pk).update(
            shirt_order_status=self.ShirtOrderStatus.PENDING, shirt_order_error=""
        )
        return create_printful_shirt_order.delay(
            external_id=self.uuid.hex, **self.shirt_order
        )

    def __str__(self):
        return (
            f"{self.donation_name} - {self.display_amount()} - {self.created_at.date()}"
        )

    def display_amount(self):
        str_amount = str(self.amount)
        return f"${str_amount[:-2]}.{str_amount[-2:]}"

    def display_gift_amount(self):
        return f"${self.gift_amount / 100:,.2f}"

    def display_shirt_value(self):
        return f"${self.shirt_value / 100:,.2f}"

    def display_shipping_amount(self):
        return f"${self.shipping_amount / 100:,.2f}"

    def send_thank_you_email(self):
        pass

    panels = [
        FieldPanel("created_at", read_only=True),
        FieldPanel("donation_name", read_only=True),
        FieldPanel("email", read_only=True),
        FieldPanel("gift_amount", read_only=True),
        FieldPanel("shirt_value", read_only=True),
        FieldPanel("shipping_amount", read_only=True),
        FieldPanel("amount", read_only=True),
        FieldPanel("stripe_payment_id", read_only=True),
        FieldPanel("corporation_name", read_only=True),
        FieldPanel("uuid", read_only=True),
        FieldPanel("giving_for_org", read_only=True),
        FieldPanel("subscribe_mailing", read_only=True),
        FieldPanel("donor_opt_out", read_only=True),
        FieldPanel("shirt_order_status", read_only=True),
        FieldPanel("shirt_order_error", read_only=True),
        FieldPanel("printful_order_id", read_only=True),
        FieldPanel("shirt_order", read_only=True),
    ]


class PopupViewSet(SnippetViewSet):
    list_display = ["__str__", "count"]


class PopupViewCount(models.Model):
    url = models.URLField(max_length=1024, unique=True)
    count = models.PositiveBigIntegerField()

    panels = [
        FieldPanel("url", read_only=True),
        FieldPanel("count", read_only=True),
    ]

    def __str__(self):
        return f"{self.url}"


class PopupViewCountViewSet(PopupViewSet):
    model = PopupViewCount


register_snippet(PopupViewCountViewSet)


class PopupDismissCount(models.Model):
    count = models.PositiveBigIntegerField()

    panels = [FieldPanel("count", read_only=True)]

    def __str__(self):
        return "Dismiss Count"


class PopupDismissCountViewSet(PopupViewSet):
    model = PopupDismissCount


register_snippet(PopupDismissCountViewSet)
