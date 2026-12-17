import datetime

import pytest
import waffle.testutils

from django.db import connection
from django.template.loader import render_to_string
from django.test.utils import CaptureQueriesContext
from model_bakery import baker

from ..constants import README_MISSING, SELECTED_LIBRARY_VIEW_COOKIE_NAME
from ..models import Library
from ..utils import benchmark_sets, designed_for_html
from ..views import (
    LibraryListBase,
    _build_quick_start_links,
    _build_release_contributors,
    _is_boost_url,
)
from versions.models import Version


@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://www.boost.org/doc/libs/1_90_0/libs/x/use.html", True),
        ("https://boost.org/anything", True),
        ("https://github.com/boostorg/beast/blob/x.cpp", True),
        ("https://github.com/someone/beast", False),
        ("https://evil.example.com/boost.org", False),
        ("ftp://boost.org/x", False),
        ("", False),
        (None, False),
    ],
)
def test_is_boost_url(url, expected):
    assert _is_boost_url(url) is expected


def test_build_quick_start_links_validates_and_falls_back():
    docs = "/doc/libs/1_90_0/libs/x/index.html"
    links = {
        "common_use_case_url": "https://www.boost.org/doc/libs/x/use.html",
        "code_example_url": "https://evil.example.com/x",  # rejected -> docs
    }
    result = _build_quick_start_links(docs, links)
    assert result == [
        {
            "label": "Common use cases",
            "url": "https://www.boost.org/doc/libs/x/use.html",
        },
        {"label": "Code Examples", "url": docs},
    ]


def test_designed_for_html_empty():
    assert designed_for_html(None) == ""
    assert designed_for_html([]) == ""


def test_designed_for_html_renders_and_escapes():
    html = designed_for_html(
        [
            {"heading": "Fast <parsing>", "description": "Handles 1M ops."},
            {"heading": "Header-only", "description": ""},
        ]
    )
    # headings + descriptions become h3/p, dynamic text is escaped
    assert "<h3>Fast &lt;parsing&gt;</h3>" in html
    assert "<p>Handles 1M ops.</p>" in html
    assert "<h3>Header-only</h3>" in html
    # no <p> emitted for the empty description
    assert html.count("<p>") == 1


def test_benchmark_sets_normalizes_widths():
    assert benchmark_sets(None) == []
    sets = benchmark_sets(
        [
            {
                "title": "Throughput",
                "unit": "req/s",
                "data": [
                    {"label": "Boost", "value": 1200},
                    {"label": "Other", "value": 600},
                ],
            }
        ]
    )
    assert sets == [
        {
            "title": "Throughput (req/s)",  # unit folded into title
            "rows": [
                {"label": "Boost", "value": 1200, "width_pct": 100.0},
                {"label": "Other", "value": 600, "width_pct": 50.0},
            ],
        }
    ]


def test_benchmark_sets_all_zero_values():
    sets = benchmark_sets([{"title": "T", "data": [{"label": "a", "value": 0}]}])
    assert sets[0]["rows"][0]["width_pct"] == 0


class _Person:
    def __init__(self, name):
        self.name = name

    def to_v3_profile_dict(self, role=None):
        return {"name": self.name, "role": role}


def test_build_release_contributors_groups_admins_before_contributors():
    profiles = _build_release_contributors(
        {
            "authors": [_Person("a")],
            "maintainers": [_Person("m")],
            "top_contributors_release_new": [_Person("n")],
            "top_contributors_release_old": [_Person("c")],
        }
    )
    assert [(p["name"], p["group"]) for p in profiles] == [
        ("a", "admin"),
        ("m", "admin"),
        ("n", "contributor"),
        ("c", "contributor"),
    ]


@pytest.mark.parametrize(
    "groups, expected_dividers",
    [
        (["admin", "admin", "contributor"], 1),
        (["admin"], 0),
        (["contributor", "contributor"], 0),
        ([None, None], 0),
    ],
)
def test_contributors_list_divides_admins_from_contributors(groups, expected_dividers):
    html = render_to_string(
        "v3/includes/_contributors_list.html",
        {
            "title": "Contributors: This Release",
            "variant": "release",
            "contributors": [
                {"name": f"p{i}", "role": "Contributor", "group": group}
                for i, group in enumerate(groups)
            ],
        },
    )
    # One hr always separates the header from the body.
    assert html.count('class="card__hr"') == 1 + expected_dividers


def test_build_quick_start_links_no_adoc_links_uses_docs():
    docs = "/doc/libs/1_90_0/libs/x/index.html"
    assert _build_quick_start_links(docs, None) == [
        {"label": "Common use cases", "url": docs},
        {"label": "Code Examples", "url": docs},
    ]


