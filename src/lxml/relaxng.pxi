# support for RelaxNG validation
from lxml.includes cimport relaxng

cdef object _rnc2rng
try:
    import rnc2rng as _rnc2rng
except ImportError:
    _rnc2rng = None


cdef int _require_rnc2rng() except -1:
    if _rnc2rng is None:
        raise RelaxNGParseError(
            'compact syntax not supported (please install rnc2rng)')
    return 0


class RelaxNGError(LxmlError):
    """Base class for RelaxNG errors.
    """

class RelaxNGParseError(RelaxNGError):
    """Error while parsing an XML document as RelaxNG.
    """

class RelaxNGValidateError(RelaxNGError):
    """Error while validating an XML document with a RelaxNG schema.
    """


cdef bint _relaxNGUsesIdTypes(xmlDoc* c_doc) noexcept:
    """Check if the schema document uses the data types ID, IDREF, IDREFS, ENTITY or ENTITIES.
    Validation adds the attributes that hold them to the ID and IDREF tables of the document.

    Included or referenced schema documents are out of reach, so assume that they use them.
    """
    cdef xmlChar* c_type
    cdef bint is_id_type
    cdef const_xmlChar* c_href = <const_xmlChar*>"http://relaxng.org/ns/structure/1.0"
    cdef xmlNode* c_node = tree.xmlDocGetRootElement(c_doc)
    tree.BEGIN_FOR_EACH_ELEMENT_FROM(c_node, c_node, 1)
    if _tagMatches(c_node, c_href, <const_xmlChar*>"data"):
        c_type = tree.xmlGetProp(c_node, <const_xmlChar*>"type")
        if c_type is not NULL:
            # The names of the other data types contain neither "ID" nor "ENTIT".
            is_id_type = (cstring_h.strstr(<const_char*>c_type, "ID") is not NULL or
                          cstring_h.strstr(<const_char*>c_type, "ENTIT") is not NULL)
            tree.xmlFree(c_type)
            if is_id_type:
                return True
    elif (_tagMatches(c_node, c_href, <const_xmlChar*>"include") or
            _tagMatches(c_node, c_href, <const_xmlChar*>"externalRef")):
        return True
    tree.END_FOR_EACH_ELEMENT_FROM(c_node)
    return False


################################################################################
# RelaxNG

