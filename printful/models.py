from django.db import models

from pages.blocks import ShirtImageColorVariantBlock

from wagtail.fields import StreamField
from wagtail.snippets.models import register_snippet


@register_snippet
class AvailableShirt(models.Model):
    name = models.CharField(
        max_length=32, help_text="Internal use only human readable name."
    )
    printful_id = models.CharField(max_length=128)
    color_images = StreamField(
        [
            (
                "variant",
                ShirtImageColorVariantBlock(),
            ),
        ],
        null=True,
        blank=True,
    )

    def __str__(self):
        return self.name
