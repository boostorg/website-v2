from .constants_utils import (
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
    generate_library_docs_url_algorithm,
    generate_library_docs_url_numeric,
    generate_library_docs_url_numeric_2,
    generate_library_docs_url_string_ref,
    generate_library_docs_url_string_view,
    generate_library_docs_url_throwexception,
    generate_library_docs_url_utility_anchor,
)

# Mapping for exceptions to loading URLs for older docs.
# key: Taken from Library.slug
# value: List of dictionaries with instructions for how to format docs URLs for
# those library-versions
#   - generator: function to use to generate the URL. Required.
#   - min_version: The earliest version that should use that generator. Optional.
#   - max_version: The most recent version that should use that generator. Optional.
#   - alternate_slug: If a slug other than the one in the db should be used to generate
#     the URL
LIBRARY_DOCS_EXCEPTIONS = {
    "any": [
        {
            "generator": generate_library_docs_url_v4,
            "min_version": "boost_1_29_0",
            "max_version": "boost_1_33_0",
        }
    ],
    "call-traits": [
        {
            "generator": generate_library_docs_url_utility_v1,
            "max_version": "boost_1_60_0",
        }
    ],
    "circular-buffer": [
        {
            "generator": generate_library_docs_url_v4,
            "max_version": "boost_1_60_0",
            "min_version": "boost_1_55_0",
        },
        {
            "generator": generate_library_docs_url_circular_buffer,
            "max_version": "boost_1_54_0",
        },
    ],
    "compressed-pair": [
        {
            "generator": generate_library_docs_url_utility_v1,
            "max_version": "boost_1_60_0",
        }
    ],
    "date-time": [
        {
            "generator": generate_library_docs_url_v4,
            "max_version": "boost_1_60_0",
        }
    ],
    "detail": [
        {
            "generator": generate_library_docs_url,
            "min_version": "boost_1_61_0",
        },
    ],
    "dynamic-bitset": [
        {
            "generator": generate_library_docs_url_double_nested_library_html,
            "max_version": "boost_1_60_0",
        }
    ],
    "enable-if": [
        {"generator": generate_library_docs_url_core, "max_version": "boost_1_60_0"}
    ],
    "function-types": [
        {"generator": generate_library_docs_url, "max_version": "boost_1_60_0"}
    ],
    "functionalhash": [
        {
            "generator": generate_library_docs_url_v4,
            "max_version": "boost_1_66_0",
            "alternate_slug": "hash",
        }
    ],
    "functionaloverloaded-function": [
        {
            "generator": generate_library_docs_url,
            "max_version": "boost_1_60_0",
            "alternate_slug": "functional/overloaded_function",
        }
    ],
    "graphparallel": [
        {
            "generator": generate_library_docs_url,
            "max_version": "boost_1_62_0",
            "min_version": "boost_1_40",
            "alternate_slug": "graph_parallel",
        },
    ],
    "identity-type": [
        {
            "generator": generate_library_docs_url_utility_v2,
            "max_version": "boost_1_60_0",
        }
    ],
    "in-place-factory-typed-in-place-factory": [
        {
            "generator": generate_library_docs_url_utility_v3,
            "max_version": "boost_1_60_0",
            "alternate_slug": "in_place_factories",
        }
    ],
    "interprocess": [
        {"generator": generate_library_docs_url_v4, "max_version": "boost_1_47_0"}
    ],
    "interval": [
        {"generator": generate_library_docs_url_numeric, "max_version": "boost_1_47_0"}
    ],
    "intrusive": [
        {"generator": generate_library_docs_url_v4, "max_version": "boost_1_47_0"}
    ],
    "io": [
        {"generator": generate_library_docs_url_v2, "min_version": "boost_1_73_0"},
        {
            "generator": generate_library_docs_url_v3,
            "max_version": "boost_1_72_0",
        },
    ],
    "iterator": [
        {"generator": generate_library_docs_url_v3, "max_version": "boost_1_60_0"},
    ],
    "lexical-cast": [
        {
            "generator": generate_library_docs_url_v4,
            "max_version": "boost_1_60_0",
            "alternate_slug": "boost_lexical_cast",
        }
    ],
    "local-function": [
        {"generator": generate_library_docs_url, "max_version": "boost_1_60_0"}
    ],
    "math-common-factor": [
        {
            "generator": generate_library_docs_url_math_v1,
            "max_version": "boost_1_60_0",
            "alternate_slug": "gcd_lcm",
        }
    ],
    "math-octonion": [
        {
            "generator": generate_library_docs_url_math_v1,
            "max_version": "boost_1_60_0",
            "alternate_slug": "octonions",
        }
    ],
    "math-quaternion": [
        {
            "generator": generate_library_docs_url_math_v1,
            "max_version": "boost_1_60_0",
            "alternate_slug": "quaternions",
        }
    ],
    "mathspecial-functions": [
        {
            "generator": generate_library_docs_url_math_v1,
            "max_version": "boost_1_60_0",
            "alternate_slug": "special",
        }
    ],
    "member-function": [
        {
            "generator": generate_library_docs_url_bind_v1,
            "max_version": "boost_1_60_0",
            "min_version": "boost_1_59_0",
            "alternate_slug": "mem_fn",
        },
        {
            "generator": generate_library_docs_url_bind_v2,
            "max_version": "boost_1_57_0",
            "alternate_slug": "mem_fn",
        },
    ],
    "min-max": [
        {
            "generator": generate_library_docs_url_algorithm,
            "max_version": "boost_1_60_0",
            "alternate_slug": "minmax",
        }
    ],
    "multi-array": [
        {"generator": generate_library_docs_url_v3, "max_version": "boost_1_60_0"},
    ],
    "multi-index": [
        {"generator": generate_library_docs_url_v3, "max_version": "boost_1_60_0"},
    ],
    "numeric-conversion": [
        {
            "generator": generate_library_docs_url_numeric_2,
            "max_version": "boost_1_60_0",
            "alternate_slug": "conversion",
        }
    ],
    "program-options": [
        {"generator": generate_library_docs_url_v4, "max_version": "boost_1_60_0"}
    ],
    "result-of": [
        {
            "generator": generate_library_docs_url_utility_anchor,
            "max_version": "boost_1_60_0",
        }
    ],
    "scope-exit": [
        {"generator": generate_library_docs_url, "max_version": "boost_1_60_0"}
    ],
    "smart-ptr": [
        {
            "generator": generate_library_docs_url_double_nested_library_htm,
            "max_version": "boost_1_60_0",
        }
    ],
    "static-assert": [
        {
            "generator": generate_library_docs_url_double_nested_library_htm,
            "max_version": "boost_1_60_0",
        }
    ],
    "string-algo": [
        {"generator": generate_library_docs_url_v4, "max_version": "boost_1_60_0"}
    ],
    "string-ref": [
        {
            "generator": generate_library_docs_url_string_ref,
            "max_version": "boost_1_77_0",
        }
    ],
    # Still need to deal with the upload changes
    "string-view": [
        {
            "generator": generate_library_docs_url_string_view,
            "max_version": "boost_1_83_0",
        }
    ],
    "throwexception": [
        {
            "generator": generate_library_docs_url_throwexception,
            "max_version": "boost_1_60_0",
            "alternate_slug": "boost_throw_exception_hpp",
        }
    ],
    "type-erasure": [
        {
            "generator": generate_library_docs_url_v4,
            "max_version": "boost_1_60_0",
            "alternate_slug": "boost_typeerasure",
        }
    ],
    "type-index": [
        {
            "generator": generate_library_docs_url_v4,
            "max_version": "boost_1_60_0",
            "alternate_slug": "boost_typeindex",
        }
    ],
    # Not loading before 1.34.0
    "type-traits": [
        {"generator": generate_library_docs_url, "max_version": "boost_1_60_0"}
    ],
    # Missing before 1.60.0
    "winapi": [{"generator": generate_library_docs_url}],
    # Not loading the ones before 1.60.0
    "value-initialized": [
        {
            "generator": generate_library_docs_url_utility_v1,
            "max_version": "boost_1_60_0",
            "alternate_slug": "value_init",
        }
    ],
}

