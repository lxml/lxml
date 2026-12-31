"""
Test cases related to XML Schema parsing and validation
"""


import gc
import unittest

from .common_imports import etree, BytesIO, HelperTestCase, fileInTestDir, make_doctest, SimpleFSPath


class ETreeXMLSchemaTestCase(HelperTestCase):
    def test_xmlschema(self):
        tree_valid = self.parse('<a><b></b></a>')
        tree_invalid = self.parse('<a><c></c></a>')
        schema = self.parse('''
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  <xsd:element name="a" type="AType"/>
  <xsd:complexType name="AType">
    <xsd:sequence>
      <xsd:element name="b" type="xsd:string" />
    </xsd:sequence>
  </xsd:complexType>
</xsd:schema>
''')
        schema = etree.XMLSchema(schema)
        self.assertTrue(schema.validate(tree_valid))
        self.assertFalse(schema.validate(tree_invalid))
        self.assertTrue(schema.validate(tree_valid))     # retry valid
        self.assertFalse(schema.validate(tree_invalid))  # retry invalid

    def test_xmlschema_error_log(self):
        tree_valid = self.parse('<a><b></b></a>')
        tree_invalid = self.parse('<a><c></c></a>')
        schema = self.parse('''
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  <xsd:element name="a" type="AType"/>
  <xsd:complexType name="AType">
    <xsd:sequence>
      <xsd:element name="b" type="xsd:string" />
    </xsd:sequence>
  </xsd:complexType>
</xsd:schema>
''')
        schema = etree.XMLSchema(schema)
        self.assertTrue(schema.validate(tree_valid))
        self.assertFalse(schema.error_log.filter_from_errors())

        self.assertFalse(schema.validate(tree_invalid))
        self.assertTrue(schema.error_log.filter_from_errors())
        self.assertTrue(schema.error_log.filter_types(
            etree.ErrorTypes.SCHEMAV_ELEMENT_CONTENT))

        self.assertTrue(schema.validate(tree_valid))
        self.assertFalse(schema.error_log.filter_from_errors())

        self.assertFalse(schema.validate(tree_invalid))
        self.assertTrue(schema.error_log.filter_from_errors())
        self.assertTrue(schema.error_log.filter_types(
            etree.ErrorTypes.SCHEMAV_ELEMENT_CONTENT))

    def test_xmlschema_error_log_path(self):
        """We don't have a guarantee that there will always be a path
        for a _LogEntry object (or even a node for which to determine
        a path), but at least when this test was created schema validation
        errors always got a node and an XPath value. If that ever changes,
        we can modify this test to something like::

            self.assertTrue(error_path is None or tree_path == error_path)

        That way, we can at least verify that if we did get a path value
        it wasn't bogus.
        """
        tree = self.parse('<a><b>42</b><b>dada</b></a>')
        schema = self.parse('''
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  <xsd:element name="a" type="AType"/>
  <xsd:complexType name="AType">
    <xsd:sequence>
      <xsd:element name="b" type="xsd:integer" maxOccurs="2"/>
    </xsd:sequence>
  </xsd:complexType>
</xsd:schema>
''')
        schema = etree.XMLSchema(schema)
        schema.validate(tree)
        tree_path = tree.getpath(tree.findall('b')[1])
        error_path = schema.error_log[0].path
        self.assertTrue(tree_path == error_path)

    _ID_SCHEMA = """\
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:element name="r"><xs:complexType><xs:sequence>
    <xs:element name="e" minOccurs="0" maxOccurs="unbounded"><xs:complexType>
      <xs:attribute name="id" type="xs:ID"/>
      <xs:attribute name="ref" type="xs:IDREF"/>
    </xs:complexType></xs:element>
  </xs:sequence></xs:complexType></xs:element>
</xs:schema>"""

    def test_xmlschema_id_attributes(self):
        # Validation adds the attributes of type xs:ID to the ID table of the document.
        schema = etree.XMLSchema(etree.XML(self._ID_SCHEMA))
        root = etree.XML('<r><e id="i1"/><e id="i2" ref="i1"/></r>')
        self.assertEqual([], root.xpath("id('i1')"))
        self.assertTrue(schema.validate(root))
        self.assertEqual([root[0]], root.xpath("id('i1')"))

    def test_xmlschema_idrefs_not_kept(self):
        # The IDREFs that validation finds do not stay in the document,
        # where a later RelaxNG validation would check them.
        schema = etree.XMLSchema(etree.XML(self._ID_SCHEMA))
        relaxng = etree.RelaxNG(etree.XML('''\
<element name="r" xmlns="http://relaxng.org/ns/structure/1.0"
         datatypeLibrary="http://www.w3.org/2001/XMLSchema-datatypes">
  <zeroOrMore><element name="e">
    <optional><attribute name="id"><data type="ID"/></attribute></optional>
    <optional><attribute name="ref"/></optional>
    <optional><attribute name="other"><data type="IDREF"/></attribute></optional>
  </element></zeroOrMore>
</element>'''))
        root = etree.XML('<r><e id="i1"/><e id="i2" ref="i1"/></r>')
        self.assertTrue(schema.validate(root))
        root.remove(root[0])  # removes the ID that 'ref' refers to
        gc.collect()  # which PyPy does only when it collects the element's proxy
        self.assertTrue(relaxng.validate(root), [error.message for error in relaxng.error_log])

    def test_xmlschema_default_attributes(self):
        schema = self.parse('''
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  <xsd:element name="a" type="AType"/>
  <xsd:complexType name="AType">
    <xsd:sequence minOccurs="4" maxOccurs="4">
      <xsd:element name="b" type="BType" />
    </xsd:sequence>
  </xsd:complexType>
  <xsd:complexType name="BType">
    <xsd:attribute name="hardy" type="xsd:string" default="hey" />
  </xsd:complexType>
</xsd:schema>
''')
        schema = etree.XMLSchema(schema, attribute_defaults=True)

        tree = self.parse('<a><b hardy="ho"/><b/><b hardy="ho"/><b/></a>')

        root = tree.getroot()
        self.assertEqual('ho', root[0].get('hardy'))
        self.assertEqual(None, root[1].get('hardy'))
        self.assertEqual('ho', root[2].get('hardy'))
        self.assertEqual(None, root[3].get('hardy'))

        self.assertTrue(schema(tree))

        root = tree.getroot()
        self.assertEqual('ho', root[0].get('hardy'))
        self.assertEqual('hey', root[1].get('hardy'))
        self.assertEqual('ho', root[2].get('hardy'))
        self.assertEqual('hey', root[3].get('hardy'))

    def test_xmlschema_default_attributes_subelement(self):
        schema = etree.XMLSchema(self.parse('''
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  <xsd:element name="s">
    <xsd:complexType>
      <xsd:sequence>
        <xsd:element name="e">
          <xsd:complexType><xsd:attribute name="a" default="inner"/></xsd:complexType>
        </xsd:element>
      </xsd:sequence>
      <xsd:attribute name="a" default="outer"/>
    </xsd:complexType>
  </xsd:element>
</xsd:schema>
'''), attribute_defaults=True)

        root = etree.XML('<r><s><e/></s></r>')
        self.assertTrue(schema.validate(root[0]))
        self.assertEqual(b'<r><s a="outer"><e a="inner"/></s></r>', etree.tostring(root))

    def test_xmlschema_default_attributes_subelement_ancestor_namespace(self):
        schema = etree.XMLSchema(self.parse('''
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema" targetNamespace="urn:t"
            elementFormDefault="qualified" attributeFormDefault="qualified">
  <xsd:element name="s">
    <xsd:complexType>
      <xsd:sequence>
        <xsd:element name="e">
          <xsd:complexType><xsd:attribute name="a" default="d"/></xsd:complexType>
        </xsd:element>
      </xsd:sequence>
    </xsd:complexType>
  </xsd:element>
</xsd:schema>
'''), attribute_defaults=True)

        # The namespace of the default attribute is declared above the validated element
        # or on it, and the attribute must use that declaration.
        for xml, expected in [
                ('<r xmlns:t="urn:t"><t:s><t:e/></t:s></r>',
                 b'<r xmlns:t="urn:t"><t:s><t:e t:a="d"/></t:s></r>'),
                ('<r><t:s xmlns:t="urn:t"><t:e/></t:s></r>',
                 b'<r><t:s xmlns:t="urn:t"><t:e t:a="d"/></t:s></r>'),
                ]:
            root = etree.XML(xml)
            self.assertTrue(schema.validate(root[0]))
            self.assertEqual(expected, etree.tostring(root))
            self.assertEqual('d', root[0][0].get('{urn:t}a'))

    def test_xmlschema_subelement_with_id_of_document(self):
        # The attribute is an ID of the document, whatever type it has in the schema, and also
        # if the validation adds it.
        for element_xml, attribute, other_type in [
                ('<b name="x"/>', 'type="xsd:ID"', 'xsd:int'),
                ('<b name="x"/>', 'type="xsd:IDREF"', 'xsd:int'),
                ('<b name="x"/>', 'type="xsd:IDREFS"', 'xsd:int'),
                ('<b name="x"/>', 'type="xsd:ENTITY"', 'xsd:int'),
                ('<b name="x"/>', 'type="xsd:ENTITIES"', 'xsd:int'),
                ('<b/>', 'type="xsd:NCName" default="x"', 'xsd:IDREF')]:
            schema = etree.XMLSchema(self.parse(f'''
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  <xsd:element name="b">
    <xsd:complexType>
      <xsd:attribute name="name" {attribute}/>
      <xsd:attribute name="other" type="{other_type}"/>
    </xsd:complexType>
  </xsd:element>
</xsd:schema>
'''), attribute_defaults=True)
            root = etree.XML(f'''
<!DOCTYPE a [
  <!NOTATION n SYSTEM "n">
  <!ENTITY x SYSTEM "x" NDATA n>
  <!ATTLIST b name ID #IMPLIED>
]>
<a>{element_xml}</a>
''')
            element = root[0]
            with self.subTest(attribute=attribute):
                self.assertTrue(schema.validate(element))
                self.assertEqual([element], root.xpath("id('x')"))

                other_root = etree.XML('<o/>', etree.XMLParser())
                other_root.append(element)
                self.assertEqual([], root.xpath("id('x')"))

    def test_xmlschema_subelement_id(self):
        # The ID of the validated element itself may be used elsewhere in the document, and it
        # is not added to the IDs of the document.
        schema_tree = self.parse('''
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  <xsd:element name="b">
    <xsd:complexType>
      <xsd:attribute name="id" type="xsd:ID"/>
      <xsd:attribute name="c" default="d"/>
    </xsd:complexType>
  </xsd:element>
</xsd:schema>
''')
        for attribute_defaults in (False, True):
            schema = etree.XMLSchema(schema_tree, attribute_defaults=attribute_defaults)
            with self.subTest(attribute_defaults=attribute_defaults):
                root = etree.XML('<a><b id="x"/><b id="x"/></a>')
                self.assertEqual([True, True], [schema.validate(b) for b in root])
                self.assertEqual([], root.xpath('id("x")'))
                root[0].set('id', 'y')
                self.assertEqual([], root.xpath('id("y")'))

                root = etree.XML('<!DOCTYPE a [<!ATTLIST b id ID #IMPLIED>]><a><b id="x"/></a>')
                self.assertTrue(schema.validate(root[0]))
                self.assertEqual([root[0]], root.xpath('id("x")'))
                root[0].set('id', 'y')
                self.assertEqual([], root.xpath('id("x")'))
                self.assertEqual([root[0]], root.xpath('id("y")'))

    def test_xmlschema_subelement_id_derived_types(self):
        id_type = '<xsd:simpleType name="t"><xsd:restriction base="xsd:ID"/></xsd:simpleType>'

        class SchemaResolver(etree.Resolver):
            def resolve(self, url, id, context):
                return self.resolve_string(
                    f'<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">{id_type}</xsd:schema>',
                    context)

        parser = etree.XMLParser()
        parser.resolvers.add(SchemaResolver())
        for declaration in [
                id_type,
                '<xsd:simpleType name="t"><xsd:list itemType="xsd:ID"/></xsd:simpleType>',
                '<xsd:simpleType name="t"><xsd:union memberTypes="xsd:int xsd:ID"/></xsd:simpleType>',
                '<xsd:include schemaLocation="types.xsd"/>']:
            schema = etree.XMLSchema(etree.XML(f'''
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  {declaration}
  <xsd:element name="b">
    <xsd:complexType><xsd:attribute name="id" type="t"/></xsd:complexType>
  </xsd:element>
</xsd:schema>
''', parser))
            with self.subTest(declaration=declaration):
                root = etree.XML('<a><b id="x"/><b id="x"/></a>')
                self.assertEqual([True, True], [schema.validate(b) for b in root])
                self.assertEqual([], root.xpath('id("x")'))

    def test_xmlschema_error_log_path_subelement(self):
        schema = etree.XMLSchema(self.parse('''
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  <xsd:element name="a">
    <xsd:complexType><xsd:sequence>
      <xsd:element name="b" type="xsd:integer" maxOccurs="2"/>
    </xsd:sequence></xsd:complexType>
  </xsd:element>
</xsd:schema>
'''))
        root = etree.XML('<r><a/><a><b>42</b><b>dada</b></a></r>')
        self.assertFalse(schema.validate(root[1]))
        # The path of the error is the path in the validated tree, as from getpath().
        self.assertEqual(['/a/b[2]'], [entry.path for entry in schema.error_log])
        tree = etree.ElementTree(root[1])
        self.assertEqual('/a/b[2]', tree.getpath(root[1][1]))

    def test_xmlschema_subelement_in_extension_function(self):
        schema = etree.XMLSchema(self.parse('''
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  <xsd:element name="b">
    <xsd:complexType>
      <xsd:sequence>
        <xsd:element name="c" type="xsd:int" maxOccurs="2"/>
      </xsd:sequence>
    </xsd:complexType>
  </xsd:element>
</xsd:schema>
'''))

        other_root = etree.XML('<o/>', etree.XMLParser())  # a document with another lock

        def validate(context, nodes):
            return schema.validate(nodes[0])

        def move_and_validate(context, nodes):
            other_root[:] = nodes
            return schema.validate(nodes[0])

        def run_xpath(element, function):
            return etree.ElementTree(element).xpath(
                'f:validate(/b)', namespaces={'f': 'urn:f'},
                extensions={('urn:f', 'validate'): function})

        def run_xslt(element, function):
            transform = etree.XSLT(etree.XML('''\
<xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform" xmlns:f="urn:f">
  <xsl:template match="/"><r><xsl:value-of select="f:validate(/b)"/></r></xsl:template>
</xsl:stylesheet>'''), extensions={('urn:f', 'validate'): function})
            return transform(element).getroot().text == 'true'

        # XPath and XSLT give the children a temporary parent while they run on a sub-element.
        for run in (run_xpath, run_xslt):
            with self.subTest(run=run.__name__):
                root = etree.XML('<a><b><c>1</c><c>2</c></b></a>')
                self.assertTrue(run(root[0], validate))
                self.assertIs(root[0], root[0][0].getparent())
                self.assertTrue(run(root[0], move_and_validate))
                self.assertEqual(b'<o><b><c>1</c><c>2</c></b></o>', etree.tostring(other_root))

                root = etree.XML('<a><b><c>1</c><c>x</c></b></a>')
                self.assertFalse(run(root[0], validate))
                self.assertEqual({'/b/c[2]'}, {entry.path for entry in schema.error_log})

    def test_xmlschema_parse(self):
        schema = self.parse('''
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  <xsd:element name="a" type="AType"/>
  <xsd:complexType name="AType">
    <xsd:sequence>
      <xsd:element name="b" type="xsd:string" />
    </xsd:sequence>
  </xsd:complexType>
</xsd:schema>
''')
        schema = etree.XMLSchema(schema)
        parser = etree.XMLParser(schema=schema)

        tree_valid = self.parse('<a><b></b></a>', parser=parser)
        self.assertEqual('a', tree_valid.getroot().tag)

        self.assertRaises(etree.XMLSyntaxError,
                          self.parse, '<a><c></c></a>', parser=parser)

    def test_xmlschema_parse_default_attributes(self):
        # does not work as of libxml2 2.7.3
        schema = self.parse('''
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  <xsd:element name="a" type="AType"/>
  <xsd:complexType name="AType">
    <xsd:sequence minOccurs="4" maxOccurs="4">
      <xsd:element name="b" type="BType" />
    </xsd:sequence>
  </xsd:complexType>
  <xsd:complexType name="BType">
    <xsd:attribute name="hardy" type="xsd:string" default="hey" />
  </xsd:complexType>
</xsd:schema>
''')
        schema = etree.XMLSchema(schema)
        parser = etree.XMLParser(schema=schema, attribute_defaults=True)

        tree_valid = self.parse('<a><b hardy="ho"/><b/><b hardy="ho"/><b/></a>',
                                parser=parser)
        root = tree_valid.getroot()
        self.assertEqual('ho', root[0].get('hardy'))
        self.assertEqual('hey', root[1].get('hardy'))
        self.assertEqual('ho', root[2].get('hardy'))
        self.assertEqual('hey', root[3].get('hardy'))

    def test_xmlschema_parse_default_attributes_schema_config(self):
        # does not work as of libxml2 2.7.3
        schema = self.parse('''
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  <xsd:element name="a" type="AType"/>
  <xsd:complexType name="AType">
    <xsd:sequence minOccurs="4" maxOccurs="4">
      <xsd:element name="b" type="BType" />
    </xsd:sequence>
  </xsd:complexType>
  <xsd:complexType name="BType">
    <xsd:attribute name="hardy" type="xsd:string" default="hey" />
  </xsd:complexType>
</xsd:schema>
''')
        schema = etree.XMLSchema(schema, attribute_defaults=True)
        parser = etree.XMLParser(schema=schema)

        tree_valid = self.parse('<a><b hardy="ho"/><b/><b hardy="ho"/><b/></a>',
                                parser=parser)
        root = tree_valid.getroot()
        self.assertEqual('ho', root[0].get('hardy'))
        self.assertEqual('hey', root[1].get('hardy'))
        self.assertEqual('ho', root[2].get('hardy'))
        self.assertEqual('hey', root[3].get('hardy'))

    def test_xmlschema_parse_fixed_attributes(self):
        # does not work as of libxml2 2.7.3
        schema = self.parse('''
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  <xsd:element name="a" type="AType"/>
  <xsd:complexType name="AType">
    <xsd:sequence minOccurs="3" maxOccurs="3">
      <xsd:element name="b" type="BType" />
    </xsd:sequence>
  </xsd:complexType>
  <xsd:complexType name="BType">
    <xsd:attribute name="hardy" type="xsd:string" fixed="hey" />
  </xsd:complexType>
</xsd:schema>
''')
        schema = etree.XMLSchema(schema)
        parser = etree.XMLParser(schema=schema, attribute_defaults=True)

        tree_valid = self.parse('<a><b/><b hardy="hey"/><b/></a>',
                                parser=parser)
        root = tree_valid.getroot()
        self.assertEqual('hey', root[0].get('hardy'))
        self.assertEqual('hey', root[1].get('hardy'))
        self.assertEqual('hey', root[2].get('hardy'))

    def test_xmlschema_stringio(self):
        schema_file = BytesIO(b'''
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  <xsd:element name="a" type="AType"/>
  <xsd:complexType name="AType">
    <xsd:sequence>
      <xsd:element name="b" type="xsd:string" />
    </xsd:sequence>
  </xsd:complexType>
</xsd:schema>
''')
        schema = etree.XMLSchema(file=schema_file)
        parser = etree.XMLParser(schema=schema)

        tree_valid = self.parse('<a><b></b></a>', parser=parser)
        self.assertEqual('a', tree_valid.getroot().tag)

        self.assertRaises(etree.XMLSyntaxError,
                          self.parse, '<a><c></c></a>', parser=parser)

    def test_xmlschema_iterparse(self):
        schema = self.parse('''
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  <xsd:element name="a" type="AType"/>
  <xsd:complexType name="AType">
    <xsd:sequence>
      <xsd:element name="b" type="xsd:string" />
    </xsd:sequence>
  </xsd:complexType>
</xsd:schema>
''')
        schema = etree.XMLSchema(schema)
        xml = BytesIO(b'<a><b></b></a>')
        events = [ (event, el.tag)
                   for (event, el) in etree.iterparse(xml, schema=schema) ]

        self.assertEqual([('end', 'b'), ('end', 'a')],
                          events)

    def test_xmlschema_iterparse_incomplete(self):
        schema = self.parse('''
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  <xsd:element name="a" type="AType"/>
  <xsd:complexType name="AType">
    <xsd:sequence>
      <xsd:element name="b" type="xsd:string" />
    </xsd:sequence>
  </xsd:complexType>
</xsd:schema>
''')
        schema = etree.XMLSchema(schema)
        xml = BytesIO(b'<a><b></b></a>')
        event, element = next(iter(etree.iterparse(xml, schema=schema)))
        self.assertEqual('end', event)
        self.assertEqual('b', element.tag)

    def test_xmlschema_iterparse_fail(self):
        schema = self.parse('''
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  <xsd:element name="a" type="AType"/>
  <xsd:complexType name="AType">
    <xsd:sequence>
      <xsd:element name="b" type="xsd:string" />
    </xsd:sequence>
  </xsd:complexType>
</xsd:schema>
''')
        schema = etree.XMLSchema(schema)
        self.assertRaises(
            etree.XMLSyntaxError,
            list, etree.iterparse(BytesIO(b'<a><c></c></a>'), schema=schema))

    def test_xmlschema_elementtree_error(self):
        self.assertRaises(ValueError, etree.XMLSchema, etree.ElementTree())

    def test_xmlschema_comment_error(self):
        self.assertRaises(ValueError, etree.XMLSchema, etree.Comment('TEST'))

    def test_xmlschema_illegal_validation_error(self):
        schema = self.parse('''
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  <xsd:element name="a" type="xsd:string"/>
</xsd:schema>
''')
        schema = etree.XMLSchema(schema)

        root = etree.Element('a')
        root.text = 'TEST'
        self.assertTrue(schema(root))

        self.assertRaises(ValueError, schema, etree.Comment('TEST'))
        self.assertRaises(ValueError, schema, etree.PI('a', 'text'))
        self.assertRaises(ValueError, schema, etree.Entity('text'))

    def test_xmlschema_invalid_schema1(self):
        schema = self.parse('''\
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  <element name="a" type="AType"/>
  <xsd:complexType name="AType">
    <xsd:sequence>
      <xsd:element name="b" type="xsd:string" />
    </xsd:sequence>
  </xsd:complexType>
</xsd:schema>
''')
        self.assertRaises(etree.XMLSchemaParseError,
                          etree.XMLSchema, schema)

    def test_xmlschema_invalid_schema2(self):
        schema = self.parse('<test/>')
        self.assertRaises(etree.XMLSchemaParseError,
                          etree.XMLSchema, schema)

    def test_xmlschema_file(self):
        # this will only work if we access the file through path or
        # file object..
        f = open(fileInTestDir('test.xsd'), 'rb')
        try:
            schema = etree.XMLSchema(file=f)
        finally:
            f.close()
        tree_valid = self.parse('<a><b></b></a>')
        self.assertTrue(schema.validate(tree_valid))

    def test_xmlschema_import_file(self):
        # this will only work if we access the file through path or
        # file object..
        schema = etree.XMLSchema(file=fileInTestDir('test_import.xsd'))
        tree_valid = self.parse(
            '<a:x xmlns:a="http://codespeak.net/lxml/schema/ns1"><b></b></a:x>')
        self.assertTrue(schema.validate(tree_valid))

    def test_xmlschema_shortcut(self):
        tree_valid = self.parse('<a><b></b></a>')
        tree_invalid = self.parse('<a><c></c></a>')
        schema = self.parse('''\
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  <xsd:element name="a" type="AType"/>
  <xsd:complexType name="AType">
    <xsd:sequence>
      <xsd:element name="b" type="xsd:string" />
    </xsd:sequence>
  </xsd:complexType>
</xsd:schema>
''')
        self.assertTrue(tree_valid.xmlschema(schema))
        self.assertFalse(tree_invalid.xmlschema(schema))

    def test_create_from_partial_doc(self):
        # this used to crash because the schema part was not properly copied out
        wsdl = self.parse('''\
<wsdl:definitions
   xmlns:wsdl="http://schemas.xmlsoap.org/wsdl/"
   xmlns:xs="http://www.w3.org/2001/XMLSchema">
 <wsdl:types>
  <xs:schema>
  </xs:schema>
 </wsdl:types>
</wsdl:definitions>
        ''')
        schema_element = wsdl.find(
            "{http://schemas.xmlsoap.org/wsdl/}types/"
            "{http://www.w3.org/2001/XMLSchema}schema"
        )
        etree.XMLSchema(schema_element)
        etree.XMLSchema(schema_element)
        etree.XMLSchema(schema_element)

    def test_xmlschema_pathlike(self):
        schema = etree.XMLSchema(file=SimpleFSPath(fileInTestDir('test.xsd')))
        tree_valid = self.parse('<a><b></b></a>')
        self.assertTrue(schema.validate(tree_valid))


