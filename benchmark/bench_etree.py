import copy
from io import BytesIO
from itertools import islice, repeat

import pytest

# lxml.etree, or xml.etree.ElementTree with --lib=et.
from trees import (
    ALL_TREES, SEARCH_TAG, TEXT, UTEXT, attribute_variants, etree, on_trees,
    text_attribute_variants, text_variants, get_tree,
)

# Variant combinations for the benchmarks that run on many trees and variants.
# Dropped from the full matrix, as redundant: tree 1 (same size as tree 2, same
# per-element work), and text/attribute pairs that only add a unicode and
# attribute mix on top of the pairs below.
SERIAL_TREES = on_trees(2, 3, 4)
SERIAL_VARIANTS = text_attribute_variants((1, 0), (2, 0), (1, 1))
COPY_VARIANTS = text_attribute_variants((0, 0), (1, 0), (2, 0), (1, 1))

WALK_DEPTH = 2000
COMMENT_RUNS = 3000


############################################################
# Reading elements
############################################################

def _deep_walk_tree():
    root = etree.Element('root')
    node = root
    for _ in range(WALK_DEPTH):
        node = etree.SubElement(node, 'node')
        node.text = TEXT
    return root


def _comment_run_tree():
    root = etree.Element('root')
    root.text = TEXT
    for i in range(COMMENT_RUNS):
        comment = etree.Comment('comment %d' % i)
        comment.tail = TEXT
        root.append(comment)
    return root


@pytest.fixture
def deep_walk_tree():
    "A deep tree with text at each level."
    return _deep_walk_tree()


@pytest.fixture
def comment_run_tree():
    "A root with many comment siblings and text tails."
    return _comment_run_tree()


def _consume_iterwalk(root, events):
    for event, element in etree.iterwalk(root, events=events):
        pass


def _consume_itertext(root):
    for text in root.itertext():
        pass


@pytest.mark.lxml_only
def test_iterwalk_deep(benchmark, deep_walk_tree):
    benchmark(_consume_iterwalk, deep_walk_tree, ('start', 'end'))


@pytest.mark.lxml_only
def test_iterwalk_comment_runs(benchmark, comment_run_tree):
    benchmark(_consume_iterwalk, comment_run_tree, ('start', 'end', 'comment'))


@pytest.mark.lxml_only
def test_itertext_deep(benchmark, deep_walk_tree):
    benchmark(_consume_itertext, deep_walk_tree)


@pytest.mark.lxml_only
def test_itertext_comment_runs(benchmark, comment_run_tree):
    benchmark(_consume_itertext, comment_run_tree)


@on_trees(4)
def test_iter_children(benchmark, root):
    def run():
        for child in root:
            pass
    benchmark(run)


@on_trees(4)
def test_iter_children_reversed(benchmark, root):
    def run():
        for child in reversed(root):
            pass
    benchmark(run)


@on_trees(4)
def test_first_child(benchmark, root):
    def run():
        for i in range(1000):
            child = root[0]
    benchmark(run)


@on_trees(4)
def test_last_child(benchmark, root):
    def run():
        for i in range(1000):
            child = root[-1]
    benchmark(run)


@on_trees(2)
def test_middle_child(benchmark, root):
    def run():
        pos = len(root) // 2
        for i in range(1000):
            child = root[pos]
    benchmark(run)


@on_trees(2)
def test_len(benchmark, children):
    def run():
        for child in children:
            for _ in map(len, repeat(child, 20)):
                pass
    benchmark(run)


@on_trees(2)
def test_tag(benchmark, children):
    def run():
        for child in children:
            child.tag
    benchmark(run)


@on_trees(2)
def test_tag_repeat(benchmark, children):
    def run():
        for child in children:
            for i in range(100):
                child.tag
    benchmark(run)


@on_trees(2)
@text_variants(0, 1, 2)
def test_text(benchmark, children):
    def run():
        for child in children:
            child.text
    benchmark(run)


@on_trees(2)
@text_variants(0, 1, 2)
def test_text_repeat(benchmark, children):
    def run():
        for child in children:
            for i in range(100):
                child.text
    benchmark(run)


@on_trees(2)
@attribute_variants(1)
def test_get_attributes(benchmark, children):
    def run():
        for child in children:
            child.get('bla1')
            child.get('{attr}test1')
    benchmark(run)


