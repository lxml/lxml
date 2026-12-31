"""Update the timings in doc/performance.txt from pytest-benchmark JSON files.

Run the benchmarks once per library and save the timings, then pass the files
to this script (see benchmark/README.rst or ``make bench-docs``)::

    python -m pytest benchmark --setup-times --benchmark-json=lxml.json
    python -m pytest benchmark --setup-times --benchmark-json=et.json --lib=et
    python doc/update_performance_results.py lxml.json et.json

The page uses the result lines of the old benchmark runner, for example
``lxe: tostring_utf16 (SATR T1) 12.3456 msec/pass``.  The four letters of the
configuration are the text variant (``-``, ``S`` or ``U``), the attribute
variant (``-`` or ``A``), ``X`` for a serialised input or ``T`` for a tree, and
``C`` for a list of children or ``R`` for the root.  They are derived from the
benchmark parameters and fixtures.  Lines without a matching result stay
unchanged.
"""

import argparse
import ast
import json
import pathlib
import re

DOC_FILE = pathlib.Path(__file__).with_name("performance.txt")
BENCHMARK_DIR = pathlib.Path(__file__).parent.parent / "benchmark"

# The library names in the page.
LIBRARY_LABELS = {'lxml': 'lxe', 'et': 'cET'}

# The old runner cut benchmark names to 28 characters.
NAME_LENGTH = 28

# Benchmarks that use two trees and have no "tree_no" parameter.
TREE_SETS = {
    'append_from_document': 'T3,T4',
    'insert_from_document': 'T3,T4',
}

# The text and attribute variants of the setup time grid, in column order.
SETUP_COLUMNS = [(0, 0), (1, 0), (2, 0), (0, 1), (1, 1), (2, 1)]
SETUP_BENCHMARK = 'build_tree'

TEXT_CODES = '-SU'
ATTRIBUTE_CODES = '-A'

_parse_result_line = re.compile(
    r"\s*(?P<library>\w+):\s*(?P<name>\w+)\s+\((?P<config>[-\w]+\s[\w,]+)\s*\)"
    r"(?P<space>\s+)(?P<time>[0-9.]+)\s+msec/pass"
).match

_is_setup_header = re.compile(r"\s*(?P<library>\w+):\s+--\s+S-\s+U-\s+-A\s+SA\s+UA\s*$").match
_parse_setup_row = re.compile(r"(?P<prefix>\s+T(?P<tree>\d):\s+)[0-9.]+(?:\s+[0-9.]+)*\s*$").match


def read_fixture_flags():
    """Return {name: (serialized, children)} for the benchmarks.

    A benchmark that uses the "root_xml" fixture works on serialised XML, and one that
    uses a "children" fixture works on a list of the root children.
    """
    flags = {}
    for path in sorted(BENCHMARK_DIR.glob("bench_*.py")):
        for node in ast.parse(path.read_text()).body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                args = {arg.arg for arg in node.args.args}
                flags[node.name[len("test_"):]] = (
                    'root_xml' in args, bool(args & {'children', 'fresh_children'}))
    return flags


def make_key(label, name, params, flags):
    "Return the (library, name, config) key that the page uses for a benchmark."
    serialized, children = flags[name]
    text_no, attrs_no = params.get('text_no', 0), params.get('attrs_no', 0)
    trees = 'T%d' % params['tree_no'] if 'tree_no' in params else TREE_SETS[name]
    config = "%s%s%s%s %s" % (
        TEXT_CODES[text_no], ATTRIBUTE_CODES[attrs_no],
        'X' if serialized else 'T', 'C' if children else 'R', trees)
    return label, name[:NAME_LENGTH], config


def read_benchmark_results(benchmark_files):
    """Read the timings of the JSON files.

    Return the msec per pass by (library, name, config) key, and the setup times in
    seconds by (library, tree number, text variant, attribute variant).
    """
    flags = read_fixture_flags()
    results = {}
    setup_times = {}
    for file_path in benchmark_files:
        with open(file_path) as f:
            data = json.load(f)
        try:
            label = LIBRARY_LABELS[data['library']]
        except KeyError:
            raise SystemExit(
                f"{file_path} has no known 'library' entry. "
                "Save it from a run of the lxml benchmark suite.") from None

        for benchmark in data['benchmarks']:
            name = benchmark['name'].split('[')[0][len("test_"):]
            params = benchmark['params'] or {}
            best = benchmark['stats']['min']
            if name == SETUP_BENCHMARK:
                setup_times[label, params['tree_no'], params['text_no'], params['attrs_no']] = best
            else:
                results[make_key(label, name, params, flags)] = 1000.0 * best  # msec

    return results, setup_times


def _format_time(value, width):
    return ("%.4f" % value).rjust(width)


def update_results(text_file, results, setup_times, not_updated):
    """Generate the lines of the text file with updated timings.

    Append a description of each timing that has no result to "not_updated".
    """
    setup_library = None
    with open(text_file) as f:
        for line in f:
            header = _is_setup_header(line)
            if header:
                setup_library = header['library']
                yield line
                continue

            row = _parse_setup_row(line) if setup_library else None
            if row:
                tree = int(row['tree'])
                try:
                    times = [setup_times[setup_library, tree, tn, an] for tn, an in SETUP_COLUMNS]
                except KeyError:
                    not_updated.append(f"setup times of {setup_library} T{tree}")
                    yield line
                else:
                    yield row['prefix'] + ' '.join(_format_time(t, 6) for t in times) + '\n'
                continue
            setup_library = None

            match = _parse_result_line(line)
            if not match:
                yield line
                continue

            d = match.groupdict()
            try:
                new_time = results[d['library'], d['name'], d['config']]
            except KeyError:
                not_updated.append(f"{d['library']}: {d['name']} ({d['config']})")
                yield line
            else:
                # Keep the column of the unit, with at least one space before the number.
                new_text = _format_time(new_time, len(d['space']) + len(d['time']))
                if not new_text.startswith(' '):
                    new_text = ' ' + new_text
                yield line[:match.start('space')] + new_text + line[match.end('time'):]


def main(benchmark_files, doc_file=DOC_FILE):
    results, setup_times = read_benchmark_results(benchmark_files)
    if not results and not setup_times:
        raise SystemExit("No benchmark results or setup times found in the input files.")

    print("Found %d benchmark results and %d setup times" % (len(results), len(setup_times)))
    not_updated = []
    new_text = "".join(update_results(doc_file, results, setup_times, not_updated))
    for description in not_updated:
        print("Failed to update benchmark results of %s" % description)
    with open(doc_file, 'w') as f:
        f.write(new_text)
    print("Updated benchmark results in %s, %d not updated" % (doc_file, len(not_updated)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("benchmark_files", nargs="+", help="JSON files from pytest-benchmark, one per library")
    parser.add_argument("--doc-file", default=DOC_FILE, help="the text file to update (default: %(default)s)")
    args = parser.parse_args()
    main(args.benchmark_files, args.doc_file)
