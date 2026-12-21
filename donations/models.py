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

    def send_thank_you_email(self):
        pass

    panels = [
        FieldPanel("created_at", read_only=True),
        FieldPanel("donation_name", read_only=True),
        FieldPanel("email", read_only=True),
        FieldPanel("gift_amount", read_only=True),
        FieldPanel("shirt_value", read_only=True),
        FieldPanel("amount", read_only=True),
        FieldPanel("stripe_payment_id", read_only=True),
        FieldPanel("corporation_name", read_only=True),
        FieldPanel("uuid", read_only=True),
        FieldPanel("giving_for_org", read_only=True),
        FieldPanel("subscribe_mailing", read_only=True),
        FieldPanel("donor_opt_out", read_only=True),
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
