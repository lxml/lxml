import pytest

bs4 = pytest.importorskip("bs4")

from lxml.html import soupparser

# The whole module needs lxml, so --lib=et deselects it.
pytestmark = pytest.mark.lxml_only

# The nesting depth stays below the default recursion limit of Python, so that
# a recursive converter can handle the deep documents as well.
DEPTH = 500
WIDTH = 3000
RUNS = 6000
ENTITY_ROWS = 2000


def _page():
    "Typical HTML page: doctype, head, attributes, inline markup, entities, comments."
    sections = []
    for i in range(40):
        sections.append(
            '<!-- section %(i)d -->\n'
            '<div class="section" id="s%(i)d" data-index="%(i)d">\n'
            '  <h2 class="title"><a href="/section/%(i)d?a=1&amp;b=2">Section %(i)d</a></h2>\n'
            '  <p>Some <b>bold</b> and <em>emphasised</em> text &amp; an entity &lt;here&gt;,\n'
            '     followed by a <a href="http://example.com/%(i)d" title="link">link</a>.</p>\n'
            '  <ul>\n%(items)s  </ul>\n'
            '  <img src="/img/%(i)d.png" alt="picture %(i)d"/>\n'
            '  <br/>\n'
            '  <p>More text<!-- inline comment --> and a tail.</p>\n'
            '</div>\n'
            % {
                'i': i,
                'items': ''.join(
                    '    <li class="item"><span>Item %d</span> text</li>\n' % j
                    for j in range(5)),
            })
    return (
        '<!DOCTYPE html PUBLIC "-//W3C//DTD HTML 4.01//EN" "http://www.w3.org/TR/html4/strict.dtd">\n'
        '<html lang="en">\n'
        '<head>\n'
        '  <meta charset="utf-8"/>\n'
        '  <title>Benchmark page</title>\n'
        '  <link rel="stylesheet" href="style.css"/>\n'
        '</head>\n'
        '<body class="page">\n'
        '<!-- start of content -->\n'
        + ''.join(sections) +
        '</body>\n'
        '</html>\n')


def _deep_chain():
    "Nested elements that have a single child each."
    return (
        '<html><body>'
        + ''.join('<div class="level" id="d%d">' % i for i in range(DEPTH))
        + 'deepest text'
        + '</div>' * DEPTH
        + '</body></html>')


def _deep_mixed():
    "Nested elements that have text before and after their child."
    return (
        '<html><body>'
        + ''.join('<div class="level" id="d%d">text before ' % i for i in range(DEPTH))
        + 'deepest text'
        + ' text after</div>' * DEPTH
        + '</body></html>')


def _wide():
    "Thousands of siblings, with text and comments in between."
    return (
        '<html><body>'
        + ''.join(
            'text run %d <span class="item" id="i%d">content</span> more text'
            '<!-- comment %d --> and a tail ' % (i, i, i)
            for i in range(WIDTH))
        + '</body></html>')


def _stray_end_tags():
    "One parent with thousands of text runs, split by unmatched end tags."
    return (
        '<html><body>'
        + ''.join('text run %d </span>' % i for i in range(RUNS))
        + '<b>bold</b>'
        + ''.join('tail run %d </span>' % i for i in range(RUNS))
        + '</body></html>')


def _entity_heavy():
    """Rows with named and numeric character references in text and attributes."""
    row = (
        '<tr><td class="a b">caf&eacute; &amp; cr&egrave;me %d &lt;x&gt;</td>'
        '<td title="&quot;t%d&quot; &copy;">&nbsp;&mdash; &#169; &#x2014; text</td></tr>'
    )
    return (
        '<html><head><title>Entities</title></head><body><table>'
        + ''.join(row % (i, i) for i in range(ENTITY_ROWS))
        + '</table></body></html>')


DOCUMENTS = {
    'page': _page,
    'deep_chain': _deep_chain,
    'deep_mixed': _deep_mixed,
    'wide': _wide,
    'stray_end_tags': _stray_end_tags,
    'entity_heavy': _entity_heavy,
}

DOCUMENT_NAMES = pytest.mark.parametrize(
    "doc_name", [name for name in DOCUMENTS if name != 'entity_heavy'])

_html = {}
_soups = {}


@pytest.fixture
def html(doc_name):
    "The HTML source of the document."
    if doc_name not in _html:
        _html[doc_name] = DOCUMENTS[doc_name]()
    return _html[doc_name]


@pytest.fixture
def soup(doc_name, html):
    """The parsed BeautifulSoup tree of the document.

    `convert_tree()` does not modify it: it only reassigns the contents of the
    <html> element to an equal list, so the same tree serves every round.
    """
    if doc_name not in _soups:
        _soups[doc_name] = bs4.BeautifulSoup(html, features='html.parser')
    return _soups[doc_name]


@DOCUMENT_NAMES
def test_fromstring(benchmark, html):
    benchmark(soupparser.fromstring, html)


@DOCUMENT_NAMES
def test_convert_tree(benchmark, soup):
    benchmark(soupparser.convert_tree, soup)


@pytest.mark.parametrize("builder", ['html.parser', 'lxml'])
@pytest.mark.parametrize("doc_name", ['entity_heavy'])
def test_fromstring_entity_builder(benchmark, html, builder):
    benchmark(soupparser.fromstring, html, features=builder)


@pytest.mark.parametrize("doc_name", ['entity_heavy'])
def test_convert_tree_entity_heavy(benchmark, soup):
    benchmark(soupparser.convert_tree, soup)
