import doctest
import sys
import unittest
import warnings
from lxml import html

class TestBasicFeatures(unittest.TestCase):
    def test_various_mixins(self):
        base_url = "http://example.org"
        doc = html.fromstring("""
        <root>
            <!-- comment -->
            &entity;
            <el/>
        </root>
        """, base_url=base_url)
        self.assertEqual(doc.getroottree().docinfo.URL, base_url)
        self.assertEqual(len(doc), 2)
        self.assertIsInstance(doc[0], html.HtmlComment)
        self.assertIsInstance(doc[1], html.HtmlElement)
        for child in doc:
            # base_url makes sense on all nodes (kinda) whereas `classes` or
            # `get_rel_links` not really
            self.assertEqual(child.base_url, base_url)

    def test_set_empty_attribute(self):
        e = html.Element('e')
        e.set('a')
        e.set('b', None)
        e.set('c', '')
        self.assertEqual(
            html.tostring(e),
            b'<e a b c=""></e>',
            "Attributes set to `None` should yield empty attributes"
        )
        self.assertEqual(e.get('a'), '', "getting the empty attribute results in an empty string")
        self.assertEqual(e.attrib, {
            'a': '',
            'b': '',
            'c': '',
        })

    def test_element_head_body(self):
        doc = html.fromstring("""
        <HTML>
          <HEAD>
          </HEAD>
          <BODY>
            <p>
          </body>
        </HTML>
        """)

        head = doc.head
        body = doc.body

        self.assertIs(doc.head, head)
        self.assertIs(doc.body, body)
        self.assertIs(doc[0].head, head)
        self.assertIs(doc[0].body, body)
        self.assertIs(doc[1].head, head)
        self.assertIs(doc[1].body, body)
        self.assertIs(doc[1][0].head, head)
        self.assertIs(doc[1][0].body, body)

    def test_element_head_body_empty(self):
        doc = html.fromstring("""
        <HTML>
        </HTML>
        """)
        self.assertIsNone(doc.head)
        self.assertIsNone(doc.body)

    def test_tostring_meta_content_type(self):
        # Content-Type meta tags are serialised like any other element now.
        source = (
            '<html><head><meta http-equiv="Content-Type" content="text/html">'
            '<title>t</title></head><body><p>x</p></body></html>')
        doc = html.fromstring(source)
        self.assertEqual(html.tostring(doc), source.encode())
        self.assertEqual(html.tostring(doc, encoding='unicode'), source)

    def test_tostring_meta_content_type_in_text(self):
        # Text that only looks like a Content-Type meta tag must be written
        # out unchanged, which the removal could not guarantee: libxml2
        # writes comments and style/script content unescaped, so the regex
        # matched the text inside them and cut everything up to the next '>',
        # which can be the element's own end tag.
        source = (
            '<div><style>p{}<meta http-equiv="Content-Type"</style>'
            '<!--</style><img src=x onerror=alert(1)>-->'
            '<script>var m = \'<meta http-equiv="Content-Type" content="">\';</script>'
            '</div>')
        div = html.fromstring(source)
        self.assertIsNone(div.find('.//img'))
        self.assertEqual(html.tostring(div, encoding='unicode'), source)
        self.assertEqual(html.tostring(div), source.encode())

    def test_tostring_include_meta_content_type_deprecated(self):
        source = '<div><meta http-equiv="Content-Type" content="text/html"></div>'
        div = html.fromstring(source)
        for value in (True, False):
            with warnings.catch_warnings(record=True) as logged:
                warnings.simplefilter('always')
                result = html.tostring(div, include_meta_content_type=value)
            self.assertEqual(result, source.encode())
            self.assertEqual(len(logged), 1)
            self.assertIs(logged[0].category, DeprecationWarning)


def test_suite():
    suite = unittest.TestSuite()
    suite.addTests([doctest.DocFileSuite('test_basic.txt')])
    suite.addTests([doctest.DocTestSuite(html)])
    suite.addTest(unittest.TestLoader().loadTestsFromModule(sys.modules[__name__]))
    return suite

if __name__ == '__main__':
    unittest.main()
