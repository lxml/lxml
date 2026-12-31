"""
Test cases related to DTD parsing and validation
"""

import gc
import threading
import unittest, sys
from io import BytesIO
from unittest import skipIf

from .common_imports import (
    etree, html,
    HelperTestCase, make_doctest,
    fileInTestDir, fileUrlInTestDir, SimpleFSPath
)


class ETreeDtdTestCase(HelperTestCase):
    def test_dtd(self):
        pass

    def test_dtd_file(self):
        parse = etree.parse
        tree = parse(fileInTestDir("test.xml"))
        root = tree.getroot()

        dtd = etree.DTD(fileInTestDir("test.dtd"))
        self.assertTrue(dtd.validate(root))

    def test_dtd_file_pathlike(self):
        parse = etree.parse
        tree = parse(fileInTestDir("test.xml"))
        root = tree.getroot()

        dtd = etree.DTD(SimpleFSPath(fileInTestDir("test.dtd")))
        self.assertTrue(dtd.validate(root))

    def test_dtd_external_id(self):
        # Only test that the 'external_id' option passes.
        # Don't fail if catalogues aren't available.
        try:
            etree.DTD(external_id="-//W3C//DTD HTML 4.01//EN")
        except etree.DTDParseError:
            pass

    def test_dtd_stringio(self):
        root = etree.XML(b"<b/>")
        dtd = etree.DTD(BytesIO(b"<!ELEMENT b EMPTY>"))
        self.assertTrue(dtd.validate(root))

    def test_dtd_parse_invalid(self):
        fromstring = etree.fromstring
        parser = etree.XMLParser(dtd_validation=True)
        xml = ('<!DOCTYPE b SYSTEM "%s"><b><a/></b>' %
                     fileInTestDir("test.dtd")).encode('utf-8')
        self.assertRaises(etree.XMLSyntaxError,
                          fromstring, xml, parser=parser)

    def test_dtd_parse_file_not_found(self):
        fromstring = etree.fromstring
        dtd_filename = fileUrlInTestDir("__nosuch.dtd")
        parser = etree.XMLParser(dtd_validation=True)
        xml = '<!DOCTYPE b SYSTEM "%s"><b><a/></b>' % dtd_filename
        self.assertRaises(etree.XMLSyntaxError, fromstring, xml, parser=parser)
        errors = None
        try:
            fromstring(xml, parser=parser)
        except etree.XMLSyntaxError:
            e = sys.exc_info()[1]
            self.assertTrue(e.error_log)
            self.assertTrue(parser.error_log)
            errors = [entry.message for entry in e.error_log
                      if dtd_filename in entry.message]
        self.assertTrue(errors)

    def test_dtd_parse_valid(self):
        parser = etree.XMLParser(dtd_validation=True)
        xml = ('<!DOCTYPE a SYSTEM "%s"><a><b/></a>' %
               fileUrlInTestDir("test.dtd"))
        root = etree.fromstring(xml, parser=parser)

    def test_dtd_parse_valid_file_url(self):
        parser = etree.XMLParser(dtd_validation=True)
        xml = ('<!DOCTYPE a SYSTEM "%s"><a><b/></a>' %
               fileUrlInTestDir("test.dtd"))
        root = etree.fromstring(xml, parser=parser)

    def test_dtd_parse_valid_relative(self):
        parser = etree.XMLParser(dtd_validation=True)
        xml = '<!DOCTYPE a SYSTEM "test.dtd"><a><b/></a>'
        root = etree.fromstring(
            xml, parser=parser, base_url=fileUrlInTestDir("test.xml"))

    def test_dtd_parse_valid_relative_file_url(self):
        parser = etree.XMLParser(dtd_validation=True)
        xml = '<!DOCTYPE a SYSTEM "test.dtd"><a><b/></a>'
        root = etree.fromstring(
            xml, parser=parser, base_url=fileUrlInTestDir("test.xml"))

    def test_dtd_invalid(self):
        root = etree.XML("<b><a/></b>")
        dtd = etree.DTD(BytesIO(b"<!ELEMENT b EMPTY>"))
        self.assertRaises(etree.DocumentInvalid, dtd.assertValid, root)

    def test_dtd_assertValid(self):
        root = etree.XML("<b><a/></b>")
        dtd = etree.DTD(BytesIO(b"<!ELEMENT b (a)><!ELEMENT a EMPTY>"))
        dtd.assertValid(root)

    def test_dtd_internal(self):
        root = etree.XML(b'''
        <!DOCTYPE b SYSTEM "none" [
        <!ELEMENT b (a)>
        <!ELEMENT a EMPTY>
        ]>
        <b><a/></b>
        ''')
        dtd = etree.ElementTree(root).docinfo.internalDTD
        self.assertTrue(dtd)
        dtd.assertValid(root)

    def test_dtd_internal_invalid(self):
        root = etree.XML(b'''
        <!DOCTYPE b SYSTEM "none" [
        <!ELEMENT b (a)>
        <!ELEMENT a (c)>
        <!ELEMENT c EMPTY>
        ]>
        <b><a/></b>
        ''')
        dtd = etree.ElementTree(root).docinfo.internalDTD
        self.assertTrue(dtd)
        self.assertFalse(dtd.validate(root))

    def test_dtd_invalid_duplicate_id(self):
        root = etree.XML(b'''
        <a><b id="id1"/><b id="id2"/><b id="id1"/></a>
        ''')
        dtd = etree.DTD(BytesIO(b"""
        <!ELEMENT a (b*)>
        <!ATTLIST b
            id ID #REQUIRED
        >
        <!ELEMENT b EMPTY>
        """))
        self.assertFalse(dtd.validate(root))
        self.assertTrue(dtd.error_log)
        self.assertTrue([error for error in dtd.error_log
                         if 'id1' in error.message])

    def _validated_documents_with_ids(self, validate_subelement=False):
        # The documents declare 'id' as ID.  Validate one against a DTD that declares the same,
        # and one against a DTD that declares 'key' as ID instead.  Validate the root element
        # or the sub-element 'c' that contains the elements with IDs.
        xml = b'''
        <!DOCTYPE a [
        <!ELEMENT a (c)>
        <!ELEMENT c (b*)>
        <!ELEMENT b EMPTY>
        <!ATTLIST b id ID #REQUIRED key CDATA #IMPLIED>
        ]>
        <a><c><b id="i1" key="k1"/><b id="i2" key="k2"/></c></a>
        '''
        documents = []
        for attlist in (b'id ID #REQUIRED key CDATA #IMPLIED', b'id CDATA #REQUIRED key ID #IMPLIED'):
            dtd = etree.DTD(BytesIO(b"<!ELEMENT a (c)><!ELEMENT c (b*)><!ELEMENT b EMPTY>"
                                    b"<!ATTLIST b " + attlist + b">"))
            root = etree.XML(xml)
            self.assertTrue(dtd.validate(root[0] if validate_subelement else root),
                            [error.message for error in dtd.error_log])
            documents.append((attlist, root))
        return documents

    def _assert_ids_kept(self, validate_subelement):
        for attlist, root in self._validated_documents_with_ids(validate_subelement):
            with self.subTest(attlist=attlist):
                self.assertEqual([root[0][0]], root.xpath("id('i1')"))
                self.assertEqual([], root.xpath("id('k1')"))

    def _assert_ids_of_removed_element(self, validate_subelement):
        for attlist, root in self._validated_documents_with_ids(validate_subelement):
            with self.subTest(attlist=attlist):
                root[0].remove(root[0][0])  # also frees the element
                gc.collect()  # which PyPy does only when it collects the element's proxy
                self.assertEqual([], root.xpath("id('i1')"))
                self.assertEqual(['i2'], root.xpath("id('i2')/@id"))

    def _assert_ids_of_changed_attribute(self, validate_subelement):
        # The validated attributes stay ID attributes: changing one replaces its ID.
        for attlist, root in self._validated_documents_with_ids(validate_subelement):
            with self.subTest(attlist=attlist):
                root[0][0].set('id', 'x1')
                self.assertEqual([], root.xpath("id('i1')"))
                self.assertEqual([root[0][0]], root.xpath("id('x1')"))
                self.assertEqual([root[0][1]], root.xpath("id('i2')"))

    def test_dtd_validation_keeps_ids(self):
        self._assert_ids_kept(validate_subelement=False)

    def test_dtd_validation_ids_of_removed_element(self):
        self._assert_ids_of_removed_element(validate_subelement=False)

    def test_dtd_validation_ids_of_changed_attribute(self):
        self._assert_ids_of_changed_attribute(validate_subelement=False)

    def test_dtd_validation_subelement_keeps_ids(self):
        self._assert_ids_kept(validate_subelement=True)

    def test_dtd_validation_subelement_ids_of_removed_element(self):
        self._assert_ids_of_removed_element(validate_subelement=True)

    def test_dtd_validation_subelement_ids_of_changed_attribute(self):
        self._assert_ids_of_changed_attribute(validate_subelement=True)

    def test_dtd_validation_subelement_with_ids(self):
        # The IDs and IDREFs of the descendants of a validated sub-element count,
        # but not those outside of it.
        dtd = etree.DTD(BytesIO(b'<!ELEMENT s (e*)><!ELEMENT e EMPTY>'
                                b'<!ATTLIST e id ID #REQUIRED ref IDREF #IMPLIED>'))
        root = etree.XML(b'<r><s><e id="i1"/><e id="i2" ref="i1"/></s></r>')
        self.assertTrue(dtd.validate(root[0]), [error.message for error in dtd.error_log])

        for xml, message in [(b'<r><s><e id="i1"/><e id="i1"/></s></r>', 'ID i1 already defined'),
                             (b'<r><s><e id="i1" ref="i2"/></s><e id="i2"/></r>',
                              'IDREF attribute ref references an unknown ID "i2"')]:
            with self.subTest(xml=xml):
                self.assertFalse(dtd.validate(etree.XML(xml)[0]))
                self.assertEqual([message], [error.message for error in dtd.error_log])

    def test_dtd_validation_repeated_id(self):
        # The ID table of the document has the second element with the ID.
        dtd = etree.DTD(BytesIO(b'<!ELEMENT r (s)><!ELEMENT s (e*)><!ELEMENT e EMPTY>'
                                b'<!ATTLIST e id ID #IMPLIED>'))
        for tag in ('r', 's'):
            with self.subTest(element=tag):
                root = etree.XML(b'<!DOCTYPE r [<!ATTLIST e id ID #IMPLIED>]>'
                                 b'<r><s><e id="i1"/></s></r>')
                root[0].insert(0, etree.Element('e', id='i1'))
                self.assertFalse(dtd.validate(next(root.iter(tag))))
                self.assertEqual(['ID i1 already defined'],
                                 [error.message for error in dtd.error_log])
                self.assertEqual([root[0][1]], root.xpath("id('i1')"))

    def _validate_with_global_log(self, dtd, element, receive):
        class Log(etree.PyErrorLog):
            def receive(self, entry):
                receive()

        def validate():
            etree.use_global_python_log(Log())  # only for this thread
            results.append(dtd.validate(element))

        results = []
        thread = threading.Thread(target=validate)
        thread.start()
        thread.join()
        return results[0]

    def test_dtd_validation_error_log_finds_document(self):
        # Python code that the validation calls (here a global error log) finds all elements in
        # their places and the DTD of the document.
        dtd = etree.DTD(BytesIO(b'<!ELEMENT r (s)><!ELEMENT s (e*)><!ELEMENT e EMPTY>'
                                b'<!ATTLIST e id ID #REQUIRED>'))
        root = etree.XML(b'<r><s><e/></s></r>')
        for element in (root, root[0]):
            with self.subTest(element=element.tag):
                found = []

                def receive():
                    tree = root.getroottree()
                    found.append((list(root.iter('e'))[0].getparent(), root[0].getparent(),
                                  tree.getroot(), tree.docinfo.externalDTD))

                self.assertFalse(self._validate_with_global_log(dtd, element, receive))
                self.assertEqual([(root[0], root, root, None)], found)

    def test_dtd_validation_error_log_changes_document(self):
        # It can also change the document.
        dtd = etree.DTD(BytesIO(b'<!ELEMENT r (s)><!ELEMENT s (e*)><!ELEMENT e EMPTY>'
                                b'<!ATTLIST e id ID #REQUIRED>'))
        for tag in ('r', 's'):
            with self.subTest(element=tag):
                root = etree.XML(b'<!DOCTYPE r [<!ATTLIST e id ID #IMPLIED>]>'
                                 b'<r><s><e id="i1"/><e id="i2"/><e id="i3"/><e/></s></r>')
                kept = [root[0][1]]

                def receive():
                    del root[0][:2]
                    gc.collect()

                element = next(root.iter(tag))
                self.assertFalse(self._validate_with_global_log(dtd, element, receive))
                self.assertEqual([], root.xpath("id('i1')"))
                self.assertEqual([root[0][0]], root.xpath("id('i3')"))
                self.assertEqual('i2', kept.pop().attrib.pop('id'))
                self.assertEqual([], root.xpath("id('i2')"))

    def test_dtd_api_internal(self):
        root = etree.XML(b'''
        <!DOCTYPE b SYSTEM "none" [
        <!ATTLIST a
          attr1 (x | y | z) "z"
          attr2 CDATA #FIXED "X"
        >
        <!ELEMENT b (a)>
        <!ELEMENT a EMPTY>
        ]>
        <b><a/></b>
        ''')
        dtd = etree.ElementTree(root).docinfo.internalDTD
        self.assertTrue(dtd)
        dtd.assertValid(root)

        seen = []
        for el in dtd.iterelements():
            if el.name == 'a':
                self.assertEqual(2, len(el.attributes()))
                for attr in el.iterattributes():
                    if attr.name == 'attr1':
                        self.assertEqual('enumeration', attr.type)
                        self.assertEqual('none', attr.default)
                        self.assertEqual('z', attr.default_value)
                        values = attr.values()
                        values.sort()
                        self.assertEqual(['x', 'y', 'z'], values)
                    else:
                        self.assertEqual('attr2', attr.name)
                        self.assertEqual('cdata', attr.type)
                        self.assertEqual('fixed', attr.default)
                        self.assertEqual('X', attr.default_value)
            else:
                self.assertEqual('b', el.name)
                self.assertEqual(0, len(el.attributes()))
            seen.append(el.name)
        seen.sort()
        self.assertEqual(['a', 'b'], seen)
        self.assertEqual(2, len(dtd.elements()))

    def test_internal_dtds(self):
        for el_count in range(2, 5):
            for attr_count in range(4):
                root = etree.XML('''
                <!DOCTYPE el0 SYSTEM "none" [
                ''' + ''.join(['''
                <!ATTLIST el%d
                  attr%d (x | y | z) "z"
                >
                ''' % (e, a) for a in range(attr_count) for e in range(el_count)
                ]) + ''.join(['''
                <!ELEMENT el%d EMPTY>
                ''' % e for e in range(1, el_count)
                ]) + '''
                ''' + '<!ELEMENT el0 (%s)>' % '|'.join([
                    'el%d' % e for e in range(1, el_count)]) + '''
                ]>
                <el0><el1 %s /></el0>
                ''' % ' '.join(['attr%d="x"' % a for a in range(attr_count)]))
                dtd = etree.ElementTree(root).docinfo.internalDTD
                self.assertTrue(dtd)
                dtd.assertValid(root)

                e = -1
                for e, el in enumerate(dtd.iterelements()):
                    self.assertEqual(attr_count, len(el.attributes()))
                    a = -1
                    for a, attr in enumerate(el.iterattributes()):
                        self.assertEqual('enumeration', attr.type)
                        self.assertEqual('none', attr.default)
                        self.assertEqual('z', attr.default_value)
                        values = sorted(attr.values())
                        self.assertEqual(['x', 'y', 'z'], values)
                    self.assertEqual(attr_count - 1, a)
                self.assertEqual(el_count - 1, e)
                self.assertEqual(el_count, len(dtd.elements()))

    def test_dtd_broken(self):
        self.assertRaises(etree.DTDParseError, etree.DTD,
                          BytesIO(b"<!ELEMENT b HONKEY>"))

    def test_parse_file_dtd(self):
        parser = etree.XMLParser(attribute_defaults=True)

        tree = etree.parse(fileInTestDir('test.xml'), parser)
        root = tree.getroot()

        self.assertEqual(
            "valueA",
            root.get("default"))
        self.assertEqual(
            "valueB",
            root[0].get("default"))

    @skipIf(etree.LIBXML_VERSION == (2, 9, 0),
            "DTD loading is broken for incremental parsing in libxml2 2.9.0")
    def test_iterparse_file_dtd_start(self):
        iterparse = etree.iterparse
        iterator = iterparse(fileInTestDir("test.xml"), events=('start',),
                             attribute_defaults=True)
        attributes = [ element.get("default")
                       for event, element in iterator ]
        self.assertEqual(
            ["valueA", "valueB"],
            attributes)

    @skipIf(etree.LIBXML_VERSION == (2, 9, 0),
            "DTD loading is broken for incremental parsing in libxml2 2.9.0")
    def test_iterparse_file_dtd_end(self):
        iterparse = etree.iterparse
        iterator = iterparse(fileInTestDir("test.xml"), events=('end',),
                             attribute_defaults=True)
        attributes = [ element.get("default")
                       for event, element in iterator ]
        self.assertEqual(
            ["valueB", "valueA"],
            attributes)

    def test_dtd_attrs(self):
        dtd = etree.DTD(fileUrlInTestDir("test.dtd"))

        # Test DTD.system_url attribute
        self.assertTrue(dtd.system_url.endswith("test.dtd"))

        # Test elements and their attributes
        a = dtd.elements()[0]
        self.assertEqual(a.name, "a")
        self.assertEqual(a.type, "element")
        self.assertEqual(a.content.name, "b")
        self.assertEqual(a.content.type, "element")
        self.assertEqual(a.content.occur, "once")

        aattr = a.attributes()[0]
        self.assertEqual(aattr.name, "default")
        self.assertEqual(aattr.type, "enumeration")
        self.assertEqual(aattr.values(), ["valueA", "valueB"])
        self.assertEqual(aattr.default_value, "valueA")

        b = dtd.elements()[1]
        self.assertEqual(b.name, "b")
        self.assertEqual(b.type, "empty")
        self.assertEqual(b.content, None)

        # Test entities and their attributes
        c = dtd.entities()[0]
        self.assertEqual(c.name, "c")
        self.assertEqual(c.orig, "&#42;")
        self.assertEqual(c.content, "*")

        # Test DTD.name attribute
        root = etree.XML(b'''
        <!DOCTYPE a SYSTEM "none" [
        <!ELEMENT a EMPTY>
        ]>
        <a/>
        ''')
        dtd = etree.ElementTree(root).docinfo.internalDTD
        self.assertEqual(dtd.name, "a")

        # Test DTD.name and DTD.systemID attributes
        parser = etree.XMLParser(dtd_validation=True)
        xml = '<!DOCTYPE a SYSTEM "test.dtd"><a><b/></a>'
        root = etree.fromstring(xml, parser=parser,
                                base_url=fileUrlInTestDir("test.xml"))

        dtd = root.getroottree().docinfo.internalDTD
        self.assertEqual(dtd.name, "a")
        self.assertEqual(dtd.system_url, "test.dtd")

    def test_declaration_escape_quote_pid(self):
        # Standard allows quotes in systemliteral, but in that case
        # systemliteral must be escaped with single quotes.
        # See http://www.w3.org/TR/REC-xml/#sec-prolog-dtd.
        root = etree.XML('''<!DOCTYPE a PUBLIC 'foo' '"'><a/>''')
        doc = root.getroottree()
        self.assertEqual(doc.docinfo.doctype,
                         '''<!DOCTYPE a PUBLIC "foo" '"'>''')
        self.assertEqual(etree.tostring(doc),
                         b'''<!DOCTYPE a PUBLIC "foo" '"'>\n<a/>''')

    def test_declaration_quote_withoutpid(self):
        root = etree.XML('''<!DOCTYPE a SYSTEM '"'><a/>''')
        doc = root.getroottree()
        self.assertEqual(doc.docinfo.doctype, '''<!DOCTYPE a SYSTEM '"'>''')
        self.assertEqual(etree.tostring(doc),
                         b'''<!DOCTYPE a SYSTEM '"'>\n<a/>''')

    def test_declaration_apos(self):
        root = etree.XML('''<!DOCTYPE a SYSTEM "'"><a/>''')
        doc = root.getroottree()
        self.assertEqual(doc.docinfo.doctype, '''<!DOCTYPE a SYSTEM "'">''')
        self.assertEqual(etree.tostring(doc),
                         b'''<!DOCTYPE a SYSTEM "'">\n<a/>''')

    def test_ietf_decl(self):
        html_data = (
            '<!DOCTYPE HTML PUBLIC "-//IETF//DTD HTML//EN">\n'
            '<html></html>')
        root = etree.HTML(html_data)
        doc = root.getroottree()
        self.assertEqual(doc.docinfo.doctype,
                         '<!DOCTYPE html PUBLIC "-//IETF//DTD HTML//EN">')
        self.assertEqual(etree.tostring(doc, method='html'), html_data.encode('utf-8'))

    def test_set_decl_public(self):
        doc = etree.Element('test').getroottree()
        doc.docinfo.public_id = 'bar'
        doc.docinfo.system_url = 'baz'
        self.assertEqual(doc.docinfo.doctype,
                         '<!DOCTYPE test PUBLIC "bar" "baz">')
        self.assertEqual(etree.tostring(doc),
                         b'<!DOCTYPE test PUBLIC "bar" "baz">\n<test/>')

    def test_html_decl(self):
        # Slightly different to one above: when we create an html element,
        # we do not start with a blank slate.
        doc = html.Element('html').getroottree()
        doc.docinfo.public_id = 'bar'
        doc.docinfo.system_url = 'baz'
        self.assertEqual(doc.docinfo.doctype,
                         '<!DOCTYPE html PUBLIC "bar" "baz">')
        self.assertEqual(etree.tostring(doc),
                         b'<!DOCTYPE html PUBLIC "bar" "baz">\n<html/>')

    def test_clean_doctype(self):
        doc = html.Element('html').getroottree()
        self.assertTrue(doc.docinfo.doctype != '')
        doc.docinfo.clear()
        self.assertTrue(doc.docinfo.doctype == '')

    def test_set_decl_system(self):
        doc = etree.Element('test').getroottree()
        doc.docinfo.system_url = 'baz'
        self.assertEqual(doc.docinfo.doctype,
                         '<!DOCTYPE test SYSTEM "baz">')
        self.assertEqual(etree.tostring(doc),
                         b'<!DOCTYPE test SYSTEM "baz">\n<test/>')

    def test_empty_decl(self):
        doc = etree.Element('test').getroottree()
        doc.docinfo.public_id = None
        self.assertEqual(doc.docinfo.doctype,
                         '<!DOCTYPE test>')
        self.assertTrue(doc.docinfo.public_id is None)
        self.assertTrue(doc.docinfo.system_url is None)
        self.assertEqual(etree.tostring(doc),
                         b'<!DOCTYPE test>\n<test/>')

    def test_invalid_decl_1(self):
        docinfo = etree.Element('test').getroottree().docinfo

        def set_public_id(value):
            docinfo.public_id = value
        self.assertRaises(ValueError, set_public_id, 'ä')
        self.assertRaises(ValueError, set_public_id, 'qwerty ä asdf')

    def test_invalid_decl_2(self):
        docinfo = etree.Element('test').getroottree().docinfo

        def set_system_url(value):
            docinfo.system_url = value
        self.assertRaises(ValueError, set_system_url, '\'"')
        self.assertRaises(ValueError, set_system_url, '"\'')
        self.assertRaises(ValueError, set_system_url, '  "  \'  ')

    def test_comment_before_dtd(self):
        data = '<!--comment--><!DOCTYPE test>\n<!-- --><test/>'
        doc = etree.fromstring(data).getroottree()
        self.assertEqual(etree.tostring(doc),
                         data.encode('utf-8'))

    def test_entity_system_url(self):
        xml = etree.parse(BytesIO(b'<!DOCTYPE test [ <!ENTITY TestReference SYSTEM "./foo.bar"> ]><a/>'))
        self.assertEqual(xml.docinfo.internalDTD.entities()[0].system_url, "./foo.bar")

    def test_entity_system_url_none(self):
        xml = etree.parse(BytesIO(b'<!DOCTYPE test [ <!ENTITY TestReference "testvalue"> ]><a/>'))
        self.assertEqual(xml.docinfo.internalDTD.entities()[0].system_url, None)


def test_suite():
    suite = unittest.TestSuite()
    suite.addTests([unittest.defaultTestLoader.loadTestsFromTestCase(ETreeDtdTestCase)])
    suite.addTests(
        [make_doctest('validation.txt')])
    return suite

if __name__ == '__main__':
    print('to test use test.py %s' % __file__)