# Mapping for duplicate library categories. If a library has one of the keys
# in this mapping as its category, the associated canonical category should be used.
# key: Duplicate category's Category.slug
# value: Category.slug of the canonical category
CATEGORY_OVERRIDES = {
    "Container": "Containers",
}

# Baseline copy for Category.short_description, shown on the Learn page
# category carousel. Applied to newly imported categories and backfilled by
# migration 0045; editors override it per category in Wagtail.
# key: Category.name
CATEGORY_DESCRIPTIONS = {
    "Algorithms": "Ready-made functions to sort, search, and transform your data",
    "Asynchronous": "Wait on tasks without freezing the rest of your program",
    "Awaitables": "Building blocks you can 'await' when writing async code",
    "Concurrent": "Do many things at once: threads, networking, and parallelism",
    "Containers": "Extra ways to store collections, beyond std::vector and std::map",
    "Coroutines": "Pause and resume functions so async logic reads top-to-bottom",
    "Correctness": "Catch bugs early with tests, assertions, and safety checks",
    "Data": "Flexible value holders like optional, variant, and tuples",
    "Data structures": "A resizable set of on/off bits you can flip and test",
    "Domain": "Everyday essentials: dates, time, unique IDs, and checksums",
    "Emulation": "Use modern C++ features even on older compilers",
    "Error-handling": "Report and recover from errors, via exceptions or codes",
    "Function-objects": "Store, pass around, and combine functions like values",
    "Generic": "Write code once that works with many different types",
    "Image-processing": "Read, write, and edit images in a type-safe, generic way",
    "Inter-language": "Connect your C++ code with other languages like Python",
    "IO": "Move data in and out: files, networks, streams, and JSON",
    "Iterators": "Walk through collections and build your own iterators",
    "Math": "Numbers done right: stats, big numbers, matrices, randomness",
    "Math and numerics": "Precise decimal math without floating-point surprises",
    "Memory": "Manage memory safely: smart pointers, pools, alignment",
    "Metaprogramming": "Inspect and compute types at compile time to generate code",
    "Miscellaneous": "A grab-bag of handy utilities, converters, and helpers",
    "Parsing": "Turn text into structured data by describing its grammar",
    "Patterns": "Ready-to-use implementations of common design patterns",
    "Preprocessor": "Do clever tricks with macros before your code compiles",
    "Programming": "General-purpose tools and techniques for everyday coding",
    "State": "Model your program's states and transitions as machines",
    "String": "Everything for text: formatting, searching, regex, Unicode",
    "System": "Talk to the OS: files, time, threads, and processes",
    "Workarounds": "Smooths over compiler quirks so your code stays portable",
}


