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

    def test_rewrite_links_css_import_spellings(self):
        # CSS matches the at-keyword case insensitively, accepts both quote
        # characters and any amount of space before the string.
        css = ('@import "a.css";\n'
               "@import 'b.css';\n"
               '@import  "c.css";\n'
               '@IMPORT "d.css";\n'
               '@import"e.css";\n'
               '@import url(f.css);\n'
               '@import url("g.css");\n')
        doc = html.fromstring('<html><head><style>%s</style></head></html>' % css)
        self.assertEqual(
            sorted(link for _, _, link, _ in doc.iterlinks()),
            ['a.css', 'b.css', 'c.css', 'd.css', 'e.css', 'f.css', 'g.css'])
        doc.make_links_absolute('http://example.com/base/')
        self.assertEqual(
            doc.find('.//style').text,
            '@import "http://example.com/base/a.css";\n'
            "@import 'http://example.com/base/b.css';\n"
            '@import  "http://example.com/base/c.css";\n'
            '@IMPORT "http://example.com/base/d.css";\n'
            '@import"http://example.com/base/e.css";\n'
            '@import url(http://example.com/base/f.css);\n'
            '@import url("http://example.com/base/g.css");\n')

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

    def test_make_links_absolute_keeps_base_href_when_not_resolving_it(self):
        doc = html.fromstring(
            '<html><head><base href="http://cdn.example.net/x/"></head>'
            '<body><a href="a">A</a></body></html>')
        doc.make_links_absolute('http://example.com/page', resolve_base_href=False)
        self.assertEqual(doc.find('.//a').get('href'), 'http://example.com/a')
        self.assertEqual(
            doc.find('.//base').get('href'), 'http://cdn.example.net/x/')

    def test_make_links_absolute_handle_failures_covers_base_href(self):
        for handle_failures, expected in [('ignore', 'http://example.com/a'),
                                          ('discard', None)]:
            with self.subTest(handle_failures=handle_failures):
                doc = html.fromstring(
                    '<html><head><base href="http://[bad/"></head>'
                    '<body><a href="a">A</a></body></html>')
                doc.make_links_absolute(
                    'http://example.com/page', handle_failures=handle_failures)
                self.assertEqual(doc.find('.//a').get('href'), expected)
                self.assertIsNone(doc.find('.//base'))

    def test_iterlinks_srcset_imagesrcset_poster(self):
        doc = html.fromstring(
            '<html><head>'
            '<link rel="preload" as="image" imagesrcset="p1.jpg 1x, p2.jpg 2x">'
            '</head><body>'
            '<img src="main.jpg" srcset="small.jpg 480w, large.jpg 800w">'
            '<picture><source srcset="wide.webp"><img src="fallback.jpg"></picture>'
            '<video poster="poster.jpg" src="movie.mp4"></video>'
            '</body></html>')
        self.assertEqual(
            sorted(link for _, _, link, _ in doc.iterlinks()),
            ['fallback.jpg', 'large.jpg', 'main.jpg', 'movie.mp4',
             'p1.jpg', 'p2.jpg', 'poster.jpg', 'small.jpg', 'wide.webp'])
        # Candidates of one attribute are reported last to first,
        # with the position of each URL in the attribute value.
        img = doc.find('.//img')
        self.assertEqual(
            [(link, pos) for el, attr, link, pos in doc.iterlinks()
             if el is img and attr == 'srcset'],
            [('large.jpg', 16), ('small.jpg', 0)])

    def test_make_links_absolute_srcset_and_poster(self):
        doc = html.fromstring(
            '<html><head>'
            '<link rel="preload" as="image" imagesrcset="p1.jpg 1x,p2.jpg 2x">'
            '</head><body>'
            '<img srcset="small.jpg 480w, data:image/png;base64,iVBORw0KGgo= 800w,'
            ' large.jpg 1200w">'
            '<video poster="poster.jpg"></video>'
            '</body></html>')
        doc.make_links_absolute('https://example.com/dir/page.html')
        self.assertEqual(
            doc.find('.//link').get('imagesrcset'),
            'https://example.com/dir/p1.jpg 1x,'
            'https://example.com/dir/p2.jpg 2x')
        self.assertEqual(
            doc.find('.//img').get('srcset'),
            'https://example.com/dir/small.jpg 480w, '
            'data:image/png;base64,iVBORw0KGgo= 800w, '
            'https://example.com/dir/large.jpg 1200w')
        self.assertEqual(
            doc.find('.//video').get('poster'),
            'https://example.com/dir/poster.jpg')

    def test_rewrite_links_srcset_none_removes_attribute(self):
        doc = html.fromstring(
            '<img src="main.jpg" srcset="small.jpg 480w, large.jpg 800w">')
        doc.rewrite_links(
            lambda link: None if link == 'small.jpg' else link + '?v=2',
            resolve_base_href=False)
        self.assertNotIn('srcset', doc.attrib)
        self.assertEqual(doc.get('src'), 'main.jpg?v=2')


class IterlinksComplexityTest(unittest.TestCase):
    # These inputs took minutes to process with the previous, quadratic regular expressions.
    n = 100000

    def assertFast(self, html_input):
        doc = html.fromstring(html_input)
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
