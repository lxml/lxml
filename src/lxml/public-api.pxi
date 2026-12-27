# Public C API for lxml.etree

cdef public api _Element deepcopyNodeToDocument(_Document doc, xmlNode* c_root):
    "Recursively copy the element into the document. doc is not modified."
    cdef xmlNode* c_node
    names_dict = doc.lock_dict_owned()
    try:
        c_node = _copyNodeToDoc(c_root, doc._c_doc)
    finally:
        _unlockDictOwned(names_dict)
    return _elementFactory(doc, c_node)

cdef public api _ElementTree elementTreeFactory(_Element context_node):
    _assertValidNode(context_node)
    return newElementTree(context_node, _ElementTree)

cdef public api _ElementTree newElementTree(_Element context_node,
                                            object subclass):
    if <void*>context_node is NULL or context_node is None:
        raise TypeError
    _assertValidNode(context_node)
    return _newElementTree(context_node._doc, context_node, subclass)

cdef public api _ElementTree adoptExternalDocument(xmlDoc* c_doc, parser, bint is_owned):
    if c_doc is NULL:
        raise TypeError
    doc = _adoptForeignDoc(c_doc, parser, is_owned)
    return _elementTreeFactory(doc, None)

cdef public api _Element elementFactory(_Document doc, xmlNode* c_node):
    if c_node is NULL or doc is None:
        raise TypeError
    return _elementFactory(doc, c_node)

cdef public api _Element makeElement(tag, _Document doc, parser,
                                     text, tail, attrib, nsmap):
    return _makeElement(tag, NULL, doc, parser, text, tail, attrib, nsmap)

cdef public api _Element makeSubElement(_Element parent, tag, text, tail,
                                        attrib, nsmap):
    _assertValidNode(parent)
    return _makeSubElement(parent, tag, text, tail, attrib, nsmap)

cdef public api void setElementClassLookupFunction(
    _element_class_lookup_function function, state):
    _setElementClassLookupFunction(function, state)

cdef public api object lookupDefaultElementClass(state, doc, xmlNode* c_node):
    return _lookupDefaultElementClasses(state, doc, c_node)

cdef public api object lookupNamespaceElementClass(state, doc, xmlNode* c_node):
    return _find_nselement_class(state, doc, c_node)

cdef public api object callLookupFallback(FallbackElementClassLookup lookup,
                                          _Document doc, xmlNode* c_node):
    return _callLookupFallback(lookup, doc, c_node)

cdef public api int tagMatches(xmlNode* c_node, const_xmlChar* c_href, const_xmlChar* c_name) noexcept:
    if c_node is NULL:
        return -1
    return _tagMatches(c_node, c_href, c_name)

cdef public api _Document documentOrRaise(object input):
    return _documentOrRaise(input)

cdef public api _Element rootNodeOrRaise(object input):
    return _rootNodeOrRaise(input)

cdef public api bint hasText(xmlNode* c_node) noexcept:
    return _hasText(c_node)

cdef public api bint hasTail(xmlNode* c_node) noexcept:
    return _hasTail(c_node)

cdef public api unicode textOf(xmlNode* c_node):
    if c_node is NULL:
        return None
    return _collectText(c_node.children)

cdef public api unicode tailOf(xmlNode* c_node):
    if c_node is NULL:
        return None
    return _collectText(c_node.next)

cdef public api int setNodeText(xmlNode* c_node, text) except -1:
    if c_node is NULL:
        raise ValueError
    return _setNodeText(c_node, text)

cdef public api int setTailText(xmlNode* c_node, text) except -1:
    if c_node is NULL:
        raise ValueError
    return _setTailText(c_node, text)

cdef public api unicode attributeValue(xmlNode* c_element, xmlAttr* c_attrib_node):
    return _attributeValue(c_element, c_attrib_node)

cdef public api unicode attributeValueFromNsName(xmlNode* c_element,
                                                const_xmlChar* ns, const_xmlChar* name):
    return _attributeValueFromNsName(c_element, ns, name)

cdef public api object getAttributeValue(_Element element, key, default):
    _assertValidNode(element)
    return _getAttributeValue(element, key, default)

cdef public api object iterattributes(_Element element, int keysvalues):
    _assertValidNode(element)
    return _attributeIteratorFactory(element, keysvalues)

cdef public api list collectAttributes(xmlNode* c_element, int keysvalues):
    return _collectAttributes(c_element, keysvalues)

cdef public api int setAttributeValue(_Element element, key, value) except -1:
    _assertValidNode(element)
    return _setAttributeValue(element, key, value)

cdef public api int delAttribute(_Element element, key) except -1:
    _assertValidNode(element)
    return _delAttribute(element, key)

cdef public api int delAttributeFromNsName(tree.xmlNode* c_element,
                                           const_xmlChar* c_href, const_xmlChar* c_name) noexcept:
    return _delAttributeFromNsName(c_element, c_href, c_name)

cdef public api bint hasChild(xmlNode* c_node) noexcept:
    return _hasChild(c_node)

