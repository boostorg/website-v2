import structlog
from django.contrib.admin.views.decorators import staff_member_required
from django.db.models.query import QuerySet
from enum import Enum
from itertools import groupby
from operator import attrgetter

from django.db.models import Q, Count
from django.http import HttpResponse, HttpResponseRedirect
from django.views import View
from django.views.decorators.http import require_GET
from django.views.generic import DetailView, TemplateView, ListView
from django.shortcuts import redirect, get_object_or_404
from django.urls import reverse
from django.contrib import messages
from django.conf import settings
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.csrf import csrf_exempt

from waffle import flag_is_active

from badges.display import active_badges_prefetch
from core.hero import release_hero_context
from core.mixins import V3Mixin
from mailing_list.mixins import MailingListCardMixin
from core.models import RenderedContent
from libraries.constants import LATEST_RELEASE_URL_PATH_STR
from libraries.mixins import VersionAlertMixin, BoostVersionMixin
from libraries.models import Commit, CommitAuthor, ReleaseReport
from libraries.tasks import generate_release_report
from libraries.utils import (
    apply_collective_author_overrides,
    cache_or_compute,
    prefer_boost_profile_links,
    set_selected_boost_version,
    determine_selected_boost_version,
    library_doc_latest_transform,
)
from versions.exceptions import BoostImportedDataException
from versions.models import Review, Version

logger = structlog.get_logger()