# This constant is for library-version docs that we know are missing
LIBRARY_DOCS_MISSING = {
    # All versions older than this one are missing docs
    "detail": [{"max_version": "boost-1.60.0"}],
    "exception": [{"max_version": "boost-1.35.0"}],
    # All versions between 1.34.0 and 1.39.0, inclusive, are missing
    "graphparallel": [{"min_version": "boost-1.34.0", "max_version": "boost-1.39.0"}],
    "log": [{"max_version": "boost-1.53.0"}],
    "winapi": [{"min_version": "boost-1.56.0", "max_version": "boost-1.60.0"}],
}

# Library-versions that we should not attempt to load at all
SKIP_LIBRARY_VERSIONS = {
    "algorithm": [{"max_version": "boost-1.49.0"}],
    "identity-type": [{"max_version": "boost-1.49.0"}],
}

# dict of sub-library: parent
SUB_LIBRARIES = {
    "functional/factory": "functional",
    "functional/forward": "functional",
    "functional/hash": "functional",
    "functional/overloaded_function": "functional",
    "math/common_factor": "math",
    "math/octonion": "math",
    "math/quaternion": "math",
    "math/special_functions": "math",
    "math/statistical_distributions": "math",
    "algorithm/minmax": "algorithm",
    "algorithm/string": "algorithm",
    "utility/call_traits": "utility",
    "utility/compressed_pair": "utility",
    "utility/identity_type": "utility",
    "utility/in_place_factories": "utility",
    "utility/operators": "utility",
    "utility/ostream_string": "utility",
    "utility/result_of": "utility",
    "utility/string_ref": "utility",
    "utility/string_view": "utility",
    "utility/value_initialized": "utility",
    "utility/enable_if": "core",
    "bind/ref": "core",
    "utility/swap": "core",
    "bind/mem_fn": "bind",
}

# List of versions for which we know docs are missing
VERSION_DOCS_MISSING = ["boost-1.33.0"]

# GitHub issue labels that mark work open to new contributors (matched case-insensitively)
CONTRIBUTOR_ISSUE_LABELS = (
    "help wanted",
    "good first issue",
    "good-first-issue",
    "pr welcome",
    "pr welcomed",
    "easy",
    "status/need-help",
)

# This constant is for library-versions missing a README
README_MISSING = (
    "⚠️ This library has no README.md or library-details.adoc; "
    "consider contributing one."
)

LIBRARY_GITHUB_URL_OVERRIDES = {
    # library.slug: url
    "outcome": "https://github.com/ned14/outcome/issues",
}

