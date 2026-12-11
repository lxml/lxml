import copy

import pytest

import trees

# Rounds for benchmarks that modify their tree.  pytest-benchmark runs one
# fresh tree per round.
MUTATING_ROUNDS = 200


def pytest_addoption(parser):
    parser.addoption(
        "--lib", choices=("lxml", "et"), default="lxml",
        help="Run the etree benchmarks with lxml.etree (default) or xml.etree.ElementTree. "
             "Benchmarks that use lxml-only features are deselected for 'et'.")
    parser.addoption(
        "--setup-times", action="store_true",
        help="Also run the benchmarks that time the tree setup, for doc/performance.txt.")


def pytest_configure(config):
    trees.use_library(config.getoption("lib"))


def pytest_collection_modifyitems(config, items):
    excluded = []
    if config.getoption("lib") == "et":
        excluded.append("lxml_only")
    if not config.getoption("setup_times"):
        excluded.append("setup_times")

    selected, deselected = [], []
    for item in items:
        is_excluded = any(item.get_closest_marker(name) for name in excluded)
        (deselected if is_excluded else selected).append(item)
    if deselected:
        config.hook.pytest_deselected(items=deselected)
        items[:] = selected


@pytest.hookimpl(optionalhook=True)
def pytest_benchmark_update_json(config, benchmarks, output_json):
    # Tells doc/update_performance_results.py which library the timings are for.
    output_json["library"] = config.getoption("lib")


def pytest_report_header(config):
    if config.getoption("lib") == "et":
        return "xml.etree.ElementTree from %s" % trees.etree.__file__
    import lxml.etree
    return "lxml %s (libxml2 %s) from %s" % (
        lxml.etree.__version__,
        '.'.join(map(str, lxml.etree.LIBXML_VERSION)),
        lxml.etree.__file__,
    )


@pytest.fixture
def text_no():
    "Text variant of the tree: 0 for none, 1 for ASCII, 2 for unicode."
    return 0


@pytest.fixture
def attrs_no():
    "Attribute variant of the tree: 0 for none, 1 for some."
    return 0


@pytest.fixture
def source_tree(tree_no, text_no, attrs_no):
    "The shared tree that fresh copies are made from."
    return trees.get_tree(tree_no, text_no, attrs_no)


@pytest.fixture
def root(source_tree):
    "The shared tree for benchmarks that do not modify it."
    return source_tree


@pytest.fixture
def children(source_tree):
    "The root children of the shared tree, for benchmarks that do not modify it."
    return source_tree[:]


@pytest.fixture
def root_xml(tree_no, text_no, attrs_no):
    "The shared tree serialized as UTF-8 bytes."
    return trees.get_xml(tree_no, text_no, attrs_no)


@pytest.fixture
def fresh_root(source_tree):
    "Setup function for `run_mutating()` that provides a copy of the tree."
    def setup():
        return (copy.deepcopy(source_tree),), {}
    return setup


@pytest.fixture
def fresh_children(source_tree):
    "Setup function for `run_mutating()` that provides the root children of a copy of the tree."
    def setup():
        return (copy.deepcopy(source_tree)[:],), {}
    return setup


@pytest.fixture
def run_mutating(benchmark):
    """Benchmark a function that modifies its argument.

    Call it as `run_mutating(function, setup)`.  Before each measured call, `setup()`
    returns the `(args, kwargs)` for it.  The setup is not measured.
    """
    def run(target, setup):
        return benchmark.pedantic(target, setup=setup, rounds=MUTATING_ROUNDS, warmup_rounds=1)
    return run
