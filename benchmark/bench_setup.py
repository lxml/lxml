"""Tree setup times, the grid in doc/performance.txt.

These benchmarks add 24 benchmarks that regression checks do not need, so they
only run with ``--setup-times``.
"""

import pytest

import trees
from trees import ALL_TREES, attribute_variants, text_variants

pytestmark = pytest.mark.setup_times


@ALL_TREES
@text_variants(0, 1, 2)
@attribute_variants(0, 1)
def test_build_tree(benchmark, tree_no, text_no, attrs_no):
    benchmark(trees.build_tree, tree_no, text_no, attrs_no)
