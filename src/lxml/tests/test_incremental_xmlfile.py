# coding: utf-8
"""
Tests for the incremental XML serialisation API.
"""

import io
import os
import sys
import unittest
import textwrap
import tempfile
from io import BytesIO

from unittest import skipIf

from lxml.etree import CDATA, LxmlSyntaxError

from .common_imports import etree, HelperTestCase


class _XmlFileTestCaseBase(HelperTestCase):
    __test__ = False
    _file = None  # to be set by specific subtypes below

    def test_element(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('test'):
                pass
        self.assertXml('<test></test>')

    def test_element_write_text(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('test'):
                xf.write('toast')
        self.assertXml('<test>toast</test>')

    def test_xmlfile_write_bytes(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('root'):
                xf.write(b'text')
        self.assertXml('<root>text</root>')

    def test_xmlfile_write_bytearray(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('root'):
                xf.write(bytearray(b'text'))
        self.assertXml('<root>text</root>')

    def test_element_write_cdata(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('test'):
                xf.write(CDATA('toast & jam'))
        self.assertXml('<test><![CDATA[toast & jam]]></test>')

    def test_element_write_empty(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('test'):
                xf.write(None)
                xf.write('')
                xf.write('')
                xf.write(None)
        self.assertXml('<test></test>')

    def test_element_nested(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('test'):
                with xf.element('toast'):
                    with xf.element('taste'):
                        xf.write('conTent')
        self.assertXml('<test><toast><taste>conTent</taste></toast></test>')

    def test_element_nested_with_text(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('test'):
                xf.write('con')
                with xf.element('toast'):
                    xf.write('tent')
                    with xf.element('taste'):
                        xf.write('inside')
                    xf.write('tnet')
                xf.write('noc')
        self.assertXml('<test>con<toast>tent<taste>inside</taste>'
                       'tnet</toast>noc</test>')

    def test_element_nested_with_cdata(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('test'):
                xf.write(CDATA('con'))
                with xf.element('toast'):
                    xf.write(CDATA('tent'))
                    with xf.element('taste'):
                        xf.write(CDATA('inside'))
                    xf.write(CDATA('tnet'))
                xf.write(CDATA('noc'))
        self.assertXml(
            '<test><![CDATA[con]]><toast><![CDATA[tent]]><taste><![CDATA[inside]]></taste>'
            '<![CDATA[tnet]]></toast><![CDATA[noc]]></test>')

    def test_write_Element(self):
        with etree.xmlfile(self._file) as xf:
            xf.write(etree.Element('test'))
        self.assertXml('<test/>')

    def test_write_Element_repeatedly(self):
        element = etree.Element('test')
        with etree.xmlfile(self._file) as xf:
            with xf.element('test'):
                for i in range(100):
                    xf.write(element)

        tree = self._parse_file()
        self.assertTrue(tree is not None)
        self.assertEqual(100, len(tree.getroot()))
        self.assertEqual({'test'}, {el.tag for el in tree.getroot()})

    def test_namespace_nsmap(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('{nsURI}test', nsmap={'x': 'nsURI'}):
                pass
        self.assertXml('<x:test xmlns:x="nsURI"></x:test>')

    def test_namespace_nested_nsmap(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('test', nsmap={'x': 'nsURI'}):
                with xf.element('{nsURI}toast'):
                    pass
        self.assertXml('<test xmlns:x="nsURI"><x:toast></x:toast></test>')

    def test_anonymous_namespace(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('{nsURI}test'):
                pass
        self.assertXml('<ns0:test xmlns:ns0="nsURI"></ns0:test>')

    def test_namespace_nested_anonymous(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('test'):
                with xf.element('{nsURI}toast'):
                    pass
        self.assertXml('<test><ns0:toast xmlns:ns0="nsURI"></ns0:toast></test>')

    def test_default_namespace(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('{nsURI}test', nsmap={None: 'nsURI'}):
                pass
        self.assertXml('<test xmlns="nsURI"></test>')

    def test_nested_default_namespace(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('{nsURI}test', nsmap={None: 'nsURI'}):
                with xf.element('{nsURI}toast'):
                    pass
        self.assertXml('<test xmlns="nsURI"><toast></toast></test>')

    def test_nested_default_namespace_and_other(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('{nsURI}test', nsmap={None: 'nsURI', 'p': 'ns2'}):
                with xf.element('{nsURI}toast'):
                    pass
                with xf.element('{ns2}toast'):
                    pass
        self.assertXml(
            '<test xmlns="nsURI" xmlns:p="ns2"><toast></toast><p:toast></p:toast></test>')

    def test_xml_namespace(self):
        # LP#1819952
        with etree.xmlfile(self._file) as xf:
            with xf.element('test', {'{http://www.w3.org/XML/1998/namespace}space': 'preserve'}):
                pass
        self.assertXml('<test xml:space="preserve"></test>')

    def test_registered_namespace(self):
        xsi = 'http://www.w3.org/2001/XMLSchema-instance'
        with etree.xmlfile(self._file) as xf:
            with xf.element('test'):
                with xf.element('toast', {f'{{{xsi}}}nil': 'true'}):
                    pass
                with xf.element('toast', {f'{{{xsi}}}nil': 'true'}, nsmap={'xsi': 'nsURI'}):
                    pass
        self.assertXml(
            '<test>'
            f'<toast xmlns:xsi="{xsi}" xsi:nil="true"></toast>'
            f'<toast xmlns:ns0="{xsi}" xmlns:xsi="nsURI" ns0:nil="true"></toast>'
            '</test>')

    def test_nested_prefix_redefined(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('{nsURI}test', nsmap={'x': 'nsURI'}):
                with xf.element('{ns2}toast', nsmap={'x': 'ns2'}):
                    with xf.element('{nsURI}taste', {'{nsURI}a': '1', '{ns2}a': '2'}):
                        pass
                with xf.element('{nsURI}toast'):
                    pass
        self.assertXml(
            '<x:test xmlns:x="nsURI">'
            '<x:toast xmlns:x="ns2">'
            '<ns0:taste xmlns:ns0="nsURI" ns0:a="1" x:a="2"></ns0:taste>'
            '</x:toast>'
            '<x:toast></x:toast>'
            '</x:test>')

    def test_nested_default_namespace_redefined(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('{nsURI}test', nsmap={None: 'nsURI'}):
                with xf.element('{ns2}toast', nsmap={None: 'ns2'}):
                    with xf.element('{nsURI}taste'):
                        pass
        self.assertXml(
            '<test xmlns="nsURI"><toast xmlns="ns2">'
            '<ns0:taste xmlns:ns0="nsURI"></ns0:taste>'
            '</toast></test>')

    def test_anonymous_namespace_and_nested_default(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('{nsURI}test'):
                with xf.element('{nsURI}toast', nsmap={None: 'nsURI'}):
                    pass
        self.assertXml(
            '<ns0:test xmlns:ns0="nsURI"><ns0:toast xmlns="nsURI"></ns0:toast></ns0:test>')

    def test_default_namespace_attribute(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('{nsURI}test', {'{nsURI}a': '1', 'a': '2'}, nsmap={None: 'nsURI'}):
                with xf.element('{nsURI}toast', {'{nsURI}a': '3'}):
                    pass
        self.assertXml(
            '<test xmlns="nsURI" xmlns:ns0="nsURI" ns0:a="1" a="2">'
            '<toast ns0:a="3"></toast>'
            '</test>')

    def test_literal_namespace_declaration(self):
        xsi = 'http://www.w3.org/2001/XMLSchema-instance'
        with etree.xmlfile(self._file) as xf:
            with xf.element('{nsURI}test', nsmap={None: 'nsURI'}):
                attrib = {'xmlns': 'ns2', 'xmlns:xsi': xsi, f'{{{xsi}}}nil': 'true'}
                with xf.element('toast', attrib):
                    with xf.element('{nsURI}taste'):
                        pass
        self.assertXml(
            '<test xmlns="nsURI">'
            f'<toast xmlns="ns2" xmlns:xsi="{xsi}" xsi:nil="true">'
            '<ns0:taste xmlns:ns0="nsURI"></ns0:taste>'
            '</toast></test>')

    def test_multiple_prefixes_for_namespace(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('{nsURI}test', {'{nsURI}a': '1'}, nsmap={'x': 'nsURI', None: 'nsURI'}):
                with xf.element('{nsURI}toast', nsmap={None: 'ns2'}):
                    pass
        self.assertXml(
            '<test xmlns="nsURI" xmlns:x="nsURI" x:a="1"><x:toast xmlns="ns2"></x:toast></test>')

    def test_pi(self):
        with etree.xmlfile(self._file) as xf:
            xf.write(etree.ProcessingInstruction('pypi'))
            with xf.element('test'):
                pass
        self.assertXml('<?pypi ?><test></test>')

    def test_comment(self):
        with etree.xmlfile(self._file) as xf:
            xf.write(etree.Comment('a comment'))
            with xf.element('test'):
                pass
        self.assertXml('<!--a comment--><test></test>')

    def test_attribute(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('test', attrib={'k': 'v'}):
                pass
        self.assertXml('<test k="v"></test>')

    def test_attribute_extra(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('test', attrib={'k': 'v'}, n='N'):
                pass
        self.assertXml('<test k="v" n="N"></test>')

    def test_attribute_extra_duplicate(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('test', attrib={'k': 'v'}, k='V'):
                pass
        self.assertXml('<test k="V"></test>')

    def test_attribute_unicode(self):
        with etree.xmlfile(self._file, encoding="utf-8") as xf:
            with xf.element('älämänt', attrib={"Тест": "Атрибут"}):
                el = etree.Element("älämänt", attrib={"Тест": "Атрибут"})
                xf.write(el)
        self.assertXml('<älämänt Тест="Атрибут"><älämänt Тест="Атрибут"/></älämänt>')

    def test_element_name_invalid(self):
        with etree.xmlfile(self._file) as xf:
            self.assertRaisesRegex(ValueError, "Invalid tag name 'a><b'", xf.element, 'a><b')
            self.assertRaisesRegex(ValueError, "Invalid tag name 'na me'", xf.element, 'na me')
            self.assertRaisesRegex(ValueError, "Invalid tag name", xf.element, '{ns}na"me')
            with xf.element('test'):
                pass
        self.assertXml('<test></test>')

    def test_attribute_name_invalid(self):
        with etree.xmlfile(self._file) as xf:
            self.assertRaisesRegex(ValueError, "Invalid attribute name 'k=\"v\" x'", xf.element, 'test', {'k="v" x': 'v'})
            self.assertRaisesRegex(ValueError, "Invalid attribute name", xf.element, 'test', {'{ns}k>': 'v'})
            self.assertRaisesRegex(ValueError, "Invalid attribute name 'k><x'", xf.element, 'test', **{'k><x': 'v'})
            with xf.element('test', {'k': 'v'}):
                pass
        self.assertXml('<test k="v"></test>')

    def test_element_name_prefixed(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('p:test', {'xmlns:p': 'nsURI'}):
                pass
        self.assertXml('<p:test xmlns:p="nsURI"></p:test>')

    def test_escaping(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('test'):
                xf.write('Comments: <!-- text -->\n')
                xf.write('Entities: &amp;')
        self.assertXml(
            '<test>Comments: &lt;!-- text --&gt;\nEntities: &amp;amp;</test>')

    def test_cdata_escaping(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('test'):
                xf.write(CDATA('Ensure ]]> is escaped using separate CDATA nodes'))
        self.assertXml(
            '<test><![CDATA[Ensure ]]]]><![CDATA[> is escaped using separate CDATA nodes]]></test>')

    def test_cdata_trailing_bracket(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('test'):
                xf.write(CDATA('End text with bracket: ]'))
        self.assertXml(
            '<test><![CDATA[End text with bracket: ]]]></test>')

    def test_encoding(self):
        with etree.xmlfile(self._file, encoding='utf-16') as xf:
            with xf.element('test'):
                xf.write('toast')
        self.assertXml('<test>toast</test>', encoding='utf-16')

    def test_buffering(self):
        with etree.xmlfile(self._file, buffered=False) as xf:
            with xf.element('test'):
                self.assertXml("<test>", reparse=False)
                xf.write('toast')
                self.assertXml("<test>toast", reparse=False)
                with xf.element('taste'):
                    self.assertXml("<test>toast<taste>", reparse=False)
                    xf.write('some', etree.Element("more"), "toast")
                    self.assertXml("<test>toast<taste>some<more/>toast", reparse=False)
                self.assertXml("<test>toast<taste>some<more/>toast</taste>", reparse=False)
                xf.write('end')
                self.assertXml("<test>toast<taste>some<more/>toast</taste>end", reparse=False)
            self.assertXml("<test>toast<taste>some<more/>toast</taste>end</test>", reparse=False)
        self.assertXml("<test>toast<taste>some<more/>toast</taste>end</test>")

    def test_flush(self):
        with etree.xmlfile(self._file, buffered=True) as xf:
            with xf.element('test'):
                self.assertXml("", reparse=False)
                xf.write('toast')
                self.assertXml("", reparse=False)
                with xf.element('taste'):
                    self.assertXml("", reparse=False)
                    xf.flush()
                    self.assertXml("<test>toast<taste>", reparse=False)
                self.assertXml("<test>toast<taste>", reparse=False)
            self.assertXml("<test>toast<taste>", reparse=False)
        self.assertXml("<test>toast<taste></taste></test>")

    def test_non_io_exception_continues_closing(self):
        try:
            with etree.xmlfile(self._file) as xf:
                with xf.element('root'):
                    with xf.element('test'):
                        xf.write("BEFORE")
                        raise TypeError("FAIL!")
                    xf.write("AFTER")
        except TypeError as exc:
            self.assertTrue("FAIL" in str(exc), exc)
        else:
            self.assertTrue(False, "exception not propagated")
        self.assertXml("<root><test>BEFORE</test></root>")

    def test_generator_close_continues_closing(self):
        def gen():
            with etree.xmlfile(self._file) as xf:
                with xf.element('root'):
                    while True:
                        content = (yield)
                        with xf.element('entry'):
                            xf.write(content)

        g = gen()
        next(g)
        g.send('A')
        g.send('B')
        g.send('C')
        g.close()
        self.assertXml("<root><entry>A</entry><entry>B</entry><entry>C</entry></root>")

    def test_failure_preceding_text(self):
        try:
            with etree.xmlfile(self._file) as xf:
                xf.write('toast')
        except etree.LxmlSyntaxError:
            self.assertTrue(True)
        else:
            self.assertTrue(False)

    def test_failure_preceding_cdata(self):
        try:
            with etree.xmlfile(self._file) as xf:
                xf.write(CDATA('toast & jam'))
        except etree.LxmlSyntaxError:
            self.assertTrue(True)
        else:
            self.assertTrue(False)

    def test_failure_trailing_text(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('test'):
                pass
            try:
                xf.write('toast')
            except etree.LxmlSyntaxError:
                self.assertTrue(True)
            else:
                self.assertTrue(False)

    def test_failure_trailing_cdata(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('test'):
                pass
            try:
                xf.write(CDATA('toast & jam'))
            except etree.LxmlSyntaxError:
                self.assertTrue(True)
            else:
                self.assertTrue(False)

    def test_failure_trailing_Element(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('test'):
                pass
            try:
                xf.write(etree.Element('test'))
            except etree.LxmlSyntaxError:
                self.assertTrue(True)
            else:
                self.assertTrue(False)

    def test_closing_out_of_order_in_error_case(self):
        cm_exit = None
        try:
            with etree.xmlfile(self._file) as xf:
                x = xf.element('test')
                cm_exit = x.__exit__
                x.__enter__()
                raise ValueError('123')
        except ValueError:
            self.assertTrue(cm_exit)
            try:
                cm_exit(ValueError, ValueError("huhu"), None)
            except etree.LxmlSyntaxError:
                self.assertTrue(True)
            else:
                self.assertTrue(False)
        else:
            self.assertTrue(False)

    def _read_file(self):
        pos = self._file.tell()
        self._file.seek(0)
        try:
            return self._file.read()
        finally:
            self._file.seek(pos)

    def _parse_file(self):
        pos = self._file.tell()
        self._file.seek(0)
        try:
            return etree.parse(self._file)
        finally:
            self._file.seek(pos)

    def tearDown(self):
        if self._file is not None:
            self._file.close()

    def assertXml(self, expected, encoding='utf8', reparse=True):
        output = self._read_file()
        self.assertEqual(output.decode(encoding), expected)

        if not reparse:
            return

        def compare(el1, el2):
            self.assertEqual(el1.tag, el2.tag)
            self.assertEqual(el1.text, el2.text)
            self.assertEqual(el1.tail, el2.tail)
            self.assertEqual(el1.attrib, el2.attrib)

            self.assertEqual(len(el1), len(el2))
            for child1, child2 in zip(el1, el2):
                compare(child1, child2)

        root_out = etree.fromstring(output)
        root_expected = etree.fromstring(expected)
        compare(root_out, root_expected)


class BytesIOXmlFileTestCase(_XmlFileTestCaseBase):
    __test__ = True

    def setUp(self):
        self._file = BytesIO()

    def test_filelike_close(self):
        with etree.xmlfile(self._file, close=True) as xf:
            with xf.element('test'):
                pass
        self.assertRaises(ValueError, self._file.getvalue)


class TempXmlFileTestCase(_XmlFileTestCaseBase):
    __test__ = True

    def setUp(self):
        self._file = tempfile.TemporaryFile()


@skipIf(sys.platform.startswith("win"), "Can't reopen temporary files on Windows")
class TempPathXmlFileTestCase(_XmlFileTestCaseBase):
    __test__ = True

    def setUp(self):
        self._tmpfile = tempfile.NamedTemporaryFile()
        self._file = self._tmpfile.name

    def tearDown(self):
        try:
            self._tmpfile.close()
        finally:
            if os.path.exists(self._tmpfile.name):
                os.unlink(self._tmpfile.name)

    def _read_file(self):
        self._tmpfile.seek(0)
        return self._tmpfile.read()

    def _parse_file(self):
        self._tmpfile.seek(0)
        return etree.parse(self._tmpfile)

    @skipIf(not os.path.exists('/dev/full'), "needs /dev/full")
    def test_write_disk_full(self):
        # Writing to /dev/full fails with ENOSPC.  The small output stays in the
        # output buffer until the file gets closed.
        with self.assertRaises(etree.SerialisationError):
            with etree.xmlfile('/dev/full') as xf:
                xf.write(etree.Element('test'))

    @skipIf(True, "temp file behaviour is too platform specific here")
    def test_buffering(self):
        pass

    @skipIf(True, "temp file behaviour is too platform specific here")
    def test_flush(self):
        pass


class SimpleFileLikeXmlFileTestCase(_XmlFileTestCaseBase):
    __test__ = True

    class SimpleFileLike:
        def __init__(self, target):
            self._target = target
            self.write = target.write
            self.tell = target.tell
            self.seek = target.seek
            self.closed = False

        def close(self):
            assert not self.closed
            self.closed = True
            self._target.close()

    def setUp(self):
        self._target = BytesIO()
        self._file = self.SimpleFileLike(self._target)

    def _read_file(self):
        return self._target.getvalue()

    def _parse_file(self):
        pos = self._file.tell()
        self._target.seek(0)
        try:
            return etree.parse(self._target)
        finally:
            self._target.seek(pos)

    def test_filelike_not_closing(self):
        with etree.xmlfile(self._file) as xf:
            with xf.element('test'):
                pass
        self.assertFalse(self._file.closed)

    def test_filelike_close(self):
        with etree.xmlfile(self._file, close=True) as xf:
            with xf.element('test'):
                pass
        self.assertTrue(self._file.closed)
        self._file = None  # prevent closing in tearDown()

    def test_write_fails(self):
        class WriteError(Exception):
            pass

        class Writer:
            def __init__(self, trigger):
                self._trigger = trigger
                self._failed = False

            def write(self, data):
                assert not self._failed, "write() called again after failure"
                if self._trigger in data:
                    self._failed = True
                    raise WriteError("FAILED: " + self._trigger.decode('utf8'))

        for trigger in ['text', 'root', 'tag', 'noflush']:
            try:
                with etree.xmlfile(Writer(trigger.encode('utf8')), encoding='utf8') as xf:
                    with xf.element('root'):
                        xf.flush()
                        with xf.element('tag'):
                            xf.write('text')
                            xf.flush()
                            xf.write('noflush')
                        xf.flush()
                    xf.flush()
            except WriteError as exc:
                self.assertTrue('FAILED: ' + trigger in str(exc))
            else:
                self.assertTrue(False, "exception not raised for '%s'" % trigger)


class HtmlFileTestCase(_XmlFileTestCaseBase):
    __test__ = True

    def setUp(self):
        self._file = BytesIO()

    def assertXml(self, expected, encoding='utf8', reparse=False):
        super(HtmlFileTestCase, self).assertXml(expected, encoding, reparse=reparse)

    def test_void_elements(self):
        # http://www.w3.org/TR/html5/syntax.html#elements-0
        void_elements = {
            "area", "base", "br", "col", "embed", "hr", "img", "input",
            "keygen", "link", "meta", "param", "source", "track", "wbr"}

        # FIXME: These don't get serialized as void elements.
        void_elements.difference_update([
            'area', 'embed', 'keygen', 'source', 'track', 'wbr'
        ])

        for tag in sorted(void_elements):
            with etree.htmlfile(self._file) as xf:
                xf.write(etree.Element(tag))
            self.assertXml('<%s>' % tag)
            self._file = BytesIO()

    def test_method_context_manager_misuse(self):
        with etree.htmlfile(self._file) as xf:
            with xf.element('foo'):
                cm = xf.method('xml')
                cm.__enter__()

                self.assertRaises(LxmlSyntaxError, cm.__enter__)

                cm2 = xf.method('xml')
                cm2.__enter__()
                cm2.__exit__(None, None, None)

                self.assertRaises(LxmlSyntaxError, cm2.__exit__, None, None, None)

                cm3 = xf.method('xml')
                cm3.__enter__()
                with xf.method('html'):
                    self.assertRaises(LxmlSyntaxError, cm3.__exit__, None, None, None)

    def test_xml_mode_write_inside_html(self):
        tag = 'foo'
        attrib = {'selected': 'bar'}
        elt = etree.Element(tag, attrib=attrib)

        with etree.htmlfile(self._file) as xf:
            with xf.element("root"):
                xf.write(elt)  # 1

                assert elt.text is None
                xf.write(elt, method='xml')  # 2

                elt.text = ""
                xf.write(elt, method='xml')  # 3

                with xf.element(tag, attrib=attrib, method='xml'):
                    pass # 4

                xf.write(elt)  # 5

                with xf.method('xml'):
                    xf.write(elt)  # 6

        self.assertXml(
            '<root>'
                '<foo selected></foo>'  # 1
                '<foo selected="bar"/>'  # 2
                '<foo selected="bar"></foo>'  # 3
                '<foo selected="bar"></foo>'  # 4
                '<foo selected></foo>'  # 5
                '<foo selected="bar"></foo>'  # 6
            '</root>')
        self._file = BytesIO()

    def test_xml_mode_element_inside_html(self):
        # The htmlfile already outputs in xml mode for .element calls. This
        # test actually illustrates a bug

        with etree.htmlfile(self._file) as xf:
            with xf.element("root"):
                with xf.element('foo', attrib={'selected': 'bar'}):
                    pass

        self.assertXml(
            '<root>'
              # '<foo selected></foo>'  # FIXME: this is the correct output
                                        # in html mode
              '<foo selected="bar"></foo>'
            '</root>')
        self._file = BytesIO()

    def test_attribute_quoting(self):
        with etree.htmlfile(self._file) as xf:
            with xf.element("tagname", attrib={"attr": '"misquoted"'}):
                xf.write("foo")

        self.assertXml('<tagname attr="&quot;misquoted&quot;">foo</tagname>')

    def test_attribute_quoting_unicode(self):
        with etree.htmlfile(self._file) as xf:
            with xf.element("tagname", attrib={"attr": '"misquöted\u3344\U00013344"'}):
                xf.write("foo")

        self.assertXml('<tagname attr="&quot;misqu&#246;ted&#13124;&#78660;&quot;">foo</tagname>')

    def test_html_name_invalid(self):
        with etree.htmlfile(self._file) as xf:
            self.assertRaisesRegex(ValueError, "Invalid HTML tag name 'p><script'", xf.element, 'p><script')
            self.assertRaisesRegex(ValueError, "Invalid HTML attribute name 'a><script'", xf.element, 'p', {'a><script': 'v'})
            self.assertRaisesRegex(ValueError, "Invalid HTML attribute name 'a onclick'", xf.element, 'p', {'a onclick': 'v'})
            self.assertRaisesRegex(ValueError, "Invalid HTML attribute name 'onclick=alert'", xf.element, 'p', {'onclick=alert': 'v'})
            with xf.element('p', {'@click': 'v'}):
                pass
        self.assertXml('<p @click="v"></p>')

    def test_unescaped_script(self):
        with etree.htmlfile(self._file) as xf:
            elt = etree.Element('script')
            elt.text = "if (a < b);"
            xf.write(elt)
        self.assertXml('<script>if (a < b);</script>')

    def test_unescaped_script_incremental(self):
        with etree.htmlfile(self._file) as xf:
            with xf.element('script'):
                xf.write("if (a < b);")

        self.assertXml('<script>if (a < b);</script>')

    def test_write_declaration(self):
        with etree.htmlfile(self._file) as xf:
            try:
                xf.write_declaration()
            except etree.LxmlSyntaxError:
                self.assertTrue(True)
            else:
                self.assertTrue(False)
            xf.write(etree.Element('html'))

    def test_write_namespaced_element(self):
        with etree.htmlfile(self._file) as xf:
            xf.write(etree.Element('{some_ns}some_tag'))
        self.assertXml('<ns0:some_tag xmlns:ns0="some_ns"></ns0:some_tag>')

    def test_open_namespaced_element(self):
        with etree.htmlfile(self._file) as xf:
            with xf.element("{some_ns}some_tag"):
                pass
        self.assertXml('<ns0:some_tag xmlns:ns0="some_ns"></ns0:some_tag>')


class AsyncXmlFileTestCase(HelperTestCase):
    def test_async_api(self):
        out = io.BytesIO()
        xf = etree.xmlfile(out)
        scm = xf.__enter__()
        acm = xf.__aenter__()
        list(acm.__await__())  # fake await to avoid destructor warning

        def api_of(obj):
            return sorted(name for name in dir(scm) if not name.startswith('__'))

        a_api = api_of(acm)

        self.assertEqual(api_of(scm), api_of(acm))
        self.assertTrue('write' in a_api)
        self.assertTrue('element' in a_api)
        self.assertTrue('method' in a_api)
        self.assertTrue(len(a_api) > 5)

    def _run_async(self, coro):
        while True:
            try:
                coro.send(None)
            except StopIteration as ex:
                return ex.value

    def test_async(self):
        code = textwrap.dedent("""\
        async def test_async_xmlfile(close=True, buffered=True):
            class Writer(object):
                def __init__(self):
                    self._data = []
                    self._all_data = None
                    self._calls = 0

                async def write(self, data):
                    self._calls += 1
                    self._data.append(data)

                async def close(self):
                    assert self._all_data is None
                    assert self._data is not None
                    self._all_data = b''.join(self._data)
                    self._data = None  # make writing fail afterwards

            async def generate(out, close=True, buffered=True):
                async with etree.xmlfile(out, close=close, buffered=buffered) as xf:
                    async with xf.element('root'):
                        await xf.write('root-text')
                        async with xf.method('html'):
                            await xf.write(etree.Element('img', src='http://huhu.org/'))
                        await xf.flush()
                        for i in range(3):
                            async with xf.element('el'):
                                await xf.write('text-%d' % i)

            out = Writer()
            await generate(out, close=close, buffered=buffered)
            if not close:
                await out.close()
            assert out._data is None, out._data
            return out._all_data, out._calls
        """)
        lns = {}
        exec(code, globals(), lns)
        test_async_xmlfile = lns['test_async_xmlfile']

        expected = (
            b'<root>root-text<img src="http://huhu.org/">'
            b'<el>text-0</el><el>text-1</el><el>text-2</el></root>'
        )

        data, calls = self._run_async(test_async_xmlfile(close=True))
        self.assertEqual(expected, data)
        self.assertEqual(2, calls)  # only flush() and close()

        data, calls = self._run_async(test_async_xmlfile(close=False))
        self.assertEqual(expected, data)
        self.assertEqual(2, calls)  # only flush() and close()

        data, unbuffered_calls = self._run_async(test_async_xmlfile(buffered=False))
        self.assertEqual(expected, data)
        self.assertTrue(unbuffered_calls > calls, unbuffered_calls)


def test_suite():
    suite = unittest.TestSuite()
    suite.addTests([
        unittest.defaultTestLoader.loadTestsFromTestCase(BytesIOXmlFileTestCase),
        unittest.defaultTestLoader.loadTestsFromTestCase(TempXmlFileTestCase),
        unittest.defaultTestLoader.loadTestsFromTestCase(TempPathXmlFileTestCase),
        unittest.defaultTestLoader.loadTestsFromTestCase(SimpleFileLikeXmlFileTestCase),
        unittest.defaultTestLoader.loadTestsFromTestCase(HtmlFileTestCase),
        unittest.defaultTestLoader.loadTestsFromTestCase(AsyncXmlFileTestCase),
    ])
    return suite


# Hide test base classes from test discovery.
del _XmlFileTestCaseBase


if __name__ == '__main__':
    print('to test use test.py %s' % __file__)
