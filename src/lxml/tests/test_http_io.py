"""
Web IO test cases (wsgiref)
"""


import unittest
import textwrap
import sys
import gzip
import os
import tempfile

from .common_imports import etree, HelperTestCase, BytesIO, _bytes
from .dummy_http_server import webserver, HTTPRequestCollector


def needs_http(test_method, _skip_when_called=unittest.skip("needs HTTP support in libxml2")):
    if "http" in etree.LIBXML_FEATURES:
        return test_method
    return _skip_when_called(test_method)


class HttpIOTestCase(HelperTestCase):
    etree = etree

    def _parse_from_http(self, data, code=200, headers=None):
        parser = self.etree.XMLParser(no_network=False)
        handler = HTTPRequestCollector(data, code, headers)
        with webserver(handler) as host_url:
            tree = self.etree.parse(host_url + 'TEST', parser=parser)
        self.assertEqual([('/TEST', [])], handler.requests)
        return tree

    @needs_http
    def test_http_client(self):
        tree = self._parse_from_http(b'<root><a/></root>')
        self.assertEqual('root', tree.getroot().tag)
        self.assertEqual('a', tree.getroot()[0].tag)

    @needs_http
    def test_http_client_404(self):
        try:
            self._parse_from_http(b'<root/>', code=404)
        except OSError:
            self.assertTrue(True)
        else:
            self.assertTrue(False, "expected IOError")

    @needs_http
    def test_http_client_gzip(self):
        f = BytesIO()
        gz = gzip.GzipFile(fileobj=f, mode='w', filename='test.xml')
        gz.write(b'<root><a/></root>')
        gz.close()
        data = f.getvalue()
        del f, gz

        headers = [('Content-Encoding', 'gzip')]
        tree = self._parse_from_http(data, headers=headers)
        self.assertEqual('root', tree.getroot().tag)
        self.assertEqual('a', tree.getroot()[0].tag)

    @needs_http
    def test_parser_input_mix(self):
        data = b'<root><a/></root>'
        handler = HTTPRequestCollector(data)
        parser = self.etree.XMLParser(no_network=False)

        with webserver(handler) as host_url:
            tree = self.etree.parse(host_url, parser=parser)
            root = tree.getroot()
            self.assertEqual('a', root[0].tag)

            root = self.etree.fromstring(data)
            self.assertEqual('a', root[0].tag)

            tree = self.etree.parse(host_url, parser=parser)
            root = tree.getroot()
            self.assertEqual('a', root[0].tag)

            root = self.etree.fromstring(data)
            self.assertEqual('a', root[0].tag)

        root = self.etree.fromstring(data)
        self.assertEqual('a', root[0].tag)

    @staticmethod
    def _dtd_referencing(url):
        return BytesIO(f'<!ENTITY % ext SYSTEM "{url}"> %ext;'.encode())

    @needs_http
    def test_dtd_entity_no_network(self):
        # DTD() let libxml2 load the DTD and its external entities over the network,
        # although the default parser forbids network access.
        handler = HTTPRequestCollector(b'<!ELEMENT b EMPTY>')
        with webserver(handler) as host_url:
            try:
                dtd = self.etree.DTD(self._dtd_referencing(host_url + 'ext.ent'))
            except self.etree.DTDParseError:
                pass
            else:
                self.assertFalse(dtd.validate(self.etree.XML(b"<b/>")))
            self.assertRaises(self.etree.DTDParseError, self.etree.DTD, host_url + 'test.dtd')
        self.assertEqual([], handler.requests)

    @needs_http
    def test_dtd_entity_network(self):
        handler = HTTPRequestCollector(b'<!ELEMENT b EMPTY>')
        self.etree.set_default_parser(self.etree.XMLParser(no_network=False))
        try:
            with webserver(handler) as host_url:
                dtd = self.etree.DTD(self._dtd_referencing(host_url + 'ext.ent'))
        finally:
            self.etree.set_default_parser()
        self.assertEqual([('/ext.ent', [])], handler.requests)
        self.assertTrue(dtd.validate(self.etree.XML(b"<b/>")))

    @needs_http
    def test_network_dtd(self):
        data = [_bytes(textwrap.dedent(s)) for s in [
            # XML file
            '''\
            <?xml version="1.0"?>
            <!DOCTYPE root SYSTEM "./file.dtd">
            <root>&myentity;</root>
            ''',
            # DTD
            '<!ENTITY myentity "DEFINED">',
        ]]

        responses = []
        def handler(environ, start_response):
            start_response('200 OK', [])
            return [responses.pop()]

        with webserver(handler) as host_url:
            # DTD network loading enabled
            responses = data[::-1]
            tree = self.etree.parse(
                host_url + 'dir/test.xml',
                parser=self.etree.XMLParser(
                    load_dtd=True, no_network=False))
            self.assertFalse(responses)  # all read
            root = tree.getroot()
            self.assertEqual('DEFINED', root.text)

            # DTD network loading disabled
            responses = data[::-1]
            try:
                self.etree.parse(
                    host_url + 'dir/test.xml',
                    parser=self.etree.XMLParser(
                        load_dtd=True, no_network=True))
            except self.etree.XMLSyntaxError:
                self.assertTrue("myentity" in str(sys.exc_info()[1]))
                self.assertEqual(1, len(responses))  # DTD not read
            except OSError:
                self.assertTrue("failed to load" in str(sys.exc_info()[1]))
                self.assertEqual(2, len(responses))  # nothing read
            else:
                self.assertTrue(False)

    _IMPORTED_SCHEMA = (
        b'<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema" targetNamespace="urn:imp">'
        b'<xs:element name="i"/></xs:schema>')

    def _schema_importing(self, url, parser=None):
        return self.etree.XML(
            '<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">'
            f'<xs:import namespace="urn:imp" schemaLocation="{url}"/>'
            '<xs:element name="root"/></xs:schema>', parser)

    @needs_http
    def test_xmlschema_import_no_network(self):
        # LP#1234114: libxml2 loads imported schemas with a parser of its own, which allowed
        # network access although the parser of the schema did not.
        handler = HTTPRequestCollector(self._IMPORTED_SCHEMA)
        with webserver(handler) as host_url:
            self.etree.XMLSchema(self._schema_importing(host_url + 'imp.xsd'))
        self.assertEqual([], handler.requests)

    @needs_http
    def test_xmlschema_import_network(self):
        handler = HTTPRequestCollector(self._IMPORTED_SCHEMA)
        parser = self.etree.XMLParser(no_network=False)
        with webserver(handler) as host_url:
            self.etree.XMLSchema(self._schema_importing(host_url + 'imp.xsd', parser))
        self.assertEqual([('/imp.xsd', [])], handler.requests)

    @needs_http
    def test_xmlschema_file_import_no_network(self):
        handler = HTTPRequestCollector(self._IMPORTED_SCHEMA)
        with tempfile.TemporaryDirectory() as temp_dir:
            filename = os.path.join(temp_dir, 'schema.xsd')
            with webserver(handler) as host_url:
                self.etree.ElementTree(self._schema_importing(host_url + 'imp.xsd')).write(filename)
                self.etree.XMLSchema(file=filename)
        self.assertEqual([], handler.requests)

    _INCLUDED_GRAMMAR = (
        b'<grammar xmlns="http://relaxng.org/ns/structure/1.0">'
        b'<start><element name="i"><empty/></element></start></grammar>')

    def _grammar_including(self, url, parser=None):
        return self.etree.XML(
            '<grammar xmlns="http://relaxng.org/ns/structure/1.0">'
            f'<include href="{url}"/></grammar>', parser)

    @needs_http
    def test_relaxng_include_no_network(self):
        # libxml2 loads included grammars with a parser of its own, which allowed network
        # access although the parser of the schema did not.
        handler = HTTPRequestCollector(self._INCLUDED_GRAMMAR)
        with webserver(handler) as host_url:
            self.assertRaises(self.etree.RelaxNGParseError,
                              self.etree.RelaxNG, self._grammar_including(host_url + 'inc.rng'))
        self.assertEqual([], handler.requests)

    @needs_http
    def test_relaxng_include_network(self):
        handler = HTTPRequestCollector(self._INCLUDED_GRAMMAR)
        parser = self.etree.XMLParser(no_network=False)
        with webserver(handler) as host_url:
            schema = self.etree.RelaxNG(self._grammar_including(host_url + 'inc.rng', parser))
        self.assertEqual([('/inc.rng', [])], handler.requests)
        self.assertTrue(schema.validate(self.etree.XML('<i/>')))

    @needs_http
    def test_relaxng_file_include_no_network(self):
        handler = HTTPRequestCollector(self._INCLUDED_GRAMMAR)
        with tempfile.TemporaryDirectory() as temp_dir:
            filename = os.path.join(temp_dir, 'schema.rng')
            with webserver(handler) as host_url:
                self.etree.ElementTree(self._grammar_including(host_url + 'inc.rng')).write(filename)
                self.assertRaises(self.etree.RelaxNGParseError, self.etree.RelaxNG, file=filename)
        self.assertEqual([], handler.requests)


def test_suite():
    suite = unittest.TestSuite()
    suite.addTests([unittest.defaultTestLoader.loadTestsFromTestCase(HttpIOTestCase)])
    return suite


if __name__ == '__main__':
    print('to test use test.py %s' % __file__)
