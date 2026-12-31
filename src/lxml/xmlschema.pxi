#  support for XMLSchema validation
from lxml.includes cimport xmlschema


class XMLSchemaError(LxmlError):
    """Base class of all XML Schema errors
    """

class XMLSchemaParseError(XMLSchemaError):
    """Error while parsing an XML document as XML Schema.
    """

class XMLSchemaValidateError(XMLSchemaError):
    """Error while validating an XML document with an XML Schema.
    """


################################################################################
# XMLSchema

cdef XPath _check_for_default_attributes = XPath(
    "boolean(//xs:attribute[@default or @fixed][1])",
    namespaces={'xs': 'http://www.w3.org/2001/XMLSchema'})

# Validating values of these built-in types adds the attributes that hold them to the
# ID and IDREF tables of the validated document, or changes their attribute type.
cdef frozenset _ID_TYPE_NAMES = frozenset({'ID', 'IDREF', 'IDREFS', 'ENTITY', 'ENTITIES'})


cdef bint _refersToIdType(xmlNode* c_element, tree.xmlAttr* c_attr) except -1:
    """Check if the attribute value contains the name of one of the types in _ID_TYPE_NAMES.
    """
    cdef const_char* c_value
    cdef xmlNode* c_text = c_attr.children
    if c_text is NULL:
        return False
    if c_text.next is NULL and c_text.type == tree.XML_TEXT_NODE:
        c_value = <const_char*>c_text.content
        if c_value is NULL or (cstring_h.strstr(c_value, "ID") is NULL and
                               cstring_h.strstr(c_value, "ENTIT") is NULL):
            return False
    for qname in _attributeValue(c_element, c_attr).split():
        if qname.rpartition(':')[2] in _ID_TYPE_NAMES:
            return True
    return False


cdef bint _xmlSchemaUsesIdTypes(xmlDoc* c_doc) except -1:
    """Check if the schema document refers to one of the built-in types in _ID_TYPE_NAMES,
    from which all its types with ID semantics derive.

    Included or imported schema documents are out of reach, so assume that they do.
    """
    cdef tree.xmlAttr* c_attr
    cdef xmlNode* c_node = tree.xmlDocGetRootElement(c_doc)
    tree.BEGIN_FOR_EACH_ELEMENT_FROM(c_node, c_node, 1)
    if _tagMatches(c_node, <const_xmlChar*>"http://www.w3.org/2001/XMLSchema", NULL):
        if (tree.xmlStrEqual(c_node.name, <const_xmlChar*>"include") or
                tree.xmlStrEqual(c_node.name, <const_xmlChar*>"import") or
                tree.xmlStrEqual(c_node.name, <const_xmlChar*>"redefine") or
                tree.xmlStrEqual(c_node.name, <const_xmlChar*>"override")):
            return True
        c_attr = c_node.properties
        while c_attr is not NULL:
            if c_attr.ns is NULL and (
                    tree.xmlStrEqual(c_attr.name, <const_xmlChar*>"type") or
                    tree.xmlStrEqual(c_attr.name, <const_xmlChar*>"base") or
                    tree.xmlStrEqual(c_attr.name, <const_xmlChar*>"itemType") or
                    tree.xmlStrEqual(c_attr.name, <const_xmlChar*>"memberTypes")):
                if _refersToIdType(c_node, c_attr):
                    return True
            c_attr = c_attr.next
    tree.END_FOR_EACH_ELEMENT_FROM(c_node)
    return False


cdef void _freeIdRefList(void* c_ref_list, const_xmlChar* name) noexcept nogil:
    tree.xmlListDelete(<tree.xmlList*> c_ref_list)


cdef extern from *:
    """
    /* libxml2 marks the IDREF table of documents as deprecated, but has no functions for it. */
    #if defined(__GNUC__)
    #pragma GCC diagnostic push
    #pragma GCC diagnostic ignored "-Wdeprecated-declarations"
    #endif
    static CYTHON_INLINE void* __lxml_swap_doc_refs(xmlDoc *c_doc, void *c_refs) {
        void *c_old_refs = c_doc->refs;
        c_doc->refs = c_refs;
        return c_old_refs;
    }
    #if defined(__GNUC__)
    #pragma GCC diagnostic pop
    #endif
    """
    void* _swapDocRefs "__lxml_swap_doc_refs" (xmlDoc* c_doc, void* c_refs) noexcept nogil


