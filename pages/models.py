import re
from datetime import timedelta
from html import unescape
from operator import itemgetter
from functools import cmp_to_key

from structlog import get_logger
from wagtail.admin.panels import FieldPanel
from wagtail.contrib.table_block.blocks import TableBlock
from wagtail.fields import RichTextField
from wagtail.models import PageManager
from wagtail.url_routing import RouteResult
from wagtail.fields import StreamField
from wagtail.search import index

from django.conf import settings
from django.core.cache import cache
from django.core.paginator import Paginator
from django.contrib.auth import get_user_model
from django.db.models import (
    ExpressionWrapper,
    FloatField,
    F,
    Func,
    OuterRef,
    Q,
    Subquery,
    Value,
    prefetch_related_objects,
)
from django.db.models.functions import Coalesce, Greatest, Now, Power
from django.db import models
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import reverse_lazy
from django.utils.functional import cached_property
from django.utils.html import strip_tags
from django.utils.text import Truncator, slugify
from django.utils.timezone import localtime, now

from stripe import StripeError, APIConnectionError, InvalidRequestError

from modelcluster.contrib.taggit import ClusterTaggableManager

from waffle import flag_is_active


from badges.display import active_badges_prefetch
from donations.models import CharitableDonation
from donations.utils import get_prices_for_product, get_default_price_for_product
from libraries.utils import library_filter_options
from pages.blocks import POST_BLOCKS, LegalPageCardBlock, FaqBlock
from pages.feed import (
    CONTENT_TYPES_BY_BLOCK,
    FEED_FILTER_TERMS,
    UNKNOWN_CONTENT_TYPE,
    PostFeedFilters,
)
from pages.forms import DonationForm
from pages.mixins import BasePage
from pages.notifications import mark_post_seen, mark_posts_seen
from pages.tasks import create_printful_shirt_order, send_donation_receipt


from news.constants import DESCRIPTION_SUMMARY_MAX_LENGTH
from news.tasks import summary_dispatcher
from news.tasks import set_thumbnail_for_video_page

logger = get_logger(__name__)

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")
_SPACE_BEFORE_PUNCTUATION_RE = re.compile(r" ([.,;:!?)])")


def _html_to_text(html):
    """Readable text from rendered block HTML.

    Tags collapse to a space rather than being dropped, so `<p>a</p><p>b</p>`
    does not read as "ab" - then the space an inline tag left in front of
    punctuation is taken back out. Entities are decoded after the tags are
    gone, so an escaped `&lt;script&gt;` cannot become one.
    """
    text = _WHITESPACE_RE.sub(" ", _HTML_TAG_RE.sub(" ", html))
    return _SPACE_BEFORE_PUNCTUATION_RE.sub(r"\1", unescape(text)).strip()


class RoutableHomePage(BasePage):
    """
    Empty home page that contains subroutes for handling special url patters.

    e.g. Making sure that outreach is found at /outreach and posts are found at /posts
    """

    # Defines this as a home page
    parent_page_types = ["wagtailcore.Page"]
    subpage_types = [
        "pages.PostIndexPage",
        "marketing.OutreachHomePage",
        "pages.DonationPage",
    ]
    max_count = 1

    def route(self, request, path_components):

        path = request.path.rstrip("/").lstrip("/")
        split_path = path.split("/")
        base, *rest = split_path

        if match_child := self.get_children().filter(slug=base).first():
            matched_route = match_child.specific.route(request, rest)
            return matched_route
        return super().route(request, path_components)