def test_library_list(library_version, tp, url_name="libraries", request_kwargs=None):
    """GET /libraries/"""
    # Create a version with a library
    if not request_kwargs:
        request_kwargs = {}
    last_year = library_version.version.release_date - datetime.timedelta(days=365)
    v2 = baker.make(
        "versions.Version", name="boost-1.78.0", release_date=last_year, beta=False
    )
    lib2 = baker.make(
        "libraries.Library",
        name="sample",
    )
    baker.make("libraries.LibraryVersion", library=lib2, version=v2)

    url = tp.reverse(url_name, **request_kwargs)
    res = tp.get(url, **request_kwargs)

    if url_name == "libraries":
        tp.response_302(res)
        return
    tp.response_200(res)
    assert "object_list" in res.context
    assert library_version in res.context["object_list"]
    assert lib2 not in res.context["object_list"]


def test_library_root_redirect_to_list(tp):
    """GET /libraries/"""
    res = tp.get("libraries")
    tp.response_302(res)
    assert res.url == "/libraries/latest/list/"


def test_library_root_redirect_honors_view_cookie(tp):
    """GET /libraries/ with a saved view preference keeps that view."""
    tp.client.cookies[SELECTED_LIBRARY_VIEW_COOKIE_NAME] = "grid"
    res = tp.get("libraries")
    tp.response_302(res)
    assert res.url == "/libraries/latest/grid/"


def test_library_list_no_data(tp):
    """GET /libraries/latest/grid/"""
    Library.objects.all().delete()
    Version.objects.all().delete()
    res = tp.get("/libraries/latest/grid/")
    tp.response_200(res)


def test_library_list_list(library_version, tp):
    """GET /libraries/latest/list"""
    test_library_list(
        library_version,
        tp,
        url_name="libraries-list",
        request_kwargs={"version_slug": "latest", "library_view_str": "list"},
    )


def test_library_list_list_no_data(tp):
    """GET /libraries/"""
    Library.objects.all().delete()
    Version.objects.all().delete()
    url = tp.reverse("libraries-list", "latest", "list")
    res = tp.get(url)
    tp.response_200(res)


def test_library_list_no_pagination(library_version, tp):
    """Library list is not paginated."""
    lib_versions = [
        baker.make(
            "libraries.LibraryVersion",
            library=baker.make("libraries.Library", name=f"lib-{i}", slug=f"lib-{i}"),
            version=library_version.version,
        )
        for i in range(30)
    ] + [library_version]
    url = tp.reverse("libraries-list", "latest", "grid")
    res = tp.get(url)
    tp.response_200(res)

    library_version_list = res.context.get("object_list")
    assert library_version_list is not None
    assert len(library_version_list) == len(lib_versions)
    assert all(lv in library_version_list for lv in lib_versions)
    page_obj = res.context.get("page_obj")
    assert getattr(page_obj, "paginator", None) is None


def test_library_list_select_category(library_version, category, tp):
    """GET /libraries/latest/grid/{category_slug}/ loads filtered results"""
    library_version.library.categories.add(category)
    # Create a new library version that is not in the selected category
    new_lib = baker.make("libraries.Library", name="New")
    new_lib_version = baker.make(
        "libraries.LibraryVersion", version=library_version.version, library=new_lib
    )
    res = tp.get(f"/libraries/latest/grid/{category.slug}/")
    tp.response_200(res)
    assert library_version in res.context["object_list"]
    assert new_lib_version not in res.context["object_list"]


@pytest.mark.parametrize("view_str", ["list", "grid", "categorized"])
def test_library_list_unknown_category_is_404(library_version, tp, view_str):
    res = tp.get(f"/libraries/latest/{view_str}/None/")
    tp.response_404(res)


@pytest.mark.skip(
    reason="This test is failing due to the way the library list is being filtered"
)
def test_library_list_select_version(library_version, tp):
    """GET /libraries/{version_slug}/list/ loads filtered results"""
    new_version = baker.make("versions.Version", name="New")
    new_lib = baker.make("libraries.Library", name="New")
    # Create a new library version that is not in the selected version
    new_lib_version = baker.make(
        "libraries.LibraryVersion", version=new_version, library=new_lib
    )
    res = tp.get(f"/libraries/{library_version.version.slug}/list/")
    tp.response_200(res)
    assert library_version.library in res.context["object_list"]
    assert new_lib_version.library not in res.context["object_list"]


