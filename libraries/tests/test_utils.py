import os
import pytest
from datetime import datetime
from dateutil.relativedelta import relativedelta
from django.db import connection
from django.test.utils import CaptureQueriesContext
from model_bakery import baker

from libraries.utils import (
    get_contributor_issue_counts,
    conditional_batched,
    hero_art_custom_properties,
    decode_content,
    generate_fake_email,
    generate_release_report_filename,
    get_first_last_day_last_month,
    build_library_intro_context,
    parse_date,
    prefer_boost_profile_links,
    update_base_tag,
    version_within_range,
    write_content_to_tempfile,
    modernize_boost_slug,
    get_tools,
)
from libraries.constants_utils import (
    generate_library_docs_url,
    generate_library_docs_url_v2,
    generate_library_docs_url_v3,
    generate_library_docs_url_v4,
    generate_library_docs_url_bind_v1,
    generate_library_docs_url_bind_v2,
    generate_library_docs_url_math_v1,
    generate_library_docs_url_utility_v1,
    generate_library_docs_url_utility_v2,
    generate_library_docs_url_utility_v3,
    generate_library_docs_url_circular_buffer,
    generate_library_docs_url_core,
    generate_library_docs_url_double_nested_library_html,
    generate_library_docs_url_double_nested_library_htm,
    generate_library_docs_url_numeric,
    generate_library_docs_url_string_ref,
    generate_library_docs_url_string_view,
)


def test_decode_content():
    byte_content = b"This is a test content"
    str_content = "This is a test content"
    decoded_byte_content = decode_content(byte_content)
    decoded_str_content = decode_content(str_content)
    assert decoded_byte_content == str_content
    assert decoded_str_content == str_content


def test_generate_fake_email():
    sample = "Tester de Testerson"
    expected = "tester_de_testerson"
    result = generate_fake_email(sample)
    assert expected in result
    assert "@example.com" in result


def test_generate_library_docs_url():
    expected = "/doc/libs/boost_1_84_0/libs/detail/doc/html/index.html"
    assert generate_library_docs_url("boost_1_84_0", "detail") == expected


def test_generate_library_docs_url_v2():
    expected = "/doc/libs/1_73_0/libs/io/doc/html/io.html"
    assert generate_library_docs_url_v2("boost_1_73_0", "io") == expected


def test_generate_library_docs_url_v3():
    expected = "/doc/libs/boost_1_72_0/libs/io/doc/index.html"
    assert generate_library_docs_url_v3("boost_1_72_0", "io") == expected


def test_generate_library_docs_url_v4():
    expected = "/doc/libs/boost_1_32_0/doc/html/any.html"
    assert generate_library_docs_url_v4("boost_1_32_0", "any") == expected


def test_generate_library_docs_url_bind_v1():
    expected = "/doc/libs/boost_1_60_0/libs/bind/doc/html/mem_fn.html"
    assert generate_library_docs_url_bind_v1("boost_1_60_0", "mem_fn") == expected


def test_generate_library_docs_url_bind_v2():
    expected = "/doc/libs/boost_1_49_0/libs/bind/mem_fn.html"
    assert generate_library_docs_url_bind_v2("boost_1_49_0", "mem_fn") == expected


def test_generate_library_docs_url_math_v1():
    expected = "/doc/libs/boost_1_60_0/libs/math/doc/html/gcd_lcm.html"
    assert generate_library_docs_url_math_v1("boost_1_60_0", "gcd_lcm") == expected


def test_generate_library_docs_url_utility_v1():
    expected = "/doc/libs/boost_1_60_0/libs/utility/call_traits.htm"
    assert (
        generate_library_docs_url_utility_v1("boost_1_60_0", "call_traits") == expected
    )


def test_generate_library_docs_url_utility_v2():
    expected = "/doc/libs/boost_1_60_0/libs/utility/identity_type/doc/html/index.html"
    assert (
        generate_library_docs_url_utility_v2("boost_1_60_0", "identity_type")
        == expected
    )


