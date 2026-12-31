import pytest
from lxml import etree

from trees import ALL_TREES

# The whole module needs lxml, so --lib=et deselects it.
pytestmark = pytest.mark.lxml_only

STYLESHEET = """\
<xsl:stylesheet version="1.0"
   xmlns:l="test"
   xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
  <l:data>TEST</l:data>
  <xsl:template match="/">
    <l:result>
      <xsl:for-each select="*/*">
        <l:test><xsl:copy-of select="document('')//l:data/text()"/></l:test>
      </xsl:for-each>
    </l:result>
  </xsl:template>
</xsl:stylesheet>
"""


@ALL_TREES
def test_xslt_document(benchmark, root):
    def run():
        transform = etree.XSLT(etree.XML(STYLESHEET))
        transform(root)
    benchmark(run)
