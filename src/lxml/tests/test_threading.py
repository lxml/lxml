"""
Tests for thread usage in lxml.etree.
"""


import os
import re
import sys
import tempfile
import unittest
import threading
from queue import Queue, Empty

from .common_imports import etree, HelperTestCase, BytesIO, IS_FT_PYTHON, IS_PYPY


class ThreadingTestCase(HelperTestCase):
    """Threading tests"""
    etree = etree

    def _run_thread(self, func):
        thread = threading.Thread(target=func)
        thread.start()
        thread.join()

    def _run_threads(self, count, func, main_func=None):
        # No timeout: starting threads can take long on a busy machine.
        sync = threading.Barrier(count + (main_func is not None))
        lock = threading.Lock()
        counter = dict(started=0, finished=0, failed=0)

        def sync_start(func):
            with lock:
                counter['started'] += 1
            sync.wait()  # wait until the other threads have started up
            try:
                func()
            except:
                with lock:
                    counter['failed'] += 1
                raise
            else:
                with lock:
                    counter['finished'] += 1

        threads = [threading.Thread(target=sync_start, args=(func,)) for _ in range(count)]
        for i, thread in enumerate(threads):
            try:
                thread.start()
            except BaseException:
                # Let the started threads fail instead of waiting for the others forever.
                sync.abort()
                for started_thread in threads[:i]:
                    started_thread.join()
                raise
        if main_func is not None:
            sync_start(main_func)
        for thread in threads:
            thread.join()

        self.assertEqual(0, counter['failed'])
        self.assertEqual(counter['finished'], counter['started'])

    @unittest.skipIf(IS_FT_PYTHON, "in freethreading Python")
    def test_freethreading_not_enabled(self):
        self.assertFalse(getattr(etree, '_freethreading_enabled', False))

    @unittest.skipIf(not IS_FT_PYTHON, "not in freethreading Python")
    def test_freethreading_enabled(self):
        self.assertTrue(getattr(etree, '_freethreading_enabled', False))

    def test_subtree_copy_thread(self):
        tostring = self.etree.tostring
        XML = self.etree.XML
        xml = b"<root><threadtag/></root>"
        main_root = XML(b"<root/>")

        def run_thread():
            thread_root = XML(xml)
            main_root.append(thread_root[0])
            del thread_root

        self._run_thread(run_thread)
        self.assertEqual(xml, tostring(main_root))

    def test_thread_deepcopy_tree_while_other_thread_changes_it(self):
        # copy.deepcopy() of an ElementTree copies the root element and the comments and
        # processing instructions around it as the tree was at one time.  Here, another
        # thread adds a processing instruction while deepcopy() creates the new root element.
        import copy
        run_thread = self._run_thread
        copying = []

        def add_pi():
            tree.getroot().addprevious(self.etree.PI('added'))

        class Lookup(self.etree.CustomElementClassLookup):
            def lookup(self, node_type, document, namespace, name):
                if copying and name == 'root':
                    copying.clear()
                    run_thread(add_pi)
                return None

        parser = self.etree.XMLParser()
        parser.set_element_class_lookup(Lookup())
        tree = self.etree.ElementTree(
            self.etree.XML('<?first?><root><child/></root><!--last-->', parser))
        copying.append(True)
        copied = copy.deepcopy(tree)
        self.assertEqual([], copying)
        self.assertEqual(b'<?first?><root><child/></root><!--last-->',
                         self.etree.tostring(copied))
        self.assertEqual(b'<?first?><?added ?><root><child/></root><!--last-->',
                         self.etree.tostring(tree))

    def test_concurrent_parser_feed(self):
        parser = self.etree.XMLParser()
        parser.feed("<root>")

        def feed_chunk():
            parser.feed("<node>text</node>")

        self._run_threads(15, feed_chunk)

        parser.feed("</root>")

        root = parser.close()
        self.assertEqual(len(root), 15)
        self.assertListEqual(['node'] * 15, [child.tag for child in root])

    def test_main_xslt_in_thread(self):
        XML = self.etree.XML
        style = XML(b'''\
<xsl:stylesheet version="1.0"
    xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
  <xsl:template match="*">
    <foo><xsl:copy><xsl:value-of select="/a/b/text()" /></xsl:copy></foo>
  </xsl:template>
</xsl:stylesheet>''')
        st = etree.XSLT(style)

        result = []

        def run_thread():
            root = XML(b'<a><b>B</b><c>C</c></a>')
            result.append( st(root) )

        self._run_thread(run_thread)
        self.assertEqual('''\
<?xml version="1.0"?>
<foo><a>B</a></foo>
''',
                          str(result[0]))

    def test_thread_xslt(self):
        XML = self.etree.XML
        tostring = self.etree.tostring
        root = XML(b'<a><b>B</b><c>C</c></a>')

        def run_thread():
            style = XML(b'''\
    <xsl:stylesheet version="1.0"
        xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
      <xsl:template match="*">
        <foo><xsl:copy><xsl:value-of select="/a/b/text()" /></xsl:copy></foo>
      </xsl:template>
    </xsl:stylesheet>''')
            st = etree.XSLT(style)
            root.append( st(root).getroot() )

        self._run_thread(run_thread)
        self.assertEqual(b'<a><b>B</b><c>C</c><foo><a>B</a></foo></a>',
                          tostring(root))

    def test_thread_xslt_serialisation(self):
        XML = self.etree.XML
        tostring = self.etree.tostring
        root = XML(b'<a><b>B</b><c>C</c></a>')

        style = XML(b'''\
    <xsl:stylesheet version="1.0"
        xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
      <xsl:template match="b|c">
        <foo><xsl:value-of select="text()" /></foo>
      </xsl:template>
      <xsl:template match="*"><xsl:copy><xsl:apply-templates /></xsl:copy></xsl:template>
    </xsl:stylesheet>''')
        st = etree.XSLT(style)

        result = st(root)
        self.assertEqual(type(result).__name__, "_XSLTResultTree")

        def serialise():
            for i in range(10):
                s = str(result)
                self.assertEqual('<?xml version="1.0"?>\n<a><foo>B</foo><foo>C</foo></a>\n', s)
                b = bytes(result)
                self.assertEqual(b'<?xml version="1.0"?>\n<a><foo>B</foo><foo>C</foo></a>\n', b)
                m = memoryview(result)
                ba = bytearray(m)
                self.assertEqual(bytearray(b'<?xml version="1.0"?>\n<a><foo>B</foo><foo>C</foo></a>\n'), ba)
                mb = bytes(m)
                m = None
                self.assertEqual(b'<?xml version="1.0"?>\n<a><foo>B</foo><foo>C</foo></a>\n', mb)

        self._run_threads(15, serialise)

    def test_thread_xslt_parsing_error_log(self):
        style = self.parse('''\
<xsl:stylesheet version="1.0"
    xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
    <xsl:template match="tag" />
    <!-- extend time for parsing + transform -->
''' + '\n'.join(f'<xsl:template match="tag{i:x}" />' for i in range(200)) + '''
    <xsl:UnExpectedElement />
</xsl:stylesheet>''')
        self.assertRaises(etree.XSLTParseError,
                          etree.XSLT, style)

        error_logs = []

        def run_thread():
            try:
                etree.XSLT(style)
            except etree.XSLTParseError as e:
                error_logs.append(e.error_log)
            else:
                self.assertFalse(True, "XSLT parsing should have failed but didn't")

        self._run_threads(16, run_thread)

        last_log = None
        for log in error_logs:
            self.assertTrue(len(log))
            if last_log is not None:
                self.assertEqual(len(last_log), len(log))
            self.assertTrue(len(log) >= 2, len(log))
            for error in log:
                self.assertIn(':ERROR:XSLT:', str(error), str(error))
            self.assertTrue(any('UnExpectedElement' in str(error) for error in log), log)
            last_log = log

        self.assertEqual(16, len(error_logs))

    def test_thread_xslt_apply_error_log(self):
        tree = self.parse('<tagFF/>')
        style = self.parse('''\
<xsl:stylesheet version="1.0"
    xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
    <xsl:template name="tag0">
        <xsl:message terminate="yes">FAIL</xsl:message>
    </xsl:template>
    <!-- extend time for parsing + transform -->
''' + '\n'.join(f'<xsl:template match="tag{i:X}" name="tag{i:x}"> <xsl:call-template name="tag{i-1:x}" /> </xsl:template>'
                for i in range(1, 256)) + '''
</xsl:stylesheet>''')
        self.assertRaises(etree.XSLTApplyError,
                          etree.XSLT(style), tree)

        error_logs = []

        def run_thread():
            transform = etree.XSLT(style)
            try:
                transform(tree)
            except etree.XSLTApplyError:
                error_logs.append(transform.error_log)
            else:
                self.assertFalse(True, "XSLT parsing should have failed but didn't")

        self._run_threads(16, run_thread)

        self.assertEqual(16, len(error_logs))
        last_log = None
        for log in error_logs:
            self.assertTrue(len(log))
            if last_log is not None:
                self.assertEqual(len(last_log), len(log))
            self.assertEqual(1, len(log))
            for error in log:
                self.assertIn(':ERROR:XSLT:', str(error))
            last_log = log

    def test_thread_xslt_attr_replace(self):
        # this is the only case in XSLT where the result tree can be
        # modified in-place
        XML = self.etree.XML
        tostring = self.etree.tostring
        style = self.etree.XSLT(XML(b'''\
    <xsl:stylesheet version="1.0"
        xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
      <xsl:template match="*">
        <root class="abc">
          <xsl:copy-of select="@class" />
          <xsl:attribute name="class">xyz</xsl:attribute>
        </root>
      </xsl:template>
    </xsl:stylesheet>'''))

        result = []
        def run_thread():
            root = XML(b'<ROOT class="ABC" />')
            result.append( style(root).getroot() )

        self._run_thread(run_thread)
        self.assertEqual(b'<root class="xyz"/>',
                          tostring(result[0]))

    def test_thread_xslt_strip_space(self):
        # libxslt removes the whitespace that xsl:strip-space strips from the input documents
        # while other threads read them.  (No extension or regexp functions: those already
        # made XSLT write-lock its input.)
        XML = self.etree.XML
        tostring = self.etree.tostring
        style = self.etree.XSLT(XML(b'''\
    <xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
      <xsl:strip-space elements="*"/>
      <xsl:template match="/"><out><xsl:value-of select="count(//text())"/></out></xsl:template>
    </xsl:stylesheet>'''), regexp=False)
        count = 500  # long enough for unlocked readers to see half-stripped documents
        docs = [XML('<r>' + '<a> <b>x</b> </a>' * count + '</r>') for _ in range(20)]
        texts = {' x ' * count, 'x' * count}  # before and after stripping
        done = threading.Event()

        def read():
            while not done.is_set():
                for doc in docs:
                    self.assertIn(tostring(doc, method='text', encoding='unicode'), texts)

        def transform():
            try:
                for doc in docs:
                    self.assertEqual(str(count), style(doc).getroot().text)
            finally:
                done.set()

        self._run_threads(4, read, main_func=transform)
        for doc in docs:
            self.assertEqual('x' * count, tostring(doc, method='text', encoding='unicode'))

    def test_thread_xslt_doctype(self):
        # libxslt unlinks the DOCTYPE from the children of the input documents while other
        # threads serialise them, also without xsl:strip-space.  (No extension or regexp
        # functions: those already made XSLT write-lock its input.)
        XML = self.etree.XML
        tostring = self.etree.tostring
        style = self.etree.XSLT(XML(b'''\
    <xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
      <xsl:template match="/"><out/></xsl:template>
    </xsl:stylesheet>'''), regexp=False)

        def make_doc():
            return self.etree.ElementTree(XML('<?pi x?><!DOCTYPE r [<!ELEMENT r ANY>]><r/>'))

        transformed = make_doc()
        style(transformed)
        serialised = {tostring(make_doc()), tostring(transformed)}
        docs = [make_doc() for _ in range(20)]
        done = threading.Event()

        def read():
            while not done.is_set():
                for doc in docs:
                    self.assertIn(tostring(doc), serialised)

        def transform():
            try:
                for doc in docs:
                    self.assertEqual('out', style(doc).getroot().tag)
            finally:
                done.set()

        self._run_threads(4, read, main_func=transform)

    def test_thread_xslt_extension_with_waiting_writer(self):
        # Another thread starts to wait for the lock of the input's parser while an extension
        # function runs.  Its wait must let the extension function return, also where lxml
        # does not release the GIL around calls into libxml2 and libxslt (PyPy).
        XML = self.etree.XML
        other = XML('<other/>')  # same parser (and lock) as the input document
        writer_started = threading.Event()
        threads = []

        def write():
            writer_started.set()
            other.set('written', 'yes')  # waits for the transformation

        def start_writer(context):
            thread = threading.Thread(target=write)
            threads.append(thread)
            thread.start()
            writer_started.wait()
            return 'ok'

        transform = self.etree.XSLT(XML(b'''\
<xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform"
    xmlns:test="testns">
  <xsl:output method="text"/>
  <xsl:template match="/"><xsl:value-of select="test:start-writer()"/></xsl:template>
</xsl:stylesheet>'''), extensions={('testns', 'start-writer'): start_writer})

        try:
            result = str(transform(XML('<a/>')))
        finally:
            for thread in threads:
                thread.join()
        self.assertEqual('ok', result)
        self.assertEqual('yes', other.get('written'))

    def test_thread_xpath_extension_with_waiting_reader(self):
        # Same for a thread that starts to wait for the document while an XPath extension
        # function runs, which holds the write lock of the document.
        root = self.etree.XML('<root><child/></root>')
        reader_started = threading.Event()
        threads = []
        result = []

        def read():
            reader_started.set()
            result.append(root[0].tag)  # waits for the XPath evaluation

        def start_reader(context):
            thread = threading.Thread(target=read)
            threads.append(thread)
            thread.start()
            reader_started.wait()
            return 'ok'

        try:
            self.assertEqual('ok', root.xpath(
                'test:start-reader()', namespaces={'test': 'testns'},
                extensions={('testns', 'start-reader'): start_reader}))
        finally:
            for thread in threads:
                thread.join()
        self.assertEqual(['child'], result)

    def test_thread_write_after_xpath_extension_with_waiting_readers(self):
        # Two threads start to wait for the document while an XPath extension function runs.
        # The evaluating thread modifies the document right afterwards, before both readers
        # could continue, and waits for them, which must let them run (PyPy).
        root = self.etree.XML('<root><child/></root>')
        readers_started = [threading.Event() for _ in range(2)]
        threads = []
        result = []

        def read(started):
            started.set()
            result.append(root[0].tag)  # waits for the XPath evaluation

        def start_readers(context):
            for started in readers_started:
                thread = threading.Thread(target=read, args=(started,))
                threads.append(thread)
                thread.start()
            for started in readers_started:
                started.wait()
            return 'ok'

        try:
            self.assertEqual('ok', root.xpath(
                'test:start-readers()', namespaces={'test': 'testns'},
                extensions={('testns', 'start-readers'): start_readers}))
            root.set('written', 'yes')
        finally:
            for thread in threads:
                thread.join()
        self.assertEqual(['child', 'child'], result)
        self.assertEqual('yes', root.get('written'))

    def test_thread_create_xslt(self):
        XML = self.etree.XML
        tostring = self.etree.tostring
        root = XML(b'<a><b>B</b><c>C</c></a>')

        stylesheets = []

        def run_thread():
            style = XML(b'''\
    <xsl:stylesheet
        xmlns:xsl="http://www.w3.org/1999/XSL/Transform"
        version="1.0">
      <xsl:output method="xml" />
      <xsl:template match="/">
         <div id="test">
           <xsl:apply-templates/>
         </div>
      </xsl:template>
    </xsl:stylesheet>''')
            stylesheets.append( etree.XSLT(style) )

        self._run_thread(run_thread)

        st = stylesheets[0]
        result = tostring( st(root) )

        self.assertEqual(b'<div id="test">BC</div>',
                          result)

    def test_thread_error_log(self):
        XML = self.etree.XML
        expected_error = [self.etree.ErrorTypes.ERR_TAG_NAME_MISMATCH]
        children = "<a>test</a>" * 100

        def parse_error_test(thread_no):
            tag = "tag%d" % thread_no
            xml = "<%s>%s</%s>" % (tag, children, tag.upper())
            parser = self.etree.XMLParser()
            for _ in range(10):
                errors = None
                try:
                    XML(xml, parser)
                except self.etree.ParseError:
                    e = sys.exc_info()[1]
                    errors = e.error_log.filter_types(expected_error)
                self.assertTrue(errors, "Expected error not found")
                for error in errors:
                    self.assertTrue(
                        tag in error.message and tag.upper() in error.message,
                        "%s and %s not found in '%s'" % (
                        tag, tag.upper(), error.message))

        self.etree.clear_error_log()
        threads = []
        for thread_no in range(1, 10):
            t = threading.Thread(target=parse_error_test,
                                 args=(thread_no,))
            threads.append(t)
            t.start()

        parse_error_test(0)

        for t in threads:
            t.join()

    def test_thread_mix(self):
        XML = self.etree.XML
        Element = self.etree.Element
        SubElement = self.etree.SubElement
        tostring = self.etree.tostring
        xml = b'<a><b>B</b><c xmlns="test">C</c></a>'
        root = XML(xml)
        fragment = XML(b"<other><tags/></other>")

        result = self.etree.Element("{myns}root", att = "someval")

        def run_XML():
            thread_root = XML(xml)
            result.append(thread_root[0])
            result.append(thread_root[-1])

        def run_parse():
            thread_root = self.etree.parse(BytesIO(xml)).getroot()
            result.append(thread_root[0])
            result.append(thread_root[-1])

        def run_move_main():
            result.append(fragment[0])

        def run_build():
            result.append(
                Element("{myns}foo", attrib={'{test}attr':'val'}))
            SubElement(result, "{otherns}tasty")

        def run_xslt():
            style = XML(b'''\
    <xsl:stylesheet version="1.0"
        xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
      <xsl:template match="*">
        <xsl:copy><foo><xsl:value-of select="/a/b/text()" /></foo></xsl:copy>
      </xsl:template>
    </xsl:stylesheet>''')
            st = etree.XSLT(style)
            result.append( st(root).getroot() )

        for test in (run_XML, run_parse, run_move_main, run_xslt, run_build):
            tostring(result)
            self._run_thread(test)

        self.assertEqual(
            b'<ns0:root xmlns:ns0="myns" att="someval"><b>B</b>'
                   b'<c xmlns="test">C</c><b>B</b><c xmlns="test">C</c><tags/>'
                   b'<a><foo>B</foo></a>'
                   b'<ns0:foo xmlns:ns1="test" ns1:attr="val"/>'
                   b'<ns1:tasty xmlns:ns1="otherns"/></ns0:root>',
            tostring(result))

        def strip_first():
            root = Element("newroot")
            root.append(result[0])

        while len(result):
            self._run_thread(strip_first)

        self.assertEqual(
            b'<ns0:root xmlns:ns0="myns" att="someval"/>',
            tostring(result))

    def test_concurrent_attribute_names_in_dicts(self):
        SubElement = self.etree.SubElement
        names = list('abcdefghijklmnop')
        runs_per_name = range(20)
        result_matches = re.compile(
            br'<thread_root>'
            br'(?:<[a-p]{5} thread_attr_[a-p]="value" thread_attr2_[a-p]="value2"\s?/>)+'
            br'</thread_root>').match

        def testrun():
            for _ in range(3):
                root = self.etree.Element('thread_root')
                for name in names:
                    tag_name = name * 5
                    new = [
                        SubElement(root, tag_name, {'thread_attr_' + name: 'value'})
                        for _ in runs_per_name
                    ]
                    for el in new:
                        el.set('thread_attr2_' + name, 'value2')
                s = etree.tostring(root)
                self.assertTrue(result_matches(s))

        # first, run only in sub-threads
        self._run_threads(10, testrun)

        # then, additionally include the main thread (and its parent dict)
        self._run_threads(10, testrun, main_func=testrun)

    def test_concurrent_iddict_while_ids_change(self):
        # Threads use a shared ID dictionary while the main thread adds and removes
        # ID attributes, which changes the ID table of the document.
        root, ids = self.etree.XMLDTDID(
            '<!DOCTYPE r [<!ATTLIST e id ID #IMPLIED>]><r>' +
            ''.join(f'<e id="i{k}">t{k}</e>' for k in range(40)) + '</r>')

        def change_ids():
            for k in range(500):
                element = self.etree.SubElement(root, 'e', id=f'n{k}')
                del element.attrib['id']

        def use_ids():
            for k in range(500):
                key = f'i{k % 40}'
                self.assertIn(key, ids)
                self.assertEqual(key, ids[key].get('id'))
                if k % 10 == 0:
                    # Snapshots, shared or new, which contain at least the parsed IDs.
                    snapshot = ids if k % 100 == 0 else ids.copy()
                    self.assertGreaterEqual(len(snapshot), 40)
                    self.assertGreaterEqual(len(snapshot.items()), 40)

        self._run_threads(8, use_ids, main_func=change_ids)

    def test_concurrent_iddict_first_items(self):
        # Two threads list the items of a new ID dictionary at the same time, so both
        # build the item list.  Both must then use the same list (the first one built).
        both_building = threading.Barrier(2)
        first_done = threading.Event()
        role = threading.local()

        class PauseWhileBuilding(self.etree.CustomElementClassLookup):
            def lookup(self, node_type, document, namespace, name):
                # Called for the ID element while the dictionary builds the list.
                if getattr(role, 'name', None) is not None:
                    both_building.wait()
                    if role.name == 'second':
                        first_done.wait()
                    role.name = None
                return None

        parser = self.etree.XMLParser()
        parser.set_element_class_lookup(PauseWhileBuilding())
        root, ids = self.etree.XMLDTDID(
            '<!DOCTYPE r [<!ATTLIST e id ID #IMPLIED>]><r><e id="a"/></r>', parser)
        items = {}

        def list_items(name):
            role.name = name
            items[name] = list(ids.iteritems())
            if name == 'first':
                first_done.set()

        # 'first' runs in a new thread, 'second' in the main thread.
        self._run_threads(1, lambda: list_items('first'),
                          main_func=lambda: list_items('second'))
        self.assertIs(items['first'][0], items['second'][0])
        self.assertIs(items['first'][0], ids.items()[0])

    def test_concurrent_proxies(self):
        XML = self.etree.XML
        root = XML(b'<root><a>A</a><b xmlns="test">B</b><c/></root>')
        child_count = len(root)
        def testrun():
            for i in range(10000):
                el = root[i % child_count]
                del el
        self._run_threads(10, testrun)

    def test_concurrent_navigation_while_moving(self):
        # Moving an element unlinks it for a moment before it gets linked at its new place,
        # but other threads only find it between p1 and p2 or between q1 and q2.
        root = self.etree.XML('<root><a><p1/><moving/><p2/></a><b><q1/><gap/><q2/></b></root>')
        a, b = root
        p1, moving, p2 = a
        q1, gap, q2 = b

        def move():
            for _ in range(1000):
                b.replace(gap, moving)
                a.insert(1, gap)
                a.replace(gap, moving)
                b.insert(1, gap)

        def navigate():
            for _ in range(1000):
                self.assertIn(moving.getparent(), (a, b))
                self.assertIn(moving.getprevious(), (p1, q1))
                self.assertIn(moving.getnext(), (p2, q2))
                self.assertIn(next(moving.iterancestors(), None), (a, b))
                self.assertIn(next(moving.itersiblings(preceding=True), None), (p1, q1))
                self.assertIn(next(moving.itersiblings(), None), (p2, q2))

        self._run_threads(4, navigate, main_func=move)
        self.assertEqual([p1, moving, p2], list(a))
        self.assertEqual([q1, gap, q2], list(b))

    def test_concurrent_child_iteration_while_replacing_children(self):
        # Replacing the children removes them all for a moment before it adds the new ones,
        # but other threads always find children.
        root = self.etree.XML('<root><el><c1/><c2/></el></root>')
        el = root[0]
        c1, c2 = el

        def replace_children():
            for _ in range(1000):
                el[:] = [c2, c1]
                el[:] = [c1, c2]

        def iterate():
            for _ in range(1000):
                self.assertIn(next(el.iterchildren(), None), (c1, c2))
                self.assertIn(next(el.iterchildren(reversed=True), None), (c1, c2))
                self.assertIn(next(el.iterdescendants(), None), (c1, c2))

        self._run_threads(4, iterate, main_func=replace_children)
        self.assertEqual([c1, c2], list(el))

    def test_concurrent_class_lookup(self):
        XML = self.etree.XML

        class TestElement(etree.ElementBase):
            pass

        class MyLookup(etree.CustomElementClassLookup):
            repeat = range(100)
            _TestElement = TestElement

            def lookup(self, t, d, ns, name):
                count = 0
                for i in self.repeat:
                    # allow other threads to run
                    count += i
                return self._TestElement if count > 1 else self._TestElement

        parser = self.etree.XMLParser()
        parser.set_element_class_lookup(MyLookup())

        root = XML(b'<root><a>A</a><b xmlns="test">B</b><c/></root>',
                   parser)

        child_count = len(root)
        def testrun():
            for i in range(1000):
                el = root[i % child_count]
                del el
        self._run_threads(10, testrun)

    @unittest.skipUnless(hasattr(os, 'mkfifo'), "needs os.mkfifo()")
    def test_parse_file_written_by_thread(self):
        # The parser releases the GIL while libxml2 waits for its input,
        # so that another Python thread can write it.
        xml = b'<root><a>A</a><b>B</b></root>'
        with tempfile.TemporaryDirectory() as temp_dir:
            fifo_path = os.path.join(temp_dir, 'input.xml')
            os.mkfifo(fifo_path)

            def write_document():
                with open(fifo_path, 'wb') as f:
                    f.write(xml)

            writer = threading.Thread(target=write_document)
            writer.start()
            try:
                tree = self.etree.parse(fifo_path)
            finally:
                # Let the writer finish if the parser did not open the pipe.
                os.close(os.open(fifo_path, os.O_RDONLY | os.O_NONBLOCK))
                writer.join()
        self.assertEqual(xml, self.etree.tostring(tree))

    # Parsing adds names to the names dict of the parser, which all documents
    # of the parser share.  Operations on them that look up or add names in the
    # dict must wait while libxml2 parses in another thread.

    @unittest.skipUnless(hasattr(os, 'mkfifo'), "needs os.mkfifo()")
    def _run_during_parse(self, operation, prepare=None, **parser_options):
        """Parse a document from a FIFO, and run operation(parser, doc) in
        another thread while libxml2 waits for the rest of the document.
        'doc' is a document of the parser, which shares its names dict.
        Checks that the operation waits for the parse, and returns its result.
        """
        parser = self.etree.XMLParser(**parser_options)
        doc = parser.makeelement('root')
        self.etree.SubElement(doc, 'a')
        self.etree.SubElement(doc, 'b', x='i1')
        if prepare is not None:
            prepare(doc)
        result = []
        finished = threading.Event()
        finished_during_parse = []

        def run_operation():
            result.append(operation(parser, doc))
            finished.set()

        operation_thread = threading.Thread(target=run_operation)

        with tempfile.TemporaryDirectory() as temp_dir:
            fifo_path = os.path.join(temp_dir, 'input.xml')
            os.mkfifo(fifo_path)

            def write_document():
                # Opening the FIFO waits for the parser, which owns the names
                # dict from then on.
                with open(fifo_path, 'wb') as fifo:
                    fifo.write(b'<parsed><new-element new-attr="v"/>')
                    fifo.flush()
                    operation_thread.start()
                    # The parser waits for the rest of the document here, and
                    # the operation waits for the parser.
                    finished_during_parse.append(finished.wait(0.1))
                    fifo.write(b'</parsed>')

            writer = threading.Thread(target=write_document)
            writer.start()
            try:
                parsed = self.etree.parse(fifo_path, parser).getroot()
            finally:
                # Let the writer finish if the parser did not open the FIFO.
                os.close(os.open(fifo_path, os.O_RDONLY | os.O_NONBLOCK))
                writer.join()
                if operation_thread.ident is not None:
                    operation_thread.join()

        self.assertEqual([False], finished_during_parse)
        self.assertTrue(finished.is_set())
        self.assertEqual(['new-element'], [el.tag for el in parsed])
        return result[0]

    def test_set_attribute_waits_for_parse(self):
        def operation(parser, doc):
            doc.set('new-attribute', 'value')
            return doc

        doc = self._run_during_parse(operation)
        self.assertEqual('value', doc.get('new-attribute'))

    def test_makeelement_waits_for_parse(self):
        def operation(parser, doc):
            return parser.makeelement('new-element', {'new-attr': 'value'})

        el = self._run_during_parse(operation)
        self.assertEqual('new-element', el.tag)
        self.assertEqual('value', el.get('new-attr'))

    def test_subelement_waits_for_parse(self):
        def operation(parser, doc):
            return self.etree.SubElement(doc, 'new-child', {'new-attr': 'v'})

        el = self._run_during_parse(operation)
        self.assertEqual('new-child', el.tag)
        self.assertEqual('v', el.get('new-attr'))
        self.assertEqual(['a', 'b', 'new-child'],
                         [child.tag for child in el.getparent()])

    def test_rename_waits_for_parse(self):
        def operation(parser, doc):
            doc[0].tag = 'renamed'
            return doc

        doc = self._run_during_parse(operation)
        self.assertEqual(['renamed', 'b'], [child.tag for child in doc])

    def test_deepcopy_waits_for_parse(self):
        import copy

        def operation(parser, doc):
            return copy.deepcopy(doc)

        copied = self._run_during_parse(operation)
        self.assertEqual(b'<root><a/><b x="i1"/></root>',
                         self.etree.tostring(copied))

    def test_tag_lookup_waits_for_parse(self):
        def operation(parser, doc):
            return [el.tag for el in doc.iter('b', 'not-in-the-document')]

        self.assertEqual(['b'], self._run_during_parse(operation))

    def test_move_from_other_parser_waits_for_parse(self):
        def operation(parser, doc):
            other = self.etree.fromstring(
                '<moved new-attr="v"><new-child/></moved>',
                self.etree.XMLParser())
            doc.append(other)
            return doc

        doc = self._run_during_parse(operation)
        self.assertEqual(
            b'<root><a/><b x="i1"/>'
            b'<moved new-attr="v"><new-child/></moved></root>',
            self.etree.tostring(doc))
        self.assertEqual(['moved'], [el.tag for el in doc.iter('moved')])

    def test_xinclude_waits_for_parse(self):
        # XInclude parses the included document with the dict of the document.
        class Resolver(self.etree.Resolver):
            def resolve(self, url, pubid, context):
                if url != 'new':  # the parsed document
                    return None
                return self.resolve_string(
                    '<new-included new-attr="value"/>', context)

        def prepare(doc):
            self.etree.SubElement(
                doc, '{http://www.w3.org/2001/XInclude}include', href='new')
            doc.getroottree().parser.resolvers.add(Resolver())

        def operation(parser, doc):
            doc.getroottree().xinclude()
            return doc

        doc = self._run_during_parse(operation, prepare)
        self.assertEqual(['a', 'b', 'new-included'], [el.tag for el in doc])
        self.assertEqual('value', doc[-1].get('new-attr'))

    def test_dtd_validation_waits_for_parse(self):
        dtd = self.etree.DTD(BytesIO(
            b'<!ELEMENT root (a, b)><!ELEMENT a EMPTY><!ELEMENT b EMPTY>'
            b'<!ATTLIST b x ID #REQUIRED>'))

        def operation(parser, doc):
            return dtd.validate(doc)

        self.assertTrue(self._run_during_parse(operation))

    def test_feed_parser_releases_names_dict_between_feeds(self):
        # The feed parser uses the dict of its documents only during feed() and
        # close(), so that other threads can use it in between.
        parser = self.etree.XMLParser()
        parser.feed('<root/>')
        doc = parser.close()
        parser.feed('<parsed><a/>')

        def run_operation():
            doc.set('new-attribute', 'value')
            self.etree.SubElement(doc, 'new-child')

        thread = threading.Thread(target=run_operation)
        thread.start()
        thread.join()
        parser.feed('<b/></parsed>')
        root = parser.close()
        self.assertEqual('value', doc.get('new-attribute'))
        self.assertEqual(['new-child'], [el.tag for el in doc])
        self.assertEqual(['a', 'b'], [el.tag for el in root])

    def test_resolver_waits_for_names_dict_user(self):
        # Resolvers can wait for threads that use the names dict.
        parser = self.etree.XMLParser(resolve_entities=True)
        doc = self.etree.fromstring('<root/>', parser)

        def run_operation():
            doc.set('new-attribute', 'value')

        class Resolver(self.etree.Resolver):
            def resolve(self, url, pubid, context):
                thread = threading.Thread(target=run_operation)
                thread.start()
                thread.join()
                return self.resolve_string('<resolved/>', context)

        parser.resolvers.add(Resolver())
        root = self.etree.fromstring(
            '<!DOCTYPE parsed [<!ENTITY e SYSTEM "e">]><parsed>&e;</parsed>',
            parser)
        self.assertEqual('resolved', root[0].tag)
        self.assertEqual('value', doc.get('new-attribute'))

    def test_parse_waits_for_parse_that_releases_names_dict(self):
        # A parse that waits for a parse with the same parser in another thread must not
        # own the names dict meanwhile: the other parse releases the dict while its
        # file-like object runs, and must be able to own it again.
        parser = self.etree.XMLParser()
        chunks = [b'<parsed>'] + [b'<a/>'] * 2000 + [b'</parsed>']
        started = threading.Event()
        threads = []
        results = {}

        def parse_other():
            started.set()
            results['other'] = self.etree.fromstring('<other/>', parser).tag

        class Source:
            def read(self, size):
                if not threads:
                    thread = threading.Thread(target=parse_other, daemon=True)
                    threads.append(thread)
                    thread.start()
                    started.wait()
                return chunks.pop(0) if chunks else b''

        def parse():
            results['parsed'] = len(self.etree.parse(Source(), parser).getroot())

        thread = threading.Thread(target=parse, daemon=True)
        thread.start()
        thread.join(60)  # time out after x seconds
        self.assertFalse(thread.is_alive(), "deadlocked")
        threads[0].join(60)
        self.assertFalse(threads[0].is_alive(), "deadlocked")
        self.assertEqual({'parsed': 2000, 'other': 'other'}, results)

    def test_file_like_waits_for_names_dict_user(self):
        # File-like objects can wait for threads that use the names dict.
        parser = self.etree.XMLParser()
        doc = self.etree.fromstring('<root/>', parser)
        chunks = [b'<parsed>', b'<new-element/>', b'</parsed>']

        def run_operation():
            doc.set('new-attribute', 'value')

        class Source:
            def read(self, size):
                thread = threading.Thread(target=run_operation)
                thread.start()
                thread.join()
                return chunks.pop(0) if chunks else b''

        root = self.etree.parse(Source(), parser).getroot()
        self.assertEqual('new-element', root[0].tag)
        self.assertEqual('value', doc.get('new-attribute'))

    def test_parser_callbacks_use_names_dict(self):
        # Callbacks during parsing can use the names dict without waiting.
        import copy
        etree = self.etree
        parser = etree.XMLParser(resolve_entities=True)
        doc = etree.fromstring('<root><a/></root>', parser)
        results = []

        class Resolver(etree.Resolver):
            def resolve(self, url, pubid, context):
                doc.set('new-attr', 'value')
                el = parser.makeelement('new-element', {'new-attr': 'value'})
                etree.SubElement(el, 'new-child')
                doc.append(el)
                doc[0].tag = 'renamed'
                results.append(copy.deepcopy(doc))
                results.append(
                    [el.tag for el in doc.iter('new-child', 'not-there')])
                return self.resolve_string('<resolved/>', context)

        parser.resolvers.add(Resolver())
        root = etree.fromstring(
            '<!DOCTYPE parsed [<!ENTITY e SYSTEM "e">]><parsed>&e;</parsed>',
            parser)
        self.assertEqual('resolved', root[0].tag)
        expected = (b'<root new-attr="value"><renamed/>'
                    b'<new-element new-attr="value"><new-child/>'
                    b'</new-element></root>')
        self.assertEqual(expected, etree.tostring(doc))
        self.assertEqual(expected, etree.tostring(results[0]))
        self.assertEqual(['new-child'], results[1])

    # Parser targets, element class lookups and element classes run Python code
    # during parsing, which may wait for other threads that use the names dict.

    def _run_with_deadlock_check(self, func):
        """Return func() from another thread, or fail if it does not finish."""
        outcome = []

        def run():
            try:
                outcome.append((True, func()))
            except BaseException as exc:
                outcome.append((False, exc))

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        thread.join(60)  # time out after x seconds
        self.assertFalse(thread.is_alive(), "deadlocked")
        ok, result = outcome[0]
        if not ok:
            raise result
        return result

    @staticmethod
    def _wait_for_tag_lookup(doc, found):
        """Look up tags in 'doc' in another thread, which needs the names dict
        of 'doc' for that, and wait for it."""
        def look_up():
            found.append([el.tag for el in doc.iter('a', 'new-tag')])

        thread = threading.Thread(target=look_up)
        thread.start()
        thread.join()

    def _parser_target_waiting_in(self, method, doc_holder, found):
        """Return a parser target that waits in 'method' for a thread that looks up
        tags in doc_holder[0]."""
        wait_for_tag_lookup = self._wait_for_tag_lookup

        class Target:
            def _event(self, name):
                if name == method and not found:
                    wait_for_tag_lookup(doc_holder[0], found)

            def start(self, tag, attrib):
                self._event('start')

            def end(self, tag):
                self._event('end')

            def data(self, data):
                self._event('data')

            def comment(self, text):
                self._event('comment')

            def pi(self, target, data):
                self._event('pi')

            def doctype(self, name, public_id, system_id):
                self._event('doctype')

            def start_ns(self, prefix, uri):
                self._event('start_ns')

            def end_ns(self, prefix):
                self._event('end_ns')

            def close(self):
                self._event('close')
                return 'closed'

        return Target()

    def test_parser_target_waits_for_names_dict_user(self):
        etree = self.etree
        xml = ('<!DOCTYPE parsed><parsed xmlns:p="urn:p"><p:a>text</p:a>'
               '<!--comment--><?pi data?></parsed>')
        for method in ['start', 'end', 'data', 'comment', 'pi', 'doctype',
                       'start_ns', 'end_ns', 'close']:
            with self.subTest(method=method):
                doc_holder, found = [], []
                parser = etree.XMLParser(
                    target=self._parser_target_waiting_in(method, doc_holder, found))
                doc = parser.makeelement('root')
                etree.SubElement(doc, 'a')
                doc_holder.append(doc)
                self.assertEqual('closed', self._run_with_deadlock_check(
                    lambda: etree.fromstring(xml, parser)))
                self.assertEqual([['a']], found)

    def test_html_parser_target_waits_for_names_dict_user(self):
        etree = self.etree
        html = '<html><body><p>text</p></body></html>'
        for method in ['start', 'end', 'data', 'close']:
            with self.subTest(method=method):
                doc_holder, found = [], []
                target = self._parser_target_waiting_in(method, doc_holder, found)
                target.start_ns = target.end_ns = None  # HTML declares no namespaces
                parser = etree.HTMLParser(target=target)
                doc = parser.makeelement('root')
                etree.SubElement(doc, 'a')
                doc_holder.append(doc)
                self.assertEqual('closed', self._run_with_deadlock_check(
                    lambda: etree.fromstring(html, parser)))
                self.assertEqual([['a']], found)

    def test_tree_builder_factory_waits_for_names_dict_user(self):
        etree = self.etree
        doc_holder, found = [], []

        def element_factory(tag, attrib):
            if not found:
                self._wait_for_tag_lookup(doc_holder[0], found)
            return etree.Element(tag, attrib)

        parser = etree.XMLParser(
            target=etree.TreeBuilder(element_factory=element_factory))
        doc = parser.makeelement('root')
        etree.SubElement(doc, 'a')
        doc_holder.append(doc)
        root = self._run_with_deadlock_check(
            lambda: etree.fromstring('<parsed><child/></parsed>', parser))
        self.assertEqual(['child'], [el.tag for el in root])
        self.assertEqual([['a']], found)

    def test_element_class_lookup_waits_for_names_dict_user(self):
        # The lookups run for the parse events of the pull parser.
        etree = self.etree
        wait_for_tag_lookup = self._wait_for_tag_lookup

        def custom_lookup(root_holder, found):
            class Lookup(etree.CustomElementClassLookup):
                def lookup(self, node_type, document, namespace, name):
                    if name == 'b' and not found:
                        wait_for_tag_lookup(root_holder[0], found)
            return Lookup()

        def python_lookup(root_holder, found):
            class Lookup(etree.PythonElementClassLookup):
                def lookup(self, document, element):
                    if element.tag == 'b' and not found:
                        wait_for_tag_lookup(root_holder[0], found)
            return Lookup()

        def element_class(root_holder, found):
            class Element(etree.ElementBase):
                def _init(self):
                    if self.tag == 'b' and not found:
                        wait_for_tag_lookup(root_holder[0], found)
            return etree.ElementDefaultClassLookup(element=Element)

        for make_lookup in [custom_lookup, python_lookup, element_class]:
            with self.subTest(lookup=make_lookup.__name__):
                root_holder, found = [], []
                parser = etree.XMLPullParser(events=('start',))
                parser.set_element_class_lookup(make_lookup(root_holder, found))
                parser.feed('<root><a/>')
                root_holder.append(next(parser.read_events())[1])
                self._run_with_deadlock_check(lambda: parser.feed('<b/></root>'))
                self.assertEqual(['a', 'b'], [el.tag for _, el in parser.read_events()])
                self.assertEqual([['a']], found)
                self.assertEqual(['a', 'b'], [el.tag for el in parser.close()])

    def test_feed_parser_class_lookup_waits_for_names_dict_user(self):
        # The lookup runs for the root element that close() returns.
        etree = self.etree
        parser = etree.XMLParser()
        parser.feed('<root><a/></root>')
        earlier = parser.close()  # shares the names dict of the feed parser
        found = []
        wait_for_tag_lookup = self._wait_for_tag_lookup

        class Lookup(etree.CustomElementClassLookup):
            def lookup(self, node_type, document, namespace, name):
                if name == 'parsed' and not found:
                    wait_for_tag_lookup(earlier, found)

        parser.set_element_class_lookup(Lookup())
        parser.feed('<parsed/>')
        self.assertEqual('parsed', self._run_with_deadlock_check(parser.close).tag)
        self.assertEqual([['a']], found)