def test_library_list_by_category(library_version, category, tp, url="libraries-list"):
    """GET /libraries/latest/categorized/"""
    # this first part of the test is weird, maybe a change in functionality happened?
    # the categorized view shows all categories - the category slug is ignored - so
    # all categories show
    reverse_url = tp.reverse(url, "latest", "categorized", category.slug)
    library_version.library.categories.add(category)
    res = tp.get(reverse_url)
    tp.response_200(res)
    assert "library_versions_by_category" in res.context
    assert "category" in res.context["library_versions_by_category"][0]
    assert "library_version_list" in res.context["library_versions_by_category"][0]

    # Create a new library version that is not in the selected version
    existing_category = library_version.library.categories.first()
    new_category = baker.make("libraries.Category", name="New Category")
    new_version = baker.make("versions.Version", name="New")
    new_lib = baker.make("libraries.Library", name="New", categories=[new_category])
    baker.make("libraries.LibraryVersion", version=new_version, library=new_lib)
    url = tp.reverse("libraries-list", library_version.version.slug, "categorized")
    res = tp.get(url)
    tp.response_200(res)
    tp.assertContext("version_slug", library_version.version.slug)
    assert existing_category in [
        x["category"] for x in res.context["library_versions_by_category"]
    ]
    assert new_category not in [
        x["category"] for x in res.context["library_versions_by_category"]
    ]


def test_library_detail(library_version, tp):
    """GET /library/latest/{library_slug}/"""
    library = library_version.library
    url = tp.reverse("library-detail", "latest", library.slug)
    response = tp.get(url)
    tp.response_200(response)


@waffle.testutils.override_flag("v3", active=True)
def test_library_detail_passes_a_long_description_through_in_full(library_version, tp):
    """A long description is no longer truncated (issue #2766).

    The hero clamps it to three lines and reveals the rest behind a "See more"
    toggle, so the full text has to reach the template.
    """
    library_version.description = "word " * 200
    library_version.save()
    url = tp.reverse("library-detail", "latest", library_version.library.slug)

    response = tp.get(url)

    tp.response_200(response)
    assert response.context["hero_description"] == library_version.description
    assert b"hero__description-toggle" in response.content


@waffle.testutils.override_flag("v3", active=True)
def test_library_detail_leaves_a_short_description_alone(library_version, tp):
    """A short description reaches the hero unchanged."""
    library_version.description = "Short and sweet."
    library_version.save()
    url = tp.reverse("library-detail", "latest", library_version.library.slug)

    response = tp.get(url)

    assert response.context["hero_description"] == "Short and sweet."


@waffle.testutils.override_flag("v3", active=True)
def test_library_detail_description_falls_back_to_the_library(library_version, tp):
    """The version's description wins; the library's is the fallback."""
    library_version.description = ""
    library_version.save()
    library_version.library.description = "From the library record."
    library_version.library.save()
    url = tp.reverse("library-detail", "latest", library_version.library.slug)

    response = tp.get(url)

    assert response.context["hero_description"] == "From the library record."


def test_library_detail_404(library, old_version, tp):
    """GET /library/latest/{bad_library_slug}/"""
    # 404 due to bad slug
    url = tp.reverse("library-detail", "latest", "bananas")
    response = tp.get(url)
    tp.response_404(response)


@waffle.testutils.override_flag("v3", active=False)
def test_library_detail_missing_version(library, old_version, tp):
    # custom error due to no existing version; pinned to the legacy template now
    # that v3 renders its own empty state
    url = tp.reverse("library-detail", old_version.display_name, library.slug)
    response = tp.get(url)
    assert (
        "There was no version of the Boost.MultiArray library in the 1.70.0 version of "
        "Boost." in response.content.decode("utf-8")
    )


@pytest.mark.parametrize("v3", [True, False])
def test_library_detail_older_version_is_canonical_to_latest(
    library_version, old_version, tp, v3
):
    library = library_version.library
    baker.make("libraries.LibraryVersion", library=library, version=old_version)
    url = tp.reverse("library-detail", old_version.display_name, library.slug)

    with waffle.testutils.override_flag("v3", active=v3):
        response = tp.get(url)

    tp.response_200(response)
    assert (
        f'<link rel="canonical" href="https://testserver/library/latest/{library.slug}/">'
        in response.content.decode("utf-8")
    )


@pytest.mark.parametrize("v3", [True, False])
def test_library_detail_latest_has_no_canonical_link(library_version, tp, v3):
    url = tp.reverse("library-detail", "latest", library_version.library.slug)

    with waffle.testutils.override_flag("v3", active=v3):
        response = tp.get(url)

    tp.response_200(response)
    assert b'rel="canonical"' not in response.content


@waffle.testutils.override_flag("v3", active=True)
def test_library_detail_missing_version_has_no_canonical_link(
    library_version, old_version, tp
):
    url = tp.reverse(
        "library-detail", old_version.display_name, library_version.library.slug
    )

    response = tp.get(url)

    assert b'rel="canonical"' not in response.content


