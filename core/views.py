import mimetypes
import os
import random
import re
from pathlib import Path

import requests
from django.db import connection
from django.db.models import Count
from django.utils import timezone

from textwrap import dedent
from urllib.parse import urljoin

import structlog
from bs4 import BeautifulSoup
import chardet
from dateutil.parser import parse
from django.conf import settings
from django.db.models import Exists, OuterRef
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.mixins import UserPassesTestMixin
from django.core.cache import caches
from django.contrib.auth.decorators import login_required
from django.http import (
    FileResponse,
    Http404,
    HttpResponse,
    HttpResponseNotFound,
    HttpResponseRedirect,
    HttpRequest,
    JsonResponse,
)
from django.shortcuts import redirect
from django.views.decorators.http import require_POST
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from django.views.generic import TemplateView
from waffle import flag_is_active

from core.forms import WysiwygImageUploadForm
from news.services import get_latest_post_cards
from core.templatetags.custom_static import large_static
from config.settings import ENABLE_DB_CACHE
from libraries.constants import (
    DEVELOP_RELEASE_URL_PATH_STR,
    LATEST_RELEASE_URL_PATH_STR,
    MASTER_RELEASE_URL_PATH_STR,
)
from libraries.mixins import VersionAlertMixin
from libraries.utils import (
    legacy_path_transform,
    build_canonical_uri,
    get_prioritized_library_view,
    get_prioritized_version,
    get_version_for_docs_path,
    set_selected_boost_version,
    modernize_boost_slug,
    designed_for_html,
    benchmark_sets,
)
from mailing_list import constants
from versions.models import Version, docs_path_to_boost_name

from . import context_processors
from .mixins import V3Mixin, iter_v3_views
from mailing_list.constants import MAILING_LIST_LABELS as _ML_LABELS
from mailing_list.mixins import (
    MailingListCardMixin,
    get_subscription_state_count_and_email,
)
from .asciidoc import convert_adoc_to_html
from .boostrenderer import (
    convert_img_paths,
    extract_file_data,
    get_content_from_s3,
    get_meta_redirect_from_html,
    get_s3_client,
)
from .constants import (
    BadgeToken,
    SourceDocType,
    BOOST_LIB_PATH_RE,
    BOOST_VERSION_REGEX,
    DOCS_BETA_VERSION_PATH_RE,
    SLACK_MEMBER_COUNT,
    STATIC_CONTENT_EARLY_EXIT_PATH_PREFIXES,
)
from .hero import community_hero_context
from .htmlhelper import (
    modernize_legacy_page,
    convert_name_to_id,
    modernize_preprocessor_docs,
    remove_library_boostlook,
    is_in_no_process_libs,
    is_in_fully_modernized_libs,
    is_in_no_wrapper_libs,
    is_managed_content_type,
    is_valid_modernize_value,
    get_is_iframe_destination,
    remove_unwanted,
    minimize_uris,
    add_canonical_link,
)
from .markdown import process_md
from .models import RenderedContent, SiteSettings, WysiwygImage
from .tasks import (
    clear_rendered_content_cache_by_cache_key,
    clear_rendered_content_cache_by_content_type,
    refresh_content_from_s3,
    save_rendered_content,
)


from libraries.models import Category, Library, LibraryVersion, Tier
from pages.routing import post_index_url
from libraries.utils import (
    get_commit_data_by_release_for_library,
    commit_data_to_stats_bars,
)

from .install_commands import INSTALL_PKG_MANAGERS, INSTALL_SYSTEM_INSTALL
from .mock_data import SharedResources  # noqa: F401

logger = structlog.get_logger()


def BSLView(request):
    file_path = os.path.join(settings.BASE_DIR, "static/license.txt")

    if os.path.exists(file_path):
        with open(file_path, "r") as file:
            content = file.read()
        return HttpResponse(content, content_type="text/plain")
    else:
        raise Http404("File not found.")


class CalendarView(V3Mixin, TemplateView):
    template_name = "calendar.html"
    v3_template_name = "v3/calendar.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["boost_calendar"] = settings.BOOST_CALENDAR
        return ctx

    def get_v3_context_data(self, **kwargs):
        ctx = super().get_v3_context_data(**kwargs)
        ctx["timezone"] = "America/Chicago"
        return ctx


class BoostDevelopmentView(CalendarView):
    template_name = "boost_development.html"


def build_recent_community_posts():
    """The four recent post cards, with their authors' active badges loaded."""
    return get_latest_post_cards(limit=4)


class CommunityView(MailingListCardMixin, V3Mixin, TemplateView):
    template_name = "community.html"
    v3_template_name = "v3/community.html"

    def dispatch(self, request, *args, **kwargs):
        response = super().dispatch(request, *args, **kwargs)
        if not flag_is_active(request, "v3"):
            return response

        version_slug = self.kwargs.get("version_slug")
        if not version_slug:
            version_data = context_processors.selected_version(self.request)
            target = (
                version_data["selected_version"].slug
                if version_data["selected_version_is_non_latest"]
                else LATEST_RELEASE_URL_PATH_STR
            )
            return redirect("community-version", version_slug=target)
        if version_slug != LATEST_RELEASE_URL_PATH_STR:
            set_selected_boost_version(version_slug, response)
        return response

    def get_v3_context_data(self, **kwargs):
        libraries_shown_in_community_page = 4
        ctx = super().get_v3_context_data(**kwargs)
        ctx["slack_member_count"] = SLACK_MEMBER_COUNT
        ctx["help_options"] = [
            {
                "quote": "I'm stuck on an error",
                "description": "Visit the CPPLang Slack for fast responses, quick debugging and real-time conversation",
                "cta_text": f"Join Slack {SLACK_MEMBER_COUNT} members",
                "cta_url": "https://cppalliance.org/slack/",
                "author": {
                    "name": "Ethan Mercer",
                    "role": "Contributor",
                    "avatar_url": large_static(
                        "img/v3/community-page/avatar-beaver-character.png"
                    ),
                },
            },
            {
                "quote": "I have a proposal for a new feature",
                "description": "Propose libraries, participate in the formal review and submit major features on the mailing list",
                "cta_text": "Subscribe now",
                "cta_url": "https://lists.boost.org/mailman3/lists/boost.lists.boost.org/",
                "author": {
                    "name": "Sofia Delgado",
                    "role": "Author",
                    "avatar_url": large_static(
                        "img/v3/community-page/avatar-mouse-character.png"
                    ),
                },
            },
            {
                "quote": "I found a bug",
                "description": "Find the library you're looking for on GitHub, follow the reporting template and let the author know",
                "cta_text": "Report it on GitHub",
                "cta_url": "https://github.com/boostorg/boost",
                "author": {
                    "name": "Lars Hoffmann",
                    "role": "Maintainer",
                    "avatar_url": large_static(
                        "img/v3/community-page/avatar-cheetah-character.png"
                    ),
                },
            },
            {
                "quote": "I have a general question",
                "description": "Post on Reddit and engage in casual chat with fellow Boost enthusiasts",
                "cta_text": "Visit Reddit",
                "cta_url": "https://www.reddit.com/user/boostlibs/",
                "author": {
                    "name": "Priya Nambiar",
                    "role": "Contributor",
                    "avatar_url": large_static(
                        "img/v3/community-page/avatar-fish-character.png"
                    ),
                },
            },
        ]
        version_slug = self.kwargs.get("version_slug", LATEST_RELEASE_URL_PATH_STR)
        selected_version = context_processors.selected_version(self.request)[
            "selected_version"
        ]

        # Subquery: does this library have any LibraryVersion at or before the
        # selected Boost version?
        existed_at_selected = LibraryVersion.objects.filter(
            library=OuterRef("pk"),
            version__name__lte=selected_version.name,
            version__full_release=True,
        )

        site_settings = SiteSettings.load()
        pinned_libs = list(
            site_settings.pinned_community_libraries.filter(
                Exists(existed_at_selected)
            ).prefetch_related("categories")
        )
        pinned_slugs = [lib.slug for lib in pinned_libs]
        remaining_slots = libraries_shown_in_community_page - len(pinned_libs)
        random_libs = (
            list(
                Library.objects.filter(tier=Tier.FLAGSHIP)
                .filter(Exists(existed_at_selected))
                .exclude(slug__in=pinned_slugs)
                .prefetch_related("categories")
                .order_by("?")[:remaining_slots]
            )
            if remaining_slots > 0
            else []
        )
        flagship_libs = pinned_libs + random_libs

        libraries = []
        for lib in flagship_libs:
            lv = (
                LibraryVersion.objects.filter(
                    library=lib,
                    version__name__lte=selected_version.name,
                    version__full_release=True,
                )
                .order_by("-version__name")
                .first()
            )
            if not lv:
                # Fallback: show the highest C++ version the library supports.
                lv = (
                    LibraryVersion.objects.filter(
                        library=lib,
                        version__full_release=True,
                    )
                    .order_by("-version__name")
                    .first()
                )
            cpp_version = (
                f"C++ {lv.cpp_standard_minimum}"
                if lv and lv.cpp_standard_minimum
                else ""
            )
            libraries.append(
                {
                    "name": lib.display_name_short,
                    "url": reverse(
                        "library-detail",
                        kwargs={
                            "version_slug": version_slug,
                            "library_slug": lib.slug,
                        },
                    ),
                    "description": lib.description or "",
                    "categories": [cat.name for cat in lib.categories.all()],
                    "cpp_version": cpp_version,
                }
            )
        ctx["libraries"] = libraries
        ctx["libraries_url"] = self.request.build_absolute_uri(
            reverse(
                "libraries-list",
                kwargs={
                    "version_slug": version_slug,
                    "library_view_str": "list",
                },
            )
        )
        ctx["posts"] = get_latest_post_cards(limit=4, request=self.request)
        ctx["news_url"] = self.request.build_absolute_uri(post_index_url(self.request))
        ctx["contribute_url"] = self.request.build_absolute_uri(
            "/doc/contributor-guide/contributors-faq.html"
        )
        ctx["install_card_pkg_managers"] = INSTALL_PKG_MANAGERS
        ctx["install_card_system_install"] = INSTALL_SYSTEM_INSTALL
        ctx["create_account_card_body_html"] = (
            "<p>Your contribution badges appear on your Boost profile with:</p>"
            "<ul>"
            "<li>Contribution statistics</li>"
            "<li>Progress towards next badge</li>"
            "</ul>"
        )
        ctx["create_account_card_preview_url"] = large_static(
            "img/v3/community-page/community-create-account-preview.png"
        )
        now = timezone.now()
        ctx["recent_threads_url"] = (
            f"https://lists.boost.org/archives/list/boost@lists.boost.org/"
            f"{now.year}/{now.month}/"
        )
        ctx["archive_url"] = (
            "https://lists.boost.org/archives/list/boost@lists.boost.org/latest"
        )
        ctx.update(community_hero_context())
        return ctx


