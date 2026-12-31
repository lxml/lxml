import copy

import pytest

from lxml import html

# The whole module needs lxml.html, so --lib=et deselects it.
pytestmark = pytest.mark.lxml_only

BASE_URL = 'http://example.com/base/'
STYLE_LINKS = 1500
STYLE_ATTR_LINKS = 1000
ATTR_LINKS = 3000
SPARSE_ITEMS = 3000
SPARSE_LINK_EVERY = 100
MALFORMED_CSS_ITEMS = 100
MALFORMED_REFRESH_ITEMS = 100


def _prefix(link):
    "Link function that changes every link, so that every value gets rebuilt."
    return 'http://cdn.example.com/' + link


def _style_text():
    "A <style> element with many url() and @import links."
    rules = ''.join(
        '.c%(i)d { background: url(img/%(i)d.png) no-repeat; margin: 0 }\n'
        '@import "sheet%(i)d.css";\n' % {'i': i}
        for i in range(STYLE_LINKS // 2))
    return '<html><head><style>\n%s</style></head><body><p>text</p></body></html>' % rules


def _style_attribute():
    "A single style attribute with many url() values."
    value = ', '.join('url(img/%d.png)' % i for i in range(STYLE_ATTR_LINKS))
    return '<html><body><div style="background-image: %s">text</div></body></html>' % value


def _attribute_links():
    "Thousands of elements that have one link attribute each."
    return '<html><body>%s</body></html>' % ''.join(
        '<a href="/page/%(i)d.html">page %(i)d</a>'
        '<img src="img/%(i)d.png" alt="picture"/>\n' % {'i': i}
        for i in range(ATTR_LINKS // 2))


def _sparse_link_attributes():
    """Many ordinary attributes and a small number of href attributes."""
    return '<html><body>%s</body></html>' % ''.join(
        '<div class="card" id="c%(i)d" data-index="%(i)d" role="group">'
        '<span class="label" title="item %(i)d" aria-label="item %(i)d">Details</span>'
        '%(link)s</div>\n' % {
            'i': i,
            'link': '<a href="/item/%d" title="open item">Open</a>' % i
            if i % SPARSE_LINK_EVERY == 0 else '',
        }
        for i in range(SPARSE_ITEMS))


def _malformed_css_style_text():
    """Stylesheet text with a valid URL before a short unterminated url()."""
    return '<html><head>%s</head></html>' % ''.join(
        '<style>.item-%(i)d { background: url("/img/%(i)d.png") url(</style>'
        % {'i': i}
        for i in range(MALFORMED_CSS_ITEMS))


def _malformed_css_style_attribute():
    """Style attributes with a valid URL before a short unterminated url()."""
    return '<html><body>%s</body></html>' % ''.join(
        '<div style="background: url(\'/img/%(i)d.png\') url(">item</div>'
        % {'i': i}
        for i in range(MALFORMED_CSS_ITEMS))


def _malformed_meta_refresh():
    """Refresh elements with a non-numeric delay and a quoted URL."""
    return '<html><head>%s</head></html>' % ''.join(
        '<meta http-equiv="refresh" content="soon; url=\'/item/%(i)d\'">'
        % {'i': i}
        for i in range(MALFORMED_REFRESH_ITEMS))


def _count_iterlinks(tree):
    """Consume every result from iterlinks()."""
    return sum(1 for _ in tree.iterlinks())


def _page():
    "Typical HTML page with links in attributes and a few style rules."
    sections = []
    for i in range(40):
        sections.append(
            '<div class="section" id="s%(i)d" style="background: url(bg/%(i)d.png)">\n'
            '  <h2><a href="/section/%(i)d?a=1&amp;b=2">Section %(i)d</a></h2>\n'
            '  <p>Some text with a <a href="http://example.com/%(i)d">link</a>\n'
            '     and a <a href="../up/%(i)d.html" title="link">relative link</a>.</p>\n'
            '  <ul>\n%(items)s  </ul>\n'
            '  <img src="/img/%(i)d.png" alt="picture %(i)d"/>\n'
            '</div>\n'
            % {
                'i': i,
                'items': ''.join(
                    '    <li><a href="item/%d/%d.html">Item</a></li>\n' % (i, j)
                    for j in range(5)),
            })
    return (
        '<html lang="en">\n'
        '<head>\n'
        '  <title>Benchmark page</title>\n'
        '  <link rel="stylesheet" href="style.css"/>\n'
        '  <style>body { background: url(img/body.png) } @import "extra.css";</style>\n'
        '  <script src="app.js"></script>\n'
        '</head>\n'
        '<body>\n'
        + ''.join(sections) +
        '</body>\n'
        '</html>\n')


DOCUMENTS = {
    'style_text': _style_text,
    'style_attribute': _style_attribute,
    'attribute_links': _attribute_links,
    'page': _page,
}

DOCUMENT_NAMES = pytest.mark.parametrize("doc_name", DOCUMENTS)

_trees = {}


@pytest.fixture
def fresh_tree(doc_name):
    "Setup function for `run_mutating()` that provides a copy of the parsed document."
    if doc_name not in _trees:
        _trees[doc_name] = html.fromstring(DOCUMENTS[doc_name]())
    source = _trees[doc_name]

    def setup():
        return (copy.deepcopy(source),), {}
    return setup


@pytest.fixture
def sparse_link_tree():
    "The parsed tree with many ordinary attributes and few links."
    return html.fromstring(_sparse_link_attributes())


@pytest.fixture
def malformed_css_style_text_tree():
    "The parsed tree with malformed CSS in style element text."
    return html.fromstring(_malformed_css_style_text())


@pytest.fixture
def malformed_css_style_attribute_tree():
    "The parsed tree with malformed CSS in style attributes."
    return html.fromstring(_malformed_css_style_attribute())


@pytest.fixture
def malformed_meta_refresh_tree():
    "The parsed tree with malformed meta refresh delays."
    return html.fromstring(_malformed_meta_refresh())


@DOCUMENT_NAMES
def test_rewrite_links(run_mutating, fresh_tree):
    run_mutating(lambda tree: tree.rewrite_links(_prefix), fresh_tree)


@DOCUMENT_NAMES
def test_make_links_absolute(run_mutating, fresh_tree):
    run_mutating(lambda tree: tree.make_links_absolute(BASE_URL), fresh_tree)


def test_iterlinks_sparse_link_attributes(benchmark, sparse_link_tree):
    benchmark(_count_iterlinks, sparse_link_tree)


def test_iterlinks_malformed_css_style_text(benchmark, malformed_css_style_text_tree):
    benchmark(_count_iterlinks, malformed_css_style_text_tree)


def test_iterlinks_malformed_css_style_attribute(benchmark, malformed_css_style_attribute_tree):
    benchmark(_count_iterlinks, malformed_css_style_attribute_tree)


def test_iterlinks_malformed_meta_refresh(benchmark, malformed_meta_refresh_tree):
    benchmark(_count_iterlinks, malformed_meta_refresh_tree)