def test_generate_library_docs_url_utility_v3():
    expected = "/doc/libs/boost_1_60_0/libs/utility/in_place_factories.html"
    assert (
        generate_library_docs_url_utility_v3("boost_1_60_0", "in_place_factories")
        == expected
    )


def test_generate_library_docs_url_circular_buffer():
    expected = "/doc/libs/boost_1_54_0/libs/circular_buffer/doc/circular_buffer.html"
    assert (
        generate_library_docs_url_circular_buffer("boost_1_54_0", "circular_buffer")
        == expected
    )


def test_generate_library_docs_url_core():
    assert generate_library_docs_url_core("boost_1_60_0", "enable_if")


def test_generate_library_docs_url_double_nested_library_html():
    expected = "/doc/libs/boost_1_60_0/libs/dynamic_bitset/dynamic_bitset.html"
    assert (
        generate_library_docs_url_double_nested_library_html(
            "boost_1_60_0", "dynamic_bitset"
        )
        == expected
    )


def test_generate_library_docs_url_double_nested_library_htm():
    expected = "/doc/libs/boost_1_60_0/libs/dynamic_bitset/dynamic_bitset.htm"
    assert (
        generate_library_docs_url_double_nested_library_htm(
            "boost_1_60_0", "dynamic_bitset"
        )
        == expected
    )


def test_generate_library_docs_url_numeric():
    expected = "/doc/libs/boost_1_60_0/libs/numeric/interval/doc/interval.htm"
    assert generate_library_docs_url_numeric("boost_1_60_0", "interval") == expected


def test_generate_library_docs_ur_string_ref():
    expected = "/doc/libs/boost_1_72_0/libs/utility/doc/html/string_ref.html"
    assert (
        generate_library_docs_url_string_ref("boost_1_72_0", "string_ref") == expected
    )


def test_generate_library_docs_url_string_view():
    expected = "/doc/libs/boost_1_72_0/libs/utility/doc/html/utility/utilities/string_view.html"  # noqa
    assert (
        generate_library_docs_url_string_view("boost_1_72_0", "string_view") == expected
    )


@pytest.mark.parametrize(
    "version, min_version, max_version, expected",
    [
        # Case: No version restrictions
        ("boost-1.84.0", None, None, True),
        # Case: Version meets minimum version requirement
        ("boost-1.84.0", "boost-1.83.0", None, True),
        # Case: Version does not meet minimum version requirement
        ("boost-1.82.0", "boost-1.83.0", None, False),
        # Case: Version meets maximum version requirement
        ("boost-1.84.0", None, "boost-1.85.0", True),
        # Case: Version does not meet maximum version requirement
        ("boost-1.86.0", None, "boost-1.85.0", False),
        # Case: Version is between min and max version
        ("boost-1.84.0", "boost-1.83.0", "boost-1.85.0", True),
        # Case: Version is exactly min version
        ("boost-1.83.0", "boost-1.83.0", "boost-1.85.0", True),
        # Case: Version is exactly max version
        ("boost-1.85.0", "boost-1.83.0", "boost-1.85.0", True),
        # Case: Version is below min version
        ("boost-1.82.0", "boost-1.83.0", "boost-1.85.0", False),
        # Case: Version is above max version
        ("boost-1.86.0", "boost-1.83.0", "boost-1.85.0", False),
    ],
)
def test_version_within_range(version, min_version, max_version, expected):
    assert version_within_range(version, min_version, max_version) == expected


def test_get_first_last_day_last_month():
    first_day, last_day = get_first_last_day_last_month()

    # Assert that the first day is indeed the first day of the month
    assert first_day.day == 1

    # Assert that the last day is the last day of the month
    assert (last_day + relativedelta(days=1)).day == 1

    # Assert that both dates are less than today's date
    assert first_day < datetime.now()
    assert last_day < datetime.now()

    # Assert that both dates belong to the same month and year
    assert first_day.month == last_day.month
    assert first_day.year == last_day.year


