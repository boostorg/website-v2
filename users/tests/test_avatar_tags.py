import pytest

from users.templatetags.avatar_tags import (
    avatar_src,
    collective_author_label,
    is_collective_author,
)


@pytest.mark.parametrize(
    "value,expected",
    [
        ("Various Authors", True),
        ("Various", True),
        ("various authors", True),
        ("  Various Authors", True),
        ("John Various", False),
        ("Variant", False),
        ("", False),
        (None, False),
        (123, False),
    ],
)
def test_is_collective_author(value, expected):
    assert is_collective_author(value) is expected


@pytest.mark.parametrize(
    "value,expected",
    [
        ("Various", "Various Authors"),
        ("various", "Various Authors"),
        ("Various Authors", "Various Authors"),
        ("Jane Doe", "Jane Doe"),
    ],
)
def test_collective_author_label(value, expected):
    assert collective_author_label(value) == expected


@pytest.mark.parametrize(
    "url,size,expected",
    [
        (
            "https://avatars.githubusercontent.com/u/1381823?v=4",
            "xl",
            "https://avatars.githubusercontent.com/u/1381823?v=4&s=96",
        ),
        (
            "https://avatars.githubusercontent.com/u/1503976",
            "md",
            "https://avatars.githubusercontent.com/u/1503976?s=80",
        ),
        (
            "https://avatars.githubusercontent.com/u/1?v=4&s=460",
            "xxxl",
            "https://avatars.githubusercontent.com/u/1?v=4&s=224",
        ),
        (
            "https://avatars.githubusercontent.com/u/1?v=4",
            "bogus",
            "https://avatars.githubusercontent.com/u/1?v=4&s=96",
        ),
        (
            "https://example.com/media/avatar.png",
            "xl",
            "https://example.com/media/avatar.png",
        ),
        ("/static/img/avatar.png", "md", "/static/img/avatar.png"),
        ("", "md", ""),
        (None, "md", None),
    ],
)
def test_avatar_src(url, size, expected):
    assert avatar_src(url, size) == expected
