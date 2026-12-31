"""
Test cases related to RelaxNG parsing and validation
"""


import gc
import threading
import unittest

from .common_imports import (
    etree, BytesIO, _bytes, HelperTestCase, fileInTestDir, make_doctest, skipif
)

try:
    import rnc2rng
except ImportError:
    rnc2rng = None


class ETreeRelaxNGTestCase(HelperTestCase):
    def test_relaxng(self):
        tree_valid = self.parse('<a><b></b></a>')
        tree_invalid = self.parse('<a><c></c></a>')
        schema = self.parse('''\
<element name="a" xmlns="http://relaxng.org/ns/structure/1.0">
  <zeroOrMore>
     <element name="b">
       <text />
     </element>
  </zeroOrMore>
</element>
''')
        schema = etree.RelaxNG(schema)
        self.assertTrue(schema.validate(tree_valid))
        self.assertFalse(schema.error_log.filter_from_errors())

        self.assertFalse(schema.validate(tree_invalid))
        self.assertTrue(schema.error_log.filter_from_errors())

        self.assertTrue(schema.validate(tree_valid))             # repeat valid
        self.assertFalse(schema.error_log.filter_from_errors())  # repeat valid

    def test_relaxng_stringio(self):
        tree_valid = self.parse('<a><b></b></a>')
        tree_invalid = self.parse('<a><c></c></a>')
        schema_file = BytesIO(b'''\
<element name="a" xmlns="http://relaxng.org/ns/structure/1.0">
  <zeroOrMore>
     <element name="b">
       <text />
     </element>
  </zeroOrMore>
</element>
''')
        schema = etree.RelaxNG(file=schema_file)
        self.assertTrue(schema.validate(tree_valid))
        self.assertFalse(schema.validate(tree_invalid))

    def test_relaxng_elementtree_error(self):
        self.assertRaises(ValueError, etree.RelaxNG, etree.ElementTree())

    def test_relaxng_error(self):
        tree_invalid = self.parse('<a><c></c></a>')
        schema = self.parse('''\
<element name="a" xmlns="http://relaxng.org/ns/structure/1.0">
  <zeroOrMore>
     <element name="b">
       <text />
     </element>
  </zeroOrMore>
</element>
''')
        schema = etree.RelaxNG(schema)
        self.assertFalse(schema.validate(tree_invalid))
        errors = schema.error_log
        self.assertTrue([log for log in errors
                         if log.level_name == "ERROR"])
        self.assertTrue([log for log in errors
                         if "not expect" in log.message])

    def test_relaxng_generic_error(self):
        tree_invalid = self.parse('''\
        <test>
          <reference id="my-ref">This is my unique ref.</reference>
          <data ref="my-ref">Valid data</data>
          <data ref="myref">Invalid data</data>
        </test>
        ''')
        schema = self.parse('''\
        <grammar datatypeLibrary="http://www.w3.org/2001/XMLSchema-datatypes"
                 xmlns="http://relaxng.org/ns/structure/1.0">
          <define name="by-ref">
            <data type="IDREF"/>
          </define>
          <start>
            <element name="test">
              <zeroOrMore>
                <element name="reference">
                  <attribute name="id">
                    <data type="ID"/>
                  </attribute>
                  <text/>
                </element>
              </zeroOrMore>
              <zeroOrMore>
                <element name="data">
                  <attribute name="ref">
                    <data type="IDREF"/>
                  </attribute>
                  <text/>
                </element>
              </zeroOrMore>
            </element>
          </start>
        </grammar>
        ''')

        schema = etree.RelaxNG(schema)
        self.assertFalse(schema.validate(tree_invalid))
        errors = schema.error_log
        self.assertTrue(errors)
        self.assertTrue([log for log in errors if "IDREF" in log.message])
        self.assertTrue([log for log in errors if "myref" in log.message])

    def test_relaxng_idrefs_not_kept(self):
        # The IDREFs that a validation finds do not stay in the document,
        # where a later validation would check them.
        def schema(ref_pattern):
            return etree.RelaxNG(etree.XML('''\
<element name="r" xmlns="http://relaxng.org/ns/structure/1.0"
         datatypeLibrary="http://www.w3.org/2001/XMLSchema-datatypes">
  <zeroOrMore><element name="e">
    <optional><attribute name="id"><data type="ID"/></attribute></optional>
    <optional><attribute name="ref">%s</attribute></optional>
    <optional><attribute name="other"><data type="IDREF"/></attribute></optional>
  </element></zeroOrMore>
</element>''' % ref_pattern))

        idref_schema = schema('<data type="IDREF"/>')
        text_schema = schema('<text/>')
        root = etree.XML('<r><e id="i1"/><e id="i2" ref="i1"/></r>')
        self.assertTrue(idref_schema.validate(root))
        root.remove(root[0])  # removes the ID that 'ref' refers to
        gc.collect()  # which PyPy does only when it collects the element's proxy
        self.assertTrue(text_schema.validate(root),
                        [error.message for error in text_schema.error_log])
        self.assertFalse(idref_schema.validate(root))

    def test_relaxng_invalid_schema(self):
        schema = self.parse('''\
<element name="a" xmlns="http://relaxng.org/ns/structure/1.0">
  <zeroOrMore>
     <element name="b" />
  </zeroOrMore>
</element>
''')
        self.assertRaises(etree.RelaxNGParseError,
                          etree.RelaxNG, schema)

    def test_relaxng_invalid_schema2(self):
        schema = self.parse('''\
<grammar xmlns="http://relaxng.org/ns/structure/1.0" />
''')
        self.assertRaises(etree.RelaxNGParseError,
                          etree.RelaxNG, schema)

    def test_relaxng_invalid_schema3(self):
        schema = self.parse('''\
<grammar xmlns="http://relaxng.org/ns/structure/1.0">
  <define name="test">
    <element name="test"/>
  </define>
</grammar>
''')
        self.assertRaises(etree.RelaxNGParseError,
                          etree.RelaxNG, schema)

    def test_relaxng_invalid_schema4(self):
        # segfault
        schema = self.parse('''\
<element name="a" xmlns="mynamespace" />
''')
        self.assertRaises(etree.RelaxNGParseError,
                          etree.RelaxNG, schema)

    def test_relaxng_include(self):
        # this will only work if we access the file through path or
        # file object..
        f = open(fileInTestDir('test1.rng'), 'rb')
        try:
            schema = etree.RelaxNG(file=f)
        finally:
            f.close()

    def _parser_resolving(self, url, data):
        # A parser whose resolver returns the data for the URL and records the requested URLs.
        requests = []

        class Resolver(etree.Resolver):
            def resolve(self, system_url, public_id, context):
                requests.append(system_url)
                if system_url == url:
                    return self.resolve_string(data, context)

        parser = etree.XMLParser()
        parser.resolvers.add(Resolver())
        return parser, requests

    def test_relaxng_include_resolver(self):
        # libxml2 loads included grammars with a parser of its own, which did not use the
        # resolvers of the schema document's parser.
        parser, requests = self._parser_resolving('honk:included.rng', '''\
<grammar xmlns="http://relaxng.org/ns/structure/1.0">
  <start><element name="b"><empty/></element></start>
</grammar>
''')
        schema = etree.RelaxNG(etree.XML('''\
<grammar xmlns="http://relaxng.org/ns/structure/1.0">
  <include href="honk:included.rng"/>
</grammar>
''', parser))
        self.assertEqual(['honk:included.rng'], requests)
        self.assertTrue(schema.validate(self.parse('<b/>')))
        self.assertFalse(schema.validate(self.parse('<c/>')))

    def test_relaxng_external_ref_resolver(self):
        parser, requests = self._parser_resolving('honk:referenced.rng', '''\
<element name="b" xmlns="http://relaxng.org/ns/structure/1.0"><empty/></element>
''')
        schema = etree.RelaxNG(etree.XML('''\
<element name="a" xmlns="http://relaxng.org/ns/structure/1.0">
  <externalRef href="honk:referenced.rng"/>
</element>
''', parser))
        self.assertEqual(['honk:referenced.rng'], requests)
        self.assertTrue(schema.validate(self.parse('<a><b/></a>')))
        self.assertFalse(schema.validate(self.parse('<a><c/></a>')))

    def test_relaxng_include_resolver_error(self):
        # The exception of the resolver propagates instead of reappearing in the next run
        # of the parser.
        class FailingResolver(etree.Resolver):
            def resolve(self, system_url, public_id, context):
                raise ValueError(system_url)

        parser = etree.XMLParser()
        parser.resolvers.add(FailingResolver())
        schema_root = etree.XML('''\
<grammar xmlns="http://relaxng.org/ns/structure/1.0">
  <include href="honk:included.rng"/>
</grammar>
''', parser)
        with self.assertRaises(ValueError) as cm:
            etree.RelaxNG(schema_root)
        self.assertEqual('honk:included.rng', str(cm.exception))
        self.assertEqual('a', etree.XML('<a/>', parser).tag)

    def test_relaxng_include_resolver_changes_document(self):
        # The resolvers run without the lock of the schema document, which all documents
        # of its parser share, so they can change these documents.
        class Resolver(etree.Resolver):
            def resolve(self, system_url, public_id, context):
                grammar = etree.XML('''\
<grammar xmlns="http://relaxng.org/ns/structure/1.0">
  <start><element name="x"><empty/></element></start>
</grammar>
''', parser)
                grammar[0][0].set('name', 'b')
                return self.resolve_string(etree.tostring(grammar), context)

        parser = etree.XMLParser()
        parser.resolvers.add(Resolver())
        schema_root = etree.XML('''\
<grammar xmlns="http://relaxng.org/ns/structure/1.0">
  <include href="honk:included.rng"/>
</grammar>
''', parser)

        outcome = []

        def build_schema():
            try:
                outcome.append(etree.RelaxNG(schema_root))
            except BaseException as exc:
                outcome.append(exc)

        # In a thread, so that a deadlock fails the test instead of blocking the test run.
        thread = threading.Thread(target=build_schema, daemon=True)
        thread.start()
        thread.join(60)
        self.assertFalse(thread.is_alive(), "RelaxNG() deadlocked")
        if isinstance(outcome[0], BaseException):
            raise outcome[0]
        self.assertTrue(outcome[0].validate(self.parse('<b/>')))

    def test_relaxng_shortcut(self):
        tree_valid = self.parse('<a><b></b></a>')
        tree_invalid = self.parse('<a><c></c></a>')
        schema = self.parse('''\
<element name="a" xmlns="http://relaxng.org/ns/structure/1.0">
  <zeroOrMore>
     <element name="b">
       <text />
     </element>
  </zeroOrMore>
</element>
''')
        self.assertTrue(tree_valid.relaxng(schema))
        self.assertFalse(tree_invalid.relaxng(schema))

    def test_multiple_elementrees(self):
        tree = self.parse('<a><b>B</b><c>C</c></a>')
        schema = etree.RelaxNG( self.parse('''\
<element name="a" xmlns="http://relaxng.org/ns/structure/1.0">
  <element name="b">
    <text />
  </element>
  <element name="c">
    <text />
  </element>
</element>
''') )
        self.assertTrue(schema.validate(tree))
        self.assertFalse(schema.error_log.filter_from_errors())

        self.assertTrue(schema.validate(tree))                   # repeat valid
        self.assertFalse(schema.error_log.filter_from_errors())  # repeat valid

        schema = etree.RelaxNG( self.parse('''\
<element name="b" xmlns="http://relaxng.org/ns/structure/1.0">
  <text />
</element>
''') )
        c_tree = etree.ElementTree(tree.getroot()[1])
        self.assertEqual(self._rootstring(c_tree), b'<c>C</c>')
        self.assertFalse(schema.validate(c_tree))
        self.assertTrue(schema.error_log.filter_from_errors())

        b_tree = etree.ElementTree(tree.getroot()[0])
        self.assertEqual(self._rootstring(b_tree), b'<b>B</b>')
        self.assertTrue(schema.validate(b_tree))
        self.assertFalse(schema.error_log.filter_from_errors())

    def test_relaxng_validate_in_python_error_log(self):
        # A Python error log that validates the document while it receives the errors
        # of a validation of the same document.
        schema_tree = self.parse('''\
<element name="a" xmlns="http://relaxng.org/ns/structure/1.0">
  <zeroOrMore><element name="b"><empty/></element></zeroOrMore>
</element>''')
        schema = etree.RelaxNG(schema_tree)
        inner_schema = etree.RelaxNG(schema_tree)
        # (A parser of its own keeps a deadlock away from the documents of other tests.)
        root = etree.XML('<a><b/><c/></a>', etree.XMLParser())
        results = []

        class ValidatingLog(etree.PyErrorLog):
            def receive(self, entry):
                if not results:
                    results.append('receive')
                    results.append(inner_schema.validate(root))

        def validate():
            # The global error log is local to this thread.
            etree.use_global_python_log(ValidatingLog())
            results.append(schema.validate(root))

        thread = threading.Thread(target=validate, daemon=True)
        thread.start()
        # The time limit only bounds the time it takes to fail.
        thread.join(60)
        self.assertEqual(['receive', False, False], results)