# Hero art for flagship library sub-pages. Paths are relative to the
# static-content bucket (the art is too heavy to commit) and LibraryDetail
# resolves them through large_static(). heros.css composites the two layers
# rather than using one baked image, which only lines up while background and
# illustration are exported at the same scale and height. No entry here means the
# no-illustration hero from #2618, which is the intended fallback.
#
# "scrim" is optional and tunes the plateau alpha of the gradient that holds the
# title and description legible, because how dark that has to be is a property of
# what is painted behind them. LibraryDetail passes it through as custom
# properties so a new illustration stays a dict entry rather than a CSS rule; see
# `--scrim-near` in heros.css. Omit it to take the shared ramp.
#
# "mobile_background" is optional and swaps in an alternate crop of the
# background at widths up to 844px, for art whose subject does not survive a
# narrow `cover` crop. "size" and "position" place it; "sky" is a three-stop
# ramp filling what it leaves uncovered, and "fade" (percent of the block) is
# where the top colour holds and clears over the artwork's cut top edge. See
# `--hero-bg-library-mobile-size` in heros.css.
# key: Library.slug
LIBRARY_HERO_ART = {
    "asio": {
        "background": "img/v3/library-heros/asio-background.webp",
        "illustration": "img/v3/library-heros/asio.webp",
        "illustration_mobile": "img/v3/library-heros/asio-mobile.webp",
        "mobile_background": {
            "image": "img/v3/library-heros/asio-background-mobile.webp",
            "position": {"x": "right", "y": "bottom"},
        },
    },
    "beast": {
        "background": "img/v3/library-heros/beast-background.webp",
        "illustration": "img/v3/library-heros/beast.webp",
        # Narrower export of the same animal, swapped in below 768px.
        "illustration_mobile": "img/v3/library-heros/beast-mobile.webp",
    },
    "bloom": {
        "background": "img/v3/library-heros/bloom-background.webp",
        "illustration": "img/v3/library-heros/bloom.webp",
    },
    "cobalt": {
        "background": "img/v3/library-heros/cobalt-background.webp",
        "illustration": "img/v3/library-heros/cobalt.webp",
        # The vent duct runs behind the header to the top of the hero, so the
        # figure spans the full block. The art carries headroom to match the
        # header inset it skips, keeping the squid its usual size.
        "figure": {"full_height": True},
        # Original crop without the headroom: the mobile figure stacks under
        # the text, where the extra canvas would only shrink the squid.
        "illustration_mobile": "img/v3/library-heros/cobalt-mobile.webp",
    },
    "container": {
        "background": "img/v3/library-heros/container-background.webp",
        "illustration": "img/v3/library-heros/container.webp",
        # Both layers are exported at one height, so sizing the background to
        # the figure's width (2560 / 1028 = 249%) keeps the tile and counter
        # behind the fridge; the flat wall colour of its top edge fills above.
        "mobile_background": {
            "size": "249% auto",
            "position": {"x": "right", "y": "bottom"},
            "sky": {"top": "#e4dfc7", "mid": "#e4dfc7", "bottom": "#e4dfc7"},
            "fade": {"hold": 55, "clear": 70},
        },
    },
    "decimal": {
        "background": "img/v3/library-heros/decimal-background.webp",
        "illustration": "img/v3/library-heros/decimal.webp",
    },
    "describe": {
        "background": "img/v3/library-heros/describe-background.webp",
        "illustration": "img/v3/library-heros/describe.webp",
    },
    "geometry": {
        "background": "img/v3/library-heros/geometry-background.webp",
        "illustration": "img/v3/library-heros/geometry.webp",
    },
    "hash2": {
        "background": "img/v3/library-heros/hash2-background.webp",
        "illustration": "img/v3/library-heros/hash2.webp",
    },
    "int128": {
        "background": "img/v3/library-heros/int128-background.webp",
        "illustration": "img/v3/library-heros/int128.webp",
        "mobile_background": {
            "size": "160% auto",
            "position": {"x": "right", "y": "bottom"},
            "sky": {"top": "#7599ae", "mid": "#7599ae", "bottom": "#7599ae"},
            "fade": {"hold": 55, "clear": 70},
        },
    },
    "json": {
        "background": "img/v3/library-heros/json-background.webp",
        "illustration": "img/v3/library-heros/json.webp",
        # Descending: the title crosses window glass, where the shared ramp reads
        # 2.72:1 against the 3.0:1 its type needs.
        "scrim": {"near": 0.46, "mid": 0.44},
        # No mobile export: this figure is wide rather than tall, so a tighter
        # crop of it would scale to the same thing. Omitting the key drops the
        # <source> and uses the desktop image at every width.
    },
    "math": {
        "background": "img/v3/library-heros/math-background.webp",
        "illustration": "img/v3/library-heros/math.webp",
        # Both layers are exported at one height, so sizing the background to
        # the figure's width (2560 / 1222 = 209.5%) keeps the rocks and kelp
        # behind the school; the flat teal of its top edge fills above it.
        "mobile_background": {
            "size": "209.5% auto",
            "position": {"x": "right", "y": "bottom"},
            "sky": {"top": "#49c5d0", "mid": "#49c5d0", "bottom": "#49c5d0"},
            "fade": {"hold": 55, "clear": 70},
        },
    },
    "mqtt5": {
        "background": "img/v3/library-heros/mqtt5-background.webp",
        "illustration": "img/v3/library-heros/mqtt5.webp",
        # Level: the shared rising ramp reads 2.96:1 over the sky here against
        # the 3.0:1 the type needs; flat at 0.40 reads 3.31:1.
        "scrim": {"near": 0.40, "mid": 0.40},
        # In narrow frames the figure takes 38% of the width at 768 against 25%
        # on desktop, so it is scaled down there.
        "figure": {"narrow_scale": 0.8},
        # Portrait crop with the roof and canopy the wide file clips, anchored
        # to the bottom so the figure keeps the path under its feet.
        "mobile_background": {
            "image": "img/v3/library-heros/mqtt5-background-mobile.webp",
            "position": {"x": "88%", "y": "bottom"},
        },
        # No illustration_mobile: the desktop figure is already a tight crop.
    },
    "mysql": {
        "background": "img/v3/library-heros/mysql-background.webp",
        "illustration": "img/v3/library-heros/mysql.webp",
    },
    "openmethod": {
        "background": "img/v3/library-heros/openmethod-background.webp",
        "illustration": "img/v3/library-heros/openmethod.webp",
        "illustration_mobile": "img/v3/library-heros/openmethod-mobile.webp",
        "mobile_background": {
            "image": "img/v3/library-heros/openmethod-background-mobile.webp",
        },
    },
    "parser": {
        "background": "img/v3/library-heros/parser-background.webp",
        "illustration": "img/v3/library-heros/parser.webp",
        # The wide desk leaves the figure small on phones; this crop trims the
        # desk ends so the moose and cow fill the width.
        "illustration_mobile": "img/v3/library-heros/parser-mobile.webp",
    },
    "pfr": {
        "background": "img/v3/library-heros/pfr-background.webp",
        "illustration": "img/v3/library-heros/pfr.webp",
        # Level rather than ascending: the scanner room is lit evenly, and the
        # wall behind the description is brighter than Beast's savanna at the
        # same stop (18% of that band above 0.85 relative luminance against
        # Beast's 1%). Held at the shared plateau's far end so the falloff still
        # descends from `--scrim-far`.
        "scrim": {"near": 0.44, "mid": 0.42},
        # Same 574-tall canvas as Beast's. `contain` scales to the box height, so
        # a shorter canvas is what makes the figure bigger in the short mobile
        # block, not a tighter crop of the animal.
        "illustration_mobile": "img/v3/library-heros/pfr-mobile.webp",
    },
    "redis": {
        "background": "img/v3/library-heros/redis-background.webp",
        "illustration": "img/v3/library-heros/redis.webp",
    },
    "regex": {
        "background": "img/v3/library-heros/regex-background.webp",
        "illustration": "img/v3/library-heros/regex.webp",
    },
    "test": {
        "background": "img/v3/library-heros/test-background.webp",
        "illustration": "img/v3/library-heros/test.webp",
    },
    "unordered": {
        "background": "img/v3/library-heros/unordered-background.webp",
        "illustration": "img/v3/library-heros/unordered.webp",
    },
    "url": {
        # Same art as UUID.
        "background": "img/v3/library-heros/url-background.webp",
        "illustration": "img/v3/library-heros/url.webp",
        "figure": {"narrow_scale": 0.8},
    },
    "uuid": {
        "background": "img/v3/library-heros/uuid-background.webp",
        "illustration": "img/v3/library-heros/uuid.webp",
        # At 768 the white name tag sits under the description and drops it
        # below legible; scaled down there it clears the text.
        "figure": {"narrow_scale": 0.8},
    },
    "variant2": {
        "background": "img/v3/library-heros/variant2-background.webp",
        "illustration": "img/v3/library-heros/variant2.webp",
    },
}

