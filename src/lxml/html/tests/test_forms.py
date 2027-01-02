import doctest
import pathlib
import sys
import tempfile
import unittest

from lxml import html


class FormSubmitTestCase(unittest.TestCase):
    def test_submit_form_local_file_action(self):
        with tempfile.TemporaryDirectory() as directory:
            secret = pathlib.Path(directory) / "secret.txt"
            secret.write_text("EVIL_LOCAL_FILE_CONTENT", encoding="utf-8")

            form = html.fromstring(
                f'<form method="POST" action="{secret.as_uri()}">'
                '<input name="a" value="1"></form>',
                base_url="http://example.com/page").forms[0]

            try:
                response = html.submit_form(form)
            except ValueError:
                # This is the normal outcome - we should never open the local file.
                pass
            else:
                with response:
                    content = response.read()
                self.assertNotIn(b"EVIL_LOCAL_FILE_CONTENT", content)


def test_suite():
    suite = unittest.TestSuite()
    suite.addTests([doctest.DocFileSuite('test_forms.txt')])
    suite.addTest(unittest.TestLoader().loadTestsFromModule(sys.modules[__name__]))
    return suite

if __name__ == '__main__':
    unittest.main()
