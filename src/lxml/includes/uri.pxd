cdef extern from "libxml/uri.h" nogil:
    ctypedef struct xmlURI

    cdef xmlURI* xmlParseURI(char* str)
    cdef void xmlFreeURI(xmlURI* uri)
    cdef unsigned char* xmlURIEscapeStr(const unsigned char* str, const unsigned char* list)