class PostIndexPage(BasePage):
    """
    Parent Index of News items, inheriting by base Page and displaying all content items when visited
    """

    parent_page_types = ["pages.RoutableHomePage"]
    subpage_types = ["pages.PostPage"]
    template = "v3/posts_list.html"
    max_count = 1

    PAGE_SIZE = 10
    RELATED_POSTS_LIMIT = 3
    # A single letter prefixes most of the feed; two already narrow an author
    # name ("Ma" for Matt and Mark) to something worth listing.
    MIN_PREFIX_SEARCH_LENGTH = 2

    def route(self, request, path_components):
        """Act as an umbrella handler for both Wagtail posts and legacy entries.

        `path_components` is the remainder of the path below this page, so for
        `/news/some-post/` it is `["some-post"]`. With the flag off an entry
        that has no `PostPage` counterpart would 404 here, so we route it to
        this page and let `serve()` hand it to the legacy detail view.
        """
        from news.models import Entry

        if (
            len(path_components) == 1
            and not flag_is_active(request, "v3")
            and not self.get_children().filter(slug=path_components[0]).exists()
        ):
            if entry := Entry.objects.filter(slug=path_components[0]).first():
                return RouteResult(self, kwargs={"pk": entry.pk})
        return super().route(request, path_components)

    def serve(self, request, *args, **kwargs):
        if not flag_is_active(request, "v3"):
            # Rather than return a 404 on non v3 views, we allow Legacy
            # and wagtail to live at the same endpoint by serving the Legacy view
            from news.views import EntryListView

            if pk := kwargs.get("pk"):
                from news.views import EntryDetailView

                return EntryDetailView.as_view()(request, pk=pk)

            return EntryListView.as_view()(request)

        # Reaching the feed acknowledges every post, so the nav dot clears
        # before this very response is rendered.
        mark_posts_seen(getattr(request, "user", None))
        return super().serve(request, *args, **kwargs)

    def _filtered_queryset(self, filters) -> models.QuerySet["PostPage"]:
        posts = (
            PostPage.objects.child_of(self)
            .live()
            .select_related("owner")
            # tags per card, the author's badge rows for the badge beside their
            # role, and their routing keys for the profile link. The badges are
            # asked for through the path because `owner` is select_related - see
            # `badges.display.active_badges_prefetch`.
            .prefetch_related(
                "tags",
                active_badges_prefetch("owner__badges"),
                "owner__profile_routing_keys",
            )
        )
        if filters.post_type:
            posts = posts.filter(content__0__type__in=filters.post_type.block_name)
        if filters.library:
            # tagged_items rather than tags: the reverse relation resolves
            # against the concrete PostPage table under either tag arrangement.
            posts = posts.filter(tagged_items__tag__slug=filters.library.slug)
        if filters.author:
            posts = posts.filter(owner=filters.author)
        return posts.order_by("-first_published_at")

    def _results(self, filters):
        """Filtered posts, searched when a term was submitted.

        The search backend rejects StreamField and tag lookups, so the filters
        are applied first and handed back in through a pk subquery. Anything
        the result rows need (select_related, prefetch_related) has to be set
        up before .search(), which returns SearchResults rather than a queryset.
        """
        posts = self._filtered_queryset(filters)
        if not filters.q:
            return posts
        searchable = (
            PostPage.objects.filter(pk__in=posts.order_by().values("pk"))
            .select_related("owner")
            .prefetch_related(
                "tags",
                active_badges_prefetch("owner__badges"),
                "owner__profile_routing_keys",
            )
        )
        results = searchable.search(filters.q)
        if len(filters.q) < self.MIN_PREFIX_SEARCH_LENGTH:
            return results
        # Full text matches whole stemmed words, so "Cris" finds an author
        # called Cris but not Cristian. The prefix pass is added rather than
        # substituted for it, so an exact hit no longer hides the wider matches.
        return self._with_prefix_matches(
            searchable, results, searchable.autocomplete(filters.q)
        )

    @staticmethod
    def _with_prefix_matches(queryset, whole_words, prefixes):
        """One queryset over both search passes.

        Whole word hits come first in their full text relevance order, then
        the prefix hits in theirs. SearchResults cannot be combined, but the
        Postgres results expose the ranked queryset behind them, and a score
        annotation makes that rank readable through a correlated subquery.
        """

        def score(results):
            ranked = results.annotate_score("score").get_queryset()
            return Subquery(
                ranked.filter(pk=OuterRef("pk")).values("score")[:1],
                output_field=FloatField(),
            )

        return (
            queryset.annotate(
                whole_word_score=score(whole_words), prefix_score=score(prefixes)
            )
            .filter(Q(whole_word_score__isnull=False) | Q(prefix_score__isnull=False))
            .order_by(
                F("whole_word_score").desc(nulls_last=True),
                F("prefix_score").desc(nulls_last=True),
                "-pk",
            )
        )

    def _related_posts(self, filters):
        """Fallback shown with the empty state: same library, search dropped.

        Only a library filter produces related posts. Without one the widest
        fallback would be the whole feed, which reads as "no results, here is
        everything" rather than as a suggestion.
        """
        if not filters.library:
            return []
        for fallback in (filters.without("q"), filters.without("q", "post_type")):
            related = list(
                self._filtered_queryset(fallback)[: self.RELATED_POSTS_LIMIT]
            )
            if related:
                return related
        return []

    def get_context(self, request, *args, **kwargs):
        ctx = super().get_context(request, *args, **kwargs)
        ctx.update(self.feed_context(request))
        return ctx

    def feed_context(self, request):
        """Template context for the posts feed.

        Public because the feed is also served from the legacy news URL, where
        the v3 flag decides between it and the v2 Entry list. The posts it
        lists are this page's children either way, so the context is built
        here rather than duplicated against the same tree.
        """
        ctx = {}
        filters = PostFeedFilters.from_request(request)
        pag = Paginator(self._results(filters), self.PAGE_SIZE)
        page_obj = pag.get_page(request.GET.get("page", 1))

        ctx["paginator"] = pag
        ctx["is_paginated"] = True
        ctx["entry_list"] = page_obj
        ctx["page_obj"] = page_obj
        ctx["header_text"] = filters.header_text
        ctx["filter_terms"] = FEED_FILTER_TERMS
        ctx["filter_value"] = filters.type_value
        ctx["library_options"] = library_filter_options()
        ctx["library_value"] = filters.library_value
        ctx["search_value"] = filters.q
        ctx["author_value"] = filters.author_value
        ctx["empty_message"] = filters.empty_message
        if not page_obj.object_list and filters.is_active:
            ctx["related_posts"] = self._related_posts(filters)
        return ctx


