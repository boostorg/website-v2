import re
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit

from django import template
from django.template.loader import render_to_string

register = template.Library()

_COLLECTIVE_AUTHOR_RE = re.compile(r"^\s*various\b", re.IGNORECASE)
COLLECTIVE_AUTHOR_LABEL = "Various Authors"


@register.filter
def is_collective_author(value):
    """True when `value` is a collective author label (e.g. "Various Authors")."""
    return isinstance(value, str) and bool(_COLLECTIVE_AUTHOR_RE.match(value))


@register.filter
def collective_author_label(value):
    """Canonical display label for a collective author, else `value` unchanged."""
    return COLLECTIVE_AUTHOR_LABEL if is_collective_author(value) else value


# CSS sizes of the v3 avatar modifiers (static/css/v3/avatar.css).
_AVATAR_CSS_PX = {"sm": 32, "md": 40, "lg": 44, "xl": 48, "xxxl": 112}


@register.filter
def avatar_src(url, size="md"):
    """Request GitHub avatars at 2x their rendered size.

    Without `s`, GitHub serves the full upload, often 400px or more and
    hundreds of KB, for a 40px circle. Other URLs pass through unchanged.
    """
    if not url:
        return url
    parts = urlsplit(str(url))
    if parts.hostname != "avatars.githubusercontent.com":
        return url
    query = dict(parse_qsl(parts.query))
    query["s"] = str(_AVATAR_CSS_PX.get(size, _AVATAR_CSS_PX["xl"]) * 2)
    return parts._replace(query=urlencode(query)).geturl()


@register.filter(is_safe=True)
def avatar_initials(value):
    """
    Return 1–2 letter initials from a name.
    """
    if not isinstance(value, str):
        return "?"

    name = value.strip()
    if not name:
        return "?"

    parts = name.split(None, 2)
    first = parts[0]

    if not first:
        return "?"

    first_initial = first[0].upper()

    if len(parts) > 1 and parts[1]:
        return first_initial + parts[1][0].upper()

    return first_initial


@register.simple_tag()
def base_avatar(
    name,
    image_url,
    href,
    is_link=True,
    alt=None,
    title=None,
    image_size=None,
    icon_size=None,
    contributor_label=None,
    avatar_type: None | Literal["wide"] = None,
):
    context = {
        "av_name": name,
        "av_href": href,
        "av_is_link": is_link,
        "av_image_url": image_url,
        "av_size": image_size,
        "av_icon_size": icon_size,
        "av_title": title,
        "av_alt": alt,
        "av_contributor_label": contributor_label,
        "av_avatar_type": avatar_type,
    }
    return render_to_string("partials/avatar.html", context)


@register.simple_tag()
def avatar(
    user=None,
    commitauthor=None,
    is_link=True,
    alt=None,
    title=None,
    image_size=None,
    icon_size=None,
    contributor_label=None,
    avatar_type=None,
    use_user_hq_image=False,
):
    def get_commit_author_attribute(commitauthor, attribute):
        if isinstance(commitauthor, dict):
            return commitauthor.get(attribute)
        try:
            return getattr(commitauthor, attribute, None)
        except AttributeError:
            return None

    kwargs = {
        "is_link": is_link,
        "alt": alt,
        "title": title,
        "image_size": image_size,
        "icon_size": icon_size,
        "contributor_label": contributor_label,
        "avatar_type": avatar_type,
    }

    if user and commitauthor:
        std_image = user.get_thumbnail_url() or get_commit_author_attribute(
            commitauthor, "avatar_url"
        )
        hq_image = user.get_hq_image_url()
        use_hq_image = use_user_hq_image and hq_image
        href = user.github_profile_url or get_commit_author_attribute(
            commitauthor, "github_profile_url"
        )
        return base_avatar(
            commitauthor.display_name,
            hq_image if use_hq_image else std_image,
            href,
            **kwargs,
        )
    elif user:
        std_image = user.get_thumbnail_url()
        hq_image = user.get_hq_image_url()
        use_hq_image = use_user_hq_image and hq_image
        return base_avatar(
            user.display_name,
            hq_image if use_hq_image else std_image,
            user.github_profile_url,
            **kwargs,
        )
    elif commitauthor:
        display_name = get_commit_author_attribute(commitauthor, "display_name")
        avatar_url = get_commit_author_attribute(commitauthor, "avatar_url")
        github_profile_url = get_commit_author_attribute(
            commitauthor, "github_profile_url"
        )
        return base_avatar(
            display_name,
            avatar_url,
            github_profile_url,
            **kwargs,
        )
    raise ValueError("Must provide user or commitauthor.")