cdef tree.xmlHashTable* _replaceIdRefTable(xmlDoc* c_doc, tree.xmlHashTable* c_refs) noexcept nogil:
    """Replace the IDREF table of the document and return the previous one.

    libxml2 adds the IDREF attributes of the validated document to its IDREF table on each
    validation and never removes them.  Only a RelaxNG or DTD validation reads the table, at
    its end, so let validations start with an empty table and discard it afterwards.
    """
    return <tree.xmlHashTable*> _swapDocRefs(c_doc, c_refs)


cdef void _freeIdRefTable(tree.xmlHashTable* c_refs) noexcept nogil:
    if c_refs is not NULL:
        tree.xmlHashFree(c_refs, <tree.xmlHashDeallocator> _freeIdRefList)


cdef void _markAttributesAsIds(xmlNode* c_node) noexcept nogil:
    """Set the type of all attributes of the element to ID until _restoreAttributeTypes().

    Validation adds the values of 'xs:ID' attributes to the ID table of the document, and
    rejects those that are already in it.  It does neither for attributes of this type.
    """
    cdef tree.xmlAttr* c_attr = c_node.properties
    while c_attr is not NULL:
        c_attr._private = <void*> (<size_t> c_attr.atype + 1)
        c_attr.atype = tree.XML_ATTRIBUTE_ID
        c_attr = c_attr.next


cdef void _restoreAttributeTypes(xmlNode* c_node) noexcept nogil:
    cdef tree.xmlAttr* c_attr = c_node.properties
    while c_attr is not NULL:
        if c_attr._private is not NULL:  # otherwise, the validation added it as a default
            c_attr.atype = <tree.xmlAttributeType> (<size_t> c_attr._private - 1)
            c_attr._private = NULL
        c_attr = c_attr.next


