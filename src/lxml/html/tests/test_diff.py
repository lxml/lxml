import doctest
import time
import unittest

from lxml.html import diff


class CleanupComplexityTest(unittest.TestCase):
    # These inputs took minutes to clean up with the previous, quadratic regular expressions.
    n = 400000

    def assertFast(self, html):
        t = time.perf_counter()
        result = diff.cleanup_html(html)
        self.assertLess(time.perf_counter() - t, 10)
        return result

    def test_unterminated_body_start_tag(self):
        html = '<body' * (self.n // 5)
        self.assertEqual(html, self.assertFast(html))

    def test_unterminated_body_end_tag(self):
        html = '</body' * (self.n // 6)
        self.assertEqual('x' + html, self.assertFast('<body>x' + html))

    def test_unterminated_ins_tag(self):
        html = '<ins' * (self.n // 4)
        self.assertEqual(html, self.assertFast(html))


def test_suite():
    suite = unittest.TestSuite()
    suite.addTests([unittest.defaultTestLoader.loadTestsFromTestCase(CleanupComplexityTest)])
    suite.addTests([doctest.DocFileSuite('test_diff.txt'),
                    doctest.DocTestSuite(diff)])
    return suite

if __name__ == '__main__':
    unittest.main()
