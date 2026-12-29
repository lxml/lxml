lxml benchmarks
===============

The benchmarks are pytest tests that use the ``benchmark`` fixture. pytest-benchmark
runs them.

Setup
-----

Build lxml in place and install the benchmark dependencies::

    python -m pip install -r requirements.txt -r benchmark-requirements.txt
    make inplace

``make bench`` builds lxml in place, runs every benchmark with pytest-benchmark
and prints a table of timings. pytest-benchmark calibrates the number of rounds
for each benchmark, so a benchmark runs many times. The build never uses coverage
tracing. ``BENCHFLAGS`` passes extra options to pytest, for example
``make bench BENCHFLAGS="-k xpath"``.

``python -m pytest benchmark --benchmark-disable`` calls each benchmark once
without timing it, which checks that the benchmarks work. Run it with
``PYTHONPATH=src`` for an in-place build.

Compare two versions locally
----------------------------

1. Save the timings of the baseline, for example on ``master``::

       make bench-save

2. Switch to your change and compare::

       make bench-compare

``bench-compare`` builds lxml in place, runs the benchmarks and compares them with the
latest saved run. It exits with an error if a benchmark is more than 15% slower
in its fastest round. Choose another threshold with
``make bench-compare BENCH_THRESHOLD=mean:5%``. The format is ``STAT:PERCENT``,
as in the pytest-benchmark option ``--benchmark-compare-fail``.

The saved runs are in ``.benchmarks/``. Timings on a laptop are noisy, so close other
programs and repeat a run before trusting a small difference.

Refresh the timings in the documentation
----------------------------------------

``doc/performance.txt`` (published as ``performance.html``) lists timings for lxml
and for ``xml.etree.ElementTree`` ("cET"), plus the tree setup times::

    make bench-docs

This builds lxml in place, runs the benchmarks for both libraries and rewrites the
numbers in ``doc/performance.txt``. The raw results are in ``.benchmarks/doc/``.
Review the diff, because the numbers depend on the machine. It takes a while, as
pytest-benchmark calibrates each benchmark.

The make target uses these options, which also work directly:

- ``--lib=et`` runs the etree benchmarks against ``xml.etree.ElementTree``. Benchmarks
  that need lxml (XPath, XSLT, objectify and the lxml-only parts of the etree API) are
  marked ``lxml_only`` and deselected. The default is ``--lib=lxml``.
- ``--setup-times`` adds the tree setup benchmarks of ``bench_setup.py``. They fill
  the setup grid of the page and stay off by default, because regression checks do not
  need them.
- ``--benchmark-json=FILE`` saves the results for ``doc/update_performance_results.py``.
  The make target does not use ``--benchmark-save``, so it leaves the baseline of
  ``bench-compare`` alone.

The script matches results to the lines of the page by benchmark name, tree and
configuration. It leaves a line unchanged and prints it if the run has no matching
benchmark, for example for combinations that the pytest benchmarks no longer run.

The benchmark workflow on pull requests
---------------------------------------

The ``Benchmarks`` workflow runs on every pull request and every push that changes the
sources, the benchmarks or the build. For Python 3.15, 3.15t
and 3.12 it builds ``origin/master`` in place and saves the timings, builds the
checked out revision and compares it with the saved timings. The comparison table is in
the job summary, and the raw timings and the log are artifacts of the run. The job does
not fail if a benchmark gets slower, because timings on shared runners are noisy.

Write a benchmark
-----------------

- Put benchmarks in ``bench_*.py`` and name the functions ``test_*``.
- Time only the operation. Build trees with the fixtures in ``conftest.py`` and
  the helpers in ``trees.py``. The trees are shared between benchmarks, so a
  benchmark must not change them.
- Use the ``run_mutating`` fixture for benchmarks that modify a tree. It calls the
  benchmark with a fresh copy of the tree for each round and keeps the copy out of the timing.
- Keep the number of parameter combinations small, because pytest-benchmark runs each
  benchmark many times.
