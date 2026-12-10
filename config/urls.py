import logging

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path, re_path, register_converter, reverse_lazy
from django.views.generic import TemplateView
from django.views.generic.base import RedirectView
from rest_framework import routers
from wagtail import urls as wagtail_urls
from wagtail.admin import urls as wagtailadmin_urls
from wagtail.documents import urls as wagtaildocs_urls

from ak.views import (
    ForbiddenView,
    HomepageView,
    InternalServerErrorView,
    NotFoundView,
    OKView,
)
from config.settings import DEBUG_TOOLBAR
from config.v3_urls import v3_urlpatterns
from core.views import (
    BSLView,
    BoostDevelopmentView,
    CalendarView,
    ClearCacheView,
    CommunityView,
    DocLibsTemplateView,
    ImageView,
    LearnPageView,
    MarkdownTemplateView,
    ModernizedDocsView,
    RedirectToDocsView,
    RedirectToHTMLDocsView,
    RedirectToHTMLToolsView,
    RedirectToLibrariesView,
    RedirectToLibraryDetailView,
    RedirectToReleaseView,
    RedirectToToolsView,
    StaticContentTemplateView,
    StorybookView,
    UserGuideTemplateView,
    flower_auth,
)
from donations.api import (
    CountPopupView,
    CountPopupDismissView,
)
from donations.views import GetTokenView
from marketing.views import PlausibleRedirectView
from libraries.api import LibrarySearchView
from libraries.views import (
    LibraryDetail,
    LibraryListDispatcher,
    LibraryMissingVersionView,
    CommitAuthorEmailCreateView,
    VerifyCommitEmailView,
    CommitEmailResendView,
    V3CommitAuthorEmailCreateView,
    V3CommitAuthorEmailWithdrawView,
    V3CommitAuthorEmailResendView,
)
from news.feeds import AtomNewsFeed, RSSNewsFeed
from news.views import (
    V3AllTypesCreateView,
    generate_description,
    generate_link_description,
)
from users.views import (
    CurrentUserAPIView,
    CurrentUserProfileView,
    GithubActivityFragmentView,
    CustomEmailVerificationSentView,
    CustomLoginView,
    CustomSignupView,
    CustomSocialSignupViewView,
    PublicUserProfileView,
    UserViewSet,
    UserAvatar,
    V3HeaderAuth,
    DeleteUserView,
    CancelDeletionView,
    DeleteImmediatelyView,
    DisconnectSocialAccountView,
)
from versions.api import ImportVersionsView, VersionViewSet
from versions.converters import BoostVersionSlugConverter
from versions.feeds import AtomVersionFeed, RSSVersionFeed
from versions.views import (
    InProgressReleaseNotesView,
    PastReviewListView,
    ScheduledReviewListView,
    VersionDetail,
    ReportPreviewView,
    ReportPreviewGenerateView,
    set_version,
)

djdt_urls = []
try:
    if DEBUG_TOOLBAR:
        from debug_toolbar.toolbar import debug_toolbar_urls

        djdt_urls = debug_toolbar_urls()
except ModuleNotFoundError:
    logging.error(
        "DEBUG_TOOLBAR enabled but Django Debug Toolbar not installed. Run `just build`"
    )

register_converter(BoostVersionSlugConverter, BoostVersionSlugConverter.URL_TYPE_NAME)

router = routers.SimpleRouter()

router.register(r"users", UserViewSet, basename="users")
router.register(r"versions", VersionViewSet, basename="versions")
router.register(r"libraries", LibrarySearchView, basename="libraries")

