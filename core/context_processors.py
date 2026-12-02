from dataclasses import dataclass
from enum import StrEnum

from django.conf import settings
from django.template.defaultfilters import capfirst
from django.urls import NoReverseMatch, reverse

from libraries.constants import LATEST_RELEASE_URL_PATH_STR
from libraries.utils import get_version_from_cookie
from pages.notifications import has_unread_posts
from pages.routing import post_index_url
from versions.converters import BoostVersionSlugConverter
from versions.models import Version

_BOOST_VERSION_SLUG_ROUTE_TOKEN = (
    f"<{BoostVersionSlugConverter.URL_TYPE_NAME}:version_slug>"
)


def _get_header_version_data(request):
    """Per-request shared accessor so `current_version` and `selected_version`
    share one DB fetch within a single request."""
    cached = getattr(request, "_header_version_data", None)
    if cached is not None:
        return cached
    data = Version.objects.get_header_dropdown_data()
    request._header_version_data = data
    return data


def _is_non_latest_version(url_version_slug, cookie_slug):
    """Whether the user's active version is a specific, non-latest one.

    Drives the dropdown button label: non-latest → show version number,
    otherwise → show "Latest". URL wins over cookie.
    """
    if url_version_slug:
        return url_version_slug != LATEST_RELEASE_URL_PATH_STR
    if cookie_slug:
        return cookie_slug != LATEST_RELEASE_URL_PATH_STR
    return False


def current_version(request):
    """Custom context processor that adds the current release to the context"""
    return {"current_version": _get_header_version_data(request).most_recent}


def selected_version(request):
    """User's active Boost version + data to render the navbar version dropdown.

    Resolution priority for `selected_version`:
    1. URL `version_slug` kwarg (on `/releases/`, `/libraries/`, `/library/` routes)
    2. `boost_version` cookie
    3. Most recent release (fallback)

    When the version comes from the URL, the dropdown renders anchor links that
    swap the version segment of the current path — shareable. Otherwise it
    renders anchor links to the `set-version` GET endpoint, which writes the
    cookie and redirects back without a visible navigation.

    Examples
    --------
    GET /releases/1.88.0/  (no cookie)
        selected_version               -> Version(slug="boost-1-88-0")
        selected_version_is_url_driven -> True       (URL mode)
        selected_version_is_non_latest -> True       (button reads "1.88.0")
        selected_version_label         -> "1.88.0"
        version_dropdown_options[i]    -> Version with `.href` attached,
                                          e.g. "/releases/1.89.0/"
        latest_href                    -> "/releases/latest/"

    GET /  (cookie boost_version="boost-1-87-0")
        selected_version               -> Version(slug="boost-1-87-0")
        selected_version_is_url_driven -> False      (cookie mode)
        selected_version_is_non_latest -> True       (button reads "1.87.0")
        selected_version_label         -> "1.87.0"
        version_dropdown_options[i]    -> Version with `.href` attached,
                                          e.g. "/set-version/?version=boost-1-87-0"
        latest_href                    -> "/set-version/?version=latest"

    GET /  (no cookie)
        selected_version               -> Version.objects.most_recent()
        selected_version_is_url_driven -> False
        selected_version_is_non_latest -> False      (button reads "Latest")
        selected_version_label         -> "Latest"

    GET /library/1.88.0/foo/  (target version "boost-1-70-0" predates "foo")
        version_dropdown_options[…].href for that version
                                       -> "/library/1.70.0/foo/"
                                          (plain version swap; target view
                                          renders the missing-version state)
    """
    url_version_slug = None
    resolver_match = getattr(request, "resolver_match", None)
    if resolver_match and _BOOST_VERSION_SLUG_ROUTE_TOKEN in (
        resolver_match.route or ""
    ):
        url_version_slug = resolver_match.kwargs.get("version_slug")

    is_url_driven = bool(url_version_slug)
    cookie_slug = get_version_from_cookie(request)

    header_data = _get_header_version_data(request)
    options = list(header_data.options)

    resolved_slug = url_version_slug or cookie_slug
    version = None
    if resolved_slug and resolved_slug != LATEST_RELEASE_URL_PATH_STR:
        version = next((v for v in options if v.slug == resolved_slug), None)
        if version is None:
            version = Version.objects.filter(slug=resolved_slug).first()
    if version is None:
        version = header_data.most_recent

    is_non_latest = _is_non_latest_version(url_version_slug, cookie_slug)
    # capfirst so the "master"/"develop" branch names render as "Master"/"Develop";
    # numeric release names are unaffected.
    label = capfirst(version.display_name) if (is_non_latest and version) else "Latest"

    latest_href = ""
    if is_url_driven and resolver_match and resolver_match.view_name:
        latest_href = _annotate_option_hrefs(
            view_name=resolver_match.view_name,
            url_kwargs=dict(resolver_match.kwargs),
            options=options,
        )
    else:
        latest_href = _annotate_set_version_hrefs(options)

    return {
        "selected_version": version,
        "selected_version_is_url_driven": is_url_driven,
        "selected_version_is_non_latest": is_non_latest,
        "selected_version_label": label,
        "version_dropdown_options": options,
        "latest_href": latest_href,
    }