cdef public api xmlNode* findChild(xmlNode* c_node, Py_ssize_t index) noexcept:
    return _findChild(c_node, index)

cdef public api xmlNode* findChildForwards(xmlNode* c_node, Py_ssize_t index) noexcept:
    return _findChildForwards(c_node, index)

cdef public api xmlNode* findChildBackwards(xmlNode* c_node, Py_ssize_t index) noexcept:
    return _findChildBackwards(c_node, index)

cdef public api xmlNode* nextElement(xmlNode* c_node) noexcept:
    return _nextElement(c_node)

cdef public api xmlNode* previousElement(xmlNode* c_node) noexcept:
    return _previousElement(c_node)

cdef public api void appendChild(_Element parent, _Element child):
    # deprecated, use appendChildToElement() instead!
    _appendChild(parent, child)

cdef public api int appendChildToElement(_Element parent, _Element child) except -1:
    return _appendChild(parent, child)

cdef public api unicode pyunicode(const_xmlChar* s):
    if s is NULL:
        raise TypeError
    return funicode(s)

cdef public api bytes utf8(object s):
    return _utf8(s)

cdef public api tuple getNsTag(object tag):
    return _getNsTag(tag)

cdef public api tuple getNsTagWithEmptyNs(object tag):
    return _getNsTagWithEmptyNs(tag)

cdef public api unicode namespacedName(xmlNode* c_node):
    return _namespacedName(c_node)

cdef public api unicode namespacedNameFromNsName(const_xmlChar* href, const_xmlChar* name):
    return _namespacedNameFromNsName(href, name)

cdef public api void iteratorStoreNext(_ElementIterator iterator, _Element node):
    # deprecated!
    iterator._storeNext(node)

cdef public api void initTagMatch(_ElementTagMatcher matcher, tag):
    # deprecated!
    matcher._initTagMatch(tag)

cdef public api tree.xmlNs* findOrBuildNodeNsPrefix(
        _Document doc, xmlNode* c_node, const_xmlChar* href, const_xmlChar* prefix) except NULL:
    if doc is None:
        raise TypeError
    return doc._findOrBuildNodeNs(c_node, href, prefix, 0)


# Document locking

cdef public api void lock_read(_Document doc) noexcept:
    doc.lock_read()

cdef public api void unlock_read(_Document doc) noexcept:
    doc.unlock_read()

cdef public api void lock_write(_Document doc) noexcept:
    doc.lock_write()

cdef public api void unlock_write(_Document doc) noexcept:
    doc.unlock_write()

cdef public api void lock_write2(_Document doc1, _Document doc2) noexcept:
    doc1.lock_write_with(doc2)

cdef public api void unlock_write2(_Document doc1, _Document doc2) noexcept:
    doc1.unlock_write_with(doc2)

cdef public api object lock_write_many(_Document doc, object other_docs):
    """Lock 'doc' and 'other_docs' (a document, a list of documents, or None) for writing,
    in the same order as lock_write2(), e.g. to copy parts of them into 'doc'.
    Pass the result to unlock_write_many().
    """
    cdef _Document other_doc
    cdef RWLock lock
    cdef list locks = None
    if other_docs is None:
        doc.lock_write()
        return None
    if isinstance(other_docs, _Document):
        lock = (<_Document>other_docs)._lock
        if lock is doc._lock:
            doc.lock_write()
            return None
        doc._lock.lock_write_with(lock)
        return lock
    for other_doc in <list>other_docs:
        if other_doc is None:
            continue
        lock = other_doc._lock
        if lock is doc._lock:
            continue
        if locks is None:
            locks = [lock]
        elif lock not in locks:
            locks.append(lock)
    if locks is None:
        doc.lock_write()
        return None
    if len(locks) == 1:
        lock = <RWLock>locks[0]
        doc._lock.lock_write_with(lock)
        return lock
    locks.append(doc._lock)
    # The order of RWLock.lock_write_with(): the lock at the higher address first.
    locks.sort(key=lambda lock: <size_t><void*>lock, reverse=True)
    for lock in locks:
        lock.lock_write()
    return locks

cdef public api int unlock_write_many(_Document doc, object locked) except -1:
    cdef RWLock lock
    if locked is None:
        doc.unlock_write()
    elif isinstance(locked, RWLock):
        doc._lock.unlock_write_with(<RWLock>locked)
    else:
        for lock in <list>locked:
            lock.unlock_write()
    return 0

# The names dict of a document is not guaranteed to be uniquely local to that document.
# It is currently shared by all documents created by a parser and by parsing,
# although the exact details may change in future releases.
# To guard against concurrent dict modifications, lock the dict around libxml2 calls that
# look up or add names in the dict of a document, e.g. xmlDictExists() or xmlSetNsProp().

cdef public api void* lock_dict(_Document doc) noexcept:
    return doc.lock_dict()

cdef public api void unlock_dict(void* names_dict) noexcept:
    _unlockDict(<python.PyObject*> names_dict)