@pytest.mark.lxml_only
@on_trees(2)
def test_root_getchildren(benchmark, root):
    benchmark(root.getchildren)


@on_trees(2)
def test_root_list_children(benchmark, root):
    benchmark(list, root)


@pytest.mark.lxml_only
@on_trees(1)
def test_getchildren(benchmark, children):
    def run():
        for child in children:
            child.getchildren()
    benchmark(run)


@on_trees(1)
def test_get_children_slice(benchmark, children):
    def run():
        for child in children:
            child[:]
    benchmark(run)


@on_trees(1)
def test_get_children_slice_2x(benchmark, children):
    def run():
        for child in children:
            child[:]
            child[:]
    benchmark(run)


@pytest.mark.lxml_only
@on_trees(2)
def test_index(benchmark, root):
    def run():
        for child in root:
            root.index(child)
    benchmark(run)


@pytest.mark.lxml_only
@on_trees(2)
def test_index_slice(benchmark, root):
    def run():
        for child in root[5:100]:
            root.index(child, 5, 100)
    benchmark(run)


@pytest.mark.lxml_only
@on_trees(2)
def test_index_slice_neg(benchmark, root):
    def run():
        for child in root[-100:-5]:
            root.index(child, start=-100, stop=-5)
    benchmark(run)


############################################################
# Walking down a deep tree
############################################################

# When lxml drops the proxy of an element, it looks for an ancestor that still
# has a proxy and, if the tree has no document, checks the whole tree for
# elements that still have a proxy.  A walk down a deep chain of elements drops
# the proxy of each element behind it, so the cost of that check per element
# adds up to a quadratic cost for the walk.  The largest depth makes that
# visible and stays below the recursion limit of Python.  The smaller depths
# show the cost for trees of a more usual size.
#
# The walk must start on a tree that is not attached to a document, and that
# no proxy but the one of the start element refers to.  The walk frees the tree,
# so every round needs a fresh one.
DEEP_DEPTHS = (16, 64, 256, 2000)
ON_DEPTHS = pytest.mark.parametrize("depth", DEEP_DEPTHS, ids=[f"depth{n}" for n in DEEP_DEPTHS])


def _fresh_deep_chain(depth, with_leaves):
    "Setup function for `run_mutating()` that provides a one-item list with the top of a detached chain."
    def setup():
        SubElement = etree.SubElement
        root = etree.Element('root')
        node = SubElement(root, 'node')
        top = node
        for _ in range(depth - 1):
            if with_leaves:
                SubElement(node, 'leaf')
            node = SubElement(node, 'node')
        root.remove(top)
        # The list lets the benchmark drop the last reference to the top element.
        return ([top],), {}
    return setup


@pytest.fixture
def fresh_deep_chain(depth):
    "Chain of `depth` elements that have one child each."
    return _fresh_deep_chain(depth, with_leaves=False)


@pytest.fixture
def fresh_deep_chain_leaves(depth):
    "Chain of `depth` elements that have a leaf and the next level as children."
    return _fresh_deep_chain(depth, with_leaves=True)


@ON_DEPTHS
def test_deep_descend_first_child(depth, run_mutating, fresh_deep_chain):
    def run(holder):
        el = holder.pop()
        for _ in range(depth - 1):
            el = el[0]
    run_mutating(run, fresh_deep_chain)


@ON_DEPTHS
def test_deep_iter(depth, run_mutating, fresh_deep_chain):
    def run(holder):
        for el in holder.pop().iter():
            pass
    run_mutating(run, fresh_deep_chain)


@ON_DEPTHS
def test_deep_descend_with_siblings(depth, run_mutating, fresh_deep_chain_leaves):
    def run(holder):
        el = holder.pop()
        for _ in range(depth - 1):
            leaf = el[0]
            el = el[1]
    run_mutating(run, fresh_deep_chain_leaves)


############################################################
# Dropping many siblings that have text and tail
############################################################

# drop_tag() and drop_tree() merge the text and tail of the dropped element into
# the text of the parent or the tail of the previous sibling.  When the siblings
# are dropped in document order, they all merge into the same text, so building
# it as a new string for each drop makes the loop quadratic.  The count makes
# that visible.
#
# Every round needs a fresh tree.  The setup also lists the children, so that
# the loop does not measure that.
DROP_SIBLINGS = 3000