def test_parse_date_iso():
    expected = datetime.now()
    result = parse_date(expected.isoformat())
    assert expected == result


def test_parse_date_str():
    expected = datetime.now()
    input_date = f"{expected.month}-{expected.day}-{expected.year}"
    result = parse_date(input_date)
    assert expected.date() == result.date()


def test_parse_date_str_none():
    expected = None
    result = parse_date("")
    assert expected == result


def test_write_content_to_tempfile():
    content = b"This is a test content"
    temp_file = write_content_to_tempfile(content)
    assert os.path.exists(temp_file.name)
    with open(temp_file.name, "rb") as f:
        file_content = f.read()
    assert file_content == content
    os.remove(temp_file.name)


def test_conditional_batched():
    # test basic functionality: batch consecutive items that pass condition
    items = [1, 2, 4, 3, 6, 8, 5, 10, 12, 7]
    # even numbers should be batched
    result = list(conditional_batched(items, 2, lambda x: x % 2 == 0))

    # consecutive even numbers get batched, odd numbers are individual, order preserved
    assert result == [(1,), (2, 4), (3,), (6, 8), (5,), (10, 12), (7,)]


def test_conditional_batched_all_pass():
    # test when all items pass the condition
    items = [2, 4, 6, 8, 10]
    result = list(conditional_batched(items, 2, lambda x: x % 2 == 0))

    assert result == [(2, 4), (6, 8), (10,)]


def test_conditional_batched_all_fail():
    # test when all items fail the condition
    items = [1, 3, 5, 7, 9]
    result = list(conditional_batched(items, 2, lambda x: x % 2 == 0))

    assert result == [(1,), (3,), (5,), (7,), (9,)]


def test_conditional_batched_strict_mode():
    # test strict mode with incomplete batch
    items = [2, 4, 6]
    with pytest.raises(ValueError, match="conditional_batched\\(\\): incomplete batch"):
        list(conditional_batched(items, 2, lambda x: x % 2 == 0, strict=True))


def test_conditional_batched_strict_mode_complete():
    # test strict mode with complete batches
    items = [2, 4, 6, 8]
    result = list(conditional_batched(items, 2, lambda x: x % 2 == 0, strict=True))

    assert result == [(2, 4), (6, 8)]


def test_conditional_batched_invalid_n():
    # test invalid batch size
    items = [1, 2, 3]

    with pytest.raises(ValueError, match="n must be at least one"):
        list(conditional_batched(items, 0, lambda x: True))


@pytest.mark.parametrize(
    "html, base_uri, expected",
    [
        # Test basic base tag replacement
        (
            '<html><head><base href="/old/path/"></head><body>content</body></html>',
            "/new/path/",
            '<html><head><base href="/new/path/"></head><body>content</body></html>',
        ),
        # Test with different base tag format (no trailing slash)
        (
            '<base href="https://example.com/docs">',
            "https://newsite.com/documentation",
            '<base href="https://newsite.com/documentation">',
        ),
        # Test multiple base tags (should replace all occurrences)
        (
            '<base href="/old1/"><base href="/old2/">',
            "/new/",
            '<base href="/new/"><base href="/new/">',
        ),
        # Test with empty base URI
        (
            '<base href="/docs/">',
            "",
            '<base href="">',
        ),
        # Test with complex HTML structure
        (
            """<!DOCTYPE html>
                <html>
                <head>
                    <meta charset="utf-8">
                    <base href="/doc/libs/1_84_0/">
                    <title>Test</title>
                </head>
                <body>content</body>
                </html>""",
            "/doc/libs/latest/",
            """<!DOCTYPE html>
                <html>
                <head>
                    <meta charset="utf-8">
                    <base href="/doc/libs/latest/">
                    <title>Test</title>
                </head>
                <body>content</body>
                </html>""",
        ),
    ],
)
def test_update_base_tag(html, base_uri, expected):
    """Test update_base_tag replaces base tag href correctly."""
    result = update_base_tag(html, base_uri)
    assert result == expected