@waffle.testutils.override_flag("v3", active=True)
def test_library_detail_missing_version_v3_empty_state(
    library_version, old_version, tp
):
    """The v3 subpage swaps in the empty state, pointing at the current release."""
    library = library_version.library
    url = tp.reverse("library-detail", old_version.display_name, library.slug)
    response = tp.get(url)
    tp.response_200(response)
    tp.assertContext("library_version_missing", True)
    tp.assertContext(
        "library_version_missing_description",
        "There is no version of the Boost.MultiArray library for Boost 1.70.0. "
        "The first release of Boost.MultiArray library was version 1.79.0.",
    )
    tp.assertContext("library_version_missing_cta_label", "Switch to latest (1.79.0)")
    tp.assertContext(
        "library_version_missing_cta_url",
        tp.reverse("library-detail", "latest", library.slug),
    )


@waffle.testutils.override_flag("v3", active=True)
def test_library_detail_missing_version_v3_cta_targets_newest_available(
    library, version, old_version, tp
):
    """A library that left Boost points at its last release, not at latest."""
    baker.make("libraries.LibraryVersion", library=library, version=old_version)
    url = tp.reverse("library-detail", version.display_name, library.slug)
    response = tp.get(url)
    tp.response_200(response)
    tp.assertContext(
        "library_version_missing_description",
        "There is no version of the Boost.MultiArray library for Boost 1.79.0. "
        "The last release which included Boost.MultiArray was 1.70.0.",
    )
    tp.assertContext("library_version_missing_cta_label", "Switch to 1.70.0")
    tp.assertContext(
        "library_version_missing_cta_url",
        tp.reverse("library-detail", old_version.slug, library.slug),
    )


@waffle.testutils.override_flag("v3", active=True)
def test_library_detail_missing_version_v3_before_first_release_of_departed_library(
    library, version, old_version, tp
):
    """A release older than the first still gets the "first release" sentence.

    A library that has left Boost is still missing from the releases that predate
    it, and there "the last release which included it" would answer a question the
    visitor did not ask.
    """
    older_version = baker.make(
        "versions.Version",
        name="boost-1.60.0",
        release_date=datetime.date.today() - datetime.timedelta(days=730),
        fully_imported=True,
    )
    baker.make("libraries.LibraryVersion", library=library, version=old_version)
    url = tp.reverse("library-detail", older_version.display_name, library.slug)
    response = tp.get(url)
    tp.response_200(response)
    tp.assertContext(
        "library_version_missing_description",
        "There is no version of the Boost.MultiArray library for Boost 1.60.0. "
        "The first release of Boost.MultiArray library was version 1.70.0.",
    )


@waffle.testutils.override_flag("v3", active=True)
def test_library_detail_missing_version_v3_develop_branch_of_departed_library(
    library, version, old_version, tp
):
    """A branch head gets the "last release" sentence and the branch wording.

    develop carries no version number, so it cannot be placed by the numeric
    comparison, but it is by definition ahead of every release.
    """
    develop = baker.make(
        "versions.Version",
        name="develop",
        slug="develop",
        release_date=datetime.date.today(),
        full_release=False,
        fully_imported=True,
    )
    baker.make("libraries.LibraryVersion", library=library, version=old_version)
    url = tp.reverse("library-detail", develop.slug, library.slug)
    response = tp.get(url)
    tp.response_200(response)
    tp.assertContext(
        "library_version_missing_description",
        "There is no version of the Boost.MultiArray library for the develop branch. "
        "The last release which included Boost.MultiArray was 1.70.0.",
    )
    tp.assertContext("library_version_missing_cta_label", "Switch to 1.70.0")
    tp.assertContext(
        "library_version_missing_cta_url",
        tp.reverse("library-detail", old_version.slug, library.slug),
    )


@waffle.testutils.override_flag("v3", active=True)
def test_library_detail_missing_version_v3_renders_text_empty_state(
    tp, library, library_version, old_version
):
    """The v3 subpage renders the text-based empty state plus a latest CTA."""
    url = tp.reverse("library-detail", old_version.display_name, library.slug)
    content = tp.get_check_200(url).content.decode("utf-8")
    assert 'class="empty-state empty-state--page"' in content
    assert "No library records available for this version." in content
    assert (
        f"There is no version of the {library.display_name} library for Boost "
        f"{old_version.display_name}." in content
    )
    assert f"Switch to latest ({library_version.version.display_name})" in content


@waffle.testutils.override_flag("v3", active=True)
def test_library_detail_missing_version_v3_without_latest_cta(
    tp, library, old_version, version
):
    """No CTA when the library has no records in the latest release either."""
    url = tp.reverse("library-detail", old_version.display_name, library.slug)
    content = tp.get_check_200(url).content.decode("utf-8")
    assert "No library records available for this version." in content
    assert "Switch to latest" not in content