class ClearCacheView(UserPassesTestMixin, View):
    http_method_names = ["get"]
    login_url = "/login/"

    def get(self, request, *args, **kwargs):
        """Clears the redis and database cache for given parameters.

        Params (must pass one):
            content_type: The content type to clear. Example: "text/asciidoc"
            cache_key: The cache key to clear.
        """
        content_type = self.request.GET.get("content_type")
        cache_key = self.request.GET.get("cache_key")
        if not content_type and not cache_key:
            return HttpResponseNotFound()

        if content_type:
            clear_rendered_content_cache_by_content_type.delay(content_type)

        if cache_key:
            clear_rendered_content_cache_by_cache_key.delay(cache_key)

        return HttpResponse("Cache cleared")

    def handle_no_permission(self):
        """Handle a user without permission to access this page."""
        return HttpResponse(
            "You do not have permission to access this page.", status=403
        )

    def test_func(self):
        """Check if the user is a staff member"""
        return self.request.user.is_staff


class MarkdownTemplateView(TemplateView):
    template_name = "markdown_template.html"
    content_dir = settings.BASE_CONTENT
    markdown_local = None

    def setup(self, request, *args, **kwargs):
        super().setup(request, *args, **kwargs)
        self.markdown_local = kwargs.get("markdown_local", None)

    def build_path(self):
        """
        Builds the path from URL kwargs
        """
        content_path = self.kwargs.get("content_path")
        updated_legacy_path = legacy_path_transform(content_path)
        if updated_legacy_path != content_path:
            return redirect(
                reverse(
                    self.request.resolver_match.view_name,
                    kwargs={"content_path": updated_legacy_path},
                )
            )

        print(self.markdown_local)
        if self.markdown_local:
            # Can we find a file with this path?
            path = (
                f"{settings.TEMPLATES[0]['DIRS'][0]}/markdown/{self.markdown_local}.md"
            )
            if os.path.isfile(path):
                return path

        if not content_path:
            return

        # If the request includes the file extension, return that
        if content_path[-5:] == ".html" or content_path[-3:] == ".md":
            return f"{self.content_dir}/{content_path}"

        # Trim any trailing slashes
        if content_path[-1] == "/":
            content_path = content_path[:-1]

        # Can we find a markdown file with this path?
        path = f"{self.content_dir}/{content_path}.md"

        # Note: The get() method also checks isfile(), but since we need to try multiple
        # paths/extensions, we need to call it here as well.
        if os.path.isfile(path):
            return path

        # Can we find an HTML file with this path?
        path = f"{self.content_dir}/{content_path}.html"
        if os.path.isfile(path):
            return path

        # Can we find an index file with this path?
        path = f"{self.content_dir}/{content_path}/index.html"
        if os.path.isfile(path):
            return path

        # If we get here, there is nothing else for us to try.
        return

    def get(self, request, *args, **kwargs):
        """
        Verifies the file and returns the frontmatter and content
        """
        path = self.build_path()

        # Avoids a TypeError from os.path.isfile if there is no path
        if not path:
            logger.info(
                "markdown_template_view_no_valid_path",
                content_path=kwargs.get("content_path"),
                status_code=404,
            )
            raise Http404("Markdown not found")

        if not os.path.isfile(path):
            logger.info(
                "markdown_template_view_no_valid_file",
                content_path=kwargs.get("content_path"),
                path=path,
                status_code=404,
            )
            raise Http404("Post not found")

        context = {}
        context["frontmatter"], context["content"] = process_md(path)
        logger.info(
            "markdown_template_view_success",
            content_path=kwargs.get("content_path"),
            path=path,
            status_code=200,
        )
        return self.render_to_response(context)


class LearnPageView(MailingListCardMixin, V3Mixin, TemplateView):
    v3_template_name = "v3/learn_page.html"

    def get_v3_context_data(self, **kwargs):
        ctx = super().get_v3_context_data(**kwargs)
        ctx["learn_card_data"] = [
            {
                "title": "I want to learn:",
                "text": (
                    "How to install Boost, use its libraries, build projects, "
                    "and get help when you need it."
                ),
                "links": [
                    {
                        "label": "Explore common use cases",
                        "url": "/doc/user-guide/common-introduction.html",
                    },
                    {
                        "label": "Build with CMake",
                        "url": "/doc/user-guide/building-with-cmake.html",
                    },
                    {
                        "label": "Visit the FAQ",
                        "url": "/doc/user-guide/faq.html",
                    },
                ],
                "url": "/doc/user-guide/getting-started.html",
                "label": "Get started with Boost",
                "image_src": large_static("img/v3/learn-page/learn-how-to.webp"),
                "mobile_image_src": large_static("img/v3/learn-page/learn-how-to.webp"),
            },
            {
                "title": "I want to contribute:",
                "text": (
                    "How to contribute to Boost, propose new libraries, "
                    "and engage in formal reviews."
                ),
                "links": [
                    {
                        "label": "Contribute to an existing library",
                        "url": "/doc/contributor-guide/contributors-faq.html",
                    },
                    {
                        "label": "Learn about formal reviews",
                        "url": "/doc/formal-reviews/submissions.html",
                    },
                    {
                        "label": "Visit the Contributors FAQ",
                        "url": "/doc/contributor-guide/contributors-faq.html",
                    },
                ],
                "url": "/doc/contributor-guide/requirements/library-requirements.html",
                "label": "Propose a new library",
                "image_src": large_static("img/v3/learn-page/learn-contribute.webp"),
                "mobile_image_src": large_static(
                    "img/v3/learn-page/learn-contribute.webp"
                ),
            },
        ]

        ctx["library_cards"] = self._build_category_cards()

        ctx["why_boost_cards"] = [
            {
                "title": "Write code faster",
                "description": "Production-ready solutions that save months of development.",
            },
            {
                "title": "World-class engineering",
                "description": "Built and maintained by C++ standards committee members and industry experts.",
            },
            {
                "title": "Proven reliability",
                "description": "Trusted in millions of applications, from startups to Fortune 500 infrastructure.",
            },
            {
                "title": "Security you can trust",
                "description": "Rigorous peer review catches what solo development misses.",
            },
            {
                "title": "Modern approach to C++",
                "description": "Balancing current standards with what delivers the best performance.",
            },
            {
                "title": "Shaping the future",
                "description": "Over two dozen Boost libraries have been adopted into the ISO C++ standard.",
            },
        ]

        ctx["post_cards_data"] = {
            "heading": "Posts from the Boost community",
            "view_all_url": post_index_url(self.request),
            "view_all_label": "View all posts",
            "posts": get_latest_post_cards(limit=4, request=self.request),
        }
        ctx["boost_community_data"] = {
            "heading": "The Boost community",
            "primary_cta_label": "Explore the community",
            "primary_cta_url": reverse("community"),
            "items": [
                {
                    "title": "Stay up to date",
                    "description": "Watch the Boost GitHub org for the latest releases and activity.",
                    "cta_url": "https://github.com/boostorg/boost",
                    "cta_label": "Watch now",
                    "icon_name": "calendar-multiple-check",
                },
                {
                    "title": "Get help",
                    "description": "Chat with thousands of C++ developers on the CPPLang Slack.",
                    "cta_url": "https://cppalliance.org/slack/",
                    "cta_label": "Join now",
                    "icon_name": "headset",
                },
                {
                    "title": "Fix an issue",
                    "description": "Browse open issues and contribute fixes on GitHub.",
                    "cta_url": "https://github.com/boostorg/boost/issues",
                    "cta_label": "Get involved",
                    "icon_name": "chat",
                },
            ],
        }
        return ctx

    @staticmethod
    def _build_category_cards():
        """Return library categories shuffled per request, with live counts."""
        categories = list(
            Category.objects.annotate(library_count=Count("libraries", distinct=True))
            .filter(library_count__gt=0)
            .exclude(name__isnull=True)
            .exclude(name="")
            .only("name", "slug", "short_description")
        )
        random.shuffle(categories)
        cards = []
        for category in categories:
            cards.append(
                {
                    "title": category.name,
                    "description": category.short_description,
                    "badge_count": category.library_count,
                    "cta_label": "Start here",
                    "cta_href": category.get_filter_url(),
                }
            )
        return cards


class ContentNotFoundException(Exception):
    pass


