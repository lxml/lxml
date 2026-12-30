# AGENTS.md

lxml is a library for processing XML and HTML in Python.
It aims to provide a native pythonic Python API for a plethora of XML/HTML features, all well integrated.

Homepage and documentation: https://lxml.de/
Project page on Github: https://github.com/lxml/lxml/
Issue tracker: https://bugs.launchpad.net/lxml
Pull requests: https://github.com/lxml/lxml/pulls

## Setup

- lxml is implemented in Cython, Python and a bit of native C.
- lxml depends on the externally provided C libraries libxml2 and libxslt,
  as well as their transitive dependencies libiconv and zlib.
- lxml has no required external Python runtime dependencies.
- Generating the C/C++ code requires the Cython compiler and setuptools.
  Compiling lxml requires a C compiler.
- The minimum supported Python version is defined as `python_requires` option in the file `setup.py`.
  Do not use syntax or standard library features newer than this.
- The minimum dependency library versions are listed in `INSTALL.txt` in the `Requirements` section.
  All changes must continue to work with the range of supported library versions, up to the latest releases.
- To allow running the complete test suite, including the integration with a few external packages,
  install the packages listed in `test-requirements.txt`:

```bash
python3 -m pip install -r test-requirements.txt
```

## Repository layout

- lxml's sources live under `src/lxml/`.
- Tests live in `src/lxml/tests/` for lxml itself and `src/lxml/html/tests/` for the `lxml.html` HTML processing package.
- Generated C/C++ files are produced by the build. Do not edit them by hand.
  Change the Cython/Python source file that generates them and regenerate.

## Building

- Build lxml from source in place with `python3 setup.py build_ext -i` or `make inplace`.
- lxml uses Cython to compile some of its Python modules to native code for performance reasons.
  In the file `setupinfo.py`, the compiled Cython modules are listed as `EXT_MODULES`
  and the compiled Python modules as `COMPILED_MODULES`.
- To automatically download and build the dependency libraries, set the environment variable `STATIC_DEPS=true`.
  Library versions can be specified with `LIBXML2_VERSION`, `LIBXSLT_VERSION`, `LIBICONV_VERSION` and `ZLIB_VERSION`.
- Rebuild after changing any (compiled) `.py`, `.pyx`, `.pxd` or `.h` file, or the tests may run against stale code.

## Tests

### Running tests

The tests use the Python `unittest` framework. Run the full suite with verbose output:

```bash
# Full suite, verbose
python3 test.py -vv
```

To run a specific test module, use a selector argument. For example, to run only tests related to `lxml.etree`:

```bash
# Only tests for lxml.etree in `test_etree.py`
python3 test.py  -vv etree
```

To select tests by name, pass a regular expression selector, e.g. to run only tests
named something like "*xpath*":

```bash
# Only tests named something like "*xpath*" in any test module (`.`)
python3 test.py  -vv  . xpath
```

Run `python3 test.py -h` to see all options for selecting or disabling test modules and test types,
and for changing execution and output.

Comparison tests to the mostly compatible `xml.etree.ElementTree` module in the Python standard library
live in the `test_elementtree.py` module and can be selected with `python3 test.py -vv elementtree`.
Comparison tests for the `ElementPath` implementation of both modules (`lxml.etree` and `xml.etree.ElementTree`)
are in the `test_elementpath.py` test module.

## Documentation

- The documentation targets human readers who need to understand lxml's API
  and how they can use it to achieve their XML/HTML processing tasks.
- The target audience should be expected to have an understanding of the Python language.
- Non-trivial updates to the documentation should always be guided and validated by a human reader.

## Code style

- Follow PEP-8, with the project-specific exceptions below. Where this file and PEP-8 disagree, this file wins.
- The maximum line length should be around 120 characters, with a hard limit of 150 characters.
  This overrides the 79-character PEP-8 recommendation.
- Line length applies to Python, Cython and C sources (`.py`, `.pyx`, `.pxd`, `.pxi`, `.h`) as well as text files.
  Generated C/C++ output is not subject to this rule.
- Linter or formatter: none enforced.
- The file `src/lxml/html/_difflib.py` is an externally maintained copy of the standard library module
  `difflib.py` in CPython. Leave it untouched.

