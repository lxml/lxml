"""
Tests for thread usage in lxml.etree.
"""


import copy
import os
import re
import sys
import tempfile
import unittest
import threading
import warnings
from queue import Queue, Empty

from .common_imports import etree, HelperTestCase, BytesIO, IS_FT_PYTHON, IS_PYPY, needs_feature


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

    def test_thread_xslt_extension_waits_for_thread(self):
        # An extension function that waits for stylesheets to be parsed and applied
        # in another thread, e.g. in a thread pool.
        XML = self.etree.XML
        style = b'''\
<xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
  <xsl:output method="text"/>
  <xsl:template match="/">inner-<xsl:value-of select="name(*)"/></xsl:template>
</xsl:stylesheet>'''
        inner = self.etree.XSLT(XML(style))
        threads = []
        inner_results = []

        def transform_in_thread(context):
            done = threading.Event()

            def run_thread():
                # Parse in this thread: transformations with extension functions lock
                # all documents of the parser of their input document for writing.
                try:
                    inner_results.append(str(inner(XML('<b/>'))))
                    inner_results.append(str(self.etree.XSLT(XML(style))(XML('<c/>'))))
                finally:
                    done.set()

            thread = threading.Thread(target=run_thread)
            threads.append(thread)
            thread.start()
            # The time limit only bounds the time it takes to fail.
            return 'done' if done.wait(60) else 'deadlock'

        transform = self.etree.XSLT(XML(b'''\
<xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform"
    xmlns:test="testns">
  <xsl:output method="text"/>
  <xsl:template match="/"><xsl:value-of select="test:transform-in-thread()"/></xsl:template>
</xsl:stylesheet>'''), extensions={('testns', 'transform-in-thread'): transform_in_thread})

        try:
            result = str(transform(XML('<a/>')))
        finally:
            for thread in threads:
                thread.join()
        self.assertEqual('done', result)
        self.assertEqual(['inner-b', 'inner-c'], inner_results)

    def test_thread_xslt_shared_new_names(self):
        # Concurrent runs of one stylesheet that copy names which the stylesheet does not contain.
        XML = self.etree.XML
        identity = self.etree.XSLT(XML(b'''\
<xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
  <xsl:template match="@*|node()">
    <xsl:copy><xsl:apply-templates select="@*|node()"/></xsl:copy>
  </xsl:template>
</xsl:stylesheet>'''))

        def run_thread():
            thread_id = threading.get_ident()
            for i in range(50):
                names = [f"t{thread_id}i{i}n{k}" for k in range(20)]
                result = identity(XML(
                    '<r>' + ''.join(f'<{name} {name}="v"/>' for name in names) + '</r>'))
                self.assertEqual(names, [el.tag for el in result.getroot()])
                self.assertEqual(names, [el.keys()[0] for el in result.getroot()])

        self._run_threads(8, run_thread)

    def test_thread_xslt_shared_function_calls(self):
        # Concurrent runs of one stylesheet that calls XPath functions, extension functions
        # and an extension element that applies templates.
        XML = self.etree.XML

        class Wrap(etree.XSLTExtension):
            def execute(self, context, self_node, input_node, output_parent):
                wrapper = etree.Element('wrapped')
                wrapper.text = ''.join(self.process_children(context))
                output_parent.append(wrapper)

        stylesheet = self.etree.XSLT(XML(b'''\
<xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform"
    xmlns:ext="testns" extension-element-prefixes="ext">
  <xsl:template match="/r">
    <out count="{count(*)}"><xsl:apply-templates/></out>
  </xsl:template>
  <xsl:template match="item">
    <ext:wrap><xsl:value-of select="concat(ext:double(string(@n)), '-', name())"/></ext:wrap>
  </xsl:template>
</xsl:stylesheet>'''), extensions={
            ('testns', 'double'): lambda context, value: str(2 * int(value)),
            ('testns', 'wrap'): Wrap(),
        })

        def run_thread():
            for i in range(20):
                values = [i * 10 + k for k in range(5)]
                result = stylesheet(XML(
                    '<r>' + ''.join(f'<item n="{n}"/>' for n in values) + '</r>'))
                out = result.getroot()
                self.assertEqual(str(len(values)), out.get('count'))
                self.assertEqual([f'{2 * n}-item' for n in values],
                                 [el.text for el in out.iterchildren('wrapped')])

        self._run_threads(8, run_thread)

    def test_thread_xslt_shared_profiled_runs(self):
        # Profiled runs of one stylesheet add their profiles to the compiled templates.
        XML = self.etree.XML
        callers = 'abcdef'
        stylesheet = self.etree.XSLT(XML(
            '<xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform">'
            '<xsl:template match="/r"><out><xsl:apply-templates/></out></xsl:template>' +
            ''.join(f'<xsl:template match="{name}"><xsl:call-template name="leaf"/></xsl:template>'
                    for name in callers) +
            '<xsl:template name="leaf"><leaf/></xsl:template>'
            '</xsl:stylesheet>'))
        source = '<r>' + ''.join(f'<{name}/>' for name in callers) + '</r>'

        def run_thread(transform):
            for _ in range(20):
                result = transform(XML(source), profile_run=True)
                self.assertEqual(['leaf'] * len(callers), [el.tag for el in result.getroot()])
                self.assertEqual('profile', result.xslt_profile.getroot().tag)

        self._run_threads(8, lambda: run_thread(stylesheet))
        # Copies use separate templates, but the profiling timer of libxslt is global.
        copies = [copy.copy(stylesheet) for _ in range(8)]
        self._run_threads(8, lambda: run_thread(copies.pop()))

    def test_thread_xslt_extension_waits_for_same_stylesheet(self):
        # An extension function that waits for the same stylesheet to run in another thread.
        XML = self.etree.XML
        threads = []
        inner_results = []

        def transform_in_thread(context, name):
            if name != 'outer':
                return name
            done = threading.Event()

            def run_thread():
                try:
                    inner_results.append(str(transform(XML('<inner/>'))))
                finally:
                    done.set()

            thread = threading.Thread(target=run_thread)
            threads.append(thread)
            thread.start()
            # The time limit only bounds the time it takes to fail.
            return 'done' if done.wait(60) else 'deadlock'

        transform = self.etree.XSLT(XML(b'''\
<xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform"
    xmlns:test="testns">
  <xsl:output method="text"/>
  <xsl:template match="/"><xsl:value-of select="test:transform-in-thread(name(*))"/></xsl:template>
</xsl:stylesheet>'''), extensions={('testns', 'transform-in-thread'): transform_in_thread})

        try:
            result = str(transform(XML('<outer/>')))
        finally:
            for thread in threads:
                thread.join()
        self.assertEqual('done', result)
        self.assertEqual(['inner'], inner_results)

    @needs_feature("schematron")
    def test_thread_schematron_shared(self):
        # Concurrent validations with one Schematron schema that calls XPath functions.
        XML = self.etree.XML
        schematron = self.etree.Schematron(XML(b'''\
<schema xmlns="http://purl.oclc.org/dsdl/schematron">
  <pattern id="items">
    <rule context="/r">
      <assert test="count(item) = number(@expected)">wrong item count</assert>
      <assert test="not(item[string-length(@n) = 0])">empty item</assert>
    </rule>
  </pattern>
</schema>'''))

        def run_thread():
            for i in range(30):
                valid = XML(f'<r expected="{i % 5}">' + '<item n="1"/>' * (i % 5) + '</r>')
                invalid = XML(f'<r expected="{i % 5 + 1}"><item n=""/></r>')
                self.assertTrue(schematron.validate(valid))
                self.assertFalse(schematron.validate(invalid))

        self._run_threads(8, run_thread)

    _computed_name_stylesheet = b"""\
<xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
  <xsl:template match="/*">
    <out><xsl:element name="{concat('computed_', name())}"/></out>
  </xsl:template>
</xsl:stylesheet>"""

    def test_thread_xslt_stylesheet_names(self):
        # Runs look up names in the stylesheet while another thread adds names to the
        # documents of the parser that parsed the stylesheet.
        XML = self.etree.XML
        parser = self.etree.XMLParser()
        stylesheet = self.etree.XSLT(XML(self._computed_name_stylesheet, parser))
        other = XML('<other/>', parser)

        def add_names():
            for i in range(1000):
                other.set(f'name{i}', 'value')

        def transform():
            for i in range(100):
                result = stylesheet(XML(f'<in{i}/>'))
                self.assertEqual(f'computed_in{i}', result.getroot()[0].tag)

        self._run_threads(4, transform, main_func=add_names)

    def test_thread_xslt_result_names(self):
        # The results of runs keep their names apart from the documents of the input's
        # parser, to which another thread adds names meanwhile.
        XML = self.etree.XML
        parser = self.etree.XMLParser()
        stylesheet = self.etree.XSLT(XML(self._computed_name_stylesheet))
        inputs = [[XML(f'<in{thread}_{i}/>', parser) for i in range(100)] for thread in range(4)]
        other = XML('<other/>', parser)

        def add_names():
            for i in range(1000):
                other.set(f'name{i}', 'value')

        def transform():
            for doc in inputs.pop():
                result = stylesheet(doc)
                self.assertEqual('computed_' + doc.tag, result.getroot()[0].tag)

        self._run_threads(4, transform, main_func=add_names)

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

    def _run_while_thread_paused(self, call_in_thread, exception_types, while_paused,
                                 pause_at_error=1):
        # Runs call_in_thread() in a thread, pauses that thread when it reports its
        # 'pause_at_error'-th error, and runs while_paused() in this thread in the meantime.
        # Returns the exception of the call in the thread and the result of while_paused().
        error_reported = threading.Event()
        resume = threading.Event()
        reported = []

        class PauseAtError(self.etree.PyErrorLog):
            # As global error log of the thread, this receives each error before
            # the error log of the called object receives it.
            def receive(self, log_entry):
                reported.append(log_entry)
                if len(reported) == pause_at_error:
                    error_reported.set()
                    resume.wait()

        thread_exceptions = []

        def run_in_thread():
            self.etree.use_global_python_log(PauseAtError())
            try:
                call_in_thread()
            except exception_types as exc:
                thread_exceptions.append(exc)
            finally:
                error_reported.set()

        thread = threading.Thread(target=run_in_thread)
        thread.start()
        try:
            error_reported.wait()
            result = while_paused()
        finally:
            resume.set()
            thread.join()

        self.assertGreaterEqual(len(reported), pause_at_error)
        self.assertEqual(1, len(thread_exceptions))
        return thread_exceptions[0], result

    def _call_while_other_thread_reports(self, call, exception_types):
        # Runs call('in_thread') in a thread, pauses that thread when it reports
        # its first error, and runs call('in_main') in this thread in the meantime.
        # Returns the exceptions of both calls (thread first).
        def call_in_main():
            try:
                call('in_main')
            except exception_types as exc:
                return exc
            return None

        return self._run_while_thread_paused(
            lambda: call('in_thread'), exception_types, call_in_main)

    def _assert_while_other_thread_reports(self, validator, assert_method):
        # Calls 'assert_method' of the validator for invalid documents (see above).
        return self._call_while_other_thread_reports(
            lambda name: getattr(validator, assert_method)(self.etree.XML(f'<{name}/>')),
            (self.etree.DocumentInvalid, AssertionError))

    def _assert_own_validation_errors(self, validator):
        thread_error, main_error = self._assert_while_other_thread_reports(
            validator, 'assertValid')

        for error, own, other in [(thread_error, 'in_thread', 'in_main'),
                                  (main_error, 'in_main', 'in_thread')]:
            self.assertIsInstance(error, self.etree.DocumentInvalid)
            self.assertIn(own, str(error))
            self.assertNotIn(other, str(error))
            messages = [entry.message for entry in error.error_log]
            self.assertTrue(messages)
            for message in messages:
                self.assertIn(own, message)

        # The validation in the thread finished last.
        self.assertEqual(
            [entry.message for entry in thread_error.error_log],
            [entry.message for entry in validator.error_log])

    def test_thread_xmlschema_error_log(self):
        self._assert_own_validation_errors(self.etree.XMLSchema(self.etree.XML(
            '<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">'
            '<xs:element name="a"/></xs:schema>')))

    def test_thread_xmlschema_subclass_error_log(self):
        class XMLSchemaSubclass(self.etree.XMLSchema):
            def __call__(self, etree):
                return super().__call__(etree)

        self._assert_own_validation_errors(XMLSchemaSubclass(self.etree.XML(
            '<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">'
            '<xs:element name="a"/></xs:schema>')))

    def test_thread_xmlschema_assert_(self):
        schema = self.etree.XMLSchema(self.etree.XML(
            '<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">'
            '<xs:element name="a"/></xs:schema>'))
        thread_error, main_error = self._assert_while_other_thread_reports(
            schema, 'assert_')

        self.assertIsInstance(thread_error, AssertionError)
        self.assertIn('in_thread', str(thread_error))
        self.assertNotIn('in_main', str(thread_error))
        self.assertIsInstance(main_error, AssertionError)
        self.assertIn('in_main', str(main_error))
        self.assertNotIn('in_thread', str(main_error))

    def test_thread_relaxng_error_log(self):
        self._assert_own_validation_errors(self.etree.RelaxNG(self.etree.XML(
            '<element name="a" xmlns="http://relaxng.org/ns/structure/1.0">'
            '<empty/></element>')))

    def test_thread_dtd_error_log(self):
        self._assert_own_validation_errors(
            self.etree.DTD(BytesIO(b'<!ELEMENT a EMPTY>')))

    @needs_feature("schematron")
    def test_thread_schematron_error_log(self):
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', DeprecationWarning)
            schematron = self.etree.Schematron(self.etree.XML(
                '<schema xmlns="http://purl.oclc.org/dsdl/schematron"><pattern name="p">'
                '<rule context="/*"><assert test="false()">invalid <name/></assert></rule>'
                '</pattern></schema>'))
        self._assert_own_validation_errors(schematron)

    def test_thread_isoschematron_error_log(self):
        from lxml import isoschematron
        self._assert_own_validation_errors(isoschematron.Schematron(self.etree.XML(
            '<schema xmlns="http://purl.oclc.org/dsdl/schematron"><pattern>'
            '<rule context="/*"><assert test="false()">invalid <value-of select="name()"/></assert></rule>'
            '</pattern></schema>')))

    def test_thread_xslt_error_log(self):
        transform = self.etree.XSLT(self.etree.XML('''\
<xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
  <xsl:template match="/*">
    <xsl:message>processing <xsl:value-of select="name()"/></xsl:message>
    <xsl:message terminate="yes">failed <xsl:value-of select="name()"/></xsl:message>
  </xsl:template>
</xsl:stylesheet>'''))

        def messages(error_log):
            return [entry.message for entry in error_log]

        self.assertRaises(self.etree.XSLTApplyError, transform, self.etree.XML('<in_main/>'))
        self.assertEqual(['processing in_main', 'failed in_main'], messages(transform.error_log))

        # While a transformation runs in another thread, 'error_log' shows the last
        # finished one.
        thread_error, messages_while_running = self._run_while_thread_paused(
            lambda: transform(self.etree.XML('<in_thread/>')),
            self.etree.XSLTApplyError,
            lambda: messages(transform.error_log),
            pause_at_error=2)
        self.assertEqual(['processing in_main', 'failed in_main'], messages_while_running)

        self.assertEqual('failed in_thread', str(thread_error))
        self.assertEqual(['processing in_thread', 'failed in_thread'], messages(thread_error.error_log))
        self.assertEqual(['processing in_thread', 'failed in_thread'], messages(transform.error_log))

    def _assert_usable_after_memory_errors(self, call, root):
        # Let the first memory allocations of a call fail, one per call.
        if sys.version_info < (3, 13):
            self.skipTest("before Python 3.13, Cython crashes if it cannot allocate a lock")
        try:
            from _testcapi import remove_mem_hooks, set_nomemory
        except ImportError:
            self.skipTest("_testcapi is not available")

        failures = 0
        for i in range(40):
            set_nomemory(i, i + 1)
            try:
                call(root)
            except MemoryError:
                failures += 1
            finally:
                remove_mem_hooks()
        self.assertNotEqual(0, failures)

        # If a call kept a lock, other threads would wait for it forever.
        thread = threading.Thread(target=self.etree.SubElement, args=(root, 'new'), daemon=True)
        thread.start()
        thread.join(60)
        self.assertFalse(thread.is_alive())

    def test_thread_xslt_after_memory_error(self):
        self._assert_usable_after_memory_errors(
            self.etree.XSLT(self.etree.XML(self._computed_name_stylesheet)),
            self.etree.XML('<a/>'))

    @needs_feature("schematron")
    def test_thread_schematron_after_memory_error(self):
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', DeprecationWarning)
            schematron = self.etree.Schematron(self.etree.XML(
                '<schema xmlns="http://purl.oclc.org/dsdl/schematron"><pattern name="p">'
                '<rule context="/*"><assert test="true()">invalid</assert></rule>'
                '</pattern></schema>'))
        self._assert_usable_after_memory_errors(schematron, self.etree.XML('<a/>'))

    def test_thread_xinclude_error_log(self):
        xinclude = self.etree.XInclude()
        thread_error, main_error = self._call_while_other_thread_reports(
            lambda name: xinclude(self.etree.XML(
                '<doc xmlns:xi="http://www.w3.org/2001/XInclude">'
                f'<xi:include href="lxml-test-missing-{name}.xml"/></doc>')),
            self.etree.XIncludeError)

        for error, own, other in [(thread_error, 'in_thread', 'in_main'),
                                  (main_error, 'in_main', 'in_thread')]:
            self.assertIsInstance(error, self.etree.XIncludeError)
            self.assertIn(own, str(error))
            self.assertNotIn(other, str(error))
            messages = [entry.message for entry in error.error_log]
            self.assertTrue(any(own in message for message in messages), messages)
            self.assertFalse(any(other in message for message in messages), messages)

        # The XInclude processing in the thread finished last.
        self.assertEqual(
            [entry.message for entry in thread_error.error_log],
            [entry.message for entry in xinclude.error_log])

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
    # dict must wait for a parse that runs in another thread.

    def _run_during_parse(self, operation, prepare=None, **parser_options):
        """Parse with a parser that has a Python parser target, and start
        operation(parser, doc) in another thread when the target receives the
        first element.  'doc' is a document of the parser, which shares its
        names dict.  The target then checks for each further element that the
        operation did not finish before the parser.
        Returns the result of the operation.
        """
        element_count = 10000
        started = threading.Event()
        finished = threading.Event()
        result = []
        finished_during_parse = []

        def run_operation():
            started.set()
            result.append(operation(parser, doc))
            finished.set()

        thread = threading.Thread(target=run_operation)

        class Target:
            count = 0

            def start(self, tag, attrib):
                if not self.count:
                    thread.start()
                    started.wait()
                elif finished.is_set() and not finished_during_parse:
                    finished_during_parse.append(self.count)
                self.count += 1

            def close(self):
                return self.count

        parser = self.etree.XMLParser(target=Target(), **parser_options)
        doc = parser.makeelement('root')
        self.etree.SubElement(doc, 'a')
        self.etree.SubElement(doc, 'b', x='i1')
        if prepare is not None:
            prepare(doc)
        xml = ''.join(f'<new{i}/>' for i in range(element_count))
        count = self.etree.fromstring(f'<parsed>{xml}</parsed>', parser)
        thread.join()
        # the elements that the target received after the operation finished
        self.assertEqual([], finished_during_parse)
        self.assertTrue(finished.is_set())
        self.assertEqual(element_count + 1, count)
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