def test_update_base_tag_no_base_tag():
    """Test update_base_tag when there is no base tag in the HTML."""
    html = "<html><head><title>Test</title></head><body>content</body></html>"
    base_uri = "/new/path/"
    result = update_base_tag(html, base_uri)
    # Should return the original HTML unchanged since there's no base tag to replace
    assert result == html


@pytest.mark.parametrize(
    "version_slug, published_format, expected_prefix, should_have_timestamp",
    [
        # Published format (no timestamp)
        ("boost-1-84-0", True, "release-report-boost-1-84-0.pdf", False),
        ("boost-1-85-0", True, "release-report-boost-1-85-0.pdf", False),
        # Draft format (with timestamp)
        ("boost-1-84-0", False, "release-report-boost-1-84-0-", True),
        ("boost-1-85-0", False, "release-report-boost-1-85-0-", True),
    ],
)
def test_generate_release_report_filename(
    version_slug, published_format, expected_prefix, should_have_timestamp
):
    """Test generate_release_report_filename generates correct filenames."""
    result = generate_release_report_filename(version_slug, published_format)
    assert result.startswith(expected_prefix)
    assert result.endswith(".pdf")

    if should_have_timestamp:
        # timestamp should be in ISO format (contains 'T' and timezone info)
        assert "T" in result
        # should have the pattern: release-report-{slug}-{timestamp}.pdf
        assert len(result.split("-")) >= 4  # release, report, slug, timestamp
    else:
        # published format should not have a timestamp
        assert "T" not in result
        # should be release-report-{slug}.pdf
        assert result == expected_prefix


def test_generate_release_report_filename_timestamp_format():
    """Test that the timestamp in the filename is a valid ISO format."""
    version_slug = "boost-1-84-0"
    result = generate_release_report_filename(version_slug, published_format=False)

    # extract the timestamp portion (between last dash and .pdf)
    # format: release-report-boost-1-84-0-{timestamp}.pdf
    timestamp_part = result.replace("release-report-boost-1-84-0-", "").replace(
        ".pdf", ""
    )
    # parse it as an ISO format datetime to ensure it's valid
    try:
        datetime.fromisoformat(timestamp_part)
    except ValueError:
        pytest.fail(f"Timestamp '{timestamp_part}' is not a valid ISO format")


def test_modernize_boost_slug():
    """Test that the modernizer turns an old style slug into the correct new style slug"""
    old_slug = "1_81_0"
    new_slug = "boost-1-81-0"
    assert new_slug == modernize_boost_slug(old_slug)