cdef class XMLSchema(_Validator):
    """XMLSchema(self, etree=None, file=None)
    Turn a document into an XML Schema validator.

    Either pass a schema as Element or ElementTree, or pass a file or
    filename through the ``file`` keyword argument.

    Passing the ``attribute_defaults`` boolean option will make the
    schema insert default/fixed attributes into validated documents.
    """
    cdef xmlschema.xmlSchema* _c_schema
    cdef _Document _doc
    cdef bint _has_default_attributes
    cdef bint _add_attribute_defaults
    cdef bint _uses_id_types

    def __cinit__(self):
        self._has_default_attributes = True # play it safe
        self._add_attribute_defaults = False
        self._uses_id_types = True  # play it safe

    def __init__(self, etree=None, *, file=None, bint attribute_defaults=False):
        if self._c_schema is not NULL:
            raise RuntimeError("Repeated call to XMLSchema.__init__()")

        cdef xmlschema.xmlSchemaParserCtxt* parser_ctxt
        cdef xmlDoc* c_doc
        cdef _ParserContext implied_context

        self._add_attribute_defaults = attribute_defaults
        _Validator.__init__(self)
        c_doc = NULL
        if etree is not None:
            doc = _documentOrRaise(etree)
            root_node = _rootNodeOrRaise(etree)
            doc.lock_read()
            try:
                c_doc = _copyDocRoot(doc._c_doc, root_node._c_node, doc)
            finally:
                doc.unlock_read()
            self._doc = _documentFactory(c_doc, doc._parser)
            parser_ctxt = xmlschema.xmlSchemaNewDocParserCtxt(c_doc)
        elif file is not None:
            file = _getFSPathOrObject(file)
            if _isString(file):
                filename = _encodeFilename(file)
                parser_ctxt = xmlschema.xmlSchemaNewParserCtxt(_cstr(filename))
            else:
                self._doc = _parseDocument(file, None, None)
                parser_ctxt = xmlschema.xmlSchemaNewDocParserCtxt(self._doc._c_doc)
        else:
            raise XMLSchemaParseError, "No tree or file given"

        if parser_ctxt is NULL:
            raise MemoryError()

        # Need a cast here because older libxml2 releases do not use 'const' in the functype.
        xmlschema.xmlSchemaSetParserStructuredErrors(
            parser_ctxt, <xmlerror.xmlStructuredErrorFunc> _receiveError, <void*>self._error_log)

        try:
            # calling xmlSchemaParse on a schema with imports or
            # includes will cause libxml2 to create an internal
            # context for parsing, so push an implied context to route
            # resolve requests to the document's parser (the default parser
            # for a file name), which also decides about network access.
            __GLOBAL_PARSER_CONTEXT.pushImpliedContextFromParser(
                self._doc._parser if self._doc is not None
                else __GLOBAL_PARSER_CONTEXT.getDefaultParser())

            with nogil:
                old_resource_loader = _register_xmlschema_resource_loader(parser_ctxt)
                self._c_schema = xmlschema.xmlSchemaParse(parser_ctxt)
                _reset_resource_loader(old_resource_loader)

            implied_context = __GLOBAL_PARSER_CONTEXT.popImpliedContext()

        finally:
            xmlschema.xmlSchemaFreeParserCtxt(parser_ctxt)

        # Raise the exception of a failed resolver here, not in the next run of the parser.
        implied_context._raise_if_stored()

        if self._c_schema is NULL:
            raise XMLSchemaParseError(
                self._error_log._buildExceptionMessage(
                    "Document is not valid XML Schema"),
                self._error_log)

        if self._doc is not None:
            self._has_default_attributes = _check_for_default_attributes(self._doc)
            self._uses_id_types = _xmlSchemaUsesIdTypes(self._doc._c_doc)
        self._add_attribute_defaults = attribute_defaults and self._has_default_attributes

    def __dealloc__(self):
        xmlschema.xmlSchemaFree(self._c_schema)

    def __call__(self, etree):
        """__call__(self, etree)

        Validate doc using XML Schema.

        Returns true if document is valid, false if not.
        """
        cdef xmlschema.xmlSchemaValidCtxt* valid_ctxt
        cdef _Document doc
        cdef _Element root_node
        cdef xmlDoc* c_doc
        cdef xmlNode* c_node
        cdef bint in_place
        cdef list errors = []
        cdef _LogEntry entry
        cdef tree.xmlHashTable* c_refs = NULL
        cdef int ret
        cdef bint add_attribute_defaults = self._add_attribute_defaults
        cdef bint uses_id_types = self._uses_id_types
        # Adding the default attributes modifies the document, and so does adding the attributes
        # of the types with ID semantics to its ID and IDREF tables.
        cdef bint write_locked = add_attribute_defaults or uses_id_types

        assert self._c_schema is not NULL, "Schema instance not initialised"
        doc = _documentOrRaise(etree)
        root_node = _rootNodeOrRaise(etree)
        c_node = root_node._c_node

        valid_ctxt = xmlschema.xmlSchemaNewValidCtxt(self._c_schema)
        if valid_ctxt is NULL:
            raise MemoryError()

        if write_locked:
            try:
                doc.lock_write()
            except BaseException:
                xmlschema.xmlSchemaFreeValidCtxt(valid_ctxt)
                raise
        else:
            doc.lock_read()
        try:
            if add_attribute_defaults:
                xmlschema.xmlSchemaSetValidOptions(
                    valid_ctxt, xmlschema.XML_SCHEMA_VAL_VC_I_CREATE)

            self._error_log.clear()
            # A sub-element is validated in its place, as the root of the validation, unless XPath
            # or XSLT call this while it is in their fake root document (under the write lock).
            in_place = (tree.xmlDocGetRootElement(doc._c_doc) is not c_node
                        and not _isInFakeRootDoc(doc._c_doc, c_node))
            # Need casts here because older libxml2 releases do not use 'const' in the functype.
            if in_place:
                # Change the paths of the errors to those in the validated tree before Python
                # code or other threads can see them.
                xmlschema.xmlSchemaSetValidStructuredErrors(
                    valid_ctxt, <xmlerror.xmlStructuredErrorFunc> _collectError, <void*>errors)
            else:
                xmlschema.xmlSchemaSetValidStructuredErrors(
                    valid_ctxt, <xmlerror.xmlStructuredErrorFunc> _receiveError, <void*>self._error_log)

            # Validation can add attributes and IDs, which use the names dict.
            names_dict = doc.lock_dict_owned()
            try:
                c_doc = doc._c_doc if in_place else _fakeRootDoc(doc, c_node)
                if uses_id_types:
                    c_refs = _replaceIdRefTable(doc._c_doc, NULL)
                with nogil:
                    if in_place:
                        if uses_id_types:
                            # Elements outside of the validated tree may have the ID of its root.
                            _markAttributesAsIds(c_node)
                        ret = xmlschema.xmlSchemaValidateOneElement(valid_ctxt, c_node)
                        if uses_id_types:
                            _restoreAttributeTypes(c_node)
                    else:
                        ret = xmlschema.xmlSchemaValidateDoc(valid_ctxt, c_doc)
                if uses_id_types:
                    _freeIdRefTable(_replaceIdRefTable(doc._c_doc, c_refs))
                _destroyFakeDoc(doc._c_doc, c_doc)
            finally:
                _unlockDictOwned(names_dict)
            if in_place:
                _rebaseTreeLogPaths(errors, c_node)
        finally:
            if write_locked:
                doc.unlock_write()
            else:
                doc.unlock_read()
            xmlschema.xmlSchemaFreeValidCtxt(valid_ctxt)

        for entry in errors:
            _forwardEntry(self._error_log, entry)

        if ret == -1:
            raise XMLSchemaValidateError(
                "Internal error in XML Schema validation.",
                self._error_log)
        if ret == 0:
            return True
        else:
            return False

    cdef _ParserSchemaValidationContext _newSaxValidator(
            self, bint add_default_attributes):
        cdef _ParserSchemaValidationContext context
        context = _ParserSchemaValidationContext.__new__(_ParserSchemaValidationContext)
        context._schema = self
        context._add_default_attributes = (self._has_default_attributes and (
            add_default_attributes or self._add_attribute_defaults))
        return context