class RelaxNGCompactTestCase(HelperTestCase):

    pytestmark = skipif('rnc2rng is None')

    def test_relaxng_compact(self):
        tree_valid = self.parse('<a><b>B</b><c>C</c></a>')
        tree_invalid = self.parse('<a><b></b></a>')
        schema = etree.RelaxNG(file=fileInTestDir('test.rnc'))
        self.assertTrue(schema.validate(tree_valid))
        self.assertFalse(schema.validate(tree_invalid))

    def test_relaxng_compact_file_obj(self):
        with open(fileInTestDir('test.rnc')) as f:
            schema = etree.RelaxNG(file=f)

        tree_valid = self.parse('<a><b>B</b><c>C</c></a>')
        tree_invalid = self.parse('<a><b></b></a>')
        self.assertTrue(schema.validate(tree_valid))
        self.assertFalse(schema.validate(tree_invalid))

    def test_relaxng_compact_str(self):
        tree_valid = self.parse('<a><b>B</b></a>')
        tree_invalid = self.parse('<a><b>X</b></a>')
        rnc_str = 'element a { element b { "B" } }'
        schema = etree.RelaxNG.from_rnc_string(rnc_str)
        self.assertTrue(schema.validate(tree_valid))
        self.assertFalse(schema.validate(tree_invalid))


def test_suite():
    suite = unittest.TestSuite()
    suite.addTests([unittest.defaultTestLoader.loadTestsFromTestCase(ETreeRelaxNGTestCase)])
    suite.addTests(
        [make_doctest('validation.txt')])
    if rnc2rng is not None:
        suite.addTests([unittest.defaultTestLoader.loadTestsFromTestCase(RelaxNGCompactTestCase)])
    return suite

if __name__ == '__main__':
    print('to test use test.py %s' % __file__)
