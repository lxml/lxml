import pytest
from lxml import etree

from trees import ALL_TREES

# The whole module needs lxml, so --lib=et deselects it.
pytestmark = pytest.mark.lxml_only


@ALL_TREES
def test_xpath_class(benchmark, children):
    def run():
        xpath = etree.XPath("./*[1]")
        for child in children:
            xpath(child)
    benchmark(run)


@ALL_TREES
def test_xpath_class_repeat(benchmark, children):
    def run():
        for child in children:
            xpath = etree.XPath("./*[1]")
            xpath(child)
    benchmark(run)


@ALL_TREES
def test_xpath_element(benchmark, root):
    def run():
        xpath = etree.XPathElementEvaluator(root)
        for child in root:
            xpath("./*[1]")
    benchmark(run)


@ALL_TREES
def test_xpath_method(benchmark, children):
    def run():
        for child in children:
            child.xpath("./*[1]")
    benchmark(run)


@ALL_TREES
def test_multiple_xpath_or(benchmark, children):
    def run():
        xpath = etree.XPath(".//p:a00001|.//p:b00001|.//p:c00001", namespaces={'p': 'cdefg'})
        for child in children:
            xpath(child)
    benchmark(run)


@ALL_TREES
def test_multiple_iter_tag(benchmark, children):
    def run():
        for child in children:
            list(child.iter("{cdefg}a00001"))
            list(child.iter("{cdefg}b00001"))
            list(child.iter("{cdefg}c00001"))
    benchmark(run)


def return_child(_, elements):
    if elements:
        return elements[0][0]
    else:
        return ()


@ALL_TREES
def test_xpath_old_extensions(benchmark, children):
    extensions = {("test", "child"): return_child}

    def run():
        xpath = etree.XPath("t:child(.)", namespaces={"t": "test"}, extensions=extensions)
        for child in children:
            xpath(child)
    benchmark(run)


@ALL_TREES
def test_xpath_extensions(benchmark, children):
    def run():
        etree.FunctionNamespace("testns")["t"] = return_child
        try:
            xpath = etree.XPath("test:t(.)", namespaces={"test": "testns"})
            for child in children:
                xpath(child)
        finally:
            del etree.FunctionNamespace("testns")["t"]
    benchmark(run)
