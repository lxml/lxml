import os
import subprocess
import unittest, sys
from ...tests.common_imports import make_doctest, HelperTestCase

try:
    import lxml.html.soupparser
    BS_INSTALLED = True
except ImportError:
    if 'bs4' in sys.modules or 'BeautifulSoup' in sys.modules:
        raise  # seems we managed to import BS but not soupparser
    BS_INSTALLED = False

from lxml.html import tostring


if BS_INSTALLED:
    class SoupParserTestCase(HelperTestCase):
        soupparser = lxml.html.soupparser

        def test_broken_attribute(self):
            html = """\
              <html><head></head><body>
                <form><input type='text' disabled size='10'></form>
              </body></html>
            """
            root = self.soupparser.fromstring(html)
            self.assertTrue(root.find('.//input').get('disabled') is not None)

        def test_empty(self):
            tree = self.soupparser.fromstring('')
            res = b'''<html></html>'''
            self.assertEqual(tostring(tree), res)

        def test_text(self):
            tree = self.soupparser.fromstring('huhu')
            res = b'''<html>huhu</html>'''
            self.assertEqual(tostring(tree), res)

        def test_raw_text_entities(self):
            # Character references are not references inside <style> and
            # <script>, and libxml2 serialises their content unescaped.
            html = ('<div>'
                    '<style>/* &lt;/style&gt;&lt;img src=x onerror=alert(1)&gt; */</style>'
                    '<script>var a = 1 &lt; 2 &amp;&amp; 3;</script>'
                    '</div>')
            res = (b'<html><div>'
                   b'<style>/* &lt;/style&gt;&lt;img src=x onerror=alert(1)&gt; */</style>'
                   b'<script>var a = 1 &lt; 2 &amp;&amp; 3;</script>'
                   b'</div></html>')
            tree = self.soupparser.fromstring(html)
            self.assertEqual(tostring(tree), res)
            reparsed = lxml.html.fromstring(tostring(tree))
            self.assertEqual([], list(reparsed.iter('img')))

        def test_escaped_entity_reference(self):
            html = '<p title="&amp;nbsp;">&amp;lt;b&amp;gt;</p>'
            res = b'<html><p title="&amp;nbsp;">&amp;lt;b&amp;gt;</p></html>'
            tree = self.soupparser.fromstring(html)
            self.assertEqual(tostring(tree), res)

        def test_adjacent_text_in_convert_tree(self):
            source = (
                '<html><body>before</span>after'
                '<span>inner</span>tail</b>after'
                '<!--comment-->more</em>next<?pi data?>end'
                '</body></html>')
            beautifulsoup = self.soupparser.BeautifulSoup
            bsargs = {}
            if hasattr(beautifulsoup, "DEFAULT_BUILDER_FEATURES"):
                bsargs["features"] = "html.parser"
            soup = beautifulsoup(source, **bsargs)

            body = self.soupparser.convert_tree(soup)[0]
            span, comment, pi = body

            self.assertEqual(body.text, "beforeafter")
            self.assertEqual(span.text, "inner")
            self.assertEqual(span.tail, "tailafter")
            self.assertEqual(comment.text, "comment")
            self.assertEqual(comment.tail, "morenext")
            self.assertEqual(pi.text, "data")
            self.assertEqual(pi.tail, "end")
            self.assertEqual(
                tostring(body, method="html"),
                b"<body>beforeafter<span>inner</span>tailafter"
                b"<!--comment-->morenext<?pi data>end</body>")

        def test_mixed_content_order(self):
            source = '<a>before<!-- c --><?pi data?><b>inside</b>after<i/>end'
            beautifulsoup = self.soupparser.BeautifulSoup
            bsargs = {}
            if hasattr(beautifulsoup, "DEFAULT_BUILDER_FEATURES"):
                bsargs["features"] = "html.parser"
            soup = beautifulsoup(source, **bsargs)
            tree = self.soupparser.convert_tree(soup)[0]
            self.assertEqual(
                tostring(tree),
                b'<a>before<!-- c --><?pi data><b>inside</b>after'
                b'<i></i>end</a>')

        def test_deep_tree(self):
            if not hasattr(
                    self.soupparser.BeautifulSoup,
                    "DEFAULT_BUILDER_FEATURES"):
                self.skipTest("deep tree fixture requires BeautifulSoup 4")

            code = '''\
import sys
from bs4 import BeautifulSoup, Tag
from lxml.html.soupparser import convert_tree

sys.setrecursionlimit(100)
soup = BeautifulSoup("", "html.parser")
node = Tag(name="n")
soup.contents = [node]
for _ in range(50_000):
    child = Tag(name="n")
    node.contents = [child]
    node = child

root = convert_tree(soup)[0]
depth = 0
while len(root):
    depth += 1
    root = root[0]
assert depth == 50_000, depth
'''
            result = subprocess.run(
                [sys.executable, '-c', code], capture_output=True, text=True,
                timeout=60,
                env=dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path)))
            self.assertEqual(result.returncode, 0, result.stderr)

        def test_body(self):
            html = '''<body><p>test</p></body>'''
            res = b'''<html><body><p>test</p></body></html>'''
            tree = self.soupparser.fromstring(html)
            self.assertEqual(tostring(tree), res)

        def test_head_body(self):
            # HTML tag missing, parser should fix that
            html = '<head><title>test</title></head><body><p>test</p></body>'
            res = b'<html><head><title>test</title></head><body><p>test</p></body></html>'
            tree = self.soupparser.fromstring(html)
            self.assertEqual(tostring(tree), res)

        def test_wrap_html(self):
            # <head> outside <html>, parser should fix that
            html = '<head><title>title</title></head><html><body/></html>'
            res = b'<html><head><title>title</title></head><body></body></html>'
            tree = self.soupparser.fromstring(html)
            self.assertEqual(tostring(tree), res)

        def test_comment_hyphen(self):
            # These are really invalid XML as per specification
            # https://www.w3.org/TR/REC-xml/#sec-comments
            html = b'<html><!-- comment -- with double-hyphen --></html>'
            tree = self.soupparser.fromstring(html)
            self.assertEqual(tostring(tree), html)

            html = b'<html><!-- comment ends with hyphen ---></html>'
            tree = self.soupparser.fromstring(html)
            self.assertEqual(tostring(tree), html)

        def test_comment_end(self):
            # BeautifulSoup's HTML parser ends a comment only at "-->", while HTML
            # parsers also end it at "--!>" and read "<!-->" and "<!--->" as empty
            # comments.  Text beyond the end of the comment is not comment content,
            # so it must be kept, but it must not come back out as markup.
            for html in ('<div><!--c--!><img src=x onerror=alert(1)>--></div>',
                         '<div><!-->c<img src=x onerror=alert(1)>--></div>',
                         '<div><!--->c<img src=x onerror=alert(1)>--></div>'):
                tree = self.soupparser.fromstring(html)
                output = tostring(tree)
                self.assertIn(b'alert(1)', output, html)
                # Serialising and parsing again must not create new elements.
                reparsed = lxml.html.fromstring(output)
                self.assertEqual(len(tree.findall('.//img')),
                                 len(reparsed.findall('.//img')), html)

        def test_comment_pi(self):
            html = '''<!-- comment -->
<?test asdf?>
<head><title>test</title></head><body><p>test</p></body>
<!-- another comment -->'''
            res = b'''<!DOCTYPE html PUBLIC "-//W3C//DTD HTML 4.0 Transitional//EN" "http://www.w3.org/TR/REC-html40/loose.dtd">
<!-- comment --><?test asdf?><html><head><title>test</title></head><body><p>test</p></body></html><!-- another comment -->'''
            tree = self.soupparser.fromstring(html).getroottree()
            self.assertEqual(tostring(tree, method='html'), res)

        def test_doctype1(self):
            # Test document type declaration, comments and PI's
            # outside the root
            html = \