def _annotate_option_hrefs(*, view_name, url_kwargs, options):
    """Attach `.href` to each option for the current page; return the latest's.

    The swap is a plain `reverse()` with the option's version substituted in —
    on a library detail page at `/library/1.88.0/foo/`, picking 1.70.0 yields
    `/library/1.70.0/foo/` even if that library didn't exist in 1.70.0. The
    target view is responsible for rendering the empty / "not available" state.

    Examples
    --------
    Current URL /releases/1.88.0/
        view_name  = "release-detail"
        url_kwargs = {"version_slug": "boost-1-88-0"}
        → each option gets .href = "/releases/<that version>/"
        → returns "/releases/latest/"

    Current URL /libraries/1.88.0/grid/containers/
        view_name  = "libraries-list"
        url_kwargs = {"version_slug": "boost-1-88-0",
                      "library_view_str": "grid",
                      "category_slug": "containers"}
        → each option gets .href = "/libraries/<that version>/grid/containers/"
        → returns "/libraries/latest/grid/containers/"
    """
    for v in options:
        try:
            v.href = reverse(view_name, kwargs={**url_kwargs, "version_slug": v.slug})
        except NoReverseMatch:
            v.href = ""

    try:
        return reverse(
            view_name,
            kwargs={**url_kwargs, "version_slug": LATEST_RELEASE_URL_PATH_STR},
        )
    except NoReverseMatch:
        return ""


def _annotate_set_version_hrefs(options):
    """Attach `.href` to each option pointing at the cookie-setting GET
    endpoint; return the latest option's href.

    Used on pages that are not version-aware (i.e. everything except
    `/releases/`, `/libraries/`, `/library/`) — picking a version here writes
    the `boost_version` cookie and redirects back rather than navigating.
    """
    set_version_url = reverse("set-version")
    for v in options:
        v.href = f"{set_version_url}?version={v.slug}"
    return f"{set_version_url}?version={LATEST_RELEASE_URL_PATH_STR}"


class NavItem(StrEnum):
    LIBRARIES = "libraries"
    LEARN = "learn"
    NEWS = "news"
    COMMUNITY = "community"
    RELEASES = "releases"


_PATH_MAP = {
    "/doc/libs/": NavItem.LIBRARIES,  # special case - handle first
    "/doc/": NavItem.LEARN,
    "/docs/": NavItem.LEARN,
    "/learn/": NavItem.LEARN,
    "/boost-development/": NavItem.LEARN,
    "/news/": NavItem.NEWS,
    "/community/": NavItem.COMMUNITY,
    "/library/": NavItem.LIBRARIES,
    "/libraries/": NavItem.LIBRARIES,
    "/releases/": NavItem.RELEASES,
}


def _get_active_nav_item(request):
    """Determines the active nav item based on the request path."""
    for prefix, item in _PATH_MAP.items():
        if request.path.startswith(prefix):
            return item
    return "home"


def active_nav_item(request):
    """Custom context processor that adds the active nav item to the context"""
    return {"active_nav_item": _get_active_nav_item(request)}


@dataclass
class NavLink:
    """A single header navigation link."""

    label: str
    url: str
    nav_id: str = ""
    is_unread: bool = False


def edit_profile_url():
    """Shared CTA URL for the profile edit page."""
    return f"{reverse('profile-account')}?edit=true"


def header_context(request):
    """Context processor for header nav links."""
    nav_links = [
        NavLink(label="Libraries", url=reverse("libraries"), nav_id="libraries"),
        NavLink(label="Learn", url=reverse("learn"), nav_id="learn"),
        NavLink(label="Community", url=reverse("community"), nav_id="community"),
        NavLink(
            label="Posts",
            url=post_index_url(request),
            nav_id="news",
            is_unread=has_unread_posts(getattr(request, "user", None)),
        ),
        NavLink(
            label="Downloads", url=reverse("releases-most-recent"), nav_id="releases"
        ),
    ]
    return {
        "nav_links": nav_links,
        "releases_url": reverse("releases-most-recent"),
        "edit_profile_url": edit_profile_url(),
        "auth_state_url": reverse("v3-header-auth"),
        "profile_cancel_delete_url": reverse("profile-cancel-delete"),
    }


def footer_context(request):
    """Context Processor for footer page links."""
    from core.models import LegalPageSettings
    from core.models import FooterSettings

    legal_page_settings = LegalPageSettings.load(request_or_site=request)
    footer_settings = FooterSettings.load(request_or_site=request)

    return {
        "tou_page": legal_page_settings.terms_of_use_page,
        "privacy_page": legal_page_settings.privacy_policy_page,
        "footer_links": footer_settings.links,
    }


def debug(request):
    """
    Adds settings.DEBUG to the context.
    """
    return {"DEBUG": settings.DEBUG}


def css_bundle(request):
    """
    Adds settings.USE_CSS_BUNDLE to the context.
    """
    return {"USE_CSS_BUNDLE": settings.USE_CSS_BUNDLE}
