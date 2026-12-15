import doctest
import sys
import time
import unittest
from lxml import html


class TestRewriteLinks(unittest.TestCase):
    def test_rewrite_links_style_text_many_urls(self):
        css = 'a{background:url(img/%d.png)} @import "sheet%d.css";\n'
        count = 50
        doc = html.fromstring(
            '<html><head><style>%s</style></head><body></body></html>'
            % ''.join(css % (n, n) for n in range(count)))
        doc.make_links_absolute('http://example.com/base/')
        self.assertEqual(
            doc.find('.//style').text,
            ''.join(
                css.replace('img/', 'http://example.com/base/img/')
                   .replace('"sheet', '"http://example.com/base/sheet') % (n, n)
                for n in range(count)))

    def test_rewrite_links_style_text_unchanged_and_changed(self):
        doc = html.fromstring(
            '<html><head><style>a{b:url(keep)} c{d:url(x)} e{f:url(keep)} g{h:url(y)}'
            '</style></head></html>')
        doc.rewrite_links(
            lambda link: link if link == 'keep' else 'LONG-' + link,
            resolve_base_href=False)
        self.assertEqual(
            doc.find('.//style').text,
            'a{b:url(keep)} c{d:url(LONG-x)} e{f:url(keep)} g{h:url(LONG-y)}')

    def test_rewrite_links_style_attribute_many_urls(self):
        doc = html.fromstring(
            '<div style="a:url(1.png);b:url(\'2.png\');c:url(&quot;3.png&quot;)"></div>')
        doc.rewrite_links(lambda link: 'http://h/' + link, resolve_base_href=False)
        self.assertEqual(
            doc.get('style'),
            'a:url(http://h/1.png);b:url(\'http://h/2.png\');c:url("http://h/3.png")')

    def test_rewrite_links_none_removes_style_text_and_attribute(self):
        doc = html.fromstring(
            '<html><head><style>a{b:url(x)} c{d:url(y)}</style></head>'
            '<body><div style="a:url(x);b:url(y)" id="d"><a href="z">t</a></div></body></html>')
        doc.rewrite_links(
            lambda link: None if link == 'y' else link + '2',
            resolve_base_href=False)
        self.assertEqual(doc.find('.//style').text, '')
        div = doc.find('.//div')
        self.assertNotIn('style', div.attrib)
        self.assertEqual(div.get('id'), 'd')
        self.assertEqual(div[0].get('href'), 'z2')

    def test_rewrite_links_style_text_and_attribute_in_one_pass(self):
        doc = html.fromstring(
            '<html><head><style style="a:url(1);b:url(2)">c{d:url(3)} e{f:url(4)}'
            '</style></head></html>')
        doc.rewrite_links(lambda link: 'N' + link + 'N', resolve_base_href=False)
        style = doc.find('.//style')
        self.assertEqual(style.text, 'c{d:url(N3N)} e{f:url(N4N)}')
        self.assertEqual(style.get('style'), 'a:url(N1N);b:url(N2N)')

    def test_rewrite_links_none_after_replacement_in_same_value(self):
        # Links of one value are reported last to first, so the removal of
        # the first link happens after the later ones were replaced.
        doc = html.fromstring(
            '<html><head><style>a{b:url(x)} c{d:url(y)}</style></head>'
            '<body><div style="a:url(x);b:url(y)"></div></body></html>')
        doc.rewrite_links(
            lambda link: None if link == 'x' else link + '2',
            resolve_base_href=False)
        self.assertEqual(doc.find('.//style').text, '')
        self.assertNotIn('style', doc.find('.//div').attrib)

    def test_resolve_base_href_cannot_inject_markup(self):
        # The "<base href>" is part of the document and is resolved into the
        # links in <style> text, which the HTML serialiser writes unescaped.
        doc = html.fromstring(
            '<html><head><base href="</style><script>alert(1)</script>/">'
            '<style>a{b:url(img.png)}</style></head><body></body></html>')
        doc.make_links_absolute('http://example.com/dir/page.html')
        serialised = html.tostring(doc, encoding='unicode')
        self.assertEqual([], html.fromstring(serialised).findall('.//script'))
        self.assertEqual(
            doc.find('.//style').text,
            'a{b:url(http://example.com/dir/'
            '%3C/style%3E%3Cscript%3Ealert(1)%3C/script%3E/img.png)}')

import lxml.html


class IterlinksComplexityTest(unittest.TestCase):
    # These inputs took minutes to process with the previous, quadratic regular expressions.
    n = 100000

    def assertFast(self, html):
        doc = lxml.html.fromstring(html)
        t = time.perf_counter()
        links = list(doc.iterlinks())
        self.assertLess(time.perf_counter() - t, 10)
        return [link for el, attr, link, pos in links]

    def test_meta_refresh_without_semicolon(self):
        content = 'a' * self.n
        links = self.assertFast(
            '<html><head><meta http-equiv="refresh" content="%s"></head></html>' % content)
        self.assertEqual([content], links)

    def test_meta_refresh_with_newline(self):
        content = ';' * self.n + '&#10;x'
        links = self.assertFast(
            '<html><head><meta http-equiv="refresh" content="%s"></head></html>' % content)
        self.assertEqual([';' * (self.n - 1) + '\nx'], links)

    def test_unterminated_css_url_in_style_element(self):
        links = self.assertFast(
            '<html><head><style>%s</style></head></html>' % ('url(' * (self.n // 4)))
        self.assertEqual([], links)

    def test_unterminated_css_url_in_style_attribute(self):
        links = self.assertFast('<p style="%s">x</p>' % ("url('" * (self.n // 5)))
        self.assertEqual([], links)


def test_suite():
    suite = unittest.TestSuite()
    suite.addTests([unittest.defaultTestLoader.loadTestsFromTestCase(IterlinksComplexityTest)])
    suite.addTests([doctest.DocFileSuite('test_rewritelinks.txt')])
    suite.addTest(unittest.TestLoader().loadTestsFromModule(sys.modules[__name__]))
    return suite

if __name__ == '__main__':
    unittest.main()