'''<!DOCTYPE html PUBLIC "-//W3C//DTD HTML 4.01//EN" "http://www.w3.org/TR/html4/strict.dtd">
<!--another comment--><html><head><title>My first HTML document</title></head><body><p>Hello world!</p></body></html><?foo bar>'''

            res = \
b'''<!DOCTYPE html PUBLIC "-//W3C//DTD HTML 4.01//EN" "http://www.w3.org/TR/html4/strict.dtd">
<!--another comment--><html><head><title>My first HTML document</title></head><body><p>Hello world!</p></body></html><?foo bar?>'''

            tree = self.soupparser.fromstring(html).getroottree()
            self.assertEqual(tree.docinfo.public_id, "-//W3C//DTD HTML 4.01//EN")
            self.assertEqual(tostring(tree), res)

        def test_doctype2(self):
            # Test document type declaration, comments and PI's
            # outside the root
            html = \
'''<!DOCTYPE html PUBLIC "-//IETF//DTD HTML//EN">
<!--another comment--><html><head><title>My first HTML document</title></head><body><p>Hello world!</p></body></html><?foo bar?>'''

            res = \
b'''<!DOCTYPE html PUBLIC "-//IETF//DTD HTML//EN">
<!--another comment--><html><head><title>My first HTML document</title></head><body><p>Hello world!</p></body></html><?foo bar?>'''

            tree = self.soupparser.fromstring(html).getroottree()
            self.assertEqual(tree.docinfo.public_id, "-//IETF//DTD HTML//EN")
            self.assertEqual(tostring(tree), res)

        def test_doctype_html5(self):
            # html 5 doctype declaration
            html = b'<!DOCTYPE html>\n<html lang="en"></html>'

            tree = self.soupparser.fromstring(html).getroottree()
            self.assertTrue(tree.docinfo.public_id is None)
            self.assertEqual(tostring(tree), html)


def test_suite():
    suite = unittest.TestSuite()
    if BS_INSTALLED:
        suite.addTests([unittest.defaultTestLoader.loadTestsFromTestCase(SoupParserTestCase)])
        #suite.addTests([make_doctest('elementsoup.txt')])  # FIXME: Py2-only ?
    return suite


if __name__ == '__main__':
    unittest.main()