class BaseStaticContentTemplateView(TemplateView):
    template_name = "adoc_content.html"
    allowed_db_save_types = {"text/asciidoc"}
    html_content_types = {"text/html", "text/html; charset=utf-8"}

    def get(self, request, *args, **kwargs):
        """Return static content that originates in S3.

        The result is cached in a couple of different places to avoid multiple
        roundtrips to S3.

        Any valid S3 key to the S3 bucket specified in settings can be returned by
        this view. Pages like the Help page are stored in S3 and rendered via
        this view, for example.

        See the *_static_config.json files for URL mappings to specific S3 keys.
        """
        content_path = self.kwargs.get("content_path")

        # Exit early for paths we know we don't want to handle here. We know that these
        #  paths should have been resolved earlier by the URL router, and if we return
        #  a 404 here redirecting will be handled by the webserver configuration.
        if content_path.startswith(STATIC_CONTENT_EARLY_EXIT_PATH_PREFIXES):
            raise Http404("Content not found")

        updated_legacy_path = legacy_path_transform(content_path)
        if updated_legacy_path != content_path:
            return redirect(
                reverse(
                    self.request.resolver_match.view_name,
                    kwargs={"content_path": updated_legacy_path},
                )
            )

        # For some reason, if a user cancels a social signup (cancelling a GitHub
        # signup, for example), the redirect URL comes through this view, so we
        # must manually redirect it.
        if "accounts/github/login/callback" in content_path:
            return redirect(content_path)

        try:
            content_path = self.get_library_content_path(content_path)
            self.content_dict = self.get_content(content_path)
            # If the content is an HTML file with a meta redirect, redirect the user.
            if self.content_dict.get("redirect"):
                return redirect(self.content_dict.get("redirect"))

        except ContentNotFoundException:
            logger.info(f"get_content_from_s3_view_not_in_cache {content_path} 404")
            raise Http404("Content not found")
        return super().get(request, *args, **kwargs)

    def get_library_content_path(self, content_path):
        # here we handle the translation from "release/..." to /$version_x_y_z/...
        if content_path.startswith(f"{LATEST_RELEASE_URL_PATH_STR}/"):
            version = Version.objects.most_recent()
            content_path = content_path.replace(
                f"{LATEST_RELEASE_URL_PATH_STR}/", f"{version.stripped_boost_url_slug}/"
            )
        return content_path

    def cache_result(self, static_content_cache, cache_key, result):
        static_content_cache.set(cache_key, result)

    def get_content(self, content_path):
        """Return content from cache, database, or S3."""
        static_content_cache = caches["static_content"]
        cache_key = f"static_content_{content_path}"
        result = self.get_from_cache(static_content_cache, cache_key)

        if result is None:
            result = self.get_from_database(cache_key)
            if result:
                # When we get a result from the database, we refresh its content
                refresh_content_from_s3.delay(content_path, cache_key)

        if result is None:
            result = self.get_from_s3(content_path)
            if result:
                # Save to database
                self.save_to_database(cache_key, result)
                # Cache the result
                self.cache_result(static_content_cache, cache_key, result)

        if result is None:
            logger.info(
                "get_content_from_s3_view_no_valid_object",
                key=content_path,
                status_code=404,
            )
            raise ContentNotFoundException("Content not found")

        return result

    def get_context_data(self, **kwargs):
        """Return the content and content type for the template.

        In some cases, the content type is changed depending on the context.

        """
        context = super().get_context_data(**kwargs)
        content_type = self.content_dict.get("content_type")
        content = self.content_dict.get("content")

        if content_type == "text/asciidoc":
            content_type = "text/html"

        context.update(
            {
                "content": content,
                "content_type": content_type,
                "selected_version": self.get_selected_version(),
                # These pages are served through a shared HTTP cache, so their
                # HTML must not bake in one visitor's login state. The header
                # leaves the auth slot empty and fetches it per request.
                "defer_auth_state": True,
            }
        )
        logger.info(
            "get_content_from_s3_view_success", key=self.kwargs.get("content_path")
        )

        return context

    def get_selected_version(self) -> Version | None:
        content_path = self.kwargs.get("content_path")
        boost_name = docs_path_to_boost_name(content_path)
        if not boost_name:
            return None
        try:
            version = Version.objects.get(name=boost_name)
        except Version.DoesNotExist:
            version = None
        return version

    def get_from_cache(self, static_content_cache, cache_key):
        cached_result = static_content_cache.get(cache_key)
        return cached_result if cached_result else None

    def get_from_database(self, cache_key) -> dict[str, str | bytes] | None:
        rendered_content_cache_time = 2628288
        dev_docs = ["static_content_develop/", "static_content_master/"]
        for substring in dev_docs:
            if substring in cache_key:
                rendered_content_cache_time = 3600
        now = timezone.now()
        start_time = now - timezone.timedelta(seconds=rendered_content_cache_time)
        try:
            content_obj = RenderedContent.objects.filter(modified__gte=start_time).get(
                cache_key=cache_key
            )
            return {
                "content": content_obj.content_html.encode("utf-8"),
                "content_type": content_obj.content_type,
                "updated": content_obj.modified,
            }
        except RenderedContent.DoesNotExist:
            return None

    def get_from_s3(self, content_path):
        # Let other requests use this request's database connection while it
        # waits on S3. Closing returns it to the pool, and the next query takes
        # one again. Inside a transaction, closing would roll it back.
        if not connection.in_atomic_block:
            connection.close()
        result = get_content_from_s3(key=content_path)
        if not result:
            return None

        content = result.get("content")
        content_type = result.get("content_type")
        result["source_content_type"] = None

        # Check if the content is an asciidoc file. If so, convert it to HTML.
        # todo: confirm necessary: not clear where this is still needed, as the
        #  content type for library docs is set to text/html, maybe descriptions and
        #  release notes
        if content_type == "text/asciidoc":
            result["content"] = self.convert_adoc_to_html(content)

        # Check if the content is an HTML file. If so, check for a meta redirect.
        if content_type.startswith("text/html"):
            has_redirect = get_meta_redirect_from_html(content)
            if not has_redirect and "spirit-nav".encode() not in content:
                # Yes, this is a little gross, but it's the best we could think of.
                # The 'assert', 'url' libraries (1.89) are examples that set this,
                # is essentially everything that's not an antoradoc. Perfect is the
                # enemy of good enough.
                result["source_content_type"] = SourceDocType.ASCIIDOC

        return result

    def get_template_names(self):
        content_type = self.content_dict.get("content_type")
        if content_type == "text/asciidoc":
            return [self.template_name]
        return []

    def render_to_response(self, context, **response_kwargs):
        """Return the HTML response with a template, or just the content directly."""
        if self.get_template_names():
            content = self.process_content(context["content"])
            context["content"] = content
            return super().render_to_response(context, **response_kwargs)
        content = self.process_content(context["content"])
        return HttpResponse(content, content_type=context["content_type"])

    def save_to_database(self, cache_key, result):
        """Saves the rendered asciidoc content to the database."""
        content_type = result.get("content_type")
        if content_type in self.allowed_db_save_types:
            last_updated_at_raw = result.get("last_updated_at")
            last_updated_at = (
                parse(last_updated_at_raw) if last_updated_at_raw else None
            )
            save_rendered_content.delay(
                cache_key,
                content_type,
                result["content"],
                last_updated_at=last_updated_at,
            )

    def convert_adoc_to_html(self, content):
        """Renders asciidoc content to HTML."""
        return convert_adoc_to_html(content)

    def process_content(self, content):
        """No op, override in children if required."""
        return content


class StaticContentTemplateView(BaseStaticContentTemplateView):
    def get(self, request, content_path, *args, **kwargs):
        # filter out direct access to the doc paths
        path_regexes = [
            re.compile(rf"^{BOOST_VERSION_REGEX}/doc/html/.+$"),
            re.compile(rf"^{BOOST_VERSION_REGEX}/libs/.+$"),
        ]
        path_match = any(regex.match(content_path) for regex in path_regexes)
        if path_match:
            raise Http404("Content not found")
        return super().get(request, *args, **kwargs)

    def process_content(self, content):
        """Process the content we receive from S3"""
        content_html = self.content_dict.get("content")
        content_type = self.content_dict.get("content_type")
        content_key = self.content_dict.get("content_key")

        # Replace relative image paths will fully-qualified ones so they will render
        if content_type == "text/html" or content_type == "text/asciidoc":
            # Prefix the new URL path with "/images" so it routes through
            # our ImageView class
            url_parts = ["/images"]

            if content_key:
                # Get the path from the S3 key by stripping the filename from the S3 key
                directory = os.path.dirname(content_key)
                url_parts.append(directory.lstrip("/"))

            # Generate the replacement path to the image
            s3_path = "/".join(url_parts)
            # Process the HTML to replace the image paths
            content = convert_img_paths(str(content_html), s3_path)
        return content


def normalize_boost_doc_path(content_path: str) -> str:
    content_path = content_path.lstrip("boost_")
    if content_path.startswith(LATEST_RELEASE_URL_PATH_STR):
        version = Version.objects.most_recent()
        content_path = content_path.replace(
            f"{LATEST_RELEASE_URL_PATH_STR}/", f"{version.stripped_boost_url_slug}/"
        )
    # Special case for Boost.Process
    if content_path == "1_88_0/doc/html/process.html":
        content_path = "1_88_0/libs/process/doc/html/index.html"

    # Match versioned library paths
    matches = BOOST_LIB_PATH_RE.match(content_path)
    if matches:
        groups = matches.groups()
        if groups and not groups[0]:
            content_path = f"boost_{content_path}"

    return f"/archives/{content_path}"


