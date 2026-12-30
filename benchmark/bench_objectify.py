import pytest
from lxml import builder, etree, objectify

import trees
from trees import ALL_TREES, on_trees, text_variants

# The whole module needs lxml, so --lib=et deselects it.
pytestmark = pytest.mark.lxml_only

TEXT_FRAGMENT_COUNTS = (100, 1000, 10000)
TEXT_FRAGMENT_SIZES = pytest.mark.parametrize(
    "fragment_count", TEXT_FRAGMENT_COUNTS,
    ids=[f"fragments{count}" for count in TEXT_FRAGMENT_COUNTS])

_objectify_trees = {}


@pytest.fixture
def source_tree(tree_no, text_no, attrs_no):
    "The shared tree, parsed into objectify elements."
    key = (tree_no, text_no, attrs_no)
    if key not in _objectify_trees:
        parser = etree.XMLParser(remove_blank_text=True)
        parser.set_element_class_lookup(objectify.ObjectifyElementClassLookup())
        _objectify_trees[key] = etree.XML(trees.get_xml(*key), parser)
    return _objectify_trees[key]


@pytest.fixture
def children(source_tree):
    # Slicing an objectify element returns its same-tag siblings, not its children.
    return source_tree.getchildren()


@pytest.fixture
def text_fragments(fragment_count):
    "Small text fragments, prepared outside the timed benchmark."
    return tuple('fragment %d ' % i for i in range(fragment_count))


@pytest.fixture
def builder_text_factory():
    "The text-element factory from lxml.builder.ElementMaker."
    return builder.ElementMaker().text


@pytest.fixture
def objectify_text_factory():
    "The text-element factory from objectify.ElementMaker."
    return objectify.ElementMaker().text


def _assemble_text(factory, fragments):
    return factory(*fragments)


# The attribute lookups need a "{abc}zzzzz" child, which tree 3 does not have.
ATTRIBUTE_TREES = on_trees(1, 2, 4)


@ATTRIBUTE_TREES
def test_attribute(benchmark, root):
    def run():
        for i in range(3000):
            root.zzzzz
    benchmark(run)


@ATTRIBUTE_TREES
def test_attribute_assign_int(run_mutating, fresh_root):
    def run(root):
        for i in range(3000):
            root.XYZ = 5
    run_mutating(run, fresh_root)


@ATTRIBUTE_TREES
def test_attribute_assign_string(run_mutating, fresh_root):
    def run(root):
        for i in range(3000):
            root.XYZ = "5"
    run_mutating(run, fresh_root)


@ATTRIBUTE_TREES
def test_attribute_cached(benchmark, root):
    def run():
        cache = root.zzzzz
        for i in range(3000):
            root.zzzzz
    benchmark(run)


@ATTRIBUTE_TREES
def test_attributes_deep(benchmark, root):
    def run():
        for i in range(3000):
            root.zzzzz['{cdefg}a00001']
    benchmark(run)


@ATTRIBUTE_TREES
def test_attributes_deep_cached(benchmark, root):
    def run():
        cache1 = root.zzzzz
        cache2 = cache1['{cdefg}a00001']
        for i in range(3000):
            root.zzzzz['{cdefg}a00001']
    benchmark(run)


@ATTRIBUTE_TREES
def test_objectpath(benchmark, root):
    def run():
        path = objectify.ObjectPath(".zzzzz")
        for i in range(3000):
            path(root)
    benchmark(run)


@ATTRIBUTE_TREES
def test_objectpath_deep(benchmark, root):
    def run():
        path = objectify.ObjectPath(".zzzzz.{cdefg}a00001")
        for i in range(3000):
            path(root)
    benchmark(run)


@ATTRIBUTE_TREES
def test_objectpath_deep_cached(benchmark, root):
    def run():
        cache1 = root.zzzzz
        cache2 = cache1['{cdefg}a00001']
        path = objectify.ObjectPath(".zzzzz.{cdefg}a00001")
        for i in range(3000):
            path(root)
    benchmark(run)


@ALL_TREES
@text_variants(0, 1, 2)
def test_annotate(run_mutating, fresh_root):
    def run(root):
        objectify.annotate(root)
    run_mutating(run, fresh_root)


@ALL_TREES
def test_descendantpaths(benchmark, root):
    benchmark(root.descendantpaths)


@ATTRIBUTE_TREES
@text_variants(1)
def test_type_inference(benchmark, root):
    def run():
        el = root.aaaaa
        for i in range(1000):
            el.getchildren()
    benchmark(run)


@ATTRIBUTE_TREES
@text_variants(1)
def test_type_inference_annotated(run_mutating, fresh_root):
    def run(root):
        el = root.aaaaa
        objectify.annotate(el)
        for i in range(1000):
            el.getchildren()
    run_mutating(run, fresh_root)


@ALL_TREES
def test_elementmaker(benchmark, children):
    def run():
        E = objectify.E
        for child in children:
            root = E.this(
                "test",
                E.will(
                    E.do("nothing"),
                    E.special,
                )
            )
    benchmark(run)


@TEXT_FRAGMENT_SIZES
def test_builder_elementmaker_text_fragments(benchmark, builder_text_factory, text_fragments):
    benchmark(_assemble_text, builder_text_factory, text_fragments)


@TEXT_FRAGMENT_SIZES
def test_objectify_elementmaker_text_fragments(benchmark, objectify_text_factory, text_fragments):
    benchmark(_assemble_text, objectify_text_factory, text_fragments)