def test_library_docs_redirect(tp, library, library_version):
    """
    GET /libs/{library_slug}/
    Test that redirection occurs when the library has a documentation URL
    """
    url = tp.reverse("library-docs-redirect", library.slug)
    assert url.startswith("/libs/")

    resp = tp.get(url, follow=False)
    tp.response_302(resp)


@waffle.testutils.override_flag("v3", active=True)
def test_library_detail_v3_latest_posts_are_scoped_to_the_library(
    tp, library_version, make_post_page, wagtail_site
):
    """The posts card shows this library's posts, not the newest ones site-wide."""
    library = library_version.library
    make_post_page(title="Tagged post", tags=[library.slug])
    make_post_page(title="Unrelated post")

    url = tp.reverse("library-detail", "latest", library.slug)
    tp.response_200(tp.get(url))

    titles = [card["title"] for card in tp.get_context("library_posts")]
    assert titles == ["Tagged post"]


@waffle.testutils.override_flag("v3", active=True)
def test_library_detail_v3_about_card_falls_back_to_the_docs_link(
    tp, library_version, wagtail_site
):
    """Without adoc About content the card stays, pointing at the docs."""
    library_version.website_adoc = {}
    library_version.documentation_url = "/doc/libs/release/libs/example/"
    library_version.save()
    library = library_version.library

    url = tp.reverse("library-detail", "latest", library.slug)
    response = tp.get(url)
    tp.response_200(response)

    documentation_url = tp.get_context("documentation_url")
    assert documentation_url
    content = response.content.decode()
    assert f"About {library.display_name}" in content
    assert "Please check out the library" in content
    assert f'href="{documentation_url}"' in content


@waffle.testutils.override_flag("v3", active=True)
def test_library_detail_v3_bare_library_keeps_the_pinned_column_cards(
    tp, library_version, wagtail_site
):
    """The masonry pins its columns on About, Quick Start and Contributors, so
    those three render even when the library has no adoc content at all."""
    library_version.website_adoc = {}
    library_version.save()
    library_version.dependencies.clear()

    url = tp.reverse("library-detail", "latest", library_version.library.slug)
    response = tp.get(url)
    tp.response_200(response)

    content = response.content.decode()
    assert not tp.get_context("dependencies_list")
    assert 'class="item-e"' not in content
    for item in ('class="item-a"', 'class="item-b"', 'class="item-d"'):
        assert item in content


@waffle.testutils.override_flag("v3", active=True)
def test_library_detail_v3_latest_posts_cta_points_at_the_news_index(
    tp, library_version, make_post_page, post_index_page, wagtail_site
):
    """Unset, the card's "View all posts" button renders an empty href.

    It has to resolve to the Wagtail index rather than `reverse("news")`,
    which is the legacy entry list that v3 no longer links anywhere.
    """
    library = library_version.library
    make_post_page(title="Tagged post", tags=[library.slug])

    url = tp.reverse("library-detail", "latest", library.slug)
    tp.response_200(tp.get(url))

    cta_url = tp.get_context("library_posts_cta_url")
    assert cta_url == post_index_page.get_url()
    assert cta_url != tp.reverse("news")


@waffle.testutils.override_flag("v3", active=True)
def test_library_detail_v3_hides_the_posts_card_without_tagged_posts(
    tp, library_version, make_post_page, wagtail_site
):
    """An empty list is what the template checks to drop the card entirely."""
    library = library_version.library
    make_post_page(title="Unrelated post")

    url = tp.reverse("library-detail", "latest", library.slug)
    tp.response_200(tp.get(url))

    assert tp.get_context("library_posts") == []


def test_library_detail_context_get_commit_data_(tp, library_version):
    """
    GET /library/latest/{library_slug}/
    Test that the commit_data_by_release var appears as expected
    """
    library = library_version.library

    version_a = baker.make("versions.Version", name="a")
    version_b = baker.make("versions.Version", name="b")
    version_c = baker.make("versions.Version", name="c")

    lv_a = baker.make("libraries.LibraryVersion", version=version_a, library=library)
    lv_b = baker.make("libraries.LibraryVersion", version=version_b, library=library)
    lv_c = baker.make("libraries.LibraryVersion", version=version_c, library=library)

    for lv in [lv_a, lv_b, lv_c]:
        baker.make("libraries.Commit", library_version=lv)

    url = tp.reverse("library-detail", "latest", library.slug)
    response = tp.get_check_200(url)
    assert "commit_data_by_release" in response.context


@waffle.testutils.override_flag("v3", active=False)
def test_library_detail_chart1_shown_without_v3_flag(tp, library_version):
    """
    GET /libraries/latest/{library_slug}/
    The chart1 div should render when the v3 flag is disabled.
    """
    library = library_version.library
    url = tp.reverse("library-detail", "latest", library.slug)
    response = tp.get_check_200(url)
    assert 'id="chart1"' in response.content.decode("utf-8")


