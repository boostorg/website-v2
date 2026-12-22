"""Background page conversion work.

The command wrappers exist so the admin changelist buttons can start a long-running
command on a worker instead of holding the request open.
"""

import logging
from urllib.parse import urlsplit

from celery import shared_task
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.core.management import call_command
from django.template.loader import render_to_string

logger = logging.getLogger(__name__)


@shared_task
def convert_news_entries_task():
    """
    Run the `convert_news_entries` management command as a one-off request.

    Fundamentally idempotent, this command can be run several times without causing a problem
    so long as entries are still the source of truth (aka post launch)
    """
    call_command("convert_news_entries")


@shared_task
def update_index_task():
    """
    Run the `wagtail_update_index` management command as a one-off request.

    Needs to be run after the convert_news_entry task is run in order to ensure wagtail indexing
    is up to date for searching. Not `update_index`: haystack takes that name
    and its command is a no-op that exits successfully.
    """
    call_command("wagtail_update_index")


@shared_task
def send_post_published_email(page_id):
    """Tell a PostPage's author their post is live.

    Fired from pages.signals in response to Wagtail's `page_published` signal,
    which carries no request, so scheme/host come from the page's own
    absolute URL instead. Takes an id rather than the page itself since
    Celery arguments must serialize to JSON; the page is refetched fresh on
    the worker.
    """
    from pages.models import PostPage

    page = PostPage.objects.get(pk=page_id)
    action_url = page.get_full_url()
    parts = urlsplit(action_url)
    context = {
        "page": page,
        "action_url": action_url,
        "scheme": parts.scheme,
        "host": parts.netloc,
    }
    prefix = "v3/pages/email/post_published"
    msg = EmailMultiAlternatives(
        subject=render_to_string(f"{prefix}_subject.txt", context).strip(),
        body=render_to_string(f"{prefix}.txt", context),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[page.author.email],
    )
    msg.attach_alternative(render_to_string(f"{prefix}.html", context), "text/html")
    msg.send(fail_silently=False)


@shared_task
def send_donation_receipt(donation_id, card_last_4, card_brand, email):
    """
    Email the donor's receipt.

    When the donor accepted a thank you shirt, the receipt discloses its
    estimated value and the tax-deductible amount (the donation's `amount`)
    alongside the full gift, as required when goods are given in return for a
    contribution.
    """
    from donations.models import CharitableDonation

    donation = CharitableDonation.objects.get(id=donation_id)

    ctx = {
        "order": donation,
        "card_last_4": card_last_4,
        "card_brand": str(card_brand).capitalize(),
        "gift_amount": donation.display_gift_amount(),
        "shirt_value": donation.display_shirt_value() if donation.shirt_value else "",
        "shipping_amount": (
            donation.display_shipping_amount if donation.shipping_amount else ""
        ),
        "total_charged": f"${(donation.gift_amount + donation.shipping_amount) / 100:,.2f}",
        "deductible_amount": f"${donation.amount / 100:,.2f}",
    }

    text_content = render_to_string(
        "emails/donation_thank_you.txt",
        context=ctx,
    )

    html_content = render_to_string(
        "emails/donation_thank_you.html",
        context=ctx,
    )

    msg = EmailMultiAlternatives(
        subject="Thank you for backing Boost (your receipt is inside)",
        body=text_content,
        from_email="giving@boost.org",
        to=[email],
    )
    msg.attach_alternative(html_content, "text/html")
    msg.send()


class PrintfulOrderFailed(Exception):
    """Printful didn't take a shirt order; it's recorded on the donation."""


def _record_shirt_order(external_id, **fields):
    from donations.models import CharitableDonation

    updated = CharitableDonation.objects.filter(uuid=external_id).update(**fields)
    if not updated:
        logger.error("No donation %s to record its shirt order on", external_id)


@shared_task(bind=True, max_retries=5)
def create_printful_shirt_order(self, external_id, recipient, template_id, variant_id):
    """
    Create the Printful order for a donor's thank you shirt.

    The arguments come from DonationForm.shirt_order, which the form has
    already checked with Printful. With DEBUG off the order is confirmed, so
    Printful charges the account and sends it for fulfillment straight away.
    With DEBUG on it is only a draft, which can be confirmed or deleted in the
    Printful dashboard. `external_id` (the donation's uuid) makes the order
    unique, so a retry can't create or charge for a second one.

    Retries on Printful server errors, rate limits and network failures. When
    Printful rejects the order, or the retries run out, the donation is kept
    (the donor has paid) and marked with the failure, which shows in the
    donation admin; CharitableDonation.retry_shirt_order sends it again. The
    task then fails rather than reporting success.
    """
    import requests

    from donations.models import CharitableDonation
    from printful.printful import PrintfulAPIClient, PrintfulAPIError

    Status = CharitableDonation.ShirtOrderStatus
    client = PrintfulAPIClient()

    def fail(reason, exc):
        _record_shirt_order(
            external_id, shirt_order_status=Status.FAILED, shirt_order_error=reason
        )
        logger.error("Printful shirt order %s failed: %s", external_id, reason)
        raise PrintfulOrderFailed(reason) from exc

    def retry_or_fail(exc):
        if self.request.retries >= self.max_retries:
            fail(f"Gave up after {self.max_retries} retries: {exc}", exc)
        raise self.retry(exc=exc, countdown=60 * (self.request.retries + 1))

    confirm = settings.PRINTFUL_CONFIRM_ORDERS
    try:
        result = client.create_order(
            recipient=recipient,
            items=[
                {
                    "variant_id": variant_id,
                    "product_template_id": template_id,
                    "quantity": 1,
                }
            ],
            external_id=external_id,
            confirm=confirm,
        )
    except PrintfulAPIError as e:
        if e.status_code == 429 or e.status_code >= 500:
            retry_or_fail(e)
        try:
            result = client.get_order(f"@{external_id}")
        except (PrintfulAPIError, requests.RequestException):
            fail(f"Printful rejected the order ({e.status_code}): {e.message}", e)
        fail(f"Printful rejected the order ({e.status_code}): {e.message}", e)
    except requests.RequestException as e:
        retry_or_fail(e)

    order_id = result.get("result", {}).get("id")
    _record_shirt_order(
        external_id,
        shirt_order_status=Status.CREATED,
        printful_order_id=str(order_id or ""),
        shirt_order_error="",
    )
    logger.info(
        "Printful shirt order %s created as %s order %s",
        external_id,
        "a confirmed" if confirm else "a draft",
        order_id,
    )
    return order_id