@pytest.mark.django_db
class TestPreferBoostProfileLinks:
    """`CommitAuthor.user` is only filled in by an email match, so a contributor
    who commits under a different address keeps a GitHub link despite having an
    account. GitHub username is the second signal for the same identity.
    """

    def author_dict(self, github_username):
        return {
            "name": "Jane Doe",
            "profile_url": f"https://github.com/{github_username}",
            "role": "Contributor",
            "avatar_url": "",
            "badge": None,
            "bio": None,
        }

    def test_repoints_github_link_at_a_claimed_profile(self):
        user = baker.make(
            "users.User", display_name="Jane Doe", image=None, github_username="janedoe"
        )
        rows = [self.author_dict("janedoe")]
        prefer_boost_profile_links(rows)
        assert rows[0]["profile_url"] == user.get_absolute_url()

    def test_matches_github_username_case_insensitively(self):
        user = baker.make(
            "users.User", display_name="Jane Doe", image=None, github_username="JaneDoe"
        )
        rows = [self.author_dict("janedoe")]
        prefer_boost_profile_links(rows)
        assert rows[0]["profile_url"] == user.get_absolute_url()

    def test_leaves_an_unclaimed_stub_on_github(self):
        baker.make(
            "users.User",
            display_name="Beman Dawes",
            image=None,
            claimed=False,
            github_username="Beman",
        )
        rows = [self.author_dict("Beman")]
        prefer_boost_profile_links(rows)
        assert rows[0]["profile_url"] == "https://github.com/Beman"

    def test_leaves_a_deactivated_account_on_github(self):
        baker.make(
            "users.User",
            display_name="Jane Doe",
            image=None,
            is_active=False,
            github_username="janedoe",
        )
        rows = [self.author_dict("janedoe")]
        prefer_boost_profile_links(rows)
        assert rows[0]["profile_url"] == "https://github.com/janedoe"

    def test_leaves_rows_with_no_matching_account_alone(self):
        rows = [self.author_dict("nobody"), {"name": "X", "profile_url": None}]
        prefer_boost_profile_links(rows)
        assert rows[0]["profile_url"] == "https://github.com/nobody"
        assert rows[1]["profile_url"] is None

    def test_resolves_the_whole_list_in_one_query(self, django_assert_num_queries):
        for i in range(3):
            baker.make(
                "users.User",
                display_name=f"User {i}",
                image=None,
                github_username=f"user{i}",
            )
        rows = [self.author_dict(f"user{i}") for i in range(3)]
        # One for the users, one for their prefetched routing keys, one for
        # their prefetched badges. Three rows and a fixed count: drop any of
        # the prefetches and this grows with the list rather than staying put.
        with django_assert_num_queries(3):
            prefer_boost_profile_links(rows)
        assert all(r["profile_url"].startswith("/users/") for r in rows)


@pytest.mark.django_db
class TestBuildLibraryIntroContextQueries:
    """Every author row links a profile, which reads that user's routing keys.
    Those are prefetched, so the card must not cost a query per author.
    """

    def routing_key_queries(self, queries):
        return [
            q["sql"]
            for q in queries.captured_queries
            if "routingkey" in q["sql"].lower()
        ]

    def test_authors_and_maintainers_share_one_routing_key_query(self, library_version):
        library_version.authors.add(
            *baker.make("users.User", image=None, _quantity=3),
        )
        library_version.maintainers.add(
            *baker.make("users.User", image=None, _quantity=2),
        )

        with CaptureQueriesContext(connection) as queries:
            context = build_library_intro_context(library_version)

        assert len(context["authors"]) == 5
        # One for the authors' keys, one for the maintainers'. Not one per row.
        assert len(self.routing_key_queries(queries)) == 2

    def test_query_count_does_not_grow_with_more_authors(self, library_version):
        library_version.authors.add(
            *baker.make("users.User", image=None, _quantity=2),
        )
        with CaptureQueriesContext(connection) as few:
            build_library_intro_context(library_version)

        library_version.authors.add(
            *baker.make("users.User", image=None, _quantity=6),
        )
        with CaptureQueriesContext(connection) as many:
            context = build_library_intro_context(library_version)

        assert len(context["authors"]) == 8
        assert len(self.routing_key_queries(many)) == len(
            self.routing_key_queries(few)
        ), "adding authors must not add routing-key queries"

    def test_claimed_contributors_share_one_routing_key_query(self, library_version):
        """Top contributors fill the remaining slots; a claimed one links to its
        Boost profile, so its user and keys are preloaded too."""
        for i in range(3):
            user = baker.make(
                "users.User", display_name=f"User {i}", image=None, claimed=True
            )
            author = baker.make("libraries.CommitAuthor", name=f"User {i}", user=user)
            baker.make(
                "libraries.Commit", author=author, library_version=library_version
            )

        with CaptureQueriesContext(connection) as queries:
            context = build_library_intro_context(
                library_version, max_authors=5, include_contributors=True
            )

        assert len(context["authors"]) == 3
        assert all(a["profile_url"].startswith("/users/") for a in context["authors"])
        assert len(self.routing_key_queries(queries)) == 1


# hero_art_custom_properties