class DocLibsTemplateView(VersionAlertMixin, BaseStaticContentTemplateView):
    allowed_db_save_types = {
        "text/asciidoc",
        "text/html",
        "text/html; charset=utf-8",
        "text/css; charset=utf-8",
    }

    def dispatch(self, request, *args, **kwargs):
        response = super().dispatch(request, *args, **kwargs)
        # The page sets the cookie, so its images and CSS needn't repeat it.
        if not response.get("Content-Type", "").startswith("text/html"):
            return response
        version_slug = self.kwargs.get("content_path").split("/", 1)[0]
        if version_slug not in (
            LATEST_RELEASE_URL_PATH_STR,
            MASTER_RELEASE_URL_PATH_STR,
            DEVELOP_RELEASE_URL_PATH_STR,
        ):
            version_slug = modernize_boost_slug(version_slug)
        set_selected_boost_version(version_slug, response)
        return response

    def get_from_s3(self, content_path):
        legacy_url = normalize_boost_doc_path(content_path)
        return super().get_from_s3(legacy_url)

    def process_content(self, content: bytes):
        """Replace page header with the local one."""
        context = super().get_context_data()
        content_type = self.content_dict.get("content_type")
        modernize = self.request.GET.get("modernize", "med").lower()
        if (
            not is_managed_content_type(content_type)
            or not is_valid_modernize_value(modernize)
            or get_is_iframe_destination(self.request.headers)
        ):
            return content
        # everything from this point should be html
        canonical_path = context.get("docs_canonical_path")
        canonical_uri = (
            build_canonical_uri(self.request, canonical_path)
            if canonical_path
            else None
        )

        soup = BeautifulSoup(content, "html.parser")

        # handle libraries that expect no processing
        if is_in_no_process_libs(self.request.path):
            soup = self._required_content_changes(soup, canonical_uri=canonical_uri)
            return str(soup)

        soup = self._required_modernization_changes(soup)

        context.update(
            {
                "content": str(soup),
                "canonical_uri": canonical_uri,
            }
        )
        template_name = "original_docs.html"

        if is_in_fully_modernized_libs(self.request.path):
            # prepare a fully modernized version in an iframe
            logger.info(f"fully modernized lib {self.request.path=}")
            context_update = self._fully_modernize_content(
                soup, self.establish_source_content_type(self.request.path)
            )
            context.update(context_update)
            template_name = "docsiframe.html"

        if is_in_no_wrapper_libs(self.request.path):
            context["no_wrapper"] = True

        context["content"] = self._required_content_string_changes(context["content"])

        return render_to_string(template_name, context, request=self.request)

    def establish_source_content_type(self, path: str) -> SourceDocType:
        source_content_type = self.content_dict.get("source_content_type")
        if source_content_type is None and SourceDocType.ANTORA.value in path:
            # hacky, but solves an edge case
            source_content_type = SourceDocType.ANTORA
        return source_content_type

    def get_content(self, content_path):
        """Return content from database (cache) or S3."""
        # For now at least we're only going to cache docs this way, user guides and
        #  will continue to be cached as they were

        # Superseded betas are deleted from the database. Only beta paths are
        #  checked, so release docs don't pay for the lookup.
        if DOCS_BETA_VERSION_PATH_RE.match(
            content_path
        ) and not get_version_for_docs_path(content_path):
            raise ContentNotFoundException("Version not found")

        result = None
        if ENABLE_DB_CACHE:
            cache_key = f"static_content_{content_path}"
            # check to see if in db, if not retrieve from s3 and save to db
            result = self.get_from_database(cache_key)
            if not result and (result := self.get_from_s3(content_path)):
                self.save_to_database(cache_key, result)
            if result:
                refresh_start = SiteSettings.load().rendered_content_replacement_start
                last_updated = result.get("updated", timezone.now())
                if refresh_start and last_updated < refresh_start:
                    refresh_content_from_s3.delay(
                        f"/archives/boost_{content_path}", cache_key
                    )
        elif content_data := self.get_from_s3(content_path):
            # structure is to allow for redirect/return to be handled in a unified way
            result = {
                "content": content_data.get("content"),
                "content_type": content_data.get("content_type"),
            }

        if result is None:
            logger.info(f"get_content_from_s3_view_no_valid_object {content_path=}")
            raise ContentNotFoundException("Content not found")

        if result["content_type"] in self.html_content_types:
            result["redirect"] = get_meta_redirect_from_html(result["content"])

        return result

    @staticmethod
    def _required_content_changes(
        content: BeautifulSoup, canonical_uri: str = None
    ) -> BeautifulSoup:
        """
        Processing for all html content, things that apply no matter the source
        """
        if canonical_uri:
            content = add_canonical_link(content, canonical_uri)

        return content

    @staticmethod
    def _required_content_string_changes(content: str) -> str:
        """
        String-based processing for all html content, things that apply no matter the source
        """
        content = minimize_uris(content)
        return content

    @staticmethod
    def _required_modernization_changes(content: BeautifulSoup):
        """
        Absolute base processing for libraries that have opted in to boostlook
        modernization
        """
        content = remove_unwanted(content)

        return content

    def _fully_modernize_content(
        self,
        soup: BeautifulSoup,
        source_content_type: SourceDocType,
        modernize: str = "med",
    ):
        """For libraries that have opted in to boostlook modernization"""
        context = {"disable_theme_switcher": False, "hide_footer": True}
        if source_content_type == SourceDocType.ASCIIDOC:
            # This was used but then changed to make docs look like the original files.
            # No libraries currently run this path, but keeping it because there's a
            #  possibility this changes back. There was a different parsing used, see
            #  git history.
            soup = convert_name_to_id(soup)
            soup = remove_library_boostlook(soup)
            soup.find("head").append(
                soup.new_tag("script", src=f"{settings.STATIC_URL}js/theme_handling.js")
            )
            context["content"] = soup.prettify()
        else:
            # Potentially pass version if needed for HTML modification.
            # We disable plausible to prevent redundant 'about:srcdoc' tracking,
            # tracking is covered by docsiframe.html
            base_html = render_to_string(
                "docs_libs_placeholder.html",
                {**context, **{"disable_plausible": True}},
                request=self.request,
            )
            insert_body: bool = modernize == "max"
            head_selector = (
                "head"
                if modernize in ("max", "med")
                else {"data-modernizer": "boost-legacy-docs-extra-head"}
            )
            context["content"] = modernize_legacy_page(
                soup,
                base_html,
                insert_body=insert_body,
                head_selector=head_selector,
                original_docs_type=source_content_type,
                show_footer=False,
                show_navbar=False,
            )

        context["full_width"] = True
        return context


class UserGuideTemplateView(BaseStaticContentTemplateView):
    def get_from_s3(self, content_path):
        legacy_url = f"/doc/{content_path}"
        return super().get_from_s3(legacy_url)

    def process_content(self, content):
        """Replace page header with the local one."""
        content_type = self.content_dict.get("content_type")
        modernize = self.request.GET.get("modernize", "med").lower()

        if (
            not is_managed_content_type(content_type)
            or not is_valid_modernize_value(modernize)
            # Guide nav lives inside the iframe, and docsiframe.html only
            # injects <base target="_parent"> once the frame's load event
            # fires (seconds, with Antora's fonts). A click before that
            # navigates the frame, and without this the response is another
            # full page, header and all, inside the existing frame.
            # DocLibsTemplateView guards this for framesets like serialization.
            or get_is_iframe_destination(self.request.headers)
        ):
            # eventually check for more things, for example ensure this HTML
            # was not generate from Antora builders.
            return content

        context = {"disable_theme_switcher": False, "defer_auth_state": True}
        # TODO: investigate if this base_html + template can be removed completely,
        #  seems unused
        base_html = render_to_string(
            "userguide_placeholder.html", context, request=self.request
        )
        insert_body = modernize == "max"
        head_selector = (
            "head"
            if modernize in ("max", "med")
            else {"data-modernizer": "boost-legacy-docs-extra-head"}
        )
        # potentially pass version if needed for HTML modification
        context["skip_use_boostbook_v2"] = True
        base_html = render_to_string(
            "docs_libs_placeholder.html", context, request=self.request
        )
        context["hide_footer"] = True
        context["full_width"] = True
        soup = BeautifulSoup(content, "html.parser")
        context["content"] = modernize_legacy_page(
            soup,
            base_html,
            insert_body=insert_body,
            head_selector=head_selector,
            original_docs_type=SourceDocType.ANTORA,
            show_footer=False,
            show_navbar=False,
        )
        return render_to_string("docsiframe.html", context, request=self.request)