@pytest.fixture
def fresh_siblings():
    "Setup function for `run_mutating()` that provides a parent with text and the list of its children, which have text and tail."
    source = '<root>start %s</root>' % ''.join(
        '<child>text %d</child> tail %d ' % (i, i) for i in range(DROP_SIBLINGS))

    def setup():
        root = etree.fromstring(source)
        return (root, list(root)), {}
    return setup


@pytest.mark.lxml_only
def test_drop_tag_siblings(run_mutating, fresh_siblings):
    def run(root, children):
        for child in children:
            child.drop_tag()
    run_mutating(run, fresh_siblings)


@pytest.mark.lxml_only
def test_drop_tree_siblings(run_mutating, fresh_siblings):
    def run(root, children):
        for child in children:
            child.drop_tree()
    run_mutating(run, fresh_siblings)


############################################################
# Creating elements
############################################################

@on_trees(2)
def test_makeelement(benchmark, children):
    def run():
        empty_attrib = {}
        for child in children:
            child.makeelement('{test}test', empty_attrib)
    benchmark(run)


@on_trees(2)
def test_create_elements(benchmark, children):
    Element = etree.Element

    def run():
        for child in children:
            Element('{test}test')
    benchmark(run)


############################################################
# Modifying the tree
############################################################

def two_fresh_trees():
    "Setup function for `run_mutating()` that provides copies of trees 3 and 4."
    return (copy.deepcopy(get_tree(3)), copy.deepcopy(get_tree(4))), {}


def test_append_from_document(run_mutating):
    # Moves the children of tree 4 into tree 3.
    def run(root1, root2):
        for el in root2:
            root1.append(el)
    run_mutating(run, two_fresh_trees)


def test_insert_from_document(run_mutating):
    def run(root1, root2):
        pos = len(root1) // 2
        for el in root2:
            root1.insert(pos, el)
            pos = pos + 1
    run_mutating(run, two_fresh_trees)


@ALL_TREES
def test_rotate_children(run_mutating, fresh_root):
    def run(root):
        for i in range(50):
            el = root[0]
            del root[0]
            root.append(el)
    run_mutating(run, fresh_root)


