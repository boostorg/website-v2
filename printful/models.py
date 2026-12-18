from django.db import models

from wagtail.snippets.models import register_snippet


@register_snippet
class AvailableShirt(models):
    name = models.CharField(
        max_length=32, help_text="Internal use only human readable name."
    )
    printful_id = models.CharField(max_length=128)