HERO_MOBILE = "--hero-bg-library-mobile"


def test_hero_art_custom_properties_empty_entry_sets_nothing():
    """Art that tunes nothing renders the shared rules untouched."""
    assert hero_art_custom_properties({}) == {}
    assert hero_art_custom_properties({"illustration": "a.webp"}) == {}


def test_hero_art_custom_properties_scrim_only():
    """A scrim entry emits the plateau and nothing else, coerced to 2dp."""
    props = hero_art_custom_properties({"scrim": {"near": 0.46, "mid": 0.44}})
    assert props == {"--scrim-near": "0.46", "--scrim-mid": "0.44"}


def test_hero_art_custom_properties_partial_scrim():
    """Half a scrim emits half the properties; the other keeps its default."""
    assert hero_art_custom_properties({"scrim": {"near": 0.4}}) == {
        "--scrim-near": "0.40"
    }


def test_hero_art_custom_properties_mobile_background():
    """Every mobile slot maps to its own property, with percent units added."""
    props = hero_art_custom_properties(
        {
            "mobile_background": {
                "size": "auto 96%",
                "position": {"x": "80%", "y": "bottom"},
                "sky": {"top": "#8dd3fa", "mid": "#a9dcf5", "bottom": "#bfe3f2"},
                "fade": {"hold": 2, "clear": 24},
            }
        }
    )
    assert props == {
        f"{HERO_MOBILE}-size": "auto 96%",
        f"{HERO_MOBILE}-position-x": "80%",
        f"{HERO_MOBILE}-position-y": "bottom",
        f"{HERO_MOBILE}-sky-top": "#8dd3fa",
        f"{HERO_MOBILE}-sky-mid": "#a9dcf5",
        f"{HERO_MOBILE}-sky-bottom": "#bfe3f2",
        f"{HERO_MOBILE}-fade-hold": "2%",
        f"{HERO_MOBILE}-fade-clear": "24%",
    }


@pytest.mark.parametrize(
    "entry",
    [
        # Anything that would close the declaration and start another one.
        {"mobile_background": {"size": "auto 96%; background: url(x)"}},
        {"mobile_background": {"position": {"x": '80%" onload=alert(1)'}}},
        # Functions and keywords the grammar does not allow.
        {"mobile_background": {"size": "url(x)"}},
        {"mobile_background": {"size": "expression(1)"}},
        # Colours have to be hex; named colours and rgb() are rejected.
        {"mobile_background": {"sky": {"top": "red"}}},
        {"mobile_background": {"sky": {"top": "rgb(1, 2, 3)"}}},
        {"mobile_background": {"sky": {"top": "#8dd3f"}}},
        # Valid words in the wrong property or on the wrong axis.
        {"mobile_background": {"size": "center"}},
        {"mobile_background": {"size": "-10%"}},
        {"mobile_background": {"size": "cover cover"}},
        {"mobile_background": {"position": {"x": "cover"}}},
        {"mobile_background": {"position": {"x": "top"}}},
        {"mobile_background": {"position": {"y": "left"}}},
        # Scrim alphas outside 0-1, or not a number at all.
        {"scrim": {"near": -0.1}},
        {"scrim": {"mid": 1.5}},
        {"scrim": {"near": float("nan")}},
        {"scrim": {"near": float("inf")}},
        # full_height is a flag, not a length that could reach the style.
        {"figure": {"full_height": "0px; color: red"}},
        {"figure": {"full_height": 1}},
    ],
)
def test_hero_art_custom_properties_rejects_bad_values(entry):
    """A bad entry fails here rather than reaching the style attribute."""
    with pytest.raises(ValueError):
        hero_art_custom_properties(entry)


def test_hero_art_custom_properties_property_names_are_closed():
    """Names come from this module, never from the data, so an entry cannot
    invent a property. Unknown keys are ignored rather than passed through."""
    props = hero_art_custom_properties(
        {"mobile_background": {"size": "cover", "--evil": "1", "opacity": "0"}}
    )
    assert set(props) == {f"{HERO_MOBILE}-size"}


