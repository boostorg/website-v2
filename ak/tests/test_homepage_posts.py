import pytest
from datetime import timedelta, datetime
from django.db import connection
from django.test.utils import CaptureQueriesContext
from model_bakery import baker

from ak.homepage import build_community_posts

pytestmark = pytest.mark.django_db


def routing_key_queries(queries):
    return [
        query["sql"]
        for query in queries.captured_queries
        if "users_userprofileroutingkey" in query["sql"]
    ]


def test_community_posts_fetch_routing_keys_in_one_query(make_post_page):
    """Each card links its author's profile, which reads that author's routing
    keys. Those are prefetched, so more posts must not mean more queries.

    The ranked feed reads the Wagtail post tree, so the cards are built from
    `PostPage.owner` rather than from legacy entries.
    """
    for i in range(3):
        make_post_page(
            title=f"Post {i}",
            owner=baker.make("users.User", display_name=f"User {i}", image=None),
        )

    with CaptureQueriesContext(connection) as queries:
        posts = build_community_posts(limit=3)

    assert len(posts) == 3
    assert all(post["author"]["profile_url"] for post in posts)
    assert len(routing_key_queries(queries)) == 1


def test_community_posts_put_the_newest_post_first(make_post_page):
    for i in range(5):
        make_post_page(
            title=f"Popular {i}",
            page_views=10_000,
            first_published_at=datetime.now() - timedelta(hours=i + 1),
        )
    make_post_page(title="Newest")

    titles = [post["title"] for post in build_community_posts()]

    assert titles[0] == "Newest"
    assert len(titles) == len(set(titles)) == 5


def test_community_posts_without_live_posts(make_post_page):
    make_post_page(title="Draft", live=False)

    assert build_community_posts() == []