def test_library_detail_context_get_maintainers(tp, user, library_version):
    """
    GET /libraries/latest/{library_slug}/
    Test that the maintainers var appears as expected
    """
    library_version.maintainers.add(user)
    library = library_version.library
    # Create open and closed PRs for this library, and another random PR
    lib2 = baker.make("libraries.Library", slug="sample")
    baker.make("libraries.PullRequest", library=library, is_open=True)
    baker.make("libraries.PullRequest", library=library, is_open=False)
    baker.make("libraries.PullRequest", library=lib2, is_open=True)
    url = tp.reverse("library-detail", "latest", library.slug)
    response = tp.get(url)
    tp.response_200(response)
    assert "maintainers" in response.context
    assert len(response.context["maintainers"]) == 1
    assert response.context["maintainers"][0] == user


def test_library_detail_context_get_documentation_url_no_docs_link(
    tp, user, library_version
):
    """
    GET /library/{version_slug}/{library_slug}/
    """
    library_version.documentation_url = None
    library_version.save()

    library = library_version.library
    url = tp.reverse("library-detail", library_version.version.slug, library.slug)
    response = tp.get(url)
    tp.response_200(response)
    assert "documentation_url" in response.context
    assert response.context["documentation_url"] is None


def test_library_detail_context_get_documentation_url_missing_docs_bool(
    tp, user, library_version
):
    """
    GET /library/{version_slug}/{library_slug}/
    """
    library_version.documentation_url = None
    library_version.missing_docs = True
    library_version.save()

    library = library_version.library
    url = tp.reverse("library-detail", library_version.version.slug, library.slug)
    response = tp.get(url)
    tp.response_200(response)
    assert "documentation_url" in response.context
    assert response.context["documentation_url"] is None


def test_library_detail_context_get_documentation_url_docs_present(
    tp, user, library_version
):
    """
    GET /libraries/{version_slug}/{library_slug}/
    """
    library_version.documentation_url = "https://example.com"
    library_version.missing_docs = False
    library_version.save()

    library = library_version.library
    url = tp.reverse("library-detail", library_version.version.slug, library.slug)
    response = tp.get(url)
    tp.response_200(response)
    assert "documentation_url" in response.context
    assert response.context["documentation_url"] == library_version.documentation_url


def test_libraries_by_version_detail(tp, library_version):
    """GET /libraries/{version_slug}/{library_slug}/"""
    res = tp.get(
        "library-detail",
        library_version.version.slug,
        library_version.library.slug,
    )
    tp.response_200(res)
    assert "current_version" in res.context
    assert "selected_version" in res.context
    assert res.context["selected_version"] == library_version.version


def test_libraries_by_version_detail_no_library_found(tp, library_version):
    """GET /library/{version_slug}/{bad_library_slug}/"""
    res = tp.get(
        "library-detail",
        library_version.version.slug,
        "coffee",
    )
    tp.response_404(res)


def test_libraries_by_version_detail_no_version_found(tp, library_version):
    """GET /library/{version_slug}/{bad_library_slug}/"""
    res = tp.get(
        "library-detail",
        000000,
        library_version.library.slug,
    )
    tp.response_404(res)


def test_library_detail_context_missing_readme(tp, user, library_version):
    """
    GET /library/latest/{library_slug}/
    Test that the missing readme message appears as expected
    """

    library = library_version.library
    url = tp.reverse("library-detail", "latest", library.slug)

    response = tp.get(url)

    tp.response_200(response)
    assert "description" in response.context
    assert response.context["description"] == README_MISSING


def test_redirect_to_library_list_view(library_version, tp):
    """
    GET /libraries/{version_string}/
    Test that redirection occurs to the proper libraries list view
    """
    url = tp.reverse("redirect-to-library-list-view", "1.79.0")

    response = tp.get(url, follow=False)
    tp.response_302(response)

    # Should redirect to the libraries-list view with the version slug
    expected_redirect = "/libraries/1.79.0/list/"
    assert response.url == expected_redirect


def test_library_dependencies_no_previous_version(library_version, dependency, tp):
    """
    GET /libraries/{version_string}/
    Test that a newly introduced library has its dependencies shown
    """

    library = library_version.library
    url = tp.reverse("library-detail", "latest", library.slug)

    response = tp.get(url)
    tp.response_200(response)

    # Context dependencies should contain our dependency
    assert dependency in response.context["dependency_diff"]["current_dependencies"]
    assert dependency.name not in response.context["dependency_diff"]["added"]
    assert "dependencies_not_calculated" not in response.context


