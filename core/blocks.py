# Blocks for use sitewide, or on the Home Page

from django.core.exceptions import ValidationError
from django.db.models import TextChoices
from wagtail.blocks import (
    StructBlock,
    URLBlock,
    CharBlock,
    PageChooserBlock,
    StructValue,
    ChoiceBlock,
)


class LinkValue(StructValue):
    def url(self):
        external_url = self.get("link")
        page = self.get("page")
        href = self.get("href")
        return external_url or href or page.url


class LinkBlock(StructBlock):
    """
    A block representing a link. Used in the footer.
    """

    label = CharBlock()
    page = PageChooserBlock(required=False)
    link = URLBlock(required=False)
    href = CharBlock(required=False)

    def clean(self, value):
        result = super().clean(value)
        link_values = [
            x for x in [result.get("page"), result.get("link"), result.get("href")] if x
        ]

        if len(link_values) == 0:
            raise ValidationError("A link, page, or href value is required.")
        if len(link_values) > 1:
            raise ValidationError("Only one field can be filled.")
        return result

    class Meta:
        value_class = LinkValue


class ButonStyleChoices(TextChoices):
    PRIMARY = "primary"
    SECONDARY = "secondary"
    ACCENT = "accent"
    GREEN = "green"
    YELLOW = "yellow"
    TEAL = "teal"
    ERROR = "error"


class ButtonBlock(LinkBlock):
    """
    A block representing a customizable button. Requires a label,
    and may either follow an arbitrary url or link to another page.
    """

    label = CharBlock()
    page = PageChooserBlock(required=False)
    link = URLBlock(required=False)
    href = CharBlock(required=False)
    style = ChoiceBlock(
        choices=ButonStyleChoices.choices, default=ButonStyleChoices.PRIMARY
    )

    class Meta:
        template = "blocks/button.html"
