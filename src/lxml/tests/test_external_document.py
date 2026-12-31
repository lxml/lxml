"""
Test cases related to direct loading of external libxml2 documents
"""


import os
import subprocess
import sys
import unittest

from .common_imports import HelperTestCase, etree

DOC_NAME = b'libxml2:xmlDoc'
DESTRUCTOR_NAME = b'destructor:xmlFreeDoc'

# Exit status of the test subprocess if lxml.etree does not export the
# libxml2 functions that the test calls.  Failed tests exit with 1, crashes
# with negative statuses (POSIX) or NTSTATUS codes like 0xC0000005 (Windows),
# sanitizer reports with 1, 23, 66 or (older MemorySanitizers) 77.
SKIPPED_EXIT_STATUS = 42


class ExternalDocumentTestCase(HelperTestCase):
    def setUp(self):
        try:
            from ctypes import pythonapi
        except ImportError:
            raise unittest.SkipTest("ctypes support missing")

    def _run_in_subprocess(self, test_name):
        basedir = os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.dirname(os.path.abspath(__file__)))))
        env = os.environ.copy()
        env['LXML_TEST_EXTERNAL_DOCUMENT_SUBPROCESS'] = '1'
        result = subprocess.run(
            [sys.executable, os.path.join(basedir, 'test.py'), '-q',
             'lxml/tests/test_external_document.py', test_name],
            cwd=basedir, env=env, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, universal_newlines=True)
        if result.returncode == SKIPPED_EXIT_STATUS:
            self.skipTest("lxml.etree does not export libxml2's functions")
        self.assertEqual(0, result.returncode, result.stdout)

    def test_external_document_adoption(self):
        if os.environ.get('LXML_TEST_EXTERNAL_DOCUMENT_SUBPROCESS'):
            self._test_external_document_adoption()
        else:
            self._run_in_subprocess('test_external_document_adoption')

    def test_foreign_text_reader_with_lxml_entity_loader(self):
        # LP#911039: other libxml2 users in the process call lxml's entity loader while it is
        # installed globally, here an xmlTextReader during an XSLT transformation.  It keeps
        # itself in the '_private' field of its parser context, where lxml keeps its own context.
        if os.environ.get('LXML_TEST_EXTERNAL_DOCUMENT_SUBPROCESS'):
            self._test_foreign_text_reader_with_lxml_entity_loader()
        else:
            self._run_in_subprocess('test_foreign_text_reader_with_lxml_entity_loader')

    def _test_foreign_text_reader_with_lxml_entity_loader(self):
        import ctypes
        import tempfile

        libxml2 = ctypes.CDLL(etree.__file__)
        if not hasattr(libxml2, 'xmlReaderForMemory'):
            os._exit(SKIPPED_EXIT_STATUS)  # see _test_external_document_adoption()
        new_reader = libxml2.xmlReaderForMemory
        new_reader.restype = ctypes.c_void_p
        new_reader.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p,
                               ctypes.c_char_p, ctypes.c_int]
        read = libxml2.xmlTextReaderRead
        read.restype = ctypes.c_int
        read.argtypes = [ctypes.c_void_p]
        free_reader = libxml2.xmlFreeTextReader
        free_reader.restype = None
        free_reader.argtypes = [ctypes.c_void_p]
        XML_PARSE_NOENT, XML_PARSE_DTDLOAD = 2, 4

        with tempfile.TemporaryDirectory() as temp_dir:
            dtd_path = os.path.join(temp_dir, 'external.dtd')
            with open(dtd_path, 'w') as f:
                f.write('<!ENTITY e "external">')
            data = f'<!DOCTYPE r SYSTEM "{dtd_path}"><r>&e;</r>'.encode()

            def read_foreign(*args):
                reader = new_reader(data, len(data), b'foreign.xml', None,
                                    XML_PARSE_DTDLOAD | XML_PARSE_NOENT)
                results = []
                while not results or results[-1] == 1:
                    results.append(read(reader))
                free_reader(reader)
                return ' '.join(map(str, results))

            expected = read_foreign()
            style = etree.XSLT(etree.XML('''\
<xsl:stylesheet version="1.0"
    xmlns:xsl="http://www.w3.org/1999/XSL/Transform"
    xmlns:myns="testns"
    exclude-result-prefixes="myns">
  <xsl:template match="/"><A><xsl:value-of select="myns:read()"/></A></xsl:template>
</xsl:stylesheet>'''), extensions={('testns', 'read'): read_foreign})
            result = style(etree.XML('<a/>'))

        # The reader reports success (1) for each node and 0 at the end, -1 on errors,
        # e.g. if it could not load the DTD that declares the entity.
        self.assertEqual('0', expected.split()[-1], expected)
        self.assertEqual(f'<A>{expected}</A>', etree.tostring(result.getroot(), encoding='unicode'))

    def _test_external_document_adoption(self):
        import ctypes
        from ctypes import pythonapi

        def wrap(func, restype, *argtypes):
            func.restype = restype
            func.argtypes = list(argtypes)
            return func

        self.get_capsule_name = wrap(pythonapi.PyCapsule_GetName,
                                     ctypes.c_char_p, ctypes.py_object)
        self.capsule_is_valid = wrap(pythonapi.PyCapsule_IsValid, ctypes.c_int,
                                     ctypes.py_object, ctypes.c_char_p)
        self.new_capsule = wrap(pythonapi.PyCapsule_New, ctypes.py_object,
                                ctypes.c_void_p, ctypes.c_char_p,
                                ctypes.c_void_p)
        self.set_capsule_name = wrap(pythonapi.PyCapsule_SetName, ctypes.c_int,
                                     ctypes.py_object, ctypes.c_char_p)
        self.set_capsule_context = wrap(pythonapi.PyCapsule_SetContext,
                                        ctypes.c_int, ctypes.py_object,
                                        ctypes.c_char_p)
        self.get_capsule_context = wrap(pythonapi.PyCapsule_GetContext,
                                        ctypes.c_char_p, ctypes.py_object)
        self.get_capsule_pointer = wrap(pythonapi.PyCapsule_GetPointer,
                                        ctypes.c_void_p, ctypes.py_object,
                                        ctypes.c_char_p)
        self.set_capsule_pointer = wrap(pythonapi.PyCapsule_SetPointer,
                                        ctypes.c_int, ctypes.py_object,
                                        ctypes.c_void_p)
        self.set_capsule_destructor = wrap(pythonapi.PyCapsule_SetDestructor,
                                           ctypes.c_int, ctypes.py_object,
                                           ctypes.c_void_p)
        self.PyCapsule_Destructor = ctypes.CFUNCTYPE(None, ctypes.py_object)
        libxml2 = ctypes.CDLL(etree.__file__)
        if not (hasattr(libxml2, 'xmlReadMemory')
                and hasattr(libxml2, 'xmlFreeDoc')):
            # Static builds do not export libxml2's functions when linked with
            # "-Wl,--exclude-libs,ALL", which the Python builds of
            # python-build-standalone (e.g. uv's) use for extension modules.
            # os._exit(), since unittest would report SystemExit as an error.
            os._exit(SKIPPED_EXIT_STATUS)
        self.create_doc = wrap(libxml2.xmlReadMemory, ctypes.c_void_p,
                               ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p,
                               ctypes.c_char_p, ctypes.c_int)
        self.free_doc = wrap(libxml2.xmlFreeDoc, None, ctypes.c_void_p)

        self._assert_external_document_adoption()

    def as_capsule(self, text, capsule_name=DOC_NAME):
        if not isinstance(text, bytes):
            text = text.encode('utf-8')
        doc = self.create_doc(text, len(text), b'base.xml', b'utf-8', 0)
        ans = self.new_capsule(doc, capsule_name, None)
        self.set_capsule_context(ans, DESTRUCTOR_NAME)
        return ans

    def _assert_external_document_adoption(self):
        xml = '<r a="1">t</r>'
        self.assertRaises(TypeError, etree.adopt_external_document, None)
        capsule = self.as_capsule(xml)
        self.assertTrue(self.capsule_is_valid(capsule, DOC_NAME))
        self.assertEqual(DOC_NAME, self.get_capsule_name(capsule))
        # Create an lxml tree from the capsule (this is a move not a copy)
        root = etree.adopt_external_document(capsule).getroot()
        self.assertIsNone(self.get_capsule_name(capsule))
        self.assertEqual(root.text, 't')
        root.text = 'new text'
        # Now reset the capsule so we can copy it
        self.assertEqual(0, self.set_capsule_name(capsule, DOC_NAME))
        self.assertEqual(0, self.set_capsule_context(capsule, b'invalid'))
        # Create an lxml tree from the capsule (this is a copy not a move)
        root2 = etree.adopt_external_document(capsule).getroot()
        self.assertEqual(self.get_capsule_context(capsule), b'invalid')
        # Check that the modification to the tree using the transferred
        # document was successful
        self.assertEqual(root.text, root2.text)
        # Check that further modifications do not show up in the copy (they are
        # disjoint)
        root.text = 'other text'
        self.assertNotEqual(root.text, root2.text)
        # delete root and ensure root2 survives
        del root
        self.assertEqual(root2.text, 'new text')


def test_suite():
    suite = unittest.TestSuite()
    if sys.platform != 'win32':
        suite.addTests([unittest.defaultTestLoader.loadTestsFromTestCase(ExternalDocumentTestCase)])
    return suite


if __name__ == '__main__':
    print('to test use test.py %s' % __file__)