def test_library_added_dependencies(library_version, old_version, dependency, tp):
    """
    GET /libraries/{version_string}/
    Test that when a new dependency is added it is in the added field
    """

    library = library_version.library
    baker.make("libraries.LibraryVersion", library=library, version=old_version)
    url = tp.reverse("library-detail", "latest", library.slug)

    response = tp.get(url)
    tp.response_200(response)

    # Context dependencies should contain our dependency
    assert dependency in response.context["dependency_diff"]["current_dependencies"]
    assert dependency.name in response.context["dependency_diff"]["added"]
    assert "dependencies_not_calculated" not in response.context


def test_library_removed_dependencies(library_version, old_version, dependency, tp):
    """
    GET /libraries/{version_string}/
    Test that when a new dependency is removed it is in the removed field
    """

    library = library_version.library
    new_dependency = baker.make(
        "libraries.Library",
        name="assert",
        slug="assert",
        description=("Customizable assert macros."),
        github_url="https://github.com/boostorg/assert/tree/boost-1.90.0",
    )
    baker.make(
        "libraries.LibraryVersion",
        library=library,
        version=old_version,
        dependencies=[dependency, new_dependency],
    )
    url = tp.reverse("library-detail", "latest", library.slug)

    response = tp.get(url)
    tp.response_200(response)

    # Context dependencies should contain our dependency
    assert dependency in response.context["dependency_diff"]["current_dependencies"]
    assert dependency.name not in response.context["dependency_diff"]["added"]
    assert new_dependency.name in response.context["dependency_diff"]["removed"]
    assert "dependencies_not_calculated" not in response.context


@pytest.mark.django_db
def test_library_list_queryset_prefetches_author_profile_data(version):
    """`author_details` links the author's profile, which reads their routing
    keys.

    The prefetch has to be an ordered Prefetch queryset: `authors.first()`
    re-sorts an unordered queryset by pk, and that clone drops the prefetch
    cache, costing a query per card. Asserted at zero queries rather than a
    small number, since any per-card query is the bug.
    """
    for i in range(4):
        library = baker.make("libraries.Library", name=f"lib{i}", slug=f"lib{i}")
        library_version = baker.make(
            "libraries.LibraryVersion", library=library, version=version
        )
        library_version.authors.add(
            baker.make("users.User", display_name=f"Author {i}", image=None)
        )

    rows = list(LibraryListBase.queryset.all())
    assert len(rows) == 4

    with CaptureQueriesContext(connection) as queries:
        details = [row.author_details for row in rows]

    assert queries.captured_queries == [], [q["sql"] for q in queries.captured_queries]
    assert sum(1 for detail in details if detail["profile_url"]) == 4


@pytest.mark.django_db
def test_library_grid_falls_back_to_the_authors_github_profile(version, tp):
    """`author_details` reaches GitHub through the CommitAuthor that
    patch_commit_authors() attaches, so the grid has to patch its authors or an
    unclaimed author renders unlinked and without an avatar."""
    author = baker.make(
        "users.User",
        email="grid-author@example.com",
        display_name="Grid Author",
        image=None,
        claimed=False,
        github_username="",
    )
    commit_author = baker.make(
        "libraries.CommitAuthor",
        name="Grid Author",
        github_profile_url="https://github.com/gridauthor",
        avatar_url="https://avatars.githubusercontent.com/u/1?v=4",
        user=author,
    )
    baker.make("libraries.CommitAuthorEmail", author=commit_author, email=author.email)
    library = baker.make("libraries.Library", name="gridlib", slug="gridlib")
    library_version = baker.make(
        "libraries.LibraryVersion", library=library, version=version
    )
    library_version.authors.add(author)

    with waffle.testutils.override_flag("v3", active=True):
        response = tp.get(
            "libraries-list", version_slug=version.slug, library_view_str="grid"
        )
    tp.response_200(response)

    rows = [lv for lv in response.context["object_list"] if lv.pk == library_version.pk]
    details = rows[0].author_details
    assert details["profile_url"] == "https://github.com/gridauthor"
    assert details["avatar_url"]


@pytest.mark.django_db
def test_library_grid_patches_authors_in_one_query(version, tp):
    """The patch is per page, not per card, so adding libraries must not add
    queries for it."""
    for i in range(4):
        library = baker.make("libraries.Library", name=f"gl{i}", slug=f"gl{i}")
        library_version = baker.make(
            "libraries.LibraryVersion", library=library, version=version
        )
        library_version.authors.add(
            baker.make("users.User", display_name=f"Author {i}", image=None)
        )

    with waffle.testutils.override_flag("v3", active=True):
        with CaptureQueriesContext(connection) as queries:
            tp.get("libraries-list", version_slug=version.slug, library_view_str="grid")

    author_queries = [
        q["sql"]
        for q in queries.captured_queries
        if "libraries_commitauthor" in q["sql"]
    ]
    assert len(author_queries) == 1, author_queries