class ModernizedDocsView(View):
    """Special case view for handling sub-pages of the Boost.Preprocessor docs."""

    def get(self, request, content_path):
        soup, response = self._load_and_transform_html(content_path, request)
        if response:
            return response  # Early return for non-HTML content

        self._inject_base_tag(soup, request)
        self._rewrite_links(soup, content_path)
        self._inject_script(soup)

        html = str(soup)
        return HttpResponse(html, content_type="text/html")

    def _load_and_transform_html(self, content_path, request):
        legacy_url = normalize_boost_doc_path(content_path)
        try:
            result = get_content_from_s3(key=legacy_url)
        except ContentNotFoundException:
            raise Http404("Not found")

        content = result.get("content")
        content_type = result.get("content_type", "")

        if not content:
            return None, HttpResponse(
                content or "", content_type=content_type or "text/plain"
            )

        html = content.decode(chardet.detect(content)["encoding"])

        if content_type.startswith("text/x-c"):
            soup = self._process_cpp_code(html)
            return None, HttpResponse(soup, content_type="text/plain")

        soup = BeautifulSoup(html, "html.parser")
        soup = convert_name_to_id(soup)
        soup, _ = modernize_preprocessor_docs(soup)
        return soup, None

    def _process_cpp_code(self, html):
        lines = html.strip().splitlines()
        code_block = "\n".join(lines)
        soup = BeautifulSoup("", "html.parser")
        html = soup.new_tag("html")
        head = soup.new_tag("head")
        body = soup.new_tag("body")
        code = soup.new_tag("code", **{"class": "language-cpp"})
        code.string = code_block
        pre = soup.new_tag("pre")
        pre.append(code)
        body.append(pre)
        html.append(head)
        html.append(body)
        soup.append(html)
        return soup

    def _inject_base_tag(self, soup, request):
        if soup.head and not soup.head.find("base"):
            base_path = request.path.rsplit("/", 1)[0] + "/"
            base_href = urljoin(request.build_absolute_uri("/"), base_path.lstrip("/"))
            if not settings.LOCAL_DEVELOPMENT:
                # Slightly hacky, but it's tricky to get this right inside the iframe
                base_href = base_href.replace("http://", "https://")
            base_tag = soup.new_tag("base", href=base_href)
            soup.head.insert(0, base_tag)

    def _inject_script(self, soup):
        script_tag = soup.new_tag(
            "script", src=f"{settings.STATIC_URL}js/theme_handling.js"
        )
        if soup.head:
            soup.head.append(script_tag)

    def _rewrite_links(self, soup, content_path):
        """Turn anchor tags meant to use framesets into htmx-driven links"""

        def _set_htmx_attrs(tag, _target):
            tag["hx-target"] = _target
            tag["hx-swap"] = "innerHTML show:none"

        base_content_path = content_path.rsplit("/", 1)[0] + "/"
        for a in soup.find_all("a"):
            target = a.get("target")
            href = a.get("href", "")

            if target in ("_top", "_parent"):
                new_path = urljoin(base_content_path, href)
                a["href"] = reverse("docs-libs-page", kwargs={"content_path": new_path})
                a["target"] = "_parent"
            elif target == "index":
                _set_htmx_attrs(a, "#sidebar")
            elif target == "desc":
                _set_htmx_attrs(a, "#main")
            elif not target:
                if content_path.endswith("contents.html"):
                    _set_htmx_attrs(a, "#sidebar")
                else:
                    _set_htmx_attrs(a, "#main")

            if target and a["target"] != "_parent":
                del a["target"]


class ImageView(View):
    def get(self, request, *args, **kwargs):
        # TODO: Add caching logic
        content_path = self.kwargs.get("content_path")
        updated_legacy_path = legacy_path_transform(content_path)
        if updated_legacy_path != content_path:
            return redirect(
                reverse(
                    self.request.resolver_match.view_name,
                    kwargs={"content_path": updated_legacy_path},
                )
            )

        client = get_s3_client()
        try:
            response = client.get_object(
                Bucket=settings.STATIC_CONTENT_BUCKET_NAME, Key=content_path
            )
            file_data = extract_file_data(response, content_path)
            content = file_data["content"]
            content_type = file_data["content_type"]

            return HttpResponse(content, content_type=content_type)
        except ContentNotFoundException:
            raise Http404("Content not found")


class BaseRedirectView(View):
    """Base view for redirecting to the latest version of a library."""

    @staticmethod
    def get_latest_library_version():
        """Return the latest version for a given library."""
        return Version.objects.most_recent().stripped_boost_url_slug


class RedirectToDocsView(BaseRedirectView):
    """View to redirect to the latest version of a library."""

    def get(self, request, libname, path):
        latest_version = self.get_latest_library_version()
        new_path = f"/doc/libs/{latest_version}/libs/{libname}/{path}"
        return HttpResponseRedirect(new_path)


class RedirectToHTMLDocsView(BaseRedirectView):
    """View to redirect to the latest version of a library.
    Supports the legacy URL structure for HTML docs.
    """

    def get(self, request, libname, path):
        latest_version = self.get_latest_library_version()
        new_path = f"/doc/libs/{latest_version}/doc/html/{libname}/{path}"
        return HttpResponseRedirect(new_path)


class RedirectToToolsView(BaseRedirectView):
    """View to redirect to the latest version of a library."""

    def get(self, request, libname):
        latest_version = self.get_latest_library_version()
        new_path = f"/doc/libs/{latest_version}/tools/{libname}/"
        return HttpResponseRedirect(new_path)


class RedirectToHTMLToolsView(BaseRedirectView):
    """View to redirect to the latest version of a library.
    Supports the legacy URL structure for tools.
    """

    def get(self, request, libname, path):
        latest_version = self.get_latest_library_version()
        new_path = f"/doc/libs/{latest_version}/tools/{libname}/{path}"
        return HttpResponseRedirect(new_path)


class RedirectToReleaseView(BaseRedirectView):
    """View to redirect to a given release page."""

    def get(self, request, requested_version):
        # Get the requested version from the path of the URL.
        requested_version = requested_version.replace("_", "-")
        requested_version = requested_version.replace("version-", "")

        new_path = f"/releases/boost-{ requested_version }/"
        return HttpResponseRedirect(new_path)


class RedirectToLibraryDetailView(BaseRedirectView):
    """View to redirect to a library's detail page"""

    def get(self, request, library_slug):
        return redirect(
            reverse(
                "library-detail",
                kwargs={
                    "library_slug": library_slug,
                    "version_slug": get_prioritized_version(request),
                },
            )
        )


class RedirectToLibrariesView(BaseRedirectView):
    """View to redirect to a versioned libraries page."""

    def get(self, request, requested_version):
        # Get the requested version from the path of the URL.
        requested_version = requested_version.replace("_", "-")

        # Handle the special case for "release" versions to redirect to the
        # most recent Boost release
        view = get_prioritized_library_view(request)
        new_path = f"/libraries/{requested_version}/{view}/"
        if requested_version == "release":
            new_path = "/libraries/"
        return HttpResponseRedirect(new_path)


@method_decorator(never_cache, name="dispatch")
class QRCodeView(View):
    """Handles QR code urls, sending them to Plausible, then redirecting to the desired url.

    QR code urls are formatted /qrc/<campaign_identifier>/desired/path/to/content/, and will
    result in a redirect to /desired/path/to/content/.

    E.g. https://www.boost.org/qrc/pv-01/library/latest/beast/ will send this full url to Plausible,
    then redirect to https://www.boost.org/library/latest/beast/
    """

    def get(self, request: HttpRequest, campaign_identifier: str, main_path: str = ""):
        absolute_url = request.build_absolute_uri(request.path)
        referrer = request.headers.get("referer", "")
        user_agent = request.headers.get("user-agent", "")

        plausible_payload = {
            "name": "pageview",
            "domain": "qrc.boost.org",
            "url": absolute_url,
            "referrer": referrer,
        }

        headers = {"Content-Type": "application/json", "User-Agent": user_agent}

        client_ip = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        client_ip = client_ip or request.META.get("REMOTE_ADDR")

        if client_ip:
            headers["X-Forwarded-For"] = client_ip

        try:
            requests.post(
                "https://plausible.io/api/event",
                json=plausible_payload,
                headers=headers,
                timeout=2.0,
            )
        except Exception as e:
            # Don’t interrupt the redirect - just log it
            logger.error(f"Plausible event post failed: {e}")

        # Now that we've sent the request url to plausible, we can redirect to the main_path
        # Preserve the original querystring, if any.
        # Example: /qrc/3/library/latest/algorithm/?x=1  ->  /library/latest/algorithm/?x=1
        # `main_path` is everything after qrc/<campaign>/ thanks to <path:main_path>.
        redirect_path = "/" + main_path if main_path else "/"
        qs = request.META.get("QUERY_STRING")
        if qs:
            redirect_path = f"{redirect_path}?{qs}"

        return HttpResponseRedirect(redirect_path)


@require_POST
@login_required
def wysiwyg_image_upload(request):
    """Store an image dropped into the V3 WYSIWYG editor and return its URL.

    The response is `{"url": ...}` on success and `{"error": ...}` with a 400 on
    a rejected file, which is what the Insert Image dialog renders.
    """
    if not flag_is_active(request, "v3"):
        raise Http404

    form = WysiwygImageUploadForm(request.POST, request.FILES)
    if not form.is_valid():
        errors = form.errors.get("image") or ["Could not upload that image."]
        return JsonResponse({"error": errors[0]}, status=400)

    upload = WysiwygImage.objects.create(
        image=form.cleaned_data["image"],
        # The submitted name, which clean_image may since have re-encoded away.
        original_filename=request.FILES["image"].name[:255],
        uploaded_by=request.user,
    )
    return JsonResponse({"url": upload.image.url})


@method_decorator(never_cache, name="dispatch")
@method_decorator(staff_member_required, name="dispatch")
class StorybookView(View):
    """Serve the pre-built Storybook static bundle, restricted to staff only.

    Build the bundle first: yarn build-storybook  (outputs to var/storybook/).
    Then visit /storybook/ while logged in as a staff user.

    never_cache is required here: this site sits behind a shared CDN that
    caches responses by default. Without it, the first staff user to load a
    bundle URL gets it cached at the edge, and every later visitor - staff or
    not - is served that cached copy directly, bypassing staff_member_required
    entirely.
    """

    def get(self, request, path=""):
        root = Path(settings.STORYBOOK_ROOT)

        if not root.exists():
            return HttpResponse(
                "Storybook has not been built yet.\n\nRun: yarn build-storybook",
                status=503,
                content_type="text/plain",
            )

        target = (root / path) if path else (root / "index.html")

        # Prevent path traversal
        try:
            target.resolve().relative_to(root.resolve())
        except ValueError:
            raise Http404

        if not target.exists() or not target.is_file():
            raise Http404

        content_type, _ = mimetypes.guess_type(str(target))
        return FileResponse(
            open(target, "rb"),
            content_type=content_type or "application/octet-stream",
        )