@require_GET
def set_version(request):
    """Writes the selected version cookie, then redirects back to the referring page.

    Used by the navbar version dropdown on pages that are not version-aware
    (i.e. everything except `/releases/`, `/libraries/`, `/library/`). A plain
    GET link, so no CSRF token is required in the header on every page.
    Validation and cookie semantics are delegated to `set_selected_boost_version`.
    """
    version_slug = request.GET.get("version", "")
    referer = request.headers.get("referer", "")
    if referer and url_has_allowed_host_and_scheme(
        url=referer,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        next_url = referer
    else:
        next_url = "/"
    response = HttpResponseRedirect(next_url)
    set_selected_boost_version(version_slug, response)
    return response


@method_decorator(csrf_exempt, name="dispatch")
class VersionDetail(
    MailingListCardMixin, V3Mixin, BoostVersionMixin, VersionAlertMixin, DetailView
):
    """Web display of list of Versions"""

    model = Version
    template_name = "versions/detail.html"
    v3_template_name = "v3/release_detail.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data()
        # .get_object() is called on /releases, with no version pk nor existing context
        obj = context.get("selected_version") or self.get_object()

        # Handle the case where no data has been uploaded
        if not obj:
            messages.add_message(
                self.request,
                messages.WARNING,
                "No data has been imported yet. Please check back later.",
            )
            context["versions"] = None
            context["downloads"] = None
            context["selected_version"] = None
            context["is_current_release"] = False
            return context

        downloads = obj.downloads.all().order_by("operating_system", "display_name")
        for dl in downloads:
            dl.operating_system = dl.operating_system.replace("Bin", "Binary")

        context["downloads"] = {
            k: list(v)
            for k, v in groupby(downloads, key=attrgetter("operating_system"))
        }
        context["heading"] = self.get_version_heading(
            obj, context["current_version"] == obj
        )
        # The v3 template computes its own contributors/release notes/deps and
        # doesn't use these - skip them so we're not doing the same work twice.
        v3_active = getattr(self, "_v3_active", False)
        if not v3_active:
            context["release_notes"] = self.get_release_notes(obj)
            context["top_contributors_release"] = self.get_top_contributors_release(obj)

        context["documentation_url"] = obj.documentation_url
        report_file_info = self.get_release_report_info()
        if report_file_info:
            context["release_report_file_name"] = report_file_info["file_name"]
            context["release_report_url"] = report_file_info["file_path"]
        if not v3_active:
            try:
                context["deps"] = self.get_library_version_dependencies(obj)
            except BoostImportedDataException:
                logger.warning("Library version dependencies not set, need importing.")
                context["deps"] = None
                context["dependencies_not_calculated"] = True
        if context["version_str"] == LATEST_RELEASE_URL_PATH_STR:
            context["documentation_url"] = library_doc_latest_transform(
                obj.documentation_url
            )
            context["version_alert"] = False
        return context

    def get_release_report_info(self) -> dict | None:
        try:
            if report := ReleaseReport.objects.get(
                report_configuration__version=self.object.name, published=True
            ):
                return {
                    "file_name": report.file.name.replace(ReleaseReport.upload_dir, ""),
                    "file_path": report.get_media_file(),
                }
        except ReleaseReport.DoesNotExist:
            return {}

    def get_library_version_dependencies(self, version: Version):
        return version.get_dependency_stats()

    def get_top_contributors_release(self, version: Version):
        # Contributors for a release don't change until the next one, so the
        # result is cached for a day (see CONTRIBUTORS_CACHE_TIMEOUT).
        def compute():
            version_commits = Commit.objects.filter(library_version__version=version)
            # Narrow to this release's authors before aggregating, instead of
            # counting every author's entire history and discarding most of it
            # via HAVING - that was the slowest query on this page in production.
            author_ids = version_commits.values_list("author_id", flat=True).distinct()
            qs = (
                CommitAuthor.humans.filter(id__in=author_ids)
                .annotate(count=Count("commit", filter=Q(commit__in=version_commits)))
                # A claimed contributor links to their Boost profile and shows
                # their badge, which reads the user, their routing keys and
                # their badge rows. Badges are asked for through the path
                # because `user` is select_related - see
                # `badges.display.active_badges_prefetch`.
                .select_related("user")
                .prefetch_related(
                    "user__profile_routing_keys",
                    active_badges_prefetch("user__badges"),
                )
                .order_by("-count")
            )
            return list(qs)

        cache_key = f"{settings.CONTRIBUTORS_CACHE_KEY}:{version.id}"
        return cache_or_compute(cache_key, settings.CONTRIBUTORS_CACHE_TIMEOUT, compute)

    def get_release_notes(self, obj):
        try:
            rendered_content = RenderedContent.objects.get(
                cache_key=obj.release_notes_cache_key
            )
            return rendered_content.content_html
        except RenderedContent.DoesNotExist:
            return

    class VersionHeadingEnum(Enum):
        NEWEST_RELEASE = "Newest Release"
        LATEST_RELEASE = "Latest Release"
        BETA_RELEASE = "Beta Release"
        PRIOR_RELEASE = "Prior Release"
        DEVELOPMENT_BRANCH = "Development Branch"

    def get_version_heading(self, obj, is_current_release, v3=False):
        """Returns the heading of the versions template"""
        if is_current_release:
            heading = (
                self.VersionHeadingEnum.LATEST_RELEASE
                if v3
                else self.VersionHeadingEnum.NEWEST_RELEASE
            )
        elif all([not is_current_release, obj.beta]):
            heading = self.VersionHeadingEnum.BETA_RELEASE
        elif all([obj.full_release, not is_current_release]):
            heading = self.VersionHeadingEnum.PRIOR_RELEASE
        else:
            heading = self.VersionHeadingEnum.DEVELOPMENT_BRANCH
        return heading.value

    def get_v3_contributors(self, version):
        """Shape the release's top contributors for the v3 contributors card."""
        return apply_collective_author_overrides(
            prefer_boost_profile_links(
                [
                    author.to_v3_profile_dict("Contributor")
                    for author in self.get_top_contributors_release(version)
                ]
            )
        )

    def get_v3_context_data(self, **kwargs):
        obj = self.object
        is_current_release = self.extra_context["current_version"] == obj
        heading = self.get_version_heading(obj, is_current_release, v3=True)
        is_development_branch = (
            heading == self.VersionHeadingEnum.DEVELOPMENT_BRANCH.value
        )

        ctx = super().get_v3_context_data(**kwargs)

        ctx.update(
            {
                "hero_title": f"{heading} ({obj.display_name})",
                "is_development_branch": is_development_branch,
                "whats_new_heading": f"What's new in {obj.display_name}",
                "whats_new_approved": obj.whats_new_approved,
                "whats_new_items": (
                    obj.whats_new_items if obj.whats_new_approved else []
                ),
                "contributors_guide_url": reverse(
                    "docs-user-guide",
                    kwargs={"content_path": "contributor-guide/contributors-faq.html"},
                ),
                "release_process_url": reverse(
                    "docs-user-guide",
                    kwargs={"content_path": "user-guide/release-process.html"},
                ),
            }
        )

        ctx.update(release_hero_context(obj))

        release_notes_html = self.get_release_notes(obj)
        if release_notes_html:
            ctx["release_notes"] = {
                "title": f"Release notes version {obj.display_name}",
                "html": release_notes_html,
            }

        contributors = self.get_v3_contributors(obj)
        if contributors:
            ctx["v3_contributors"] = contributors
        return ctx

    def dispatch(self, request, *args, **kwargs):
        version_slug = self.kwargs.get("version_slug")

        if self.v3_template_name and flag_is_active(request, "v3"):
            self._v3_active = True
            if not version_slug:
                return redirect(
                    "release-detail",
                    version_slug=LATEST_RELEASE_URL_PATH_STR,
                )
            self.object = self.get_object()
            self.set_extra_context(request)
            # get_context_data() already includes the v3 context (V3Mixin merges
            # it in) - no need to build it again here.
            context = self.get_context_data()
            response = self.render_to_response(context)
            set_selected_boost_version(version_slug, response)
            return response

        self._v3_active = False
        response = super().dispatch(request, *args, **kwargs)
        # if set in kwargs, update the cookie
        if version_slug:
            set_selected_boost_version(version_slug, response)
        else:
            version_slug = (
                determine_selected_boost_version(version_slug, self.request)
                or LATEST_RELEASE_URL_PATH_STR
            )
            response = redirect(
                "release-detail",
                version_slug=version_slug,
            )
        return response

    def get_object(self, queryset=None):
        """Return the object that the view is displaying"""
        version_slug = self.kwargs.get("version_slug", LATEST_RELEASE_URL_PATH_STR)
        if version_slug == LATEST_RELEASE_URL_PATH_STR:
            return Version.objects.most_recent()

        return get_object_or_404(Version, slug=version_slug)


class InProgressReleaseNotesView(TemplateView):
    template_name = "versions/in_progress_release_notes.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["release_notes"] = self.get_in_progress_release_notes()
        return context

    def get_in_progress_release_notes(self):
        try:
            rendered_content = RenderedContent.objects.get(
                cache_key=settings.RELEASE_NOTES_IN_PROGRESS_CACHE_KEY
            )
            return rendered_content.content_html
        except RenderedContent.DoesNotExist:
            return


class PastReviewListView(ListView):
    model = Review
    template_name = "review/past_reviews.html"

    def get_queryset(self) -> QuerySet[Review]:
        qs = super().get_queryset()
        return (
            qs.filter(results__isnull=False)
            .distinct()
            .select_related("review_manager")
            .prefetch_related("results", "submitters")
            .order_by("id")
        )


class ScheduledReviewListView(ListView):
    model = Review
    template_name = "review/upcoming_reviews.html"

    def get_queryset(self) -> QuerySet[Review]:
        qs = super().get_queryset()
        return qs.exclude(results__isnull=False).distinct()


@method_decorator(staff_member_required, name="get")
class ReportPreviewView(BoostVersionMixin, View):
    extra_context = {}

    def get(self, request, *args, **kwargs):
        version_name = self.extra_context["selected_version"].name
        # TODO: this is a bit silly. There's probably a more elegant solution
        cache_key = f"release-report-,,,,,,,-{version_name}"
        # TODO: it might be better to show a friendly "report not yet generated"
        #  message instead of 404ing.
        content = get_object_or_404(RenderedContent, cache_key=cache_key)
        return HttpResponse(content.content_html)


@method_decorator(staff_member_required, name="get")
class ReportPreviewGenerateView(BoostVersionMixin, View):
    """
    Regenerate a report without importing all data.
    This is much faster - useful for when importing is not needed.
    """

    extra_context = {}

    def get(self, request, *args, **kwargs):
        version = self.extra_context["selected_version"]
        version_name = version.name
        cache_key = f"release-report-,,,,,,,-{version_name}"
        RenderedContent.objects.filter(cache_key=cache_key).delete()
        generate_release_report.delay(
            user_id=request.user.id,
            params={"version": version.id},
            base_uri=f"{settings.ACCOUNT_DEFAULT_HTTP_PROTOCOL}://{request.get_host()}",
        )
        messages.success(request, "Report generation queued.")
        return redirect("release-report-preview", version_slug=version_name)
