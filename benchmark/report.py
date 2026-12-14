"""Write pytest-benchmark JSON comparisons as a Markdown table."""

import argparse
import json


def read_benchmarks(filename):
    with open(filename) as report_file:
        report = json.load(report_file)
    return {
        result["fullname"]: result
        for result in report["benchmarks"]
    }


def time_unit(results):
    values = [
        result["stats"][metric]
        for report in results
        for result in report.values()
        for metric in ("min", "median")
    ]
    largest = max(values)
    if largest >= 1:
        return "s", 1
    if largest >= 1e-3:
        return "ms", 1e-3
    if largest >= 1e-6:
        return "µs", 1e-6
    return "ns", 1e-9


def display_name(result):
    name = result["name"]
    return name.removeprefix("test_")


def format_time(result, metric, scale):
    if result is None:
        return ""
    return f"{result['stats'][metric] / scale:.4f}"


def format_change(baseline, current, metric):
    if baseline is None or current is None:
        return ""
    base_time = baseline["stats"][metric]
    if base_time == 0:
        return ""
    change = (current["stats"][metric] / base_time - 1) * 100
    return f"{change:+.1f}%{warn_difference(change, max_margin=5)}"


def warn_difference(difference, max_margin):
    abs_difference = abs(difference)
    is_better = difference < 0

    if abs_difference < max_margin:
        return ''
    elif abs_difference < max_margin * 2:
        return ' \N{BLACK MEDIUM DOWN-POINTING TRIANGLE}' if is_better else ' \N{UP-POINTING RED TRIANGLE}'
    elif abs_difference < max_margin * 3:
        return ' \N{LARGE GREEN CIRCLE}' if is_better else ' \N{LARGE RED CIRCLE}'
    else:
        return ' \N{LARGE GREEN SQUARE}' if is_better else ' \N{LARGE RED SQUARE}'


def generate_markdown(baseline, current):
    unit, scale = time_unit((baseline, current))
    headers = [
        "Benchmark", f"Base min ({unit})", f"HEAD min ({unit})", "Δ min",
        f"Base median ({unit})", f"HEAD median ({unit})", "Δ median",
    ]
    rows = []
    for fullname in sorted(baseline.keys() | current.keys()):
        base_result = baseline.get(fullname)
        current_result = current.get(fullname)
        name = display_name(current_result or base_result).replace("|", "\\|")
        rows.append([
            name,
            format_time(base_result, "min", scale),
            format_time(current_result, "min", scale),
            format_change(base_result, current_result, "min"),
            format_time(base_result, "median", scale),
            format_time(current_result, "median", scale),
            format_change(base_result, current_result, "median"),
        ])

    yield "| " + " | ".join(headers) + " |\n"
    yield "| " + " | ".join("---" for _ in headers) + " |\n"
    for row in rows:
        yield "| " + " | ".join(row) + " |\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", help="pytest-benchmark JSON from the base run")
    parser.add_argument("current", help="pytest-benchmark JSON from the HEAD run")
    args = parser.parse_args()

    baseline = read_benchmarks(args.baseline)
    current = read_benchmarks(args.current)
    print("".join(generate_markdown(baseline, current)), end="")


if __name__ == "__main__":
    main()