DEFAULT_LIBRARIES_LANDING_VIEW = "list"
SELECTED_BOOST_VERSION_COOKIE_NAME = "boost_version"
SELECTED_LIBRARY_VIEW_COOKIE_NAME = "library_view"
LATEST_RELEASE_URL_PATH_STR = "latest"
LEGACY_LATEST_RELEASE_URL_PATH_STR = "release"
DEVELOP_RELEASE_URL_PATH_STR = "develop"
MASTER_RELEASE_URL_PATH_STR = "master"
VERSION_SLUG_PREFIX = "boost-"
RELEASE_REPORT_SEARCH_TOP_COUNTRIES_LIMIT = 5
DOCKER_CONTAINER_URL_WEB = "http://web:8000"

RELEASE_REPORT_AUTHORS_PER_PAGE_THRESHOLD = 6

# How long a commit email verification link stays valid (seconds).
COMMIT_EMAIL_CLAIM_MAX_AGE = 24 * 60 * 60  # 24 hours

# Commit-email card failures. Shared because the card's own views raise them on
# the htmx path while the profile view re-renders them after a no-JS redirect,
# and the message must be identical either way.
COMMIT_EMAIL_STALE_ACTION_ERROR = (
    "That email address can no longer be changed. Reload the page and try again."
)
# Fallback for the no-JS path: the rejected address is re-validated on the
# redirected GET to regenerate its error, so this covers the race where the
# blocking condition cleared in between and validation now passes.
COMMIT_EMAIL_ADD_FAILED_ERROR = "That email address could not be added."