class V3ComponentDemoView(V3Mixin, TemplateView):
    """Demo page for V3 design system components."""

    v3_template_name = "base.html"

    def get_context_data(self, **kwargs):
        from django.urls import reverse
        from libraries.utils import (
            patch_commit_authors,
        )

        CODE_DEMO_BEAST = """int main()
        {
            net::io_context ioc;
            tcp::resolver resolver(ioc);
            beast::tcp_stream stream(ioc);

            stream.connect(resolver.resolve("example.com", "80"));

            http::request<http::empty_body> req{http::verb::get, "/", 11};
            req.set(http::field::host, "example.com");

            http::write(stream, req);

            beast::flat_buffer buffer;
            http::response<http::string_body> res;
            http::read(stream, buffer, res);

            std::cout << res << std::endl;
        }"""

        CODE_DEMO_INSTALL = """brew install openssl

        export OPENSSL_ROOT=$(brew --prefix openssl)

        # Install bjam tool user config: https://www.bfgroup.xyz/b2/manual/release/index.html
        cp ./libs/beast/tools/user-config.jam $HOME"""

        context = super().get_context_data(**kwargs)
        context["code_demo_beast"] = CODE_DEMO_BEAST
        context["code_demo_hello"] = SharedResources.code_demo_hello
        context["code_demo_install"] = CODE_DEMO_INSTALL
        context["install_card_title"] = (
            "Install Boost and get started in your terminal."
        )
        context["install_card_pkg_managers"] = INSTALL_PKG_MANAGERS
        context["install_card_system_install"] = INSTALL_SYSTEM_INSTALL
        context["popular_terms"] = SharedResources.popular_terms
        context["demo_libs"] = [
            ("asio", "Asio"),
            ("beast", "Beast"),
            ("filesystem", "Filesystem"),
            ("json", "JSON"),
            ("spirit", "Spirit"),
        ]
        context["demo_cats"] = [
            ("algorithms", "Algorithms"),
            ("containers", "Containers"),
            ("io", "I/O"),
            ("math", "Math & Numerics"),
            ("networking", "Networking"),
        ]
        context["demo_dropdown_options"] = [
            ("blog", "Blog"),
            ("link", "Link"),
            ("news", "News"),
            ("video", "Video"),
        ]
        context["demo_combo_multi_tags"] = [
            ("algorithms", "Algorithms"),
            ("containers", "Containers"),
            ("io", "I/O"),
            ("math", "Math & Numerics"),
            ("networking", "Networking"),
            ("testing", "Testing"),
            ("concurrency", "Concurrency"),
        ]
        context["demo_badges"] = [
            {
                "icon": BadgeToken.TIER_1,
                "name": "Code Whisperer",
                "earned_date": "01/01/2025",
            },
            {
                "icon": BadgeToken.TIER_2,
                "name": "Library Alchemist",
                "earned_date": "03/04/2025",
            },
            {
                "icon": BadgeToken.TIER_3,
                "name": "Patch Wizard",
                "earned_date": "08/08/2025",
            },
            {
                "icon": BadgeToken.TIER_4,
                "name": "Bug Catcher",
                "earned_date": "02/04/2025",
            },
            {
                "icon": BadgeToken.TIER_5,
                "name": "Standard Bearer",
                "earned_date": "03/07/2025",
            },
            {
                "icon": BadgeToken.STAR_TIER_3,
                "name": "Review Hawk",
                "earned_date": "03/06/2025",
            },
            {
                "icon": BadgeToken.BOOST_DAY,
                "name": "Boost Day",
                "earned_date": "12/12/2024",
            },
        ]

        context["demo_badges_few"] = context["demo_badges"][:3]

        context["post_filter_options"] = [
            {"label": "All", "value": "all"},
            {"label": "News", "value": "news"},
            {"label": "Blog", "value": "blog"},
            {"label": "Links", "value": "links"},
            {"label": "Videos", "value": "videos"},
            {"label": "Discussions", "value": "discussions"},
            {"label": "Achievements", "value": "achievements"},
            {"label": "Issues", "value": "issues"},
        ]

        context["demo_posts"] = SharedResources.demo_posts
        context["demo_post"] = SharedResources.demo_posts[0]

        context["demo_join_community_links"] = SharedResources.demo_join_community_links

        context["demo_user_card"] = {
            "username": "vinniefalco",
            "avatar_url": "https://avatars.githubusercontent.com/u/1503976",
            "badge_name": "Bug Catcher",
            "badge": BadgeToken.TIER_3,
            "member_since": "2008",
            "role": "C++ Alliance Board Member",
            "flag_emoji": "🇺🇸",
        }

        context["button_badge_data"] = {
            "group_label": "button badges",
            "group_name": "button-badge-select",
            "badge_buttons": [
                {
                    "value": "bronze",
                    "icon": BadgeToken.TIER_1,
                    "icon_alt": "Bronze badge",
                    "checked": False,
                },
                {
                    "value": "silver",
                    "icon": BadgeToken.TIER_2,
                    "icon_alt": "Silver badge",
                    "checked": False,
                },
                {
                    "value": "gold",
                    "icon": BadgeToken.TIER_3,
                    "icon_alt": "Gold badge",
                    "checked": True,
                },
                {
                    "value": "platinum",
                    "icon": BadgeToken.TIER_4,
                    "icon_alt": "Platinum badge",
                    "checked": False,
                },
                {
                    "value": "diamond",
                    "icon": BadgeToken.TIER_5,
                    "icon_alt": "Diamond badge",
                    "checked": False,
                },
                {
                    "value": "star-tier-1",
                    "icon": BadgeToken.STAR_TIER_1,
                    "icon_alt": "Bronze star",
                    "checked": False,
                },
                {
                    "value": "star-tier-2",
                    "icon": BadgeToken.STAR_TIER_2,
                    "icon_alt": "Silver star",
                    "checked": False,
                },
                {
                    "value": "star-tier-3",
                    "icon": BadgeToken.STAR_TIER_3,
                    "icon_alt": "Gold star",
                    "checked": False,
                },
                {
                    "value": "star-tier-4",
                    "icon": BadgeToken.STAR_TIER_4,
                    "icon_alt": "Platinum star",
                    "checked": False,
                },
                {
                    "value": "star-tier-5",
                    "icon": BadgeToken.STAR_TIER_5,
                    "icon_alt": "Diamond star",
                    "checked": False,
                },
                {
                    "value": "boost-day",
                    "icon": BadgeToken.BOOST_DAY,
                    "icon_alt": "Boost Day",
                    "checked": False,
                },
            ],
        }

        cpp_options = [
            ("all", "All"),
            ("cpp03", "C++03"),
            ("cpp11", "C++11"),
            ("cpp14", "C++14"),
            ("cpp17", "C++17"),
            ("cpp20", "C++20"),
            ("cpp23", "C++23"),
        ]
        context["library_filter_fields"] = [
            {
                "type": "dropdown",
                "name": "view",
                "label": "View",
                "options": [
                    ("list", "List"),
                    ("grid", "Grid"),
                    ("category", "Category"),
                    ("grading", "Grading"),
                ],
                "selected": "list",
                "width": "narrow",
            },
            {
                "type": "dropdown",
                "name": "grading",
                "label": "Grading",
                "options": [
                    ("all", "All"),
                    ("flagship", "Flagship"),
                    ("core", "Core"),
                    ("deprecated", "Deprecated"),
                    ("legacy", "Legacy"),
                ],
                "selected": "all",
                "width": "wide",
            },
            {
                "type": "dropdown",
                "name": "min_cpp",
                "label": "Min. C++ Version",
                "options": cpp_options,
                "selected": "all",
                "width": "narrow",
            },
            # {
            #     "type": "dropdown",
            #     "name": "max_cpp",
            #     "label": "Max. C++ Version",
            #     "options": cpp_options,
            #     "selected": "all",
            #     "width": "narrow",
            # },
            {
                "type": "combo_multi",
                "name": "category",
                "label": "Category",
                "options": [
                    ("algorithms", "Algorithms"),
                    ("asynchronous", "Asynchronous"),
                    ("awaitables", "Awaitables"),
                    ("containers", "Containers"),
                    ("coroutines", "Coroutines"),
                    ("correctness", "Correctness"),
                    # More dummy data to show scrollbar
                    ("data_processing", "Data processing"),
                    ("debugging", "Debugging"),
                    ("file_systems", "File systems"),
                    ("formatting", "Formatting"),
                    ("graphics", "Graphics"),
                ],
                "width": "wide",
                "placeholder": "Search",
            },
            {
                "type": "dropdown",
                "name": "sort",
                "label": "Sort by",
                "options": [
                    ("alphabetical", "Alphabetical"),
                    ("popular", "Most Popular"),
                    ("updated", "Recently Updated"),
                    ("release", "Release Date"),
                ],
                "selected": "alphabetical",
            },
        ]

        context["demo_events"] = SharedResources.demo_events

        context["demo_events_with_links"] = SharedResources.demo_events_with_links[:3]

        context["create_account_card_preview_url"] = (
            f"{settings.STATIC_URL}img/checker.png"
        )
        context["hero_background_image_url"] = large_static(
            "img/v3/home-page/home-page-background.webp"
        )
        context["hero_legacy_image_url_light"] = (
            SharedResources.hero_legacy_image_url_light
        )
        context["hero_legacy_image_url_dark"] = (
            SharedResources.hero_legacy_image_url_dark
        )
        context["hero_image_url"] = SharedResources.hero_image_url
        context["hero_image_url_light"] = SharedResources.hero_image_url_light
        context["hero_image_url_dark"] = SharedResources.hero_image_url_dark
        context["basic_card_data"] = {
            "title": "Found a Bug?",
            "text": "We rely on developers like you to keep Boost solid. Here's how to report issues that help the whole comm",
            "primary_button_url": "www.example.com",
            "primary_button_label": "Primary Button",
            "secondary_button_url": "www.example.com",
            "secondary_button_label": "Secondary Button",
            "image": large_static("img/v3/demo-page/calendar.png"),
        }

        context["horizontal_card_data"] = SharedResources.build_anything_with_boost

        context["demo_cards_carousel_cards"] = [
            {
                "title": "Get help",
                "description": "Tap into quick answers, networking, and chat with 24,000+ members.",
                "icon_name": "info-box",
                "cta_label": "Start here",
                "cta_href": reverse("community"),
            },
            {
                "title": "Documentation",
                "description": "Browse library docs, examples, and release notes in one place.",
                "icon_name": "link",
                "cta_label": "View docs",
                "cta_href": reverse("docs"),
            },
            {
                "title": "Community",
                "description": "Mailing lists, GitHub, and community guidelines for contributors.",
                "icon_name": "human",
                "cta_label": "Join",
                "cta_href": reverse("community"),
            },
            {
                "title": "Releases",
                "description": "Latest releases, download links, and release notes.",
                "icon_name": "info-box",
                "cta_label": "Download",
                "cta_href": reverse("releases-most-recent"),
            },
            {
                "title": "Libraries",
                "description": "Explore the full catalog of Boost C++ libraries with docs and metadata.",
                "icon_name": "link",
                "cta_label": "Browse libraries",
                "cta_href": reverse("libraries"),
            },
            {
                "title": "News",
                "description": "Blog posts, announcements, and community news from the Boost project.",
                "icon_name": "device-tv",
                "cta_label": "Read news",
                "cta_href": post_index_url(self.request),
            },
            {
                "title": "Getting started",
                "description": "Step-by-step guides to build and use Boost in your projects.",
                "icon_name": "bullseye-arrow",
                "cta_label": "Get started",
                "cta_href": reverse("getting-started"),
            },
            {
                "title": "Resources",
                "description": "Learning resources, books, and other materials for Boost users.",
                "icon_name": "get-help",
                "cta_label": "View resources",
                "cta_href": reverse("resources"),
            },
            {
                "title": "Calendar",
                "description": "Community events, meetings, and review schedule.",
                "icon_name": "info-box",
                "cta_label": "View calendar",
                "cta_href": reverse("calendar"),
            },
            {
                "title": "Donate",
                "description": "Support the Boost Software Foundation and open-source C++.",
                "icon_name": "human",
                "cta_label": "Donate",
                "cta_href": reverse("donate"),
            },
        ]

        context["demo_library_highlight_slides"] = [
            {
                "name": "Beast",
                "category_tags": [
                    {"label": "Concurrent", "slug": "concurrent"},
                    {"label": "IO", "slug": "io"},
                ],
                "description": (
                    "Portable HTTP, WebSocket, and network operations using only "
                    "C++11 and Boost.Asio. Designed for performance at scale."
                ),
                "added_in_version": "1.66.0",
                "docs_url": "#",
            },
            {
                "name": "Asio",
                "category_tags": [
                    {"label": "Concurrent", "slug": "concurrent"},
                    {"label": "IO", "slug": "io"},
                ],
                "description": (
                    "Cross-platform C++ library for network and low-level I/O "
                    "programming with a consistent asynchronous model."
                ),
                "added_in_version": "1.35.0",
                "docs_url": "#",
            },
            {
                "name": "Hana",
                "category_tags": [
                    {"label": "Metaprogramming", "slug": "metaprogramming"},
                ],
                "description": (
                    "A modern C++ metaprogramming library for computations on both "
                    "types and values."
                ),
                "added_in_version": "1.61.0",
                "docs_url": "#",
            },
        ]

        context["learn_card_data"] = {
            "title": "I want to learn:",
            "text": "How to install Boost, use its libraries, build projects, and get help when you need it.",
            "links": [
                {"label": "Explore common use cases", "url": "https://www.example.com"},
                {"label": "Build with CMake", "url": "https://www.example.com"},
                {"label": "Visit the FAQ", "url": "https://www.example.com"},
            ],
            "url": "https://www.example.com",
            "label": "Get started with Boost",
            "image_src": large_static("img/v3/learn-page/learn-cheetah.webp"),
            "mobile_image_src": large_static("img/v3/learn-page/cheetah-mobile.webp"),
        }

        context["testimonial_data"] = {
            "heading": "What Engineers are saying",
            "testimonials": SharedResources.testimonials,
        }

        context["achievements_data"] = {
            "achievements": [
                {
                    "title": "Lorem Ipsum",
                    "points": 22,
                    "description": "A longer description giving a summary of the achievement.",
                }
                for _ in range(4)
            ]
        }

        context["banner_data"] = {
            "icon_name": "alert",
            "banner_message": "This is an older version of Boost and was released in 2017. The <a href='https://www.example.com'>current version</a> is 1.90.0.",
        }

        context["banner_variants"] = [
            {
                "label": "Default — version alerts, warnings and info messages",
                "variant": "",
                "icon_name": "alert",
                "banner_message": "This is a beta version of Boost. The <a href='https://www.example.com'>current version</a> is 1.90.0.",
            },
            {
                "label": "Success",
                "variant": "success",
                "icon_name": "checkbox",
                "banner_message": "Your profile was successfully updated.",
            },
            {
                "label": "Error (note: this message has an inline newline break that is only applied in mobile screensize)",
                "variant": "error",
                "icon_name": "warning-box",
                "banner_message": "Couldn't save changes.\n Check your connection and try again.",
            },
        ]

        context["account_connections_mixed"] = [
            {
                "platform": "github",
                "label": "GitHub",
                "connected": True,
                "status_text": "Connected",
                "action_label": "Manage",
                "action_url": "#",
            },
            {
                "platform": "google",
                "label": "Google",
                "connected": False,
                "status_text": "Not connected",
                "action_label": "Connect",
                "action_url": "#",
            },
        ]
        context["account_connections_all_connected"] = [
            {
                "platform": "github",
                "label": "GitHub",
                "connected": True,
                "status_text": "Connected",
                "action_label": "Manage",
                "action_url": "#",
            },
            {
                "platform": "google",
                "label": "Google",
                "connected": True,
                "status_text": "Connected",
                "action_label": "Manage",
                "action_url": "#",
            },
        ]
        context["account_connections_none_connected"] = [
            {
                "platform": "github",
                "label": "GitHub",
                "connected": False,
                "status_text": "Not connected",
                "action_label": "Connect",
                "action_url": "#",
            },
            {
                "platform": "google",
                "label": "Google",
                "connected": False,
                "status_text": "Not connected",
                "action_label": "Connect",
                "action_url": "#",
            },
        ]
        context["designed_for_demo_html"] = designed_for_html(
            [
                {
                    "heading": "High-throughput parsing",
                    "description": "Handles millions of messages per second with "
                    "near-zero allocations on the hot path.",
                },
                {
                    "heading": "Header-only",
                    "description": "Add Boost to your include path — no separate "
                    "build step required.",
                },
                {
                    "heading": "Standards-tracking",
                    "description": "APIs mirror the C++ standard where applicable.",
                },
            ]
        )
        context["benchmark_demo_sets"] = benchmark_sets(
            [
                {
                    "title": "Throughput",
                    "unit": "req/s",
                    "data": [
                        {"label": "Boost.Example", "value": 1200},
                        {"label": "Alternative A", "value": 800},
                        {"label": "Alternative B", "value": 450},
                        {"label": "Alternative C", "value": 300},
                        {"label": "Alternative D", "value": 150},
                    ],
                },
                {
                    "title": "Latency",
                    "unit": "µs",
                    "data": [
                        {"label": "Boost.Example", "value": 12},
                        {"label": "Alternative A", "value": 30},
                        {"label": "Alternative B", "value": 45},
                        {"label": "Alternative C", "value": 60},
                    ],
                },
            ]
        )
        context["markdown_data"] = {
            "title": "Markdown Block",
            "markdown": dedent("""

            ######Insert anything Required

            * Could
            * be
            * a
            * list

            Or **bold** and *italics* and whatever it needs to be formatted or [use links](https://www.example.com)!
            """),
            "button_url": "#",
            "button_label": "Optional CTA Button",
            "button_style": "primary",
        }

        context["user_profile_data"] = [
            {
                "name": "John Doe",
                "profile_url": "#",
                "role": "Author",
                "avatar_url": large_static("img/v3/demo-page/avatar.png"),
                "badge": BadgeToken.TIER_3,
                "bio": "",
            },
            {
                "name": "Richard Thomson",
                "profile_url": "#",
                "role": "Contributor",
                "avatar_url": "",
                "badge": "",
                "bio": "",
            },
            {
                "name": "Richard Thomson",
                "profile_url": "#",
                "role": "Contributor",
                "avatar_url": "",
                "badge": BadgeToken.TIER_1,
                "bio": "Big C++ fan. Not quite kidney-donation level, but close.",
            },
            {
                "name": "Richard Thomson",
                "profile_url": "#",
                "role": "Author",
                "avatar_url": "",
                "badge": "",
                "bio": "Big C++ fan. Not quite kidney-donation level, but close.",
            },
            {
                "name": "Peter Dimov",
                "profile_url": "#",
                "role": "Maintainer",
                "avatar_url": large_static("img/v3/demo-page/avatar.png"),
                "badge": BadgeToken.STAR_TIER_5,
                "bio": "",
            },
            {
                "name": "Vinnie Falco",
                "profile_url": "#",
                "role": "Author",
                "avatar_url": large_static("img/v3/demo-page/avatar.png"),
                "badge": BadgeToken.BOOST_DAY,
                "bio": "Boost Day contributor.",
            },
            {
                # Collective author: group icon, no link or role (as produced by
                # build_library_intro_context for e.g. "Various").
                "name": "Various Authors",
                "profile_url": None,
                "role": None,
                "avatar_url": "",
                "badge": "",
                "bio": "",
            },
        ]

        context["contributor_data"] = 10 * [
            {
                "name": "John Doe",
                "profile_url": "#",
                "role": "Author",
                "avatar_url": large_static("img/v3/demo-page/avatar.png"),
                "badge": BadgeToken.TIER_3,
                "bio": "",
            }
        ] + 10 * [
            {
                "name": "Richard Thomson",
                "profile_url": "#",
                "role": "Contributor",
                "avatar_url": "",
                "badge": BadgeToken.TIER_1,
                "bio": "",
            }
        ]

        context["release_contributor_data"] = context["contributor_data"][:8]

        # Hardcoded for the demo page. The production library intro context is
        # built by `libraries.utils.build_library_intro_context`; reuse it when
        # integrating this component into the real library pages.
        #
        # Demo variants for the Library Intro Card scrollable behaviour:
        # "few" stays under the 3-row cap (no scroll); "many" exceeds it.
        _intro_avatar = large_static("img/v3/demo-page/avatar.png")
        _intro_bio = "Big C++ fan. Not quite kidney-donation level, but close."
        _intro_description = (
            "Lightweight utilities that power dozens of other Boost libraries"
        )

        def _intro_authors(*authors):
            return [
                {
                    "name": name,
                    "role": role,
                    "avatar_url": _intro_avatar,
                    "badge": badge,
                    "bio": _intro_bio,
                    "profile_url": "",
                }
                for name, role, badge in authors
            ]

        def _intro_card(library_name, authors):
            return {
                "library_name": library_name,
                "description": _intro_description,
                "authors": authors,
                "cta_url": "#",
            }

        context["library_intro_few"] = _intro_card(
            "Boost.Core.",
            _intro_authors(
                ("Vinnie Falco", "Author", BadgeToken.TIER_3),
                ("Alex Wells", "Contributor", BadgeToken.TIER_2),
            ),
        )
        context["library_intro_three"] = _intro_card(
            "Boost.Asio.",
            _intro_authors(
                ("Vinnie Falco", "Author", BadgeToken.TIER_3),
                ("Alex Wells", "Maintainer", BadgeToken.TIER_2),
                ("Dave Abrahams", "Contributor", BadgeToken.TIER_1),
            ),
        )
        context["library_intro_many"] = _intro_card(
            "Boost.Beast.",
            _intro_authors(
                ("Vinnie Falco", "Author", BadgeToken.TIER_3),
                ("Alex Wells", "Maintainer", BadgeToken.TIER_2),
                ("Dave Abrahams", "Contributor", BadgeToken.TIER_1),
                ("Beman Dawes", "Contributor", BadgeToken.TIER_3),
                ("Hartmut Kaiser", "Contributor", BadgeToken.TIER_2),
                ("Andrey Semashev", "Contributor", BadgeToken.TIER_1),
            ),
        )

        latest = Version.objects.most_recent()
        if latest:
            lv = (
                LibraryVersion.objects.filter(version=latest, library__slug="beast")
                .select_related("library")
                .first()
            )
            if lv:
                deps = lv.dependencies.order_by("name")
                context["dependencies_card_data"] = [
                    {
                        "name": dep.name,
                        "url": reverse(
                            "library-detail",
                            kwargs={
                                "version_slug": "latest",
                                "library_slug": dep.slug,
                            },
                        ),
                    }
                    for dep in deps
                ]

        # Commits per release: dropdown of libraries, Beast first and default
        raw_library = self.request.GET.get("library")
        library_slug = (raw_library or "beast").strip().lower()
        # Build dropdown choices: Beast first, then others alphabetically by name
        beast = Library.objects.filter(slug="beast").first()
        rest = Library.objects.exclude(slug="beast").order_by("name")[:99]
        choices = []
        if beast:
            choices.append((beast.slug, beast.display_name))
        for lib in rest:
            choices.append((lib.slug, lib.display_name))
        context["example_library_choices"] = choices

        library = Library.objects.filter(slug__iexact=library_slug).first()
        if library:
            commit_data = get_commit_data_by_release_for_library(library)
            context["example_library_commits_bars"] = commit_data_to_stats_bars(
                commit_data[-10:] if len(commit_data) > 10 else commit_data
            )
            context["example_library_name"] = library.display_name
            context["example_library_slug"] = library.slug
            context["example_library_detail_url"] = reverse(
                "library-detail",
                kwargs={
                    "version_slug": "latest",
                    "library_slug": library.slug,
                },
            )
        else:
            context["example_library_not_found"] = library_slug
            context["example_library_slug"] = library_slug

        demo_library_items = []
        demo_libs_qs = (
            Library.objects.filter(
                slug__in=[
                    "accumulators",
                    "algorithm",
                    "align",
                    "any",
                    "array",
                    "asio",
                    "assign",
                    "atomic",
                    "beast",
                    "bimap",
                    "bind",
                ]
            )
            .prefetch_related("categories", "authors")
            .order_by("name")
        )
        # Collect one author per demo library and patch CommitAuthor data
        demo_authors = {}
        for lib in demo_libs_qs:
            author = (
                lib.authors.exclude(email__startswith="deleted-")
                .exclude(github_username="")
                .first()
            ) or lib.authors.exclude(email__startswith="deleted-").first()
            if author:
                demo_authors[lib.pk] = author
        patch_commit_authors(list(demo_authors.values()))

        for lib in demo_libs_qs:
            lv = (
                LibraryVersion.objects.filter(version=latest, library=lib).first()
                if latest
                else None
            )
            cats = [
                {"label": cat.name, "slug": cat.slug, "url": "#", "variant": "neutral"}
                for cat in lib.categories.all()[:3]
            ]
            author = demo_authors.get(lib.pk)
            demo_library_items.append(
                {
                    "library_name": lib.display_name_short,
                    "library_url": reverse(
                        "library-detail",
                        kwargs={
                            "version_slug": "latest",
                            "library_slug": lib.slug,
                        },
                    ),
                    "description": lib.description or "",
                    "categories": cats,
                    "cpp_version": (
                        lv.get_cpp_standard_minimum_display()
                        if lv and lv.cpp_standard_minimum
                        else "C++03"
                    ),
                    "author": {
                        "name": author.display_name if author else "Unknown",
                        "role": "Contributor",
                        "avatar_url": author.get_avatar_url() if author else "",
                        "badge": BadgeToken.TIER_3,
                    },
                    "doc_url": reverse(
                        "library-detail",
                        kwargs={
                            "version_slug": "latest",
                            "library_slug": lib.slug,
                        },
                    ),
                }
            )
        context["demo_library_items"] = demo_library_items

        # Mailing list subscribe demo
        from mailing_list.models import UserMailingListSubscription

        _demo_card_list_id = constants.MAILMAN_LISTS[0]
        context["demo_mailman_lists"] = constants.MAILMAN_LISTS
        context["demo_subscribe_url"] = reverse("mailing-list-subscribe")
        context["demo_quick_subscribe_url"] = reverse("mailing-list-quick-subscribe")
        context["demo_modal_subscribe_url"] = reverse("mailing-list-modal-subscribe")
        context["demo_mailing_lists"] = _ML_LABELS.values()

        mailing_list_state = None

        if self.request.user.is_authenticated:
            mailing_list_state = get_subscription_state_count_and_email(
                self.request.user, constants.MAILMAN_LISTS
            )
            context["demo_subscribed_lists"] = set(
                UserMailingListSubscription.objects.filter(
                    user=self.request.user, list_id__in=constants.MAILMAN_LISTS
                ).values_list("list_id", flat=True)
            )
        else:
            context["demo_subscribed_lists"] = set()

        context["demo_mailing_list_card_list_id"] = _demo_card_list_id
        context["demo_mailing_list_card_state"] = (
            mailing_list_state.state if mailing_list_state else None
        )
        context["demo_subscription_count"] = (
            mailing_list_state.count if mailing_list_state else 0
        )
        context["demo_subscribed_lists_email"] = (
            mailing_list_state.email if mailing_list_state else ""
        )
        # V3 paths registry
        v3_paths = [
            {
                "class_name": view_class.__name__,
                "url": f"/{entry.pattern}",
                "url_name": entry.name or "",
                "v3_template": getattr(view_class, "v3_template_name", ""),
                "has_legacy_template": bool(getattr(view_class, "template_name", None)),
            }
            for entry, view_class in iter_v3_views()
        ]
        v3_paths.sort(key=lambda p: p["class_name"])
        context["v3_paths"] = v3_paths

        _demo_total_choices = [1, 3, 5, 24]
        try:
            demo_total = int(self.request.GET.get("total", 24))
            if demo_total not in _demo_total_choices:
                demo_total = 24
        except (ValueError, TypeError):
            demo_total = 24
        try:
            demo_page = int(self.request.GET.get("page", 1))
            demo_page = max(1, min(demo_page, demo_total))
        except (ValueError, TypeError):
            demo_page = 1
        context["demo_pagination"] = {
            "current": demo_page,
            "total": demo_total,
            "total_choices": _demo_total_choices,
        }

        return context


@require_GET
def flower_auth(request):
    """Answer nginx's auth_request subrequest for /flower/.

    Returns 204 for active staff and 403 for everyone else, which nginx turns
    into a redirect to the login page. nginx treats any other status as a 500,
    so this mustn't redirect itself, e.g. with @login_required. nginx calls it
    for every Flower request, including assets, so keep it cheap.
    """
    user = request.user
    if user.is_authenticated and user.is_active and user.is_staff:
        return HttpResponse(status=204)
    return HttpResponse(status=403)
