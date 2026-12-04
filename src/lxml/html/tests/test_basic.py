import doctest
import sys
import unittest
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
        source = (
            '<html><head><meta http-equiv="Content-Type" content="text/html">'
            '<title>t</title></head><body><p>x</p></body></html>')
        doc = html.fromstring(source)
        self.assertEqual(
            html.tostring(doc),
            b'<html><head><title>t</title></head><body><p>x</p></body></html>')
        self.assertEqual(
            html.tostring(doc, include_meta_content_type=True),
            source.encode())
        # The tree itself is left unchanged.
        self.assertEqual(len(doc.head), 2)

    def test_tostring_meta_content_type_restores_tree(self):
        # The elements are taken out of the tree only while it is being
        # serialised, so the tree must come back exactly as it was,
        # surrounding text included.
        source = (
            '<div>a'
            '<meta http-equiv="Content-Type" content="text/html">b'
            '<meta http-equiv="Content-Type" content="text/plain">c'
            '<span>s</span>d'
            '<meta http-equiv="Content-Type">e'
            '</div>')
        div = html.fromstring(source)
        self.assertEqual(
            html.tostring(div), b'<div>abc<span>s</span>de</div>')
        self.assertEqual(
            html.tostring(div, include_meta_content_type=True),
            source.encode())
        self.assertEqual(
            [el.tag for el in div], ['meta', 'meta', 'span', 'meta'])
        self.assertEqual(div.text, 'a')
        self.assertEqual([el.tail for el in div], ['b', 'c', 'd', 'e'])

    def test_tostring_meta_content_type_keeps_empty_text(self):
        # Moving the tail text around must not turn an empty string into None
        # (or the other way round), because XPath can tell the two apart.
        div = html.Element('div')
        div.text = ''
        meta = html.Element('meta', {'http-equiv': 'Content-Type'})
        meta.tail = 'x'
        div.append(meta)
        span = html.Element('span')
        span.tail = ''
        div.append(span)
        meta = html.Element('meta', {'http-equiv': 'Content-Type'})
        meta.tail = 'y'
        div.append(meta)

        text_nodes = div.xpath('count(text())')
        self.assertEqual(html.tostring(div), b'<div>x<span></span>y</div>')
        self.assertEqual(div.text, '')
        self.assertEqual(div[1].tail, '')
        self.assertEqual(div.xpath('count(text())'), text_nodes)

    def test_tostring_meta_content_type_many(self):
        # Many adjacent tags must not be reordered by the detaching, and the
        # text that moves while they are out of the tree must not be copied
        # once per tag.
        count = 500
        source = '<div>t%s</div>' % ''.join(
            '<meta http-equiv="Content-Type" content="%d">%d' % (i, i)
            for i in range(count))
        tails = [str(i) for i in range(count)]
        div = html.fromstring(source)
        self.assertEqual(
            html.tostring(div, encoding='unicode'),
            '<div>t%s</div>' % ''.join(tails))
        self.assertEqual(
            html.tostring(div, include_meta_content_type=True,
                          encoding='unicode'),
            source)
        self.assertEqual([el.get('content') for el in div], tails)
        self.assertEqual([el.tail for el in div], tails)
        self.assertEqual(div.text, 't')

    def test_tostring_meta_content_type_in_text(self):
        # Text that only looks like the meta tag must be written unchanged,
        # especially when it is unescaped (script, style, comments).
        source = (
            '<div><style>p{}<meta http-equiv="Content-Type"</style>'
            '<!--</style><img src=x onerror=alert(1)>-->'
            '<script>var m = \'<meta http-equiv="Content-Type" content="">\';</script>'
            '</div>')
        div = html.fromstring(source)
        self.assertEqual(html.tostring(div, encoding='unicode'), source)
        self.assertEqual(html.tostring(div), source.encode())


def test_suite():
    suite = unittest.TestSuite()
    suite.addTests([doctest.DocFileSuite('test_basic.txt')])
    suite.addTests([doctest.DocTestSuite(html)])
    suite.addTest(unittest.TestLoader().loadTestsFromModule(sys.modules[__name__]))
    return suite

if __name__ == '__main__':
    unittest.main()