@pytest.mark.django_db
@waffle.testutils.override_flag("v3", active=True)
def test_library_list_v3_cards_link_to_latest_when_browsing_latest(library_version, tp):
    """A list browsed under "latest" must not pin cards to the resolved release,
    or the header selector flips to that release on the library page."""
    library = library_version.library
    response = tp.get("libraries-list", version_slug="latest", library_view_str="list")
    tp.response_200(response)

    expected = tp.reverse("library-detail", "latest", library.slug)
    pinned = tp.reverse("library-detail", library_version.version.slug, library.slug)
    cards = [
        lv for lv in response.context["object_list"] if lv.pk == library_version.pk
    ]
    assert cards[0].library_detail_url == expected
    assert expected in response.content.decode()
    assert pinned not in response.content.decode()


@pytest.mark.django_db
@waffle.testutils.override_flag("v3", active=True)
def test_library_list_v3_cards_keep_an_explicit_version(library_version, tp):
    library = library_version.library
    version = library_version.version
    response = tp.get(
        "libraries-list", version_slug=version.slug, library_view_str="grid"
    )
    tp.response_200(response)

    cards = [
        lv for lv in response.context["object_list"] if lv.pk == library_version.pk
    ]
    assert cards[0].library_detail_url == tp.reverse(
        "library-detail", version.slug, library.slug
    )


@pytest.mark.django_db
@waffle.testutils.override_flag("v3", active=True)
def test_library_list_v3_grouped_cards_link_to_latest(library_version, category, tp):
    """Categorized and grading views rebuild their groups after the v3 context
    hook, so their cards need the same URL treatment."""
    library = library_version.library
    library.categories.add(category)
    expected = tp.reverse("library-detail", "latest", library.slug)

    for view_str in ("categorized", "grading"):
        response = tp.get(
            "libraries-list", version_slug="latest", library_view_str=view_str
        )
        tp.response_200(response)
        grouped = [
            lv
            for group in response.context["library_versions_by_category"]
            for lv in group["library_version_list"]
            if lv.pk == library_version.pk
        ]
        assert grouped, view_str
        assert grouped[0].library_detail_url == expected, view_str


@pytest.mark.django_db
@waffle.testutils.override_flag("v3", active=True)
@pytest.mark.parametrize("view_str", ["list", "grid", "categorized", "grading"])
def test_library_list_v3_renders_tools_section(library_version, category, tp, view_str):
    """Every v3 library view renders the Tools section with version-aware links."""
    library_version.library.categories.add(category)

    response = tp.get(
        "libraries-list", version_slug="latest", library_view_str=view_str
    )
    tp.response_200(response)

    html = response.content.decode()
    assert 'id="tools"' in html
    assert "/doc/libs/latest/tools/build/doc/html/index.html" in html
    assert "/doc/libs/latest/tools/auto_index/doc/html/index.html" in html
    assert "/doc/libs/latest/tools/boostdep/doc/html/index.html" in html
    assert "/doc/libs/latest/doc/html/quickbook.html" in html
    assert "/doc/contributor-guide/testing/regression-tests.html" in html


@pytest.mark.django_db
@waffle.testutils.override_flag("v3", active=True)
def test_library_list_v3_tools_track_explicit_version(library_version, tp):
    """Selecting an explicit Boost version points versioned tools at that version."""
    version = library_version.version
    response = tp.get(
        "libraries-list", version_slug=version.slug, library_view_str="list"
    )
    tp.response_200(response)

    html = response.content.decode()
    slug = version.stripped_boost_url_slug
    assert f"/doc/libs/{slug}/tools/build/doc/html/index.html" in html
    assert f"/doc/libs/{slug}/doc/html/quickbook.html" in html


@pytest.mark.django_db
@waffle.testutils.override_flag("v3", active=True)
def test_library_list_v3_hides_tools_under_category_route(
    library_version, category, tp
):
    """Category-filtered routes omit the Tools section."""
    library_version.library.categories.add(category)
    response = tp.get(
        "libraries-list",
        version_slug="latest",
        library_view_str="list",
        category_slug=category.slug,
    )
    tp.response_200(response)
    assert 'id="tools"' not in response.content.decode()


@pytest.mark.django_db
@waffle.testutils.override_flag("v3", active=False)
@pytest.mark.parametrize("view_str", ["list", "grid", "categorized"])
def test_library_list_v2_renders_tools_section(library_version, category, tp, view_str):
    """Legacy v2 library views also render the Tools section."""
    library_version.library.categories.add(category)
    response = tp.get(
        "libraries-list", version_slug="latest", library_view_str=view_str
    )
    tp.response_200(response)

    html = response.content.decode()
    assert 'id="tools"' in html
    assert "/doc/libs/latest/tools/build/doc/html/index.html" in html
    assert "/doc/libs/latest/tools/boostdep/doc/html/index.html" in html