cdef xmlparser.xmlExternalEntityLoader _register_xmlschema_resource_loader(xmlschema.xmlSchemaParserCtxt *schema_ctxt) noexcept nogil:
    if tree.LIBXML_VERSION < 21400:
        return _register_resource_loader()
    # libxml2 2.14 has per-context document loaders.
    xmlschema.xmlSchemaSetResourceLoader(schema_ctxt, <xmlparser.xmlResourceLoader> _local_resource_loader, NULL)
    return NULL


@cython.final
@cython.internal
cdef class _ParserSchemaValidationContext:
    cdef XMLSchema _schema
    cdef xmlschema.xmlSchemaValidCtxt* _valid_ctxt
    cdef xmlschema.xmlSchemaSAXPlugStruct* _sax_plug
    cdef bint _add_default_attributes
    def __cinit__(self):
        self._valid_ctxt = NULL
        self._sax_plug = NULL
        self._add_default_attributes = False

    def __dealloc__(self):
        self.disconnect()
        if self._valid_ctxt:
            xmlschema.xmlSchemaFreeValidCtxt(self._valid_ctxt)

    cdef _ParserSchemaValidationContext copy(self):
        assert self._schema is not None, "_ParserSchemaValidationContext not initialised"
        return self._schema._newSaxValidator(
            self._add_default_attributes)

    cdef void inject_default_attributes(self, xmlDoc* c_doc) noexcept:
        # we currently need to insert default attributes manually
        # after parsing, as libxml2 does not support this at parse
        # time
        if self._add_default_attributes:
            with nogil:
                xmlschema.xmlSchemaValidateDoc(self._valid_ctxt, c_doc)

    cdef int connect(self, xmlparser.xmlParserCtxt* c_ctxt, _BaseErrorLog error_log) except -1:
        if self._valid_ctxt is NULL:
            self._valid_ctxt = xmlschema.xmlSchemaNewValidCtxt(
                self._schema._c_schema)
            if self._valid_ctxt is NULL:
                raise MemoryError()
            if self._add_default_attributes:
                xmlschema.xmlSchemaSetValidOptions(
                    self._valid_ctxt, xmlschema.XML_SCHEMA_VAL_VC_I_CREATE)
        if error_log is not None:
            # Need a cast here because older libxml2 releases do not use 'const' in the functype.
            xmlschema.xmlSchemaSetValidStructuredErrors(
                self._valid_ctxt, <xmlerror.xmlStructuredErrorFunc> _receiveError, <void*>error_log)
        self._sax_plug = xmlschema.xmlSchemaSAXPlug(
            self._valid_ctxt, &c_ctxt.sax, &c_ctxt.userData)

    cdef void disconnect(self) noexcept:
        if self._sax_plug is not NULL:
            xmlschema.xmlSchemaSAXUnplug(self._sax_plug)
            self._sax_plug = NULL
        if self._valid_ctxt is not NULL:
            xmlschema.xmlSchemaSetValidStructuredErrors(
                self._valid_ctxt, NULL, NULL)

    cdef bint isvalid(self) noexcept:
        if self._valid_ctxt is NULL:
            return 1 # valid
        return xmlschema.xmlSchemaIsValid(self._valid_ctxt)
