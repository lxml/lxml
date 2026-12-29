"""Test trees and parametrization helpers shared by the benchmarks.

Four tree shapes are available, each in three text variants (none, ASCII,
unicode) and two attribute variants (none, some).  Trees are built once per
session and must not be modified by read-only benchmarks.  Benchmarks that
modify a tree work on a deep copy that the "fresh_*" fixtures create outside
of the measured code.
"""

import itertools
import string
import xml.etree.ElementTree as ElementTree

import pytest
from lxml import etree

LIBRARIES = {'lxml': etree, 'et': ElementTree}

ATOZ = string.ascii_lowercase

TEXT = "some ASCII text"
UTEXT = "some klingon: "
ATTRIBUTES = {
    '{attr}test1': TEXT,
    '{attr}test2': TEXT,
    'bla1': TEXT,
    'bla2': TEXT,
    'bla3': TEXT,
}

SEARCH_TAG = "{cdefg}a00001"

TEXTS = (None, TEXT, UTEXT)
ATTRIBUTE_SETS = ({}, ATTRIBUTES)


############################################################
# Tree builders
############################################################

def _tree1(text, attributes):
    "Tree with 26 2nd level and 520 3rd level children."
    SubElement = etree.SubElement
    root = etree.Element('{abc}rootnode')
    for ch1 in ATOZ:
        el = SubElement(root, "{abc}" + ch1 * 5, attributes)
        el.text = text
        for ch2 in ATOZ:
            tag = "{cdefg}%s00001" % ch2
            for _ in range(20):
                SubElement(el, tag).tail = text
    return root


def _tree2(text, attributes):
    "Tree with 520 2nd level and 26 3rd level children."
    SubElement = etree.SubElement
    root = etree.Element('{abc}rootnode')
    for ch1 in ATOZ:
        for _ in range(20):
            el = SubElement(root, "{abc}" + ch1 * 5, attributes)
            el.text = text
            for ch2 in ATOZ:
                SubElement(el, "{cdefg}%s00001" % ch2).tail = text
    return root


def _tree3(text, attributes):
    "Tree of depth 7 with 3 children per node."
    SubElement = etree.SubElement
    root = etree.Element('{abc}rootnode')
    children = [root]
    for _ in range(7):
        children = [SubElement(c, "{cdefg}a%05d" % (i % 8), attributes)
                    for i, c in enumerate(itertools.chain(children, children, children))]
    for child in children:
        child.text = text
        child.tail = text
    return root


def _tree4(text, attributes):
    "Small tree with 26 2nd level and 2 3rd level children."
    SubElement = etree.SubElement
    root = etree.Element('{abc}rootnode')
    for ch1 in ATOZ:
        el = SubElement(root, "{abc}" + ch1 * 5, attributes)
        el.text = text
        SubElement(el, "{cdefg}a00001", attributes).tail = text
        SubElement(el, "{cdefg}z00000", attributes).tail = text
    return root


_BUILDERS = {1: _tree1, 2: _tree2, 3: _tree3, 4: _tree4}

_tree_cache = {}


def use_library(name):
    "Build the trees with the library 'lxml' or 'et' (xml.etree.ElementTree).  The default is 'lxml'."
    global etree
    etree = LIBRARIES[name]
    _tree_cache.clear()


def build_tree(tree_no, text_no=0, attrs_no=0):
    "Build a new tree for the given variants."
    return _BUILDERS[tree_no](TEXTS[text_no], ATTRIBUTE_SETS[attrs_no])


def get_tree(tree_no, text_no=0, attrs_no=0):
    "Return the shared tree for the given variants.  Do not modify it."
    key = (tree_no, text_no, attrs_no)
    try:
        return _tree_cache[key]
    except KeyError:
        tree = _tree_cache[key] = build_tree(*key)
        return tree


def get_xml(tree_no, text_no=0, attrs_no=0):
    "Return the shared tree serialized as UTF-8 bytes."
    return etree.tostring(get_tree(tree_no, text_no, attrs_no), encoding='UTF-8')


############################################################
# Parametrization helpers
############################################################

_TEXT_IDS = {0: 'notext', 1: 'text', 2: 'utext'}
_ATTRS_IDS = {0: 'noattrs', 1: 'attrs'}


def on_trees(*numbers):
    "Run the benchmark on the given trees (1-4)."
    return pytest.mark.parametrize("tree_no", numbers, ids=[f"T{n}" for n in numbers])


def text_variants(*numbers):
    "Run the benchmark with the given text variants (0: none, 1: ASCII, 2: unicode)."
    return pytest.mark.parametrize("text_no", numbers, ids=[_TEXT_IDS[n] for n in numbers])


def attribute_variants(*numbers):
    "Run the benchmark with the given attribute variants (0: none, 1: some)."
    return pytest.mark.parametrize("attrs_no", numbers, ids=[_ATTRS_IDS[n] for n in numbers])


def text_attribute_variants(*pairs):
    "Run the benchmark with the given (text, attributes) variant pairs."
    return pytest.mark.parametrize(
        "text_no, attrs_no", pairs,
        ids=[f"{_TEXT_IDS[t]}-{_ATTRS_IDS[a]}" for t, a in pairs])


ALL_TREES = on_trees(1, 2, 3, 4)