@on_trees(2)
def test_reorder(run_mutating, fresh_root):
    def run(root):
        for i in range(1, len(root) // 2, 3):
            el = root[0]
            del root[0]
            root[-i:-i] = [el]
    run_mutating(run, fresh_root)


@on_trees(2)
def test_reorder_slice(run_mutating, fresh_root):
    def run(root):
        for i in range(1, len(root) // 2, 3):
            els = root[0:1]
            del root[0]
            root[-i:-i] = els
    run_mutating(run, fresh_root)


@ALL_TREES
def test_clear(run_mutating, fresh_root):
    def run(root):
        root.clear()
    run_mutating(run, fresh_root)


@on_trees(2)
def test_create_subelements(run_mutating, fresh_children):
    def run(children):
        SubElement = etree.SubElement
        for child in children:
            SubElement(child, '{test}test')
    run_mutating(run, fresh_children)


@on_trees(2)
def test_append_elements(run_mutating, fresh_children):
    def run(children):
        Element = etree.Element
        for child in children:
            el = Element('{test}test')
            child.append(el)
    run_mutating(run, fresh_children)


@on_trees(2)
def test_replace_children_element(run_mutating, fresh_children):
    def run(children):
        Element = etree.Element
        for child in children:
            el = Element('{test}test')
            child[:] = [el]
    run_mutating(run, fresh_children)


@on_trees(2)
def test_replace_children(run_mutating, fresh_children):
    def run(children):
        els = [etree.Element("newchild")]
        for child in children:
            child[:] = els
    run_mutating(run, fresh_children)


@on_trees(2)
def test_remove_children(run_mutating, fresh_root):
    def run(root):
        for child in islice(root, 0, 2**30, 7):
            root.remove(child)
    run_mutating(run, fresh_root)


@on_trees(2)
def test_remove_children_reversed(run_mutating, fresh_root):
    def run(root):
        for child in islice(reversed(root), 0, 2**30, 7):
            root.remove(child)
    run_mutating(run, fresh_root)


@on_trees(2)
def test_set_attributes(run_mutating, fresh_children):
    def run(children):
        for child in children:
            child.set('a', 'bla')
    run_mutating(run, fresh_children)


@on_trees(2)
def test_setget_attributes(run_mutating, fresh_children):
    def run(children):
        for child in children:
            child.set('a', 'bla')
        for child in children:
            child.get('a')
    run_mutating(run, fresh_children)


@on_trees(2)
def test_set_text(run_mutating, fresh_children):
    def run(children):
        text = TEXT
        for child in children:
            child.text = text
    run_mutating(run, fresh_children)


@on_trees(2)
def test_set_utext(run_mutating, fresh_children):
    def run(children):
        text = UTEXT
        for child in children:
            child.text = text
    run_mutating(run, fresh_children)


############################################################
# Copying
############################################################

@ALL_TREES
@COPY_VARIANTS
def test_deepcopy(benchmark, children):
    def run():
        for child in islice(children, 0, 2**30, 7):
            copy.deepcopy(child)
    benchmark(run)


@ALL_TREES
@COPY_VARIANTS
def test_deepcopy_all(benchmark, root):
    benchmark(copy.deepcopy, root)


############################################################
# Serialisation and parsing
############################################################

@SERIAL_TREES
@text_variants(1)
def test_tostring_text_ascii(benchmark, root):
    benchmark(etree.tostring, root, method="text")


@SERIAL_TREES
@text_variants(1, 2)
def test_tostring_text_unicode(benchmark, root):
    benchmark(etree.tostring, root, method="text", encoding='unicode')


@SERIAL_TREES
@text_variants(1, 2)
def test_tostring_text_utf16(benchmark, root):
    benchmark(etree.tostring, root, method="text", encoding='UTF-16')


@pytest.mark.lxml_only
@SERIAL_TREES
@text_variants(1, 2)
def test_tostring_text_utf8_with_tail(benchmark, children):
    def run():
        for child in children:
            etree.tostring(child, method="text", encoding='UTF-8', with_tail=True)
    benchmark(run)


@SERIAL_TREES
@SERIAL_VARIANTS
def test_tostring_utf8(benchmark, root):
    benchmark(etree.tostring, root, encoding='UTF-8')


@SERIAL_TREES
@SERIAL_VARIANTS
def test_tostring_utf16(benchmark, root):
    benchmark(etree.tostring, root, encoding='UTF-16')


@SERIAL_TREES
@SERIAL_VARIANTS
def test_tostring_utf8_unicode_XML(benchmark, root):
    def run():
        xml = etree.tostring(root, encoding='UTF-8').decode('UTF-8')
        etree.XML(xml)
    benchmark(run)


@SERIAL_TREES
@SERIAL_VARIANTS
def test_write_utf8_parse_bytesIO(benchmark, root):
    def run():
        f = BytesIO()
        etree.ElementTree(root).write(f, encoding='UTF-8')
        f.seek(0)
        etree.parse(f)
    benchmark(run)


@SERIAL_TREES
@SERIAL_VARIANTS
def test_parse_bytesIO(benchmark, root_xml):
    def run():
        f = BytesIO(root_xml)
        etree.parse(f)
    benchmark(run)


@SERIAL_TREES
@SERIAL_VARIANTS
def test_XML(benchmark, root_xml):
    benchmark(etree.XML, root_xml)


@SERIAL_TREES
@SERIAL_VARIANTS
def test_iterparse_bytesIO(benchmark, root_xml):
    def run():
        f = BytesIO(root_xml)
        for event, element in etree.iterparse(f):
            pass
    benchmark(run)


@SERIAL_TREES
@SERIAL_VARIANTS
def test_iterparse_bytesIO_clear(benchmark, root_xml):
    def run():
        f = BytesIO(root_xml)
        for event, element in etree.iterparse(f):
            element.clear()
    benchmark(run)


############################################################
# Iterating and searching
############################################################

@ALL_TREES
def test_iter_all(benchmark, root):
    def run():
        all(el is not None for el in root.iter())
    benchmark(run)


@ALL_TREES
def test_iter_one_at_a_time(benchmark, root):
    def run():
        all(el is not None for el in islice(root.iter(), 2**30, None, 3))
    benchmark(run)


@ALL_TREES
def test_iter_islice(benchmark, root):
    def run():
        all(el is not None for el in islice(root.iter(), 10, 110))
    benchmark(run)


@ALL_TREES
def test_iter_tag(benchmark, root):
    def run():
        all(el is not None for el in islice(root.iter(SEARCH_TAG), 3, 10))
    benchmark(run)


@ALL_TREES
def test_iter_tag_all(benchmark, root):
    def run():
        all(el is not None for el in root.iter(SEARCH_TAG))
    benchmark(run)


@ALL_TREES
def test_iter_tag_one_at_a_time(benchmark, root):
    def run():
        all(el is not None for el in islice(root.iter(SEARCH_TAG), 2**30, None, 3))
    benchmark(run)


@ALL_TREES
def test_iter_tag_none(benchmark, root):
    def run():
        all(el is not None for el in root.iter("{ThisShould}NeverExist"))
    benchmark(run)


@ALL_TREES
def test_iter_tag_text(benchmark, root):
    def run():
        [e.text for e in root.iter(SEARCH_TAG)]
    benchmark(run)


@ALL_TREES
def test_findall(benchmark, root):
    benchmark(root.findall, ".//*")


@ALL_TREES
def test_findall_child(benchmark, root):
    benchmark(root.findall, ".//*/" + SEARCH_TAG)


@ALL_TREES
def test_findall_child_predicate(benchmark, root):
    benchmark(root.findall, f".//*[{SEARCH_TAG}]")


@ALL_TREES
def test_findall_tag(benchmark, root):
    benchmark(root.findall, ".//" + SEARCH_TAG)


@ALL_TREES
def test_findall_path(benchmark, root):
    benchmark(root.findall, ".//*[%s]/./%s/./*" % (SEARCH_TAG, SEARCH_TAG))


@pytest.mark.lxml_only
@ALL_TREES
def test_xpath_path(benchmark, root):
    ns, tag = SEARCH_TAG[1:].split('}')
    benchmark(root.xpath, ".//*[p:%s]/./p:%s/./*" % (tag, tag), namespaces={'p': ns})


@ALL_TREES
def test_iterfind(benchmark, root):
    def run():
        all(el is not None for el in root.iterfind(".//*"))
    benchmark(run)


@ALL_TREES
def test_iterfind_tag(benchmark, root):
    def run():
        all(el is not None for el in root.iterfind(".//" + SEARCH_TAG))
    benchmark(run)


@ALL_TREES
def test_iterfind_child_predicate(benchmark, root):
    def run():
        all(el is not None for el in root.iterfind(f".//*[{SEARCH_TAG}]"))
    benchmark(run)


@ALL_TREES
def test_iterfind_child_text_predicate(benchmark, root):
    def run():
        all(el is not None for el in root.iterfind(f".//*[{SEARCH_TAG} = '']"))
    benchmark(run)


@ALL_TREES
def test_iterfind_islice(benchmark, root):
    def run():
        all(el is not None for el in islice(root.iterfind(".//*"), 10, 110))
    benchmark(run)


@pytest.mark.lxml_only
@ALL_TREES
def test_xpath_single(benchmark, root):
    ns, tag = SEARCH_TAG[1:].split('}')
    xpath = etree.XPath('.//p:%s[1]' % tag, namespaces={'p': ns})
    benchmark(xpath, root)


@ALL_TREES
def test_find_single(benchmark, root):
    benchmark(root.find, ".//%s" % SEARCH_TAG)


@ALL_TREES
def test_iter_single(benchmark, root):
    def run():
        next(root.iter(SEARCH_TAG))
    benchmark(run)


@pytest.mark.lxml_only
@ALL_TREES
def test_xpath_two(benchmark, root):
    ns, tag = SEARCH_TAG[1:].split('}')
    xpath = etree.XPath('.//p:%s[position() < 3]' % tag, namespaces={'p': ns})
    benchmark(xpath, root)


@ALL_TREES
def test_iterfind_two(benchmark, root):
    def run():
        it = root.iterfind(".//%s" % SEARCH_TAG)
        next(it)
        next(it)
    benchmark(run)


@ALL_TREES
def test_iter_two(benchmark, root):
    def run():
        it = root.iter(SEARCH_TAG)
        next(it)
        next(it)
    benchmark(run)