def test_every_shipped_hero_art_entry_is_valid():
    """Walk LIBRARY_HERO_ART itself, so a typo fails CI rather than a 500 in
    production."""
    from libraries.constants import LIBRARY_HERO_ART

    for slug, art in LIBRARY_HERO_ART.items():
        props = hero_art_custom_properties(art)
        assert all(k.startswith("--") for k in props), slug
        # Art is all-or-nothing: a background with no illustration would add the
        # composite class and leave nothing to composite over it.
        if art.get("background"):
            assert art.get("illustration"), slug


def test_hero_art_custom_properties_full_height():
    """full_height drops the header inset; False or absent keeps it."""
    assert hero_art_custom_properties({"figure": {"full_height": True}}) == {
        "--hero-fg-library-top": "0px"
    }
    assert hero_art_custom_properties({"figure": {"full_height": False}}) == {}


def test_get_contributor_issue_counts(library):
    from django.core.cache import cache

    cache.delete("contributor_issue_counts")
    other = baker.make("libraries.Library")
    labeled = {"labels": [{"name": "Help Wanted"}, {"name": "bug"}]}
    baker.make("libraries.Issue", library=library, is_open=True, data=labeled)
    baker.make(
        "libraries.Issue",
        library=library,
        is_open=True,
        data={"labels": [{"name": "good first issue"}]},
    )
    # closed, unlabeled and look-alike labels don't count
    baker.make("libraries.Issue", library=library, is_open=False, data=labeled)
    baker.make(
        "libraries.Issue",
        library=other,
        is_open=True,
        data={"labels": [{"name": "bug"}]},
    )
    baker.make(
        "libraries.Issue",
        library=other,
        is_open=True,
        data={"labels": [{"name": "no help wanted"}]},
    )

    assert get_contributor_issue_counts() == {library.id: 2}
    cache.delete("contributor_issue_counts")


def test_get_tools_sorted_and_version_specific(version):
    tools = get_tools(version=version)
    names = [tool["name"] for tool in tools]
    assert names == sorted(names, key=str.lower)

    by_name = {tool["name"]: tool for tool in tools}
    slug = version.stripped_boost_url_slug
    assert by_name["AutoIndex"]["url"] == (
        f"/doc/libs/{slug}/tools/auto_index/doc/html/index.html"
    )
    assert by_name["BoostDep"]["url"] == (
        f"/doc/libs/{slug}/tools/boostdep/doc/html/index.html"
    )
    assert by_name["Boost.Build"]["url"] == (
        f"/doc/libs/{slug}/tools/build/doc/html/index.html"
    )
    assert by_name["QuickBook"]["url"] == f"/doc/libs/{slug}/doc/html/quickbook.html"
    assert (
        by_name["Regression"]["url"]
        == "/doc/contributor-guide/testing/regression-tests.html"
    )
    assert by_name["boostlook"]["url"] == "https://github.com/boostorg/boostlook"
    assert by_name["boostlook"]["is_external"] is True
    assert by_name["QuickBook"]["is_external"] is False


def test_get_tools_preserves_latest_slug(version):
    tools = get_tools(version=version, version_slug="latest")
    by_name = {tool["name"]: tool for tool in tools}
    assert by_name["QuickBook"]["url"] == "/doc/libs/latest/doc/html/quickbook.html"
    assert (
        by_name["AutoIndex"]["url"]
        == "/doc/libs/latest/tools/auto_index/doc/html/index.html"
    )


def test_get_tools_without_version():
    tools = get_tools()
    by_name = {tool["name"]: tool for tool in tools}
    assert by_name["QuickBook"]["url"] == ""
    assert (
        by_name["Regression"]["url"]
        == "/doc/contributor-guide/testing/regression-tests.html"
    )
    assert by_name["boostlook"]["url"] == "https://github.com/boostorg/boostlook"
