from datetime import timedelta, datetime
from pages.models import PostPage


def test_ranked_includes_new_post_with_no_views(make_post_page):
    for i in range(5):
        make_post_page(
            title=f"Older {i}",
            page_views=100,
            first_published_at=datetime.now() - timedelta(days=i + 1),
        )
    fresh = make_post_page(title="Fresh")

    assert fresh in PostPage.objects.ranked().live()[:5]