urlpatterns = (
    [
        path("", HomepageView.as_view(), name="home"),
        path("admin/", admin.site.urls),
        path("oauth2/", include("oauth2_provider.urls", namespace="oauth2_provider")),
        path("feed/downloads.rss", RSSVersionFeed(), name="downloads_feed_rss"),
        path("feed/downloads.atom", AtomVersionFeed(), name="downloads_feed_atom"),
        path("feed/news.rss", RSSNewsFeed(), name="news_feed_rss"),
        path("feed/news.atom", AtomNewsFeed(), name="news_feed_atom"),
        path("LICENSE_1_0.txt", BSLView, name="license"),
        path(
            "qrc/<str:campaign_identifier>/",
            PlausibleRedirectView.as_view(),
            name="qr_code_root",
        ),  # just in case
        path(
            "qrc/<str:campaign_identifier>/<path:main_path>",
            PlausibleRedirectView.as_view(),
            name="qr_code",
        ),
        path(
            "bsm/<str:campaign_identifier>/",
            PlausibleRedirectView.as_view(),
            name="bsm_root",
        ),
        path(
            "bsm/<str:campaign_identifier>/<path:main_path>",
            PlausibleRedirectView.as_view(),
            name="bsm",
        ),
        path(
            "accounts/social/signup/",
            CustomSocialSignupViewView.as_view(),
            name="socialaccount_signup",
        ),
        path("accounts/signup/", CustomSignupView.as_view(), name="account_signup"),
        path("accounts/login/", CustomLoginView.as_view(), name="account_login"),
        path(
            "accounts/confirm-email/",
            CustomEmailVerificationSentView.as_view(),
            name="account_confirm_email",
        ),
        path("accounts/", include("allauth.urls")),
        path("donations/", include("donations.urls")),
        path("users/me/", CurrentUserProfileView.as_view(), name="profile-account"),
        path("users/me/delete/", DeleteUserView.as_view(), name="profile-delete"),
        path(
            "users/me/disconnect-social/<str:platform>/",
            DisconnectSocialAccountView.as_view(),
            name="profile-disconnect-social",
        ),
        path(
            "users/me/cancel-delete/",
            CancelDeletionView.as_view(),
            name="profile-cancel-delete",
        ),
        path(
            "users/me/delete-immediately/",
            DeleteImmediatelyView.as_view(),
            name="profile-delete-immediately",
        ),
        path("users/avatar/", UserAvatar.as_view(), name="user-avatar"),
        path(
            "users/header-auth/",
            V3HeaderAuth.as_view(),
            name="v3-header-auth",
        ),
        # Must stay last of the single-segment "users/..." routes: `slug`
        # matches "me" and "avatar" too, so every literal segment has to be
        # registered ahead of it.
        path(
            "users/<slug:routing_key>/github-activity/",
            GithubActivityFragmentView.as_view(),
            name="profile-github-activity",
        ),
        path(
            "users/<slug:routing_key>/",
            PublicUserProfileView.as_view(),
            name="profile-user",
        ),
        path("api/v1/users/me/", CurrentUserAPIView.as_view(), name="current-user"),
        path(
            "api/v1/import-versions/",
            ImportVersionsView.as_view(),
            name="import-versions",
        ),
        path(
            "api/v1/count-popup/",
            CountPopupView.as_view(),
            name="count_popup",
        ),
        path(
            "api/v1/count-dismiss/",
            CountPopupDismissView.as_view(),
            name="count_dismiss",
        ),
        path(
            "api/v1/get-token/",
            GetTokenView.as_view(),
            name="get_token",
        ),
        path("api/v1/", include(router.urls)),
        path("200", OKView.as_view(), name="ok"),
        path("403", ForbiddenView.as_view(), name="forbidden"),
        path("404", NotFoundView.as_view(), name="not_found"),
        path("500", InternalServerErrorView.as_view(), name="internal_server_error"),
        # Temp docs path
        path(
            "docs/",
            TemplateView.as_view(template_name="docs_temp.html"),
            name="docs",
        ),
        path("health/", include("health_check.urls")),
        path("asciidoctor_sandbox/", include("asciidoctor_sandbox.urls")),
        path("learn/", LearnPageView.as_view(), name="learn"),
        path("community/", CommunityView.as_view(), name="community"),
        path(
            "community/<boostversionslug:version_slug>/",
            CommunityView.as_view(),
            name="community-version",
        ),
        # Boost community calendar
        path("calendar/", CalendarView.as_view(), name="calendar"),
        path(
            "boost-development/",
            BoostDevelopmentView.as_view(),
            name="boost-development",
        ),
        # Boost versions views
        path("set-version/", set_version, name="set-version"),
        path("releases/", VersionDetail.as_view(), name="releases-most-recent"),
        path(
            "releases/boost-in-progress/",
            InProgressReleaseNotesView.as_view(),
            name="release-in-progress",
        ),
        path(
            "releases/<boostversionslug:version_slug>/",
            VersionDetail.as_view(),
            name="release-detail",
        ),
        path(
            "releases/<boostversionslug:version_slug>/report",
            ReportPreviewView.as_view(),
            name="release-report-preview",
        ),
        path(
            "releases/<boostversionslug:version_slug>/report/generate",
            ReportPreviewGenerateView.as_view(),
            name="release-report-generate",
        ),
        path(
            "donate/",
            TemplateView.as_view(template_name="donate/donate.html"),
            name="donate",
        ),
        path(
            "style-guide/",
            TemplateView.as_view(template_name="style_guide.html"),
            name="style-guide",
        ),
        path("libraries/", LibraryListDispatcher.as_view(), name="libraries"),
        path(
            "libraries/<boostversionslug:version_slug>/<str:library_view_str>/",
            LibraryListDispatcher.as_view(),
            name="libraries-list",
        ),
        path(
            "libraries/<boostversionslug:version_slug>/<str:library_view_str>/<slug:category_slug>/",
            LibraryListDispatcher.as_view(),
            name="libraries-list",
        ),
        path(
            "library/<boostversionslug:version_slug>/<slug:library_slug>/",
            LibraryDetail.as_view(),
            name="library-detail",
        ),
        path(
            "library/<boostversionslug:version_slug>/<slug:library_slug>/missing/",
            LibraryMissingVersionView.as_view(),
            name="library-detail-version-missing",
        ),
        path(
            "libraries/commit_author_email_create/",
            CommitAuthorEmailCreateView.as_view(),
            name="commit-author-email-create",
        ),
        path(
            "libraries/commit_author_email_verify/<str:token>/",
            VerifyCommitEmailView.as_view(),
            name="commit-author-email-verify",
        ),
        path(
            "libraries/resend_author_email_verify/<uuid:claim_hash>/",
            CommitEmailResendView.as_view(),
            name="commit-author-email-verify-resend",
        ),
        path(
            "libraries/commit_author_email_create_v3/",
            V3CommitAuthorEmailCreateView.as_view(),
            name="v3-commit-author-email-create",
        ),
        path(
            "libraries/commit_author_email_v3/<int:pk>/withdraw/",
            V3CommitAuthorEmailWithdrawView.as_view(),
            name="v3-commit-author-email-withdraw",
        ),
        path(
            "libraries/commit_author_email_v3/<int:pk>/resend/",
            V3CommitAuthorEmailResendView.as_view(),
            name="v3-commit-author-email-resend",
        ),
        # Redirect for '/libs/' legacy boost.org urls.
        re_path(
            r"^libs/(?P<library_slug>[-\w]+)/?$",
            LibraryDetail.as_view(redirect_to_docs=True),
            name="library-docs-redirect",
        ),
        path("feedback/", include("feedback.urls")),
        path("mailing-list/", include("mailing_list.urls")),
        path("news/", include("news.urls")),
        path("v3/news/add/", V3AllTypesCreateView.as_view(), name="v3-news-create"),
        path(
            "v3/news/generate-description/",
            generate_description,
            name="v3-news-generate-description",
        ),
        path(
            "v3/news/generate-link-description/",
            generate_link_description,
            name="v3-news-generate-link-description",
        ),
        path(
            "people/detail/",
            TemplateView.as_view(template_name="boost/people_detail.html"),
            name="boost-people-detail",
        ),
        path(
            "people/",
            TemplateView.as_view(
                template_name="boost/people.html", extra_context={"range": range(50)}
            ),
            name="boost-people",
        ),
        path(
            "moderators/",
            TemplateView.as_view(
                template_name="boost/moderators.html",
                extra_context={"range": range(50)},
            ),
            name="boost-moderators",
        ),
        path(
            "resources/",
            TemplateView.as_view(template_name="resources/resources.html"),
            name="resources",
        ),
        path(
            "review/past/",
            PastReviewListView.as_view(),
            name="review-past",
        ),
        path(
            "review/request/",
            TemplateView.as_view(template_name="review/review_form.html"),
            name="review-request",
        ),
        path(
            "review/upcoming/",
            ScheduledReviewListView.as_view(),
            name="review-upcoming",
        ),
        path(
            "review/detail/",
            TemplateView.as_view(template_name="review/review_detail.html"),
            name="review-request",
        ),
        path(
            "review/",
            RedirectView.as_view(
                url=reverse_lazy(
                    "docs-user-guide",
                    kwargs={"content_path": "formal-reviews/submissions.html"},
                ),
                permanent=True,
            ),
            name="review-process",
        ),
        path(
            "getting-started/",
            TemplateView.as_view(template_name="support/getting_started.html"),
            name="getting-started",
        ),
        # Patches
        path(
            "patches/",
            include("patches.urls", namespace="patches-urls"),
        ),
        # Internal functions
        path("internal/flower-auth/", flower_auth, name="flower-auth"),
        path("internal/clear-cache/", ClearCacheView.as_view(), name="clear-cache"),
        # Storybook — pre-built static bundle, staff only
        path("storybook/", StorybookView.as_view(), {"path": ""}, name="storybook"),
        path("storybook/<path:path>", StorybookView.as_view()),
        path(
            "internal/modernized-docs/<path:content_path>",
            ModernizedDocsView.as_view(),
            name="modernized_docs",
        ),
        # Wagtail stuff
        path("cms/", include(wagtailadmin_urls)),
        path("documents/", include(wagtaildocs_urls)),
        # Custom Django views (must come before Wagtail catch-all)
        path("testimonials/", include("testimonials.urls")),
    ]
    + v3_urlpatterns
    + [
        re_path(
            r"^lib/(?P<library_slug>[^/]+)/?$",
            RedirectToLibraryDetailView.as_view(),
            name="redirect-to-library-view",
        ),
        path(
            "libraries/<str:requested_version>/",
            RedirectToLibrariesView.as_view(),
            name="redirect-to-library-list-view",
        ),
        # Redirects for old boost.org urls.
        re_path(
            r"^libs/(?P<libname>[^/]+)/(?P<path>.*)/?$",
            RedirectToDocsView.as_view(),
            name="redirect-to-latest-lib",
        ),
        re_path(
            r"^doc/html/(?P<libname>[^/]+)/(?P<path>.*)/?$",
            RedirectToHTMLDocsView.as_view(),
            name="redirect-to-latest-html",
        ),
        re_path(
            r"^tools/(?P<libname>[^/]+)/?$",
            RedirectToToolsView.as_view(),
            name="redirect-to-latest-tools",
        ),
        re_path(
            r"^users/history/(?P<requested_version>[^/]+).html/?$",
            RedirectToReleaseView.as_view(),
            name="redirect-to-release",
        ),
        re_path(
            r"^doc/libs/(?P<requested_version>[^/]+)/?$",
            RedirectToLibrariesView.as_view(),
            name="redirect-to-library-page",
        ),
        re_path(
            r"^tools/(?P<libname>[^/]+)/(?P<path>.*)$",
            RedirectToHTMLToolsView.as_view(),
            name="redirect-to-latest-tools-html",
        ),
    ]
    + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    + [
        # Libraries docs, some HTML parts are re-written
        re_path(
            r"^doc/libs/(?P<content_path>.+)/?",
            DocLibsTemplateView.as_view(),
            name="docs-libs-page",
        ),
        # TODO: Greg - determine correct route for user-guide
        re_path(
            r"^doc/(?P<content_path>.+)/?",
            UserGuideTemplateView.as_view(),
            name="docs-user-guide",
        ),
        # Markdown content
        re_path(
            r"^markdown/(?P<content_path>.+)/?",
            MarkdownTemplateView.as_view(),
            name="markdown-page",
        ),
        # Images from static content
        re_path(
            r"^images/(?P<content_path>.+)/?",
            ImageView.as_view(),
            name="images-page",
        ),
        # Static content (exclude Wagtail paths)
        re_path(
            r"^(?!__debug__|outreach/|testimonials/|news/|terms-of-use/|privacy/|donations/)(?P<content_path>.+)/?",
            StaticContentTemplateView.as_view(),
            name="static-content-page",
        ),
    ]
    + djdt_urls
    + [path("", include(wagtail_urls))]
)

# Pattern library (for Storybook) — only when ENABLE_PATTERN_LIBRARY=True.
# Protected by PatternLibraryStaffMiddleware (core/middleware.py).
if getattr(settings, "ENABLE_PATTERN_LIBRARY", False):
    from pattern_library import urls as pattern_library_urls

    urlpatterns.insert(0, path("pattern-library/", include(pattern_library_urls)))

handler404 = "ak.views.custom_404_view"