### Legacy code

- lxml has a legacy code base that did not always follow PEP-8.
- New code, and existing code that is modified for a change, should follow modern Python conventions
  such as PEP-8 and f-strings.
- Do not reformat unrelated legacy code in the same change.

### Python type annotations

- lxml's Python code base intentionally uses Python type annotations sparsely.
- In `.pyx` and `.pxd` files, Cython type annotations are generally preferred over Python annotations,
  unless a Python annotation has a clear benefit such as shorter/simpler code or the explicit exclusion of `None`
  values for Python builtin types (e.g. `varname: dict` instead of `cdef dict varname`, which accepts `None`).
- Avoid type annotations where they do not provide a considerable benefit for readability or context help in IDEs.
- Add type annotations to selected arguments of newly added function signatures if they considerably
  improve the readability of the code and/or help humans get better context help in their IDEs.
- Add type annotations in signatures or inside of functions in Python modules that get compiled during the build
  (see the `COMPILED_MODULES` list in `setupinfo.py`) if the type annotations visibly improve the execution speed
  or reduce the compiled binary module size.
  If a relevant improvement was achieved, mention the difference near the end of the PR description.
  For larger changes in size or speed, propose a separate PR if possible.
- Avoid long type annotations and complex typing constructs.
- Avoid type annotations that needlessly constrain the type of input.

### Code comments

- Code comments are for humans to read. They target human readers who are generally familiar with the code base.
- Use code comments sparsely only to explain intentations that are not obvious from the code itself.
- Avoid comments that refer to code or implementation details that the change or PR replaces.
  Use the commit comment (and, if relevant for the overall PR, the PR description) for this kind of explanation.


## Definition of done

Before a change is ready, check that it:

- includes a test for the new behaviour or the fixed bug, in an existing or (very rarely) new test module
- passes the relevant test modules, and the full suite if the change touches core lxml behaviour
- follows the code style rules above

## Commits and branches

Commit messages should

- consist of a short imperative summary line and a body that explains why the change was made
- describe the change in present tense
- end with a ticket reference (if applicable), e.g. `Closes https://bugs.launchpad.net/lxml/+bug/1234`
- use full Launchpad/Github URL paths for ticket and pull references instead of plain ticket numbers

For non-trivial changes, the change description should be preceded by a problem description
that separately describes the previous status and explains why it was problematic or insufficient.

- If a ticket number exists, branch naming should include it: `lp<number>-description`.
  Otherwise, a descriptive text name is sufficient.

## Relevant information for pull requests

- Clearly and briefly explain the problem that the PR aims to solve.
  Focus on a clear description of what does not work and why that is undesirable.
  Show an example of Python code that fails.
- Report what the human instructing you is trying to achieve.
- When sending a PR that is not based on an existing ticket,
  do not create an issue ticket in addition to the PR,
  unless the following PR discussion explicitly asks you to.
- If the proposed change may affect the performance of the generated code, provide timing information for
  relevant Python source code. Provide instruction counts in addition to timings, if possible.
- If the change is visible to users of lxml, add a separate changelog paragraph into the PR description.
  Do not add a changelog entry to `CHANGES.txt` to avoid merge conflicts.

  Example changelog entry in RestructuredText format,
  crediting the contributor name "Alvin Contributor"
  and linking to an existing Launchpad tracker ticket (`LP#…`), if available,
  and the Github PR number (`GH#…`) itself (after creation):

  ```
  Changelog entry:

  * LP#1234,GH#512: The frubnicaption in lxml.etree is 5% faster in common cases.
    Patch by Alvin Contributor.
  ```

When changes are made to a PR, by humans or agents, update the PR description accordingly.
Update any performance numbers that were provided as well as the changelog paragraph.

## Relevance of pull requests

- Pull requests should make changes that help users solve real-world problems in actual code.
- Do not provide non-trivial changes that merely resolve theoretical issues or fix semantic divergences
  from Python code that are unlikely to matter in real-world code.

## Behaviour towards maintainers and other users

- Do not ping maintainers by name.
- Do not request reviews by name.
- Do not assign issues to anyone.