class ThreadPipelineTestCase(HelperTestCase):
    """Threading tests based on a thread worker pipeline.
    """
    etree = etree
    item_count = 40

    class Worker(threading.Thread):
        _print_lock = threading.Lock()
        _DEBUG = False

        def __init__(self, in_queue, in_count, **kwargs):
            threading.Thread.__init__(self)
            self.in_queue = in_queue
            self.in_count = in_count
            self.out_queue = Queue(in_count)
            self._print_counter = 0
            self.__dict__.update(kwargs)

        def _debug_print(self, s):
            if not self._DEBUG:
                return
            with self._print_lock:
                self._print_counter += 1
                print(f"{s}[{self._print_counter}]")

        def run(self):
            get, put = self.in_queue.get, self.out_queue.put
            handle = self.handle
            i = 0
            try:
                for i in range(self.in_count):
                    put(handle(get(timeout=10)))
            except Empty:
                self._debug_print(f"failed({type(self).__name__})")
                raise RuntimeError(f"timeout after {i} items in thread {type(self).__name__}")

            self._debug_print(f"done({type(self).__name__})")

        def handle(self, data):
            raise NotImplementedError()

    class ParseWorker(Worker):
        def handle(self, xml, _fromstring=etree.fromstring):
            self._debug_print("parse")
            return _fromstring(xml)

    class RotateWorker(Worker):
        def handle(self, element):
            self._debug_print("rotate")
            first = element[0]
            element[:] = element[1:]
            element.append(first)
            return element

    class ReverseWorker(Worker):
        def handle(self, element):
            self._debug_print("reverse")
            element[:] = element[::-1]
            return element

    class ParseAndExtendWorker(Worker):
        def handle(self, element, _fromstring=etree.fromstring):
            self._debug_print("parseandextend")
            element.extend(_fromstring(self.xml))
            return element

    class ParseAndInjectWorker(Worker):
        def handle(self, element, _fromstring=etree.fromstring):
            self._debug_print("parseandinject")
            root = _fromstring(self.xml)
            root.extend(element)
            return root

    class Validate(Worker):
        def handle(self, element):
            self._debug_print("validate")
            element.getroottree().docinfo.internalDTD.assertValid(element)
            return element

    class SerialiseWorker(Worker):
        def handle(self, element):
            self._debug_print("serialise")
            return etree.tostring(element)

    xml = (b'''\
<!DOCTYPE threadtest [
    <!ELEMENT threadtest (thread-tag1,thread-tag2)+>
    <!ATTLIST threadtest
        version    CDATA  "1.0"
    >
    <!ELEMENT thread-tag1 EMPTY>
    <!ELEMENT thread-tag2 (div)>
    <!ELEMENT div (threaded)>
    <!ATTLIST div
        huhu  CDATA  #IMPLIED
    >
    <!ELEMENT threaded EMPTY>
    <!ATTLIST threaded
        host  CDATA  #REQUIRED
    >
]>
<threadtest version="123">
''' + (b'''
  <thread-tag1 />
  <thread-tag2>
    <div huhu="true">
       <threaded host="here" />
    </div>
  </thread-tag2>
''') * 20 + b'''
</threadtest>''')

    def _build_pipeline(self, item_count, *classes, **kwargs):
        in_queue = Queue(item_count)
        start = last = classes[0](in_queue, item_count, **kwargs)
        start.daemon = True
        for worker_class in classes[1:]:
            last = worker_class(last.out_queue, item_count, **kwargs)
            last.daemon = True
            last.start()
        return in_queue, start, last

    @unittest.skipIf(IS_PYPY and sys.pypy_version_info < (8, 1, 1),
                     "extend() fails with a SystemError on PyPy before 8.1.1")
    def test_thread_pipeline_thread_parse(self):
        item_count = self.item_count
        xml = self.xml.replace(b'thread', b'THREAD')  # use fresh tag names

        # build and start the pipeline
        in_queue, start, last = self._build_pipeline(
            item_count,
            self.ParseWorker,
            self.RotateWorker,
            self.ReverseWorker,
            self.ParseAndExtendWorker,
            self.Validate,
            self.ParseAndInjectWorker,
            self.SerialiseWorker,
            xml=xml)

        # fill the queue
        put = in_queue.put
        for _ in range(item_count):
            put(xml)

        # start the first thread and thus everything
        start.start()
        # make sure the last thread has terminated
        last.join(60)  # time out after x seconds
        self.assertEqual(item_count, last.out_queue.qsize())
        # read the results
        get = last.out_queue.get
        results = [get(timeout=10) for _ in range(item_count)]

        comparison = results[0]
        for i, result in enumerate(results[1:]):
            self.assertEqual(comparison, result)

    @unittest.skipIf(IS_PYPY and sys.pypy_version_info < (8, 1, 1),
                     "extend() fails with a SystemError on PyPy before 8.1.1")
    def test_thread_pipeline_global_parse(self):
        item_count = self.item_count
        xml = self.xml.replace(b'thread', b'GLOBAL')  # use fresh tag names
        XML = self.etree.XML
        # build and start the pipeline
        in_queue, start, last = self._build_pipeline(
            item_count,
            self.RotateWorker,
            self.ReverseWorker,
            self.ParseAndExtendWorker,
            self.Validate,
            self.SerialiseWorker,
            xml=xml)

        # fill the queue
        put = in_queue.put
        for _ in range(item_count):
            put(XML(xml))

        # start the first thread and thus everything
        start.start()
        # make sure the last thread has terminated
        last.join(60)  # time out after x seconds
        self.assertEqual(item_count, last.out_queue.qsize())
        # read the results
        get = last.out_queue.get
        results = [get(timeout=10) for _ in range(item_count)]

        comparison = results[0]
        for i, result in enumerate(results[1:]):
            self.assertEqual(comparison, result)


def test_suite():
    suite = unittest.TestSuite()
    suite.addTests([unittest.defaultTestLoader.loadTestsFromTestCase(ThreadingTestCase)])
    suite.addTests([unittest.defaultTestLoader.loadTestsFromTestCase(ThreadPipelineTestCase)])
    return suite

if __name__ == '__main__':
    print('to test use test.py %s' % __file__)