class ETreeXMLSchemaResolversTestCase(HelperTestCase):
    resolver_schema_int = BytesIO(b"""\
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema"
    xmlns:etype="http://codespeak.net/lxml/test/external"
    targetNamespace="http://codespeak.net/lxml/test/internal">
        <xsd:import namespace="http://codespeak.net/lxml/test/external" schemaLocation="XXX.xsd" />
        <xsd:element name="a" type="etype:AType"/>
</xsd:schema>""")

    resolver_schema_int2 = BytesIO(b"""\
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema"
    xmlns:etype="http://codespeak.net/lxml/test/external"
    targetNamespace="http://codespeak.net/lxml/test/internal">
        <xsd:import namespace="http://codespeak.net/lxml/test/external" schemaLocation="YYY.xsd" />
        <xsd:element name="a" type="etype:AType"/>
</xsd:schema>""")

    resolver_schema_ext = """\
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema"
    targetNamespace="http://codespeak.net/lxml/test/external">
    <xsd:complexType name="AType">
      <xsd:sequence><xsd:element name="b" type="xsd:string" minOccurs="0" maxOccurs="unbounded" /></xsd:sequence>
    </xsd:complexType>
</xsd:schema>"""

    class simple_resolver(etree.Resolver):
        def __init__(self, schema):
            self.schema = schema

        def resolve(self, url, id, context):
            assert url == 'XXX.xsd'
            return self.resolve_string(self.schema, context)

    # tests:

    def test_xmlschema_resolvers(self):
        # test that resolvers work with schema.
        parser = etree.XMLParser()
        parser.resolvers.add(self.simple_resolver(self.resolver_schema_ext))
        schema_doc = etree.parse(self.resolver_schema_int, parser = parser)
        schema = etree.XMLSchema(schema_doc)

    def test_xmlschema_resolvers_root(self):
        # test that the default resolver will get called if there's no
        # specific parser resolver.
        root_resolver = self.simple_resolver(self.resolver_schema_ext)
        default_resolvers = etree.get_default_parser().resolvers
        default_resolvers.add(root_resolver)
        try:
            schema_doc = etree.parse(self.resolver_schema_int)
            schema = etree.XMLSchema(schema_doc)
        finally:
            default_resolvers.remove(root_resolver)

    def test_xmlschema_resolvers_noroot(self):
        # test that the default resolver will not get called when a
        # more specific resolver is registered.

        class res_root(etree.Resolver):
            def resolve(self, url, id, context):
                assert False
                return None

        root_resolver = res_root()
        default_resolvers = etree.get_default_parser().resolvers
        default_resolvers.add(root_resolver)
        try:
            parser = etree.XMLParser()
            parser.resolvers.add(self.simple_resolver(self.resolver_schema_ext))

            schema_doc = etree.parse(self.resolver_schema_int, parser = parser)
            schema = etree.XMLSchema(schema_doc)
        finally:
            default_resolvers.remove(root_resolver)

    def test_xmlschema_nested_resolvers(self):
        # test that resolvers work in a nested fashion.

        resolver_schema = self.resolver_schema_ext

        class res_nested(etree.Resolver):
            def __init__(self, ext_schema):
                self.ext_schema = ext_schema

            def resolve(self, url, id, context):
                assert url == 'YYY.xsd'
                return self.resolve_string(self.ext_schema, context)

        class res(etree.Resolver):
            def __init__(self, ext_schema_1, ext_schema_2):
                self.ext_schema_1 = ext_schema_1
                self.ext_schema_2 = ext_schema_2

            def resolve(self, url, id, context):
                assert url == 'XXX.xsd'

                new_parser = etree.XMLParser()
                new_parser.resolvers.add(res_nested(self.ext_schema_2))
                new_schema_doc = etree.parse(self.ext_schema_1, parser = new_parser)
                new_schema = etree.XMLSchema(new_schema_doc)

                return self.resolve_string(resolver_schema, context)

        parser = etree.XMLParser()
        parser.resolvers.add(res(self.resolver_schema_int2, self.resolver_schema_ext))
        schema_doc = etree.parse(self.resolver_schema_int, parser = parser)
        schema = etree.XMLSchema(schema_doc)

    def test_xmlschema_resolver_exception(self):
        # The exception of a resolver that fails for an import or include comes from
        # XMLSchema(), not from the next parse with the parser of the schema document.
        class failing_resolver(etree.Resolver):
            def resolve(self, url, id, context):
                raise ValueError("cannot resolve " + url)

        parser = etree.XMLParser()
        parser.resolvers.add(failing_resolver())
        for schema_xml in [
                b'<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">'
                b'<xsd:import namespace="http://codespeak.net/lxml/test/external"'
                b' schemaLocation="XXX.xsd"/></xsd:schema>',
                b'<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">'
                b'<xsd:include schemaLocation="XXX.xsd"/></xsd:schema>',
                ]:
            schema_doc = etree.fromstring(schema_xml, parser)
            self.assertRaisesRegex(ValueError, "XXX.xsd", etree.XMLSchema, schema_doc)
            self.assertEqual('ok', etree.fromstring('<ok/>', parser).tag)

    def test_xmlschema_file_resolver_exception(self):
        # For a schema file name, the resolvers of the default parser load the imports,
        # and the exception of a failing one comes from XMLSchema().
        class failing_resolver(etree.Resolver):
            def resolve(self, url, id, context):
                if url.endswith('test_inc.xsd'):
                    raise ValueError("cannot resolve " + url)
                return None

        resolver = failing_resolver()
        default_resolvers = etree.get_default_parser().resolvers
        default_resolvers.add(resolver)
        try:
            self.assertRaisesRegex(
                ValueError, "test_inc.xsd",
                etree.XMLSchema, file=fileInTestDir('test_import.xsd'))
        finally:
            default_resolvers.remove(resolver)
        self.assertEqual('ok', etree.fromstring('<ok/>').tag)


def test_suite():
    suite = unittest.TestSuite()
    suite.addTests([unittest.defaultTestLoader.loadTestsFromTestCase(ETreeXMLSchemaTestCase)])
    suite.addTests([unittest.defaultTestLoader.loadTestsFromTestCase(ETreeXMLSchemaResolversTestCase)])
    suite.addTests(
        [make_doctest('validation.txt')])
    return suite


if __name__ == '__main__':
    print('to test use test.py %s' % __file__)