# Boost tools maintained alongside libraries (mostly under tools/ in the
# superproject). Rendered in the Tools section of the libraries pages.
TOOLS = [
    {
        "name": "AutoIndex",
        "description": (
            "AutoIndex is a tool for taking the grunt work out of indexing a "
            "BoostBook/DocBook document (perhaps generated by your QuickBook file "
            "mylibrary.qbk, and perhaps using also Doxygen autodoc) that describes "
            "C/C++ code."
        ),
        "version_specific": True,
        "url_path": "tools/auto_index/doc/html/index.html",
    },
    {
        "name": "bcp",
        "description": (
            "A utility to extract subsets of Boost; to determine which parts of "
            "Boost your code is using; and to print reports on Boost usage "
            "(including Licence information)."
        ),
        "version_specific": True,
        "url_path": "tools/bcp/",
    },
    {
        "name": "Boost.Build",
        "description": (
            "The Boost build system, including the full Boost version of the jam "
            "sources."
        ),
        "version_specific": True,
        "url_path": "tools/build/doc/html/index.html",
    },
    {
        "name": "BoostBook",
        "description": (
            "A Boost documentation system, based on DocBook and the Extensible "
            "Stylesheet Language (XSL), used by some Boost libraries."
        ),
        "version_specific": True,
        "url_path": "tools/boostbook/index.html",
    },
    {
        "name": "BoostDep",
        "description": (
            "BoostDep is a tool for generating Boost dependency reports. It scans "
            "the header or source files of the Boost libraries for #include "
            "directives, builds a dependency graph from this information and "
            "outputs its findings in plain text or HTML."
        ),
        "version_specific": True,
        "url_path": "tools/boostdep/doc/html/index.html",
    },
    {
        "name": "boostlook",
        "description": "A CSS framework for Boost C++ Library documentation.",
        "version_specific": False,
        "url_path": "https://github.com/boostorg/boostlook",
    },
    {
        "name": "Inspect",
        "description": (
            "The inspection tool used to detect errors in the Boost directory "
            "hierarchy."
        ),
        "version_specific": True,
        "url_path": "tools/inspect/index.html",
    },
    {
        "name": "QuickBook",
        "description": (
            "QuickBook is a WikiWiki style documentation tool geared towards C++ "
            "documentation using simple rules and markup for simple formatting "
            "tasks. QuickBook generates BoostBook XML."
        ),
        "version_specific": True,
        "url_path": "doc/html/quickbook.html",
    },
    {
        "name": "Regression",
        "description": "The Boost regression testing system reporting sources.",
        "version_specific": False,
        "url_path": "/doc/contributor-guide/testing/regression-tests.html",
    },
]