class ExtractEpoch(Func):
    function = "EXTRACT"
    template = "%(function)s(EPOCH FROM %(expressions)s)"
    output_field = FloatField()


class PostPageManager(PageManager):
    def ranked(self):
        gravity = float(getattr(settings, "POSTS_RANKING_GRAVITY", 2.0))
        # `first_published_at` is nullable; without the Coalesce its NULL score
        # would sort ahead of every real post under Postgres' DESC NULLS FIRST.
        published_at = Coalesce("first_published_at", "last_published_at", Now())
        age_in_hours = ExpressionWrapper(
            Greatest(ExtractEpoch(Now() - published_at), Value(0.0)) / Value(3600.0),
            output_field=FloatField(),
        )
        score = ExpressionWrapper(
            (F("page_views") + Value(10))
            / Power(age_in_hours + Value(2.0), Value(gravity)),
            output_field=FloatField(),
        )
        return (
            self.get_queryset().annotate(ranking_score=score).order_by("-ranking_score")
        )


class PostPage(BasePage):
    """
    News items, inheriting from base Page and having their content defined by a stream field named content
    """

    objects = PostPageManager()

    parent_page_types = ["pages.PostIndexPage"]
    subpage_types = []
    template = "news/v3/detail.html"

    content = StreamField(POST_BLOCKS, min_num=1, max_num=1)
    image = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=True,
        related_name="+",
        on_delete=models.SET_NULL,
    )
    video_thumbnail = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=True,
        related_name="+",
        on_delete=models.SET_NULL,
    )
    summary = models.TextField(
        blank=True, default="", help_text="AI generated summary. Delete to regenerate."
    )
    tags = ClusterTaggableManager(through="pages.TaggedContent", blank=True)
    page_views = models.PositiveIntegerField(default=0)

    def serve(self, request, *args, **kwargs):
        if not flag_is_active(request, "v3"):
            # Rather than return a 404 on non v3 views, we allow Legacy
            # and wagtail to live at the same endpoint by serving the Legacy view
            from news.views import EntryDetailView

            return EntryDetailView.as_view()(request, slug=self.slug)

        mark_post_seen(getattr(request, "user", None), self.pk)
        return super().serve(request, *args, **kwargs)

    def get_content(self):
        if self.post_content_type in ["News", "Blogpost"]:
            return self.content
        else:
            return None

    def get_context(self, request, *args, **kwargs):
        ctx = super().get_context(request, *args, **kwargs)
        # Each card renders its author, which reads their badges and routing
        # keys: one query for the page rather than one per card.
        pages: models.QuerySet = (
            PostPage.objects.live()
            .select_related("owner")
            .prefetch_related(
                active_badges_prefetch("owner__badges"),
                "owner__profile_routing_keys",
            )
            .order_by("-first_published_at")
        )
        if self.first_published_at:
            next_objects = pages.filter(first_published_at__gt=self.first_published_at)
        else:
            next_objects = pages
        if next_objects.exists():
            ctx["next_post_items"] = [next_objects.last()]
        ctx["related_posts"] = (
            pages.filter(tags__in=self.tags.all()).exclude(pk=self.pk).distinct()[:3]
        ) or pages.filter(content__0__type=self.stream_content_type).exclude(
            pk=self.pk
        )[
            :3
        ]
        ctx["object"] = self.specific
        # Wagtail resolves the page being viewed by itself, so its author is not
        # one of the rows the queryset above prefetched.
        if self.owner_id is not None:
            prefetch_related_objects(
                [self.owner], active_badges_prefetch(), "profile_routing_keys"
            )
        ctx["post_author"] = self.author
        ctx["user_can_edit"] = self.user_can_edit(request.user)
        ctx["user_can_delete"] = self.user_can_delete(request.user)
        ctx["user_can_approve"] = False

        return ctx

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.title)
        result = super().save(*args, **kwargs)

        if not self.summary and self.live:
            logger.info(f"Passing {self.pk=} to dispatcher")
            summary_dispatcher.delay(self.pk, "PostPage")

        if not self.video_thumbnail and self.post_content_type == "Video" and self.live:
            logger.info(f"Setting thumbnail for {self.pk=}")
            set_thumbnail_for_video_page.delay(self.pk)

        return result

    def get_preview_context(self, request, mode_name):
        ctx = super().get_preview_context(request, mode_name)
        ctx["is_preview"] = True
        return ctx

    def edit_url(self):
        return reverse_lazy("v3-news-edit", kwargs={"slug": self.slug})

    def delete_url(self):
        return reverse_lazy("v3-news-delete", kwargs={"slug": self.slug})

    def to_v3_post_card_dict(self, author_role=None):
        """Dict shape consumed by `v3/includes/_post_card.html` items.

        The two meta slots match the post list at /news/: the type of the post
        ("News", "Video") and the library it is tagged with, rendered as
        "#beast". `self.tag` is a library `ContentTag`, not a post type, so it
        belongs in the second slot rather than the first.
        """
        return {
            "title": self.title,
            "url": self.get_absolute_url(),
            "date": self.date or self.publish_at,
            "category": self.type_label,
            "tag": str(self.tag) if self.tag else "",
            "author": (
                self.author.to_v3_profile_dict(role=author_role)
                if self.author
                else None
            ),
        }

    @cached_property
    def use_summary(self):
        return bool(len(self.summary))

    @property
    def visible_content(self):
        if self.post_content_type == "Video":
            return None
        if self.use_summary:
            return self.summary
        return self.content

    @property
    def card_summary(self):
        """Blurb for a post card: the description, or text from the body.

        Always text, never the body's markup. A card is a few lines wide, and
        the body carries headings, lists and images sized for the post page.
        """
        if self.post_content_type == "Video":
            return ""
        if self.use_summary:
            return self.summary
        return Truncator(_html_to_text(str(self.content))).chars(
            DESCRIPTION_SUMMARY_MAX_LENGTH
        )

    @property
    def needs_approval(self):
        return self.workflow_in_progress

    @cached_property
    def search_body(self):
        """Plain-text body used for search indexing.

        Indexing `content` directly stores the raw block output, which for
        markdown and rich text is HTML - a search for "p" would then match
        every post through its `<p>` tags.

        Failures are swallowed on purpose: the indexing task records an error
        without re-raising, so a raising indexer would quietly make the post
        unfindable instead of failing loudly.
        """
        try:
            field = self._meta.get_field("content")
            return strip_tags(" ".join(field.get_searchable_content(self.content)))
        except Exception:
            logger.exception("search_body_failed", page_id=self.pk)
            return ""

    @cached_property
    def stream_content_type(self):
        if not len(self.content):
            return ""
        else:
            return self.content[0].block.name

    @cached_property
    def post_content_type(self):
        return CONTENT_TYPES_BY_BLOCK.get(
            self.stream_content_type, UNKNOWN_CONTENT_TYPE
        ).content_type

    @cached_property
    def icon_name(self):
        return CONTENT_TYPES_BY_BLOCK.get(
            self.stream_content_type, UNKNOWN_CONTENT_TYPE
        ).icon_name

    @cached_property
    def filter_name(self):
        return CONTENT_TYPES_BY_BLOCK.get(
            self.stream_content_type, UNKNOWN_CONTENT_TYPE
        ).filter_name

    @cached_property
    def author(self):
        return self.owner

    def get_absolute_url(self):
        return self.url

    @cached_property
    def image_url(self):
        if not self.image:
            return ""
        return self.image.get_rendition("original").url

    @cached_property
    def created_at(self):
        return self.first_published_at

    @cached_property
    def publish_at(self):
        return self.last_published_at

    @cached_property
    def date(self):
        return self.first_published_at

    @cached_property
    def type_label(self):
        """How the post's type is worded on a card, e.g. "Blog".

        Deliberately not `post_content_type`. That is the internal name of the
        type, and for one of them the two differ: a reader is shown "Blog"
        where the code says "Blogpost".
        """
        return CONTENT_TYPES_BY_BLOCK.get(
            self.stream_content_type, UNKNOWN_CONTENT_TYPE
        ).header_label

    @cached_property
    def tag(self):
        if self.tags.exists():
            return self.tags.first()
        return None

    @cached_property
    def external_url(self):
        if self.post_content_type == "Link":
            return self.content[0].value
        elif self.post_content_type == "Video":
            return self.content[0].value.url
        else:
            return None

    # Measured from the first revision, so a later edit does not restart it.
    EDIT_WINDOW = timedelta(hours=6)

    @property
    def edit_window_remaining(self):
        """Time left in the edit window, or None once it has closed.

        Not cached: the value moves with the clock, so a `cached_property`
        would freeze it for the life of the request's page object.
        """
        first_revision = self.revisions.order_by("created_at").first()
        if not first_revision:
            return None

        remaining = (first_revision.created_at + self.EDIT_WINDOW) - localtime(now())
        return remaining if remaining > timedelta(0) else None

    @property
    def edit_window_remaining_display(self):
        """The remaining window as "5h 9m", or "9m" inside the last hour."""
        remaining = self.edit_window_remaining
        if remaining is None:
            return ""

        # Clamped: the final 59 seconds would floor to "0m" while still editable.
        minutes = max(1, int(remaining.total_seconds() // 60))
        hours, minutes = divmod(minutes, 60)
        return f"{hours}h {minutes}m" if hours else f"{minutes}m"

    def _in_edit_window(self):
        return self.edit_window_remaining is not None

    def user_can_edit(self, user):
        return self.owner == user and self._in_edit_window()

    def user_can_delete(self, user):
        return self.owner == user and self._in_edit_window()

    content_panels = BasePage.content_panels + [
        "tags",
        "content",
        "image",
        "summary",
        "video_thumbnail",
        FieldPanel("page_views", read_only=True),
    ]

    # `title` is already indexed by Page.search_fields, so it is not repeated
    # here. Note that filters have to be applied *before* .search(): the search
    # backend rejects StreamField and tag lookups, and the SearchResults it
    # returns is not a queryset. See PostIndexPage._results for how the feed
    # works around that.
    search_fields = BasePage.search_fields + [
        index.SearchField("search_body"),
        index.SearchField("summary"),
        index.SearchField("post_content_type"),
        index.RelatedFields(
            "tags",
            [
                index.SearchField("name"),
                index.SearchField("slug"),
            ],
        ),
        index.RelatedFields(
            "owner",
            [
                index.SearchField("display_name"),
                index.AutocompleteField("display_name"),
            ],
        ),
        # Prefix matching reads its own vector. Title and author only: prefixes
        # over body text match far more than a partially typed name should.
        index.AutocompleteField("title"),
    ]


class LegalPage(BasePage):
    """Simple policy/legal page: title + rich text body.

    "Last Updated" in the template uses the built-in `last_published_at`,
    so republishing in Wagtail auto-updates the visible date.
    """

    template = "v3/legal_page.html"

    parent_page_types = ["pages.RoutableHomePage"]
    subpage_types = []

    body = RichTextField(features=settings.RICH_TEXT_FEATURES, blank=True)
    image = models.ForeignKey(
        "wagtailimages.Image",
        verbose_name=("Image"),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    cards = StreamField(
        [
            ("card", LegalPageCardBlock()),
        ],
        null=True,
        blank=True,
    )

    content_panels = BasePage.content_panels + [
        "body",
        "image",
        "cards",
    ]

    @property
    def even_cards(self):
        return self.cards[0::2]

    @property
    def odd_cards(self):
        return self.cards[1::2]


class DonationPage(BasePage):
    """
    Simple copy + form page for accepting donations.

    Handles the logic for submitted payments, and allows for
    customizing page copy as well accepted donation amounts and
    minimums
    """

    template = "v3/donation_page.html"

    parent_page_types = ["pages.RoutableHomePage"]
    subpage_types = []

    header_text = models.TextField(
        default="",
    )
    legal_copy = RichTextField(
        help_text="Text that will appear in small font underneath the form as a disclaimer.",
        default="",
    )
    image = models.ForeignKey(
        "wagtailimages.Image",
        verbose_name=("Image"),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    donation_product_id = models.CharField(
        default="",
        help_text=(
            "Stripe Product ID for the donation product. Used to submit the purchase,"
            " and automatically populates the available donation amounts with the prices from stripe."
            " A user selects amount price will be presented as a fillable field, and the minimum price"
            " from stripe will be respected by the form."
        ),
    )
    testimonial_quote = models.TextField(
        default="",
        help_text="Quote from boost user to display as a testimonial.",
    )
    testimonial_user = models.ForeignKey(
        get_user_model(),
        on_delete=models.SET_NULL,
        null=True,
    )
    usage_table = StreamField(
        [
            ("table", TableBlock()),
        ],
        min_num=1,
        max_num=1,
        null=True,
    )
    faq_content = StreamField(
        [
            ("faq", FaqBlock()),
        ],
        null=True,
        blank=True,
    )

    content_panels = BasePage.content_panels + [
        "image",
        "header_text",
        "donation_product_id",
        "legal_copy",
        "testimonial_quote",
        "testimonial_user",
        "usage_table",
        "faq_content",
    ]

    def get_context(self, request, *args, **kwargs):
        ctx = super().get_context(request, *args, **kwargs)
        ctx["donation_form"] = DonationForm()
        ctx["public_key"] = settings.STRIPE_PUBLIC_KEY

        try:
            ctx["donation_prices"], ctx["default_donation_price"] = (
                self.get_donation_prices()
            )  # cached 5 min
        except StripeError or APIConnectionError or InvalidRequestError:
            logger.exception(
                "donation_prices_unavailable", product=self.donation_product_id
            )
            ctx["donation_prices"], ctx["default_donation_price"] = [], None

        return ctx

    def get_donation_prices(self):
        PRICES_KEY = "donation_prices"
        DEFAULT_PRICE_KEY = "default_donation_price"

        if (donation_prices := cache.get(PRICES_KEY)) and (
            default_price := cache.get(DEFAULT_PRICE_KEY)
        ):
            return donation_prices, default_price

        def cmp(a, b):
            """
            Comparison function. Handle null case, and returns class -1, 0, 1. Null is always treated as max value
            so it will be sorted to the end of the list.
            """
            a_val = itemgetter("unit_amount")(a)
            b_val = itemgetter("unit_amount")(b)

            if not a_val and b_val:
                return 1
            elif not b_val and a_val:
                return -1
            elif not a_val and not b_val:
                return 0
            else:
                return (int(a_val) > int(b_val)) - (int(a_val) < int(b_val))

        donation_prices = sorted(
            get_prices_for_product(self.donation_product_id).to_dict().get("data"),
            key=cmp_to_key(cmp),
        )
        default_price = get_default_price_for_product(self.donation_product_id)

        cache.set(PRICES_KEY, donation_prices, 300)
        cache.set(DEFAULT_PRICE_KEY, default_price, 300)

        return donation_prices, default_price

    def serve(self, request):

        if request.method == "POST":
            form = DonationForm(request.POST)
            try:
                if form.is_valid():
                    order = form.save()
                    if order.get("payment_intent_status") == "requires_action":
                        return JsonResponse(
                            {"errors": {"stripe_error": "Card requires action."}},
                            status=400,
                        )
                    # A shirt is accepted once the payment has gone through
                    # (form validation already checked the shipping details)
                    shirt_accepted = bool(
                        order.get("payment_intent_status") == "succeeded"
                        and form.shirt_order
                    )
                    # The gift alone: covered shirt shipping is charged too but
                    # is not part of the gift
                    gift_cents = order.get("amount") - order.get("shipping_amount", 0)
                    shirt_value_cents = (
                        DonationForm.SHIRT_VALUE_CENTS if shirt_accepted else 0
                    )
                    donation = CharitableDonation.objects.create(
                        donation_name=f"{order.get("first_name")} {order.get("last_name")}",
                        email=order.get("email"),
                        # The tax-deductible amount: the gift less the estimated
                        # value of a thank you shirt the donor accepted
                        amount=gift_cents - shirt_value_cents,
                        gift_amount=gift_cents,
                        shirt_value=shirt_value_cents,
                        stripe_payment_id=order.get("payment_intent_id"),
                        corporation_name=order.get("organization"),
                        giving_for_org=order.get("giving_for_org"),
                        subscribe_mailing=order.get("subscribe_mailing"),
                        donor_opt_out=order.get("donor_opt_out"),
                        shipping_amount=order.get("shipping_amount", 0),
                        # Kept on the donation so a failed order can be resent
                        shirt_order=form.shirt_order if shirt_accepted else None,
                        shirt_order_status=(
                            CharitableDonation.ShirtOrderStatus.PENDING
                            if shirt_accepted
                            else CharitableDonation.ShirtOrderStatus.NONE
                        ),
                    )

                    card_last_4 = order.get("card4")
                    card_brand = order.get("card_brand")
                    email = order.get("email")

                    send_donation_receipt.delay(
                        donation.id, card_last_4, card_brand, email
                    )

                    if shirt_accepted:
                        create_printful_shirt_order.delay(
                            external_id=donation.uuid.hex, **form.shirt_order
                        )

                    return JsonResponse(
                        {
                            "redirect_url": reverse_lazy(
                                "thank_you", kwargs={"slug": donation.uuid}
                            )
                        }
                    )
                else:
                    response = JsonResponse({"errors": form.errors})
                    response.status_code = 400
                    return response
            except StripeError or APIConnectionError or InvalidRequestError as e:
                response = JsonResponse({"errors": {"stripe_error": e.user_message}})
                response.status_code = e.http_status or 400
                return response

        context = self.get_context(request)
        return render(
            request,
            self.get_template(request),
            context,
        )