cdef class RelaxNG(_Validator):
    """RelaxNG(self, etree=None, file=None)
    Turn a document into a Relax NG validator.

    Either pass a schema as Element or ElementTree, or pass a file or
    filename through the ``file`` keyword argument.
    """
    cdef relaxng.xmlRelaxNG* _c_schema
    cdef bint _uses_id_types

    def __cinit__(self):
        self._uses_id_types = True  # play it safe

    def __init__(self, etree=None, *, file=None):
        if self._c_schema is not NULL:
            raise RuntimeError("Repeated call to RelaxNG.__init__()")

        cdef _Document doc
        cdef _Element root_node
        cdef xmlDoc* fake_c_doc = NULL
        cdef relaxng.xmlRelaxNGParserCtxt* parser_ctxt = NULL
        cdef bint write_locked = False
        cdef _ParserContext implied_context
        _Validator.__init__(self)
        if etree is not None:
            doc = _documentOrRaise(etree)
            root_node = _rootNodeOrRaise(etree)
            write_locked = doc.lock_fakedoc(root_node._c_node)
            try:
                fake_c_doc = _fakeRootDoc(doc, root_node._c_node)
            except:
                doc.unlock_fakedoc(write_locked)
                raise
            self._uses_id_types = _relaxNGUsesIdTypes(fake_c_doc)
            # libxml2 parses a copy of the document, so the resolvers that it calls
            # while parsing do not run under the document lock.
            parser_ctxt = relaxng.xmlRelaxNGNewDocParserCtxt(fake_c_doc)
            _destroyFakeDoc(doc._c_doc, fake_c_doc)
            doc.unlock_fakedoc(write_locked)
        elif file is not None:
            if isinstance(file, str):
                if file[-4:].lower() == '.rnc':
                    _require_rnc2rng()
                    rng_data_utf8 = _utf8(_rnc2rng.dumps(_rnc2rng.load(file)))
                    doc = _parseMemoryDocument(rng_data_utf8, parser=None, url=file)
                    self._uses_id_types = _relaxNGUsesIdTypes(doc._c_doc)
                    parser_ctxt = relaxng.xmlRelaxNGNewDocParserCtxt(doc._c_doc)
                else:
                    doc = None
                    filename = _encodeFilename(file)
                    with self._error_log, lxml_document_loader:
                        parser_ctxt = relaxng.xmlRelaxNGNewParserCtxt(_cstr(filename))
            elif (_getFilenameForFile(file) or '')[-4:].lower() == '.rnc':
                _require_rnc2rng()
                rng_data_utf8 = _utf8(_rnc2rng.dumps(_rnc2rng.load(file)))
                doc = _parseMemoryDocument(
                    rng_data_utf8, parser=None, url=_getFilenameForFile(file))
                self._uses_id_types = _relaxNGUsesIdTypes(doc._c_doc)
                parser_ctxt = relaxng.xmlRelaxNGNewDocParserCtxt(doc._c_doc)
            else:
                doc = _parseDocument(file, parser=None, base_url=None)
                self._uses_id_types = _relaxNGUsesIdTypes(doc._c_doc)
                parser_ctxt = relaxng.xmlRelaxNGNewDocParserCtxt(doc._c_doc)
        else:
            raise RelaxNGParseError, "No tree or file given"

        if parser_ctxt is NULL:
            raise RelaxNGParseError(
                self._error_log._buildExceptionMessage(
                    "Document is not parsable as Relax NG"),
                self._error_log)

        try:
            # libxml2 parses included and referenced schemas (and a schema file name) with
            # parser contexts of its own, so push an implied context to route their resolve
            # requests to the document's parser (the default parser for a file name), which
            # also decides about network access.
            __GLOBAL_PARSER_CONTEXT.pushImpliedContextFromParser(
                doc._parser if doc is not None else __GLOBAL_PARSER_CONTEXT.getDefaultParser())

            # Need a cast here because older libxml2 releases do not use 'const' in the functype.
            relaxng.xmlRelaxNGSetParserStructuredErrors(
                parser_ctxt, <xmlerror.xmlStructuredErrorFunc> _receiveError, <void*>self._error_log)
            _connectGenericErrorLog(self._error_log, xmlerror.XML_FROM_RELAXNGP)
            with nogil:
                # free the GIL as libxml2 reads the included schemas here (e.g. over HTTP)
                old_resource_loader = _register_relaxng_resource_loader(parser_ctxt)
                self._c_schema = relaxng.xmlRelaxNGParse(parser_ctxt)
                _reset_resource_loader(old_resource_loader)
            _connectGenericErrorLog(None)

            implied_context = __GLOBAL_PARSER_CONTEXT.popImpliedContext()
        finally:
            relaxng.xmlRelaxNGFreeParserCtxt(parser_ctxt)

        # Raise the exception of a failed resolver here, not in the next run of the parser.
        implied_context._raise_if_stored()

        if self._c_schema is NULL:
            raise RelaxNGParseError(
                self._error_log._buildExceptionMessage(
                    "Document is not valid Relax NG"),
                self._error_log)

    def __dealloc__(self):
        relaxng.xmlRelaxNGFree(self._c_schema)

    def __call__(self, etree):
        """__call__(self, etree)

        Validate doc using Relax NG.

        Returns true if document is valid, false if not."""
        cdef _Document doc
        cdef _Element root_node
        cdef xmlDoc* c_doc
        cdef relaxng.xmlRelaxNGValidCtxt* valid_ctxt
        cdef tree.xmlHashTable* c_refs = NULL
        cdef int ret

        assert self._c_schema is not NULL, "RelaxNG instance not initialised"
        doc = _documentOrRaise(etree)
        root_node = _rootNodeOrRaise(etree)

        valid_ctxt = relaxng.xmlRelaxNGNewValidCtxt(self._c_schema)
        if valid_ctxt is NULL:
            raise MemoryError()

        cdef bint uses_id_types = self._uses_id_types
        cdef bint write_locked = uses_id_types
        if uses_id_types:
            # Validation adds attributes to the ID and IDREF tables of the document.
            doc.lock_write()
        else:
            write_locked = doc.lock_fakedoc(root_node._c_node)
        try:
            self._error_log.clear()
            # Need a cast here because older libxml2 releases do not use 'const' in the functype.
            relaxng.xmlRelaxNGSetValidStructuredErrors(
                valid_ctxt, <xmlerror.xmlStructuredErrorFunc> _receiveError, <void*>self._error_log)
            _connectGenericErrorLog(self._error_log, xmlerror.XML_FROM_RELAXNGV)
            # Validation can add IDs, which libxml2 < 2.13 adds to the names dict.
            names_dict = doc.lock_dict_owned()
            try:
                c_doc = _fakeRootDoc(doc, root_node._c_node)
                if uses_id_types:
                    c_refs = _replaceIdRefTable(doc._c_doc, NULL)
                with nogil:
                    ret = relaxng.xmlRelaxNGValidateDoc(valid_ctxt, c_doc)
                if uses_id_types:
                    _freeIdRefTable(_replaceIdRefTable(doc._c_doc, c_refs))
                _destroyFakeDoc(doc._c_doc, c_doc)
            finally:
                _unlockDictOwned(names_dict)
        finally:
            doc.unlock_fakedoc(write_locked)
            _connectGenericErrorLog(None)
            relaxng.xmlRelaxNGFreeValidCtxt(valid_ctxt)

        if ret == -1:
            raise RelaxNGValidateError(
                "Internal error in Relax NG validation",
                self._error_log)
        if ret == 0:
            return True
        else:
            return False

    @classmethod
    def from_rnc_string(cls, src, base_url=None):
        """Parse a RelaxNG schema in compact syntax from a text string

        Requires the rnc2rng package to be installed.

        Passing the source URL or file path of the source as 'base_url'
        will enable resolving resource references relative to the source.
        """
        _require_rnc2rng()
        rng_str = utf8(_rnc2rng.dumps(_rnc2rng.loads(src)))
        return cls(_parseMemoryDocument(rng_str, parser=None, url=base_url))


cdef xmlparser.xmlExternalEntityLoader _register_relaxng_resource_loader(relaxng.xmlRelaxNGParserCtxt *rng_ctxt) noexcept nogil:
    if tree.LIBXML_VERSION < 21400:
        return _register_resource_loader()
    # libxml2 2.14 has per-context document loaders.
    relaxng.xmlRelaxNGSetResourceLoader(rng_ctxt, <xmlparser.xmlResourceLoader> _local_resource_loader, NULL)
    return NULL
