<?xml version="1.0" encoding="utf-8"?>
<!--
  Periodic: a Define-XML 2.1 / ARM 1.0 stylesheet that shows a study as a periodic table.
  Part of DefineYAML (MIT, see LICENSE). Written from scratch, not a fork of define2-1.xsl.

  XSLT 1.0, no extensions, no xsl:import, nothing fetched: the HTML is one offline file.
  Everything is readable without JavaScript; the script only adds search, filters, previews
  and the theme switch. Text shown is the first TranslatedText, as in the CDISC stylesheet.
-->
<xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform"
  xmlns:odm="http://www.cdisc.org/ns/odm/v1.3" xmlns:def="http://www.cdisc.org/ns/def/v2.1"
  xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:arm="http://www.cdisc.org/ns/arm/v1.0"
  exclude-result-prefixes="odm def xlink arm">
  <xsl:output method="html" indent="no" encoding="utf-8" doctype-system="about:legacy-compat"/>

  <!-- Codelist terms listed next to a variable before "+n more". -->
  <xsl:param name="termsInline" select="5"/>

  <xsl:key name="ig" match="odm:ItemGroupDef" use="@OID"/>
  <xsl:key name="igName" match="odm:ItemGroupDef" use="@Name"/>
  <xsl:key name="igClass" match="odm:ItemGroupDef" use="concat('c:', def:Class/@Name)"/>
  <xsl:key name="it" match="odm:ItemDef" use="@OID"/>
  <xsl:key name="itByVl" match="odm:ItemDef" use="def:ValueListRef/@ValueListOID"/>
  <xsl:key name="itByCl" match="odm:ItemDef" use="odm:CodeListRef/@CodeListOID"/>
  <xsl:key name="ref" match="odm:ItemRef" use="@ItemOID"/>
  <xsl:key name="refByMt" match="odm:ItemRef" use="@MethodOID"/>
  <xsl:key name="vl" match="def:ValueListDef" use="@OID"/>
  <xsl:key name="wc" match="def:WhereClauseDef" use="@OID"/>
  <xsl:key name="cl" match="odm:CodeList" use="@OID"/>
  <xsl:key name="mt" match="odm:MethodDef" use="@OID"/>
  <xsl:key name="cm" match="def:CommentDef" use="@OID"/>
  <xsl:key name="cmUse" match="*[@def:CommentOID]" use="@def:CommentOID"/>
  <xsl:key name="std" match="def:Standard" use="@OID"/>
  <xsl:key name="leaf" match="def:leaf" use="@ID"/>

  <xsl:variable name="study" select="/odm:ODM/odm:Study[1]"/>
  <xsl:variable name="mdv" select="$study/odm:MetaDataVersion[1]"/>
  <xsl:variable name="igs" select="$mdv/odm:ItemGroupDef"/>
  <xsl:variable name="cls" select="$mdv/odm:CodeList"/>
  <xsl:variable name="mts" select="$mdv/odm:MethodDef"/>
  <xsl:variable name="cms" select="$mdv/def:CommentDef"/>
  <xsl:variable name="rds" select="$mdv/arm:AnalysisResultDisplays/arm:ResultDisplay"/>
  <xsl:variable name="docs" select="$mdv/def:leaf"/>

  <!-- ============================== page ============================== -->

  <xsl:template match="/">
    <html lang="en">
      <head>
        <meta name="viewport" content="width=device-width, initial-scale=1"/>
        <title>
          <xsl:value-of select="$study/odm:GlobalVariables/odm:StudyName"/>
          <xsl:text> - define.xml</xsl:text>
        </title>
        <style><xsl:call-template name="css"/></style>
        <script><xsl:text>document.documentElement.className="js";try{var t=localStorage.getItem("define-theme");if(t)document.documentElement.setAttribute("data-theme",t)}catch(e){}</xsl:text></script>
      </head>
      <body>
        <a class="skip" href="#main">Skip to content</a>
        <xsl:call-template name="rail"/>
        <main id="main">
          <xsl:call-template name="hero"/>
          <div class="page">
            <xsl:if test="$igs"><xsl:call-template name="index"/></xsl:if>
            <xsl:if test="$rds"><xsl:call-template name="analyses"/></xsl:if>
            <xsl:apply-templates select="$igs"/>
            <xsl:if test="$cls"><xsl:call-template name="codelists"/></xsl:if>
            <xsl:if test="$mts"><xsl:call-template name="methods"/></xsl:if>
            <xsl:if test="$cms"><xsl:call-template name="comments"/></xsl:if>
            <xsl:call-template name="about"/>
          </div>
        </main>
        <dialog id="find" aria-label="Search this document">
          <input id="find-q" type="search" autocomplete="off" spellcheck="false"
            placeholder="Variable, dataset, codelist, method" aria-label="Search"/>
          <p id="find-n" role="status"></p>
          <div id="find-r"></div>
        </dialog>
        <div id="peek" role="tooltip" hidden="hidden"></div>
        <script><xsl:call-template name="js"/></script>
      </body>
    </html>
  </xsl:template>

  <xsl:template name="rail">
    <nav id="rail" aria-label="Contents">
      <div class="rail-top">
        <a class="brand" href="#main"><xsl:value-of select="$study/odm:GlobalVariables/odm:StudyName"/></a>
        <button type="button" id="menu" class="needs-js" aria-expanded="false" aria-controls="rail-body">Contents</button>
      </div>
      <button type="button" id="open-find" class="needs-js">Search <kbd>/</kbd></button>
      <div id="rail-body">
        <xsl:if test="$rds">
          <h2><a href="#analyses">Analysis results</a></h2>
          <ul>
            <xsl:for-each select="$rds">
              <li><a href="#rd-{@OID}"><span><xsl:value-of select="@Name"/></span></a></li>
            </xsl:for-each>
          </ul>
        </xsl:if>
        <xsl:if test="$igs">
          <h2><a href="#datasets">Datasets</a></h2>
          <ul>
            <xsl:for-each select="$igs">
              <li>
                <a href="#ds-{@OID}">
                  <i><xsl:attribute name="class"><xsl:call-template name="hue"/></xsl:attribute></i>
                  <b><xsl:value-of select="@Name"/></b>
                  <span><xsl:apply-templates select="odm:Description" mode="line"/></span>
                </a>
              </li>
            </xsl:for-each>
          </ul>
        </xsl:if>
        <h2>Reference</h2>
        <ul>
          <xsl:if test="$cls"><li><a href="#codelists"><span>Codelists</span><em><xsl:value-of select="count($cls)"/></em></a></li></xsl:if>
          <xsl:if test="$mts"><li><a href="#methods"><span>Methods</span><em><xsl:value-of select="count($mts)"/></em></a></li></xsl:if>
          <xsl:if test="$cms"><li><a href="#comments"><span>Comments</span><em><xsl:value-of select="count($cms)"/></em></a></li></xsl:if>
          <li><a href="#about"><span>Standards and file</span></a></li>
        </ul>
        <xsl:if test="$docs">
          <h2>Documents</h2>
          <ul>
            <xsl:for-each select="$docs">
              <li>
                <xsl:call-template name="ext">
                  <xsl:with-param name="href" select="@xlink:href"/>
                  <xsl:with-param name="text" select="def:title"/>
                </xsl:call-template>
              </li>
            </xsl:for-each>
          </ul>
        </xsl:if>
        <button type="button" id="theme" class="needs-js">Switch theme</button>
      </div>
    </nav>
  </xsl:template>

  <xsl:template name="hero">
    <header class="hero">
      <h1><xsl:value-of select="$study/odm:GlobalVariables/odm:StudyName"/></h1>
      <p class="lede"><xsl:value-of select="$study/odm:GlobalVariables/odm:StudyDescription"/></p>
      <p class="meta">
        <xsl:text>Protocol </xsl:text>
        <b><xsl:value-of select="$study/odm:GlobalVariables/odm:ProtocolName"/></b>
        <xsl:for-each select="$mdv/def:Standards/def:Standard[@Type='IG']">
          <span><xsl:value-of select="concat(@Name, ' ', @Version)"/></span>
        </xsl:for-each>
        <span><xsl:value-of select="concat('Define-XML ', $mdv/@def:DefineVersion)"/></span>
        <xsl:if test="/odm:ODM/@CreationDateTime">
          <span><xsl:value-of select="concat('Created ', substring(/odm:ODM/@CreationDateTime, 1, 10))"/></span>
        </xsl:if>
      </p>
      <xsl:if test="$igs">
        <div class="ptable">
          <xsl:for-each select="$igs[generate-id() = generate-id(key('igClass', concat('c:', def:Class/@Name))[1])]">
            <section class="family">
              <h2>
                <xsl:choose>
                  <xsl:when test="def:Class/@Name"><xsl:value-of select="def:Class/@Name"/></xsl:when>
                  <xsl:otherwise>No class given</xsl:otherwise>
                </xsl:choose>
              </h2>
              <div class="tiles">
                <xsl:for-each select="key('igClass', concat('c:', def:Class/@Name))">
                  <a href="#ds-{@OID}">
                    <xsl:attribute name="class">
                      <xsl:text>tile </xsl:text>
                      <xsl:call-template name="hue"/>
                      <xsl:if test="string-length(@Name) &gt; 4"> long</xsl:if>
                      <xsl:if test="string-length(@Name) &gt; 6"> xlong</xsl:if>
                      <xsl:if test="@def:HasNoData='Yes'"> empty</xsl:if>
                    </xsl:attribute>
                    <small>
                      <xsl:value-of select="count(odm:ItemRef)"/>
                      <xsl:text> var</xsl:text>
                      <xsl:if test="count(odm:ItemRef) != 1">s</xsl:if>
                      <xsl:if test="@def:HasNoData='Yes'">, no data</xsl:if>
                    </small>
                    <b><xsl:value-of select="@Name"/></b>
                    <span><xsl:apply-templates select="odm:Description" mode="line"/></span>
                  </a>
                </xsl:for-each>
              </div>
            </section>
          </xsl:for-each>
        </div>
      </xsl:if>
    </header>
  </xsl:template>

  <!-- ============================ datasets ============================ -->

  <xsl:template name="index">
    <section id="datasets" class="block">
      <h2>Datasets</h2>
      <div class="mixbox">
        <h3>Where the variables come from</h3>
        <xsl:call-template name="mix"><xsl:with-param name="refs" select="$igs/odm:ItemRef"/></xsl:call-template>
      </div>
      <table class="grid idx">
        <thead><tr><th>Dataset</th><th>Description</th><th>Structure</th><th>Keys</th><th>File</th></tr></thead>
        <tbody>
          <xsl:for-each select="$igs">
            <tr>
              <td data-h="Dataset">
                <a class="code" href="#ds-{@OID}"><xsl:value-of select="@Name"/></a>
                <xsl:call-template name="flags"/>
              </td>
              <td data-h="Description"><xsl:apply-templates select="odm:Description"/></td>
              <td data-h="Structure"><xsl:value-of select="@def:Structure"/></td>
              <td data-h="Keys"><xsl:call-template name="keys"/></td>
              <td data-h="File"><xsl:call-template name="archive"/></td>
            </tr>
          </xsl:for-each>
        </tbody>
      </table>
    </section>
  </xsl:template>

  <xsl:template match="odm:ItemGroupDef">
    <xsl:variable name="ig" select="@OID"/>
    <xsl:variable name="hue"><xsl:call-template name="hue"/></xsl:variable>
    <section id="ds-{@OID}" class="block ds {$hue}" data-find="Dataset" data-t="{@Name}">
      <xsl:attribute name="data-d"><xsl:apply-templates select="odm:Description" mode="line"/></xsl:attribute>
      <header class="ds-head">
        <h2>
          <span class="plate"><xsl:value-of select="@Name"/></span>
          <span class="ds-title"><xsl:apply-templates select="odm:Description" mode="line"/></span>
          <xsl:call-template name="flags"/>
        </h2>
        <dl class="facts">
          <xsl:if test="@def:Structure"><div class="wide"><dt>Structure</dt><dd><xsl:value-of select="@def:Structure"/></dd></div></xsl:if>
          <xsl:if test="def:Class">
            <div>
              <dt>Class</dt>
              <dd>
                <xsl:value-of select="def:Class/@Name"/>
                <xsl:for-each select="def:Class/def:SubClass">
                  <br/><xsl:value-of select="@Name"/>
                  <xsl:if test="@ParentClass and @ParentClass != ../@Name"> (under <xsl:value-of select="@ParentClass"/>)</xsl:if>
                </xsl:for-each>
              </dd>
            </div>
          </xsl:if>
          <div><dt>Keys</dt><dd><xsl:call-template name="keys"/></dd></div>
          <xsl:if test="@def:StandardOID"><div><dt>Standard</dt><dd><xsl:call-template name="standard"/></dd></div></xsl:if>
          <div>
            <dt>Purpose</dt>
            <dd>
              <xsl:value-of select="@Purpose"/>
              <xsl:if test="@Repeating='Yes'">, repeating</xsl:if>
              <xsl:if test="@Repeating='No'">, not repeating</xsl:if>
              <xsl:if test="@IsReferenceData='Yes'">, reference data</xsl:if>
            </dd>
          </div>
          <xsl:if test="@Domain">
            <div>
              <dt>Domain</dt>
              <dd>
                <xsl:value-of select="@Domain"/>
                <xsl:for-each select="odm:Alias[@Context='DomainDescription']"><xsl:value-of select="concat(' (', @Name, ')')"/></xsl:for-each>
              </dd>
            </div>
          </xsl:if>
          <xsl:if test="@SASDatasetName and @SASDatasetName != @Name"><div><dt>SAS name</dt><dd><xsl:value-of select="@SASDatasetName"/></dd></div></xsl:if>
          <xsl:for-each select="odm:Alias[not(@Context='DomainDescription' and ../@Domain)]">
            <div><dt>Alias, <xsl:value-of select="@Context"/></dt><dd><xsl:value-of select="@Name"/></dd></div>
          </xsl:for-each>
          <xsl:if test="@def:ArchiveLocationID"><div><dt>File</dt><dd><xsl:call-template name="archive"/></dd></div></xsl:if>
          <xsl:variable name="kin" select="key('igName', concat('SUPP', @Name)) | key('igName', concat('SQ', @Name)) | key('igName', substring-after(@Name, 'SUPP'))[starts-with(current()/@Name, 'SUPP')]"/>
          <xsl:if test="$kin">
            <div>
              <dt>Related</dt>
              <dd><xsl:for-each select="$kin"><a href="#ds-{@OID}"><xsl:value-of select="@Name"/></a><xsl:text> </xsl:text></xsl:for-each></dd>
            </div>
          </xsl:if>
        </dl>
        <xsl:call-template name="comment"/>
        <xsl:if test="odm:ItemRef">
          <xsl:call-template name="mix"><xsl:with-param name="refs" select="odm:ItemRef"/></xsl:call-template>
          <div class="tools needs-js">
            <input type="search" class="rowfilter" placeholder="Filter variables" aria-label="Filter variables in {@Name}"/>
            <xsl:if test="key('it', odm:ItemRef/@ItemOID)/def:ValueListRef">
              <button type="button" class="vlall">Hide value level</button>
            </xsl:if>
            <span class="shown" role="status"></span>
          </div>
        </xsl:if>
      </header>
      <xsl:if test="odm:ItemRef">
        <table class="grid vars">
          <thead><tr><th>Variable</th><th>Label</th><th>Type</th><th>Codelist or format</th><th>Origin and derivation</th></tr></thead>
          <xsl:for-each select="odm:ItemRef">
            <xsl:sort select="@OrderNumber" data-type="number"/>
            <xsl:variable name="it" select="key('it', @ItemOID)[1]"/>
            <tbody id="v-{$ig}-{@ItemOID}" data-find="Variable" data-t="{../@Name}.{$it/@Name}">
              <xsl:attribute name="data-cat"><xsl:call-template name="category"/></xsl:attribute>
              <xsl:attribute name="data-d"><xsl:apply-templates select="$it/odm:Description" mode="line"/></xsl:attribute>
              <tr>
                <td data-h="Variable">
                  <xsl:choose>
                    <xsl:when test="$it">
                      <b class="code"><xsl:value-of select="$it/@Name"/></b>
                      <xsl:if test="@KeySequence"><span class="key" title="Key variable, position {@KeySequence}">key <xsl:value-of select="@KeySequence"/></span></xsl:if>
                      <xsl:if test="$it/@SASFieldName and $it/@SASFieldName != $it/@Name"><small>SAS name <xsl:value-of select="$it/@SASFieldName"/></small></xsl:if>
                    </xsl:when>
                    <xsl:otherwise><xsl:call-template name="missing"><xsl:with-param name="oid" select="@ItemOID"/></xsl:call-template></xsl:otherwise>
                  </xsl:choose>
                  <xsl:call-template name="flags"/>
                </td>
                <xsl:call-template name="cells"><xsl:with-param name="it" select="$it"/><xsl:with-param name="ig" select="$ig"/></xsl:call-template>
              </tr>
              <xsl:call-template name="valuelist">
                <xsl:with-param name="it" select="$it"/>
                <xsl:with-param name="ig" select="$ig"/>
                <xsl:with-param name="path" select="concat('v-', $ig, '-', @ItemOID)"/>
              </xsl:call-template>
            </tbody>
          </xsl:for-each>
        </table>
      </xsl:if>
    </section>
  </xsl:template>

  <!-- Value-level rows. A value may itself have a value list; $depth stops a cycle. -->
  <xsl:template name="valuelist">
    <xsl:param name="it"/><xsl:param name="ig"/><xsl:param name="path"/><xsl:param name="depth" select="1"/>
    <xsl:for-each select="$it/def:ValueListRef">
      <xsl:variable name="list" select="key('vl', @ValueListOID)[1]"/>
      <tr class="vlhead">
        <td colspan="5">
          <xsl:choose>
            <xsl:when test="$list">
              <button type="button" class="vltoggle" aria-expanded="true">
                <xsl:value-of select="concat($it/@Name, ' by value')"/>
                <em><xsl:value-of select="count($list/odm:ItemRef)"/></em>
              </button>
              <xsl:apply-templates select="$list/odm:Description"/>
            </xsl:when>
            <xsl:otherwise><xsl:call-template name="missing"><xsl:with-param name="oid" select="@ValueListOID"/></xsl:call-template></xsl:otherwise>
          </xsl:choose>
        </td>
      </tr>
      <xsl:for-each select="$list/odm:ItemRef">
        <xsl:sort select="@OrderNumber" data-type="number"/>
        <xsl:variable name="value" select="key('it', @ItemOID)[1]"/>
        <tr class="vl" id="{$path}-{@ItemOID}">
          <td data-h="When">
            <xsl:call-template name="where"><xsl:with-param name="ig" select="$ig"/></xsl:call-template>
            <xsl:if test="@KeySequence"><span class="key">key <xsl:value-of select="@KeySequence"/></span></xsl:if>
            <xsl:call-template name="flags"/>
            <xsl:if test="not($value)"><xsl:call-template name="missing"><xsl:with-param name="oid" select="@ItemOID"/></xsl:call-template></xsl:if>
          </td>
          <xsl:call-template name="cells"><xsl:with-param name="it" select="$value"/><xsl:with-param name="ig" select="$ig"/><xsl:with-param name="parent" select="$it/@Name"/></xsl:call-template>
        </tr>
        <xsl:if test="$depth &lt; 3">
          <xsl:call-template name="valuelist">
            <xsl:with-param name="it" select="$value"/><xsl:with-param name="ig" select="$ig"/>
            <xsl:with-param name="path" select="concat($path, '-', @ItemOID)"/>
            <xsl:with-param name="depth" select="$depth + 1"/>
          </xsl:call-template>
        </xsl:if>
      </xsl:for-each>
    </xsl:for-each>
  </xsl:template>

  <!-- The four cells after the name; context: ItemRef. -->
  <xsl:template name="cells">
    <xsl:param name="it"/><xsl:param name="ig"/><xsl:param name="parent"/>
    <td data-h="Label">
      <xsl:apply-templates select="$it/odm:Description"/>
      <xsl:if test="$parent and $it/@Name != $parent"><small><xsl:value-of select="$it/@Name"/></small></xsl:if>
      <xsl:if test="@Role">
        <small>
          <xsl:choose>
            <xsl:when test="key('cl', @RoleCodeListOID)"><a href="#cl-{@RoleCodeListOID}"><xsl:value-of select="@Role"/></a></xsl:when>
            <xsl:otherwise><xsl:value-of select="@Role"/></xsl:otherwise>
          </xsl:choose>
        </small>
      </xsl:if>
      <xsl:for-each select="$it/odm:Alias"><small><xsl:value-of select="concat(@Context, ': ', @Name)"/></small></xsl:for-each>
    </td>
    <td data-h="Type">
      <xsl:value-of select="$it/@DataType"/>
      <xsl:if test="$it/@Length">
        <small>
          <xsl:value-of select="concat('length ', $it/@Length)"/>
          <xsl:if test="$it/@SignificantDigits"><xsl:value-of select="concat(', ', $it/@SignificantDigits, ' decimal')"/><xsl:if test="$it/@SignificantDigits != 1">s</xsl:if></xsl:if>
        </small>
      </xsl:if>
      <xsl:if test="$it/@def:DisplayFormat"><small><xsl:value-of select="concat('format ', $it/@def:DisplayFormat)"/></small></xsl:if>
      <xsl:if test="@Mandatory='Yes'"><small>mandatory</small></xsl:if>
    </td>
    <td data-h="Codelist or format">
      <xsl:for-each select="$it/odm:CodeListRef"><xsl:call-template name="terms"/></xsl:for-each>
      <xsl:if test="contains('|date|time|datetime|partialDate|partialTime|partialDatetime|incompleteDatetime|durationDatetime|intervalDatetime|', concat('|', $it/@DataType, '|')) and $it">ISO 8601</xsl:if>
    </td>
    <td data-h="Origin and derivation">
      <xsl:for-each select="$it/def:Origin">
        <div class="origin">
          <i><xsl:attribute name="class">dot <xsl:call-template name="originhue"/></xsl:attribute></i>
          <b><xsl:value-of select="@Type"/></b>
          <xsl:if test="@Source"><xsl:value-of select="concat(' by ', @Source)"/></xsl:if>
          <xsl:if test="odm:Description"><xsl:text>: </xsl:text><xsl:apply-templates select="odm:Description" mode="inline"/></xsl:if>
          <xsl:call-template name="docrefs"/>
        </div>
      </xsl:for-each>
      <xsl:if test="@MethodOID">
        <xsl:variable name="m" select="key('mt', @MethodOID)[1]"/>
        <xsl:choose>
          <xsl:when test="$m">
            <div class="how">
              <a href="#mt-{@MethodOID}">Method</a>
              <xsl:if test="$m/@Type and $m/@Type != 'Computation'"><xsl:value-of select="concat(' (', $m/@Type, ')')"/></xsl:if>
              <xsl:text> </xsl:text>
              <xsl:apply-templates select="$m/odm:Description" mode="inline"/>
              <xsl:if test="$m/odm:FormalExpression"><xsl:text> </xsl:text><a class="peek" href="#mt-{@MethodOID}">See code</a></xsl:if>
              <xsl:for-each select="$m"><xsl:call-template name="docrefs"/></xsl:for-each>
            </div>
          </xsl:when>
          <xsl:otherwise><xsl:call-template name="missing"><xsl:with-param name="oid" select="@MethodOID"/></xsl:call-template></xsl:otherwise>
        </xsl:choose>
      </xsl:if>
      <xsl:for-each select="$it"><xsl:call-template name="comment"/></xsl:for-each>
    </td>
  </xsl:template>

  <!-- Codelist link and its first terms; context: CodeListRef. -->
  <xsl:template name="terms">
    <xsl:variable name="cl" select="key('cl', @CodeListOID)[1]"/>
    <xsl:choose>
      <xsl:when test="not($cl)"><xsl:call-template name="missing"><xsl:with-param name="oid" select="@CodeListOID"/></xsl:call-template></xsl:when>
      <xsl:otherwise>
        <a class="peek" href="#cl-{$cl/@OID}"><xsl:value-of select="$cl/@Name"/></a>
        <xsl:for-each select="$cl/odm:ExternalCodeList"><small><xsl:value-of select="concat(@Dictionary, ' ', @Version)"/></small></xsl:for-each>
        <xsl:variable name="all" select="$cl/odm:CodeListItem | $cl/odm:EnumeratedItem"/>
        <xsl:if test="$all">
          <ul class="terms">
            <xsl:for-each select="$all">
              <xsl:sort select="@OrderNumber" data-type="number"/>
              <xsl:if test="position() &lt;= $termsInline">
                <li><code><xsl:value-of select="@CodedValue"/></code><xsl:if test="odm:Decode"><xsl:text> </xsl:text><xsl:apply-templates select="odm:Decode" mode="line"/></xsl:if></li>
              </xsl:if>
            </xsl:for-each>
          </ul>
          <xsl:if test="count($all) &gt; $termsInline"><small>+<xsl:value-of select="count($all) - $termsInline"/> more</small></xsl:if>
        </xsl:if>
      </xsl:otherwise>
    </xsl:choose>
  </xsl:template>

  <!-- ========================= where clauses ========================== -->

  <!-- Context: anything holding def:WhereClauseRef. Several refs are OR, several checks AND. -->
  <xsl:template name="where">
    <xsl:param name="ig"/>
    <xsl:variable name="many" select="count(def:WhereClauseRef) &gt; 1"/>
    <xsl:for-each select="def:WhereClauseRef">
      <xsl:if test="position() &gt; 1"><div class="or">or</div></xsl:if>
      <xsl:variable name="wc" select="key('wc', @WhereClauseOID)[1]"/>
      <div>
        <xsl:attribute name="class">where<xsl:if test="$many"> boxed</xsl:if></xsl:attribute>
        <xsl:if test="not($wc)"><xsl:call-template name="missing"><xsl:with-param name="oid" select="@WhereClauseOID"/></xsl:call-template></xsl:if>
        <xsl:for-each select="$wc/odm:RangeCheck">
          <div>
            <xsl:if test="position() &gt; 1"><span class="and">and </span></xsl:if>
            <xsl:call-template name="check"><xsl:with-param name="ig" select="$ig"/></xsl:call-template>
          </div>
        </xsl:for-each>
        <xsl:for-each select="$wc"><xsl:call-template name="comment"/></xsl:for-each>
      </div>
    </xsl:for-each>
  </xsl:template>

  <xsl:template name="check">
    <xsl:param name="ig"/>
    <xsl:variable name="oid" select="@def:ItemOID"/>
    <xsl:variable name="it" select="key('it', $oid)[1]"/>
    <xsl:variable name="uses" select="key('ref', $oid)[parent::odm:ItemGroupDef]"/>
    <xsl:variable name="here" select="$uses[../@OID = $ig]"/>
    <xsl:choose>
      <xsl:when test="not($it)"><xsl:call-template name="missing"><xsl:with-param name="oid" select="$oid"/></xsl:call-template></xsl:when>
      <xsl:when test="$here"><a class="code" href="#v-{$ig}-{$oid}"><xsl:value-of select="$it/@Name"/></a></xsl:when>
      <xsl:when test="$uses"><a class="code" href="#v-{$uses[1]/../@OID}-{$oid}"><xsl:value-of select="concat($uses[1]/../@Name, '.', $it/@Name)"/></a></xsl:when>
      <xsl:otherwise><span class="code"><xsl:value-of select="$it/@Name"/></span></xsl:otherwise>
    </xsl:choose>
    <xsl:choose>
      <xsl:when test="@Comparator='EQ'"> = </xsl:when>
      <xsl:when test="@Comparator='NE'"> &#x2260; </xsl:when>
      <xsl:when test="@Comparator='LT'"> &lt; </xsl:when>
      <xsl:when test="@Comparator='LE'"> &#x2264; </xsl:when>
      <xsl:when test="@Comparator='GT'"> &gt; </xsl:when>
      <xsl:when test="@Comparator='GE'"> &#x2265; </xsl:when>
      <xsl:when test="@Comparator='IN'"> in </xsl:when>
      <xsl:when test="@Comparator='NOTIN'"> not in </xsl:when>
      <xsl:otherwise><xsl:value-of select="concat(' ', @Comparator, ' ')"/></xsl:otherwise>
    </xsl:choose>
    <xsl:variable name="cl" select="key('cl', $it/odm:CodeListRef/@CodeListOID)[1]"/>
    <xsl:variable name="few" select="count(odm:CheckValue) &lt; 4"/>
    <xsl:for-each select="odm:CheckValue">
      <xsl:if test="position() &gt; 1">, </xsl:if>
      <code><xsl:value-of select="."/></code>
      <xsl:variable name="decode" select="$cl/odm:CodeListItem[@CodedValue = current()]/odm:Decode"/>
      <xsl:if test="$few and $decode"><span class="dim"> (<xsl:apply-templates select="$decode" mode="line"/>)</span></xsl:if>
    </xsl:for-each>
    <xsl:apply-templates select="odm:FormalExpression"/>
  </xsl:template>

  <!-- ======================== analysis results ======================== -->

  <xsl:template name="analyses">
    <section id="analyses" class="block">
      <h2>Analysis results</h2>
      <xsl:for-each select="$rds">
        <article class="display" id="rd-{@OID}" data-find="Analysis" data-t="{@Name}">
          <xsl:attribute name="data-d"><xsl:apply-templates select="odm:Description" mode="line"/></xsl:attribute>
          <header>
            <h3><xsl:value-of select="@Name"/></h3>
            <xsl:apply-templates select="odm:Description"/>
            <xsl:call-template name="docrefs"/>
          </header>
          <xsl:for-each select="arm:AnalysisResult">
            <section class="result" id="ar-{@OID}">
              <h4><xsl:apply-templates select="odm:Description" mode="line"/></h4>
              <dl class="facts">
                <div><dt>Purpose</dt><dd><xsl:value-of select="@AnalysisPurpose"/></dd></div>
                <div><dt>Reason</dt><dd><xsl:value-of select="@AnalysisReason"/></dd></div>
                <xsl:if test="@ParameterOID">
                  <div>
                    <dt>Parameter</dt>
                    <dd>
                      <xsl:variable name="poid" select="@ParameterOID"/>
                      <xsl:variable name="pref" select="key('ref', $poid)[parent::odm:ItemGroupDef][1]"/>
                      <xsl:choose>
                        <xsl:when test="$pref"><a class="code" href="#v-{$pref/../@OID}-{$poid}"><xsl:value-of select="concat($pref/../@Name, '.', key('it', $poid)/@Name)"/></a></xsl:when>
                        <xsl:otherwise><xsl:call-template name="missing"><xsl:with-param name="oid" select="$poid"/></xsl:call-template></xsl:otherwise>
                      </xsl:choose>
                    </dd>
                  </div>
                </xsl:if>
              </dl>
              <table class="grid ads">
                <thead><tr><th>Dataset</th><th>Analysis variables</th><th>Records used</th></tr></thead>
                <tbody>
                  <xsl:for-each select="arm:AnalysisDatasets/arm:AnalysisDataset">
                    <xsl:variable name="ig" select="@ItemGroupOID"/>
                    <tr>
                      <td data-h="Dataset">
                        <xsl:choose>
                          <xsl:when test="key('ig', $ig)"><a class="code" href="#ds-{$ig}"><xsl:value-of select="key('ig', $ig)/@Name"/></a></xsl:when>
                          <xsl:otherwise><xsl:call-template name="missing"><xsl:with-param name="oid" select="$ig"/></xsl:call-template></xsl:otherwise>
                        </xsl:choose>
                      </td>
                      <td data-h="Analysis variables">
                        <xsl:for-each select="arm:AnalysisVariable">
                          <xsl:variable name="it" select="key('it', @ItemOID)[1]"/>
                          <div>
                            <xsl:choose>
                              <xsl:when test="$it"><a class="code" href="#v-{$ig}-{@ItemOID}"><xsl:value-of select="$it/@Name"/></a><xsl:text> </xsl:text><xsl:apply-templates select="$it/odm:Description" mode="line"/></xsl:when>
                              <xsl:otherwise><xsl:call-template name="missing"><xsl:with-param name="oid" select="@ItemOID"/></xsl:call-template></xsl:otherwise>
                            </xsl:choose>
                          </div>
                        </xsl:for-each>
                      </td>
                      <td data-h="Records used">
                        <xsl:call-template name="where"><xsl:with-param name="ig" select="$ig"/></xsl:call-template>
                        <xsl:if test="not(def:WhereClauseRef)"><span class="dim">All records</span></xsl:if>
                      </td>
                    </tr>
                  </xsl:for-each>
                </tbody>
              </table>
              <xsl:for-each select="arm:AnalysisDatasets"><xsl:call-template name="comment"/></xsl:for-each>
              <xsl:for-each select="arm:Documentation">
                <h5>Documentation</h5>
                <xsl:apply-templates select="odm:Description"/>
                <xsl:call-template name="docrefs"/>
              </xsl:for-each>
              <xsl:for-each select="arm:ProgrammingCode">
                <h5>Program<xsl:if test="@Context"><xsl:value-of select="concat(', ', @Context)"/></xsl:if></h5>
                <xsl:for-each select="arm:Code"><xsl:call-template name="code"/></xsl:for-each>
                <xsl:call-template name="docrefs"/>
              </xsl:for-each>
            </section>
          </xsl:for-each>
        </article>
      </xsl:for-each>
    </section>
  </xsl:template>

  <!-- =========================== reference ============================ -->

  <xsl:template name="codelists">
    <section id="codelists" class="block">
      <h2>Codelists</h2>
      <div class="cards">
        <xsl:for-each select="$cls">
          <xsl:sort select="@Name"/>
          <xsl:variable name="items" select="odm:CodeListItem | odm:EnumeratedItem"/>
          <article class="card" id="cl-{@OID}" data-find="Codelist" data-t="{@Name}">
            <xsl:attribute name="data-d"><xsl:apply-templates select="odm:Description" mode="line"/></xsl:attribute>
            <h3><xsl:value-of select="@Name"/></h3>
            <p class="sub">
              <span><xsl:value-of select="@DataType"/></span>
              <xsl:if test="@SASFormatName"><span>SAS format <xsl:value-of select="@SASFormatName"/></span></xsl:if>
              <xsl:for-each select="odm:Alias"><span><xsl:call-template name="alias"/></span></xsl:for-each>
              <xsl:if test="@def:StandardOID"><span><xsl:call-template name="standard"/></span></xsl:if>
              <xsl:call-template name="flags"/>
            </p>
            <xsl:apply-templates select="odm:Description"/>
            <xsl:call-template name="comment"/>
            <xsl:for-each select="odm:ExternalCodeList">
              <p class="dict">
                <b><xsl:value-of select="@Dictionary"/></b>
                <xsl:if test="@Version"><xsl:value-of select="concat(', version ', @Version)"/></xsl:if>
                <xsl:if test="@ref"><small>Reference: <xsl:value-of select="@ref"/></small></xsl:if>
                <xsl:if test="@href">
                  <small><xsl:call-template name="ext"><xsl:with-param name="href" select="@href"/><xsl:with-param name="text" select="@href"/></xsl:call-template></small>
                </xsl:if>
              </p>
            </xsl:for-each>
            <xsl:if test="$items">
              <details>
                <xsl:if test="count($items) &lt;= 12"><xsl:attribute name="open">open</xsl:attribute></xsl:if>
                <summary><xsl:value-of select="count($items)"/> term<xsl:if test="count($items) != 1">s</xsl:if></summary>
                <table class="termtable">
                  <tbody>
                    <xsl:for-each select="$items">
                      <xsl:sort select="@OrderNumber" data-type="number"/>
                      <tr>
                        <td><code><xsl:value-of select="@CodedValue"/></code></td>
                        <td>
                          <xsl:apply-templates select="odm:Decode"/>
                          <xsl:for-each select="odm:Description"><small><xsl:apply-templates select="." mode="inline"/></small></xsl:for-each>
                          <xsl:if test="@Rank"><small>rank <xsl:value-of select="@Rank"/></small></xsl:if>
                          <xsl:if test="@def:ExtendedValue='Yes'"><span class="tag">extended</span></xsl:if>
                        </td>
                        <td><xsl:for-each select="odm:Alias"><div><xsl:call-template name="alias"/></div></xsl:for-each></td>
                      </tr>
                    </xsl:for-each>
                  </tbody>
                </table>
              </details>
            </xsl:if>
            <xsl:if test="key('ref', key('itByCl', @OID)/@OID)">
              <details class="used">
                <summary>Used by</summary>
                <p><xsl:for-each select="key('ref', key('itByCl', @OID)/@OID)"><xsl:call-template name="reflink"/></xsl:for-each></p>
              </details>
            </xsl:if>
          </article>
        </xsl:for-each>
      </div>
    </section>
  </xsl:template>

  <xsl:template name="methods">
    <section id="methods" class="block">
      <h2>Methods</h2>
      <div class="cards">
        <xsl:for-each select="$mts">
          <article class="card" id="mt-{@OID}" data-find="Method" data-t="{@Name}">
            <xsl:attribute name="data-d"><xsl:apply-templates select="odm:Description" mode="line"/></xsl:attribute>
            <h3><xsl:value-of select="@Name"/></h3>
            <p class="sub">
              <span><xsl:value-of select="@Type"/></span>
              <xsl:for-each select="odm:Alias"><span><xsl:call-template name="alias"/></span></xsl:for-each>
            </p>
            <xsl:apply-templates select="odm:Description"/>
            <xsl:apply-templates select="odm:FormalExpression"/>
            <xsl:call-template name="docrefs"/>
            <xsl:if test="key('refByMt', @OID)">
              <p class="usedline">Used by <xsl:for-each select="key('refByMt', @OID)"><xsl:call-template name="reflink"/></xsl:for-each></p>
            </xsl:if>
          </article>
        </xsl:for-each>
      </div>
    </section>
  </xsl:template>

  <xsl:template name="comments">
    <section id="comments" class="block">
      <h2>Comments</h2>
      <div class="cards">
        <xsl:for-each select="$cms">
          <article class="card" id="cm-{@OID}" data-find="Comment" data-t="{@OID}">
            <xsl:attribute name="data-d"><xsl:apply-templates select="odm:Description" mode="line"/></xsl:attribute>
            <h3 class="oid"><xsl:value-of select="@OID"/></h3>
            <xsl:apply-templates select="odm:Description"/>
            <xsl:call-template name="docrefs"/>
            <xsl:if test="key('cmUse', @OID)">
              <p class="usedline">
                <xsl:text>Used by </xsl:text>
                <xsl:for-each select="key('cmUse', @OID)">
                  <xsl:choose>
                    <xsl:when test="self::odm:ItemDef"><xsl:for-each select="key('ref', @OID)"><xsl:call-template name="reflink"/></xsl:for-each></xsl:when>
                    <xsl:when test="self::odm:ItemGroupDef"><a href="#ds-{@OID}"><xsl:value-of select="@Name"/></a></xsl:when>
                    <xsl:when test="self::odm:CodeList"><a href="#cl-{@OID}"><xsl:value-of select="@Name"/></a></xsl:when>
                    <xsl:when test="self::def:Standard"><a href="#about"><xsl:value-of select="concat(@Name, ' ', @PublishingSet, ' ', @Version)"/></a></xsl:when>
                    <xsl:when test="self::arm:AnalysisDatasets"><a href="#ar-{../@OID}"><xsl:value-of select="../../@Name"/></a></xsl:when>
                    <xsl:when test="self::odm:MetaDataVersion"><a href="#about">this file</a></xsl:when>
                    <xsl:when test="self::def:WhereClauseDef"><span>a condition (<xsl:value-of select="@OID"/>)</span></xsl:when>
                  </xsl:choose>
                  <xsl:text> </xsl:text>
                </xsl:for-each>
              </p>
            </xsl:if>
          </article>
        </xsl:for-each>
      </div>
    </section>
  </xsl:template>

  <xsl:template name="about">
    <section id="about" class="block">
      <h2>Standards and file</h2>
      <xsl:if test="$mdv/def:Standards/def:Standard">
        <table class="grid stds">
          <thead><tr><th>Standard</th><th>Type</th><th>Version</th><th>Status</th><th>Comment</th></tr></thead>
          <tbody>
            <xsl:for-each select="$mdv/def:Standards/def:Standard">
              <tr>
                <td data-h="Standard"><b><xsl:value-of select="@Name"/></b><xsl:if test="@PublishingSet"><xsl:value-of select="concat(' ', @PublishingSet)"/></xsl:if></td>
                <td data-h="Type"><xsl:choose><xsl:when test="@Type='IG'">Implementation guide</xsl:when><xsl:when test="@Type='CT'">Controlled terminology</xsl:when><xsl:otherwise><xsl:value-of select="@Type"/></xsl:otherwise></xsl:choose></td>
                <td data-h="Version"><xsl:value-of select="@Version"/></td>
                <td data-h="Status"><xsl:value-of select="@Status"/></td>
                <td data-h="Comment"><xsl:call-template name="comment"/></td>
              </tr>
            </xsl:for-each>
          </tbody>
        </table>
      </xsl:if>
      <xsl:if test="$docs">
        <table class="grid">
          <thead><tr><th>Document</th><th>Location</th><th>Kind</th></tr></thead>
          <tbody>
            <xsl:for-each select="$docs">
              <tr>
                <td data-h="Document"><xsl:call-template name="ext"><xsl:with-param name="href" select="@xlink:href"/><xsl:with-param name="text" select="def:title"/></xsl:call-template></td>
                <td data-h="Location"><xsl:value-of select="@xlink:href"/></td>
                <td data-h="Kind">
                  <xsl:choose>
                    <xsl:when test="$mdv/def:AnnotatedCRF/def:DocumentRef/@leafID = @ID">Annotated CRF</xsl:when>
                    <xsl:when test="$mdv/def:SupplementalDoc/def:DocumentRef/@leafID = @ID">Supplemental document</xsl:when>
                    <xsl:otherwise>Referenced document</xsl:otherwise>
                  </xsl:choose>
                </td>
              </tr>
            </xsl:for-each>
          </tbody>
        </table>
      </xsl:if>
      <dl class="facts">
        <div class="wide">
          <dt>Metadata version</dt>
          <dd>
            <xsl:value-of select="$mdv/@Name"/>
            <xsl:if test="$mdv/@Description and $mdv/@Description != $mdv/@Name"><small><xsl:value-of select="$mdv/@Description"/></small></xsl:if>
            <xsl:for-each select="$mdv"><xsl:call-template name="comment"/></xsl:for-each>
          </dd>
        </div>
        <xsl:for-each select="/odm:ODM/@FileOID | /odm:ODM/@def:Context | /odm:ODM/@CreationDateTime | /odm:ODM/@AsOfDateTime | /odm:ODM/@Originator | /odm:ODM/@SourceSystem | /odm:ODM/@SourceSystemVersion | /odm:ODM/@ODMVersion | $mdv/@def:DefineVersion">
          <div>
            <dt>
              <xsl:choose>
                <xsl:when test="local-name()='FileOID'">File OID</xsl:when>
                <xsl:when test="local-name()='CreationDateTime'">Created</xsl:when>
                <xsl:when test="local-name()='AsOfDateTime'">As of</xsl:when>
                <xsl:when test="local-name()='SourceSystem'">Source system</xsl:when>
                <xsl:when test="local-name()='SourceSystemVersion'">Source system version</xsl:when>
                <xsl:when test="local-name()='ODMVersion'">ODM version</xsl:when>
                <xsl:when test="local-name()='DefineVersion'">Define-XML version</xsl:when>
                <xsl:otherwise><xsl:value-of select="local-name()"/></xsl:otherwise>
              </xsl:choose>
            </dt>
            <dd><xsl:value-of select="."/></dd>
          </div>
        </xsl:for-each>
      </dl>
    </section>
  </xsl:template>

  <!-- ======================== shared fragments ======================== -->

  <xsl:template match="odm:Description | odm:Decode">
    <div class="txt"><xsl:apply-templates select="." mode="line"/></div>
  </xsl:template>
  <xsl:template match="odm:Description | odm:Decode" mode="inline">
    <span class="txt"><xsl:apply-templates select="." mode="line"/></span>
  </xsl:template>
  <xsl:template match="odm:Description | odm:Decode" mode="line">
    <xsl:call-template name="trim"><xsl:with-param name="s" select="string(odm:TranslatedText[1])"/></xsl:call-template>
  </xsl:template>

  <!-- Blank ends off, inner line breaks and indents kept. -->
  <xsl:template name="trim">
    <xsl:param name="s"/>
    <xsl:variable name="n" select="string-length($s)"/>
    <xsl:choose>
      <xsl:when test="normalize-space($s) = ''"/>
      <xsl:when test="normalize-space(substring($s, $n)) = ''"><xsl:call-template name="trim"><xsl:with-param name="s" select="substring($s, 1, $n - 1)"/></xsl:call-template></xsl:when>
      <xsl:when test="normalize-space(substring($s, 1, 1)) = ''"><xsl:call-template name="trim"><xsl:with-param name="s" select="substring($s, 2)"/></xsl:call-template></xsl:when>
      <xsl:otherwise><xsl:value-of select="$s"/></xsl:otherwise>
    </xsl:choose>
  </xsl:template>

  <!-- HTML drops one line feed straight after <pre>; only blanks at the end are cut. -->
  <xsl:template name="code">
    <xsl:param name="s" select="string(.)"/>
    <xsl:choose>
      <xsl:when test="$s != '' and normalize-space(substring($s, string-length($s))) = ''"><xsl:call-template name="code"><xsl:with-param name="s" select="substring($s, 1, string-length($s) - 1)"/></xsl:call-template></xsl:when>
      <xsl:otherwise><pre><xsl:value-of select="$s"/></pre></xsl:otherwise>
    </xsl:choose>
  </xsl:template>
  <xsl:template match="odm:FormalExpression">
    <h5>Code<xsl:if test="@Context"><xsl:value-of select="concat(', ', @Context)"/></xsl:if></h5>
    <xsl:call-template name="code"/>
  </xsl:template>

  <xsl:template name="missing">
    <xsl:param name="oid"/>
    <span class="missing">Not defined in this file: <xsl:value-of select="$oid"/></span>
  </xsl:template>

  <xsl:template name="flags">
    <xsl:if test="@def:IsNonStandard='Yes'"><span class="tag">non-standard</span></xsl:if>
    <xsl:if test="@def:HasNoData='Yes'"><span class="tag warn">no data</span></xsl:if>
  </xsl:template>

  <xsl:template name="comment">
    <xsl:if test="@def:CommentOID">
      <xsl:variable name="c" select="key('cm', @def:CommentOID)[1]"/>
      <div class="note">
        <xsl:choose>
          <xsl:when test="$c">
            <a href="#cm-{@def:CommentOID}">Comment</a><xsl:text> </xsl:text>
            <xsl:apply-templates select="$c/odm:Description" mode="inline"/>
            <xsl:for-each select="$c"><xsl:call-template name="docrefs"/></xsl:for-each>
          </xsl:when>
          <xsl:otherwise><xsl:call-template name="missing"><xsl:with-param name="oid" select="@def:CommentOID"/></xsl:call-template></xsl:otherwise>
        </xsl:choose>
      </div>
    </xsl:if>
  </xsl:template>

  <xsl:template name="standard">
    <xsl:variable name="s" select="key('std', @def:StandardOID)[1]"/>
    <xsl:choose>
      <xsl:when test="$s">
        <xsl:value-of select="$s/@Name"/>
        <xsl:if test="$s/@PublishingSet"><xsl:value-of select="concat(' ', $s/@PublishingSet)"/></xsl:if>
        <xsl:value-of select="concat(' ', $s/@Version)"/>
        <xsl:if test="$s/@Status and $s/@Status != 'Final'"><xsl:value-of select="concat(' (', $s/@Status, ')')"/></xsl:if>
      </xsl:when>
      <xsl:otherwise><xsl:call-template name="missing"><xsl:with-param name="oid" select="@def:StandardOID"/></xsl:call-template></xsl:otherwise>
    </xsl:choose>
  </xsl:template>

  <xsl:template name="alias">
    <xsl:choose>
      <xsl:when test="@Context='nci:ExtCodeID'"><span class="nci" title="NCI code"><xsl:value-of select="@Name"/></span></xsl:when>
      <xsl:otherwise><xsl:value-of select="concat(@Context, ': ', @Name)"/></xsl:otherwise>
    </xsl:choose>
  </xsl:template>

  <!-- Key variables, with qualifiers in the SUPP/SQ dataset that are part of the key. -->
  <xsl:template name="keys">
    <xsl:variable name="supp" select="key('igName', concat('SUPP', @Name)) | key('igName', concat('SQ', @Name))"/>
    <xsl:variable name="qual" select="key('vl', key('it', $supp/odm:ItemRef/@ItemOID)[@Name='QVAL']/def:ValueListRef/@ValueListOID)/odm:ItemRef[@KeySequence]"/>
    <span class="keys">
      <xsl:for-each select="odm:ItemRef[@KeySequence] | $qual">
        <xsl:sort select="@KeySequence" data-type="number"/>
        <xsl:if test="position() &gt; 1">, </xsl:if>
        <xsl:if test="parent::def:ValueListDef">QNAM.</xsl:if>
        <xsl:value-of select="key('it', @ItemOID)/@Name"/>
      </xsl:for-each>
    </span>
  </xsl:template>

  <xsl:template name="archive">
    <xsl:if test="@def:ArchiveLocationID">
      <xsl:variable name="leaf" select="key('leaf', @def:ArchiveLocationID)[1]"/>
      <xsl:choose>
        <xsl:when test="$leaf"><xsl:call-template name="ext"><xsl:with-param name="href" select="$leaf/@xlink:href"/><xsl:with-param name="text" select="$leaf/def:title"/></xsl:call-template></xsl:when>
        <xsl:otherwise><xsl:call-template name="missing"><xsl:with-param name="oid" select="@def:ArchiveLocationID"/></xsl:call-template></xsl:otherwise>
      </xsl:choose>
    </xsl:if>
  </xsl:template>

  <!-- Link to where an ItemRef is shown; a value-level one goes to its row under the parent. -->
  <xsl:template name="reflink">
    <xsl:variable name="oid" select="@ItemOID"/>
    <xsl:variable name="name" select="key('it', $oid)/@Name"/>
    <xsl:choose>
      <xsl:when test="parent::odm:ItemGroupDef"><a class="use" href="#v-{../@OID}-{$oid}"><xsl:value-of select="concat(../@Name, '.', $name)"/></a><xsl:text> </xsl:text></xsl:when>
      <xsl:otherwise>
        <xsl:for-each select="key('ref', key('itByVl', ../@OID)/@OID)[parent::odm:ItemGroupDef]">
          <a class="use" href="#v-{../@OID}-{@ItemOID}-{$oid}"><xsl:value-of select="concat(../@Name, '.', key('it', @ItemOID)/@Name, ' (by value)')"/></a><xsl:text> </xsl:text>
        </xsl:for-each>
      </xsl:otherwise>
    </xsl:choose>
  </xsl:template>

  <!-- ===================== documents and hyperlinks ==================== -->

  <xsl:template name="docrefs">
    <xsl:for-each select="def:DocumentRef">
      <xsl:variable name="leaf" select="key('leaf', @leafID)[1]"/>
      <div class="doc">
        <xsl:choose>
          <xsl:when test="$leaf">
            <xsl:call-template name="ext"><xsl:with-param name="href" select="$leaf/@xlink:href"/><xsl:with-param name="text" select="$leaf/def:title"/></xsl:call-template>
            <xsl:for-each select="def:PDFPageRef">
              <xsl:if test="position() &gt; 1">;</xsl:if>
              <xsl:if test="@Title"><xsl:value-of select="concat(' ', @Title)"/></xsl:if>
              <xsl:if test="@Type='PhysicalRef' and (@PageRefs or @FirstPage)"> p.</xsl:if>
              <xsl:if test="@PageRefs">
                <xsl:call-template name="pages">
                  <xsl:with-param name="href" select="$leaf/@xlink:href"/>
                  <xsl:with-param name="list" select="normalize-space(@PageRefs)"/>
                  <xsl:with-param name="named" select="@Type='NamedDestination'"/>
                </xsl:call-template>
              </xsl:if>
              <xsl:if test="@FirstPage">
                <xsl:text> </xsl:text>
                <xsl:call-template name="ext">
                  <xsl:with-param name="href" select="$leaf/@xlink:href"/>
                  <xsl:with-param name="frag" select="concat('#page=', @FirstPage)"/>
                  <xsl:with-param name="text"><xsl:value-of select="@FirstPage"/><xsl:if test="@LastPage"><xsl:value-of select="concat('&#x2013;', @LastPage)"/></xsl:if></xsl:with-param>
                </xsl:call-template>
              </xsl:if>
            </xsl:for-each>
          </xsl:when>
          <xsl:otherwise><xsl:call-template name="missing"><xsl:with-param name="oid" select="@leafID"/></xsl:call-template></xsl:otherwise>
        </xsl:choose>
      </div>
    </xsl:for-each>
  </xsl:template>

  <!-- One link per blank-separated page or named destination. -->
  <xsl:template name="pages">
    <xsl:param name="href"/><xsl:param name="list"/><xsl:param name="named"/>
    <xsl:variable name="one" select="substring-before(concat($list, ' '), ' ')"/>
    <xsl:if test="$one != ''">
      <xsl:text> </xsl:text>
      <xsl:call-template name="ext">
        <xsl:with-param name="href" select="$href"/>
        <xsl:with-param name="frag"><xsl:choose>
          <xsl:when test="$named"><xsl:value-of select="concat('#', $one)"/></xsl:when>
          <xsl:when test="number($one) = number($one)"><xsl:value-of select="concat('#page=', $one)"/></xsl:when>
        </xsl:choose></xsl:with-param>
        <xsl:with-param name="text"><xsl:choose>
          <xsl:when test="$named"><xsl:call-template name="unblank"><xsl:with-param name="s" select="$one"/></xsl:call-template></xsl:when>
          <xsl:otherwise><xsl:value-of select="$one"/></xsl:otherwise>
        </xsl:choose></xsl:with-param>
      </xsl:call-template>
      <xsl:call-template name="pages"><xsl:with-param name="href" select="$href"/><xsl:with-param name="list" select="substring-after($list, ' ')"/><xsl:with-param name="named" select="$named"/></xsl:call-template>
    </xsl:if>
  </xsl:template>

  <!-- A blank in a named destination is written #20. -->
  <xsl:template name="unblank">
    <xsl:param name="s"/>
    <xsl:choose>
      <xsl:when test="contains($s, '#20')"><xsl:value-of select="concat(substring-before($s, '#20'), ' ')"/><xsl:call-template name="unblank"><xsl:with-param name="s" select="substring-after($s, '#20')"/></xsl:call-template></xsl:when>
      <xsl:otherwise><xsl:value-of select="$s"/></xsl:otherwise>
    </xsl:choose>
  </xsl:template>

  <!-- External link. The href comes from the file, so only relative, http(s) and file URLs
       become links: a define.xml must not be able to run script (javascript:, data:). -->
  <xsl:template name="ext">
    <xsl:param name="href"/><xsl:param name="frag"/><xsl:param name="text"/>
    <xsl:variable name="h" select="normalize-space($href)"/>
    <xsl:variable name="path" select="substring-before(concat(translate($h, '?#', '//'), '/'), '/')"/>
    <xsl:variable name="scheme" select="translate(substring-before($path, ':'), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')"/>
    <xsl:variable name="label">
      <xsl:choose><xsl:when test="normalize-space($text) != ''"><xsl:value-of select="normalize-space($text)"/></xsl:when><xsl:otherwise><xsl:value-of select="$h"/></xsl:otherwise></xsl:choose>
    </xsl:variable>
    <xsl:choose>
      <xsl:when test="$h != '' and (not(contains($path, ':')) or $scheme = 'http' or $scheme = 'https' or $scheme = 'file')">
        <a class="ext" href="{$h}{$frag}" target="_blank" rel="noopener"><xsl:value-of select="$label"/></a>
      </xsl:when>
      <xsl:otherwise><span><xsl:value-of select="$label"/></span></xsl:otherwise>
    </xsl:choose>
  </xsl:template>

  <!-- ============================= colour ============================== -->

  <!-- Tile colour by observation class; related SDTM and ADaM classes share one. -->
  <xsl:template name="hue">
    <xsl:variable name="c" select="def:Class/@Name"/>
    <xsl:choose>
      <xsl:when test="contains($c, 'SPECIAL PURPOSE') or contains($c, 'SUBJECT LEVEL')">k1</xsl:when>
      <xsl:when test="contains($c, 'INTERVENTIONS')">k2</xsl:when>
      <xsl:when test="contains($c, 'EVENTS') or contains($c, 'OCCURRENCE')">k3</xsl:when>
      <xsl:when test="contains($c, 'FINDINGS') or contains($c, 'BASIC DATA')">k4</xsl:when>
      <xsl:when test="contains($c, 'TRIAL DESIGN')">k5</xsl:when>
      <xsl:when test="contains($c, 'RELATIONSHIP')">k6</xsl:when>
      <xsl:otherwise>k0</xsl:otherwise>
    </xsl:choose>
  </xsl:template>

  <xsl:template name="originhue">
    <xsl:choose>
      <xsl:when test="@Type='Collected'">o1</xsl:when>
      <xsl:when test="@Type='Derived'">o2</xsl:when>
      <xsl:when test="@Type='Assigned'">o3</xsl:when>
      <xsl:when test="@Type='Predecessor'">o4</xsl:when>
      <xsl:when test="@Type='Protocol'">o5</xsl:when>
      <xsl:otherwise>o0</xsl:otherwise>
    </xsl:choose>
  </xsl:template>

  <!-- ItemRef -> exactly one origin category, so the counts of a bar add up. -->
  <xsl:template name="category">
    <xsl:variable name="it" select="key('it', @ItemOID)[1]"/>
    <xsl:variable name="t" select="$it/def:Origin/@Type"/>
    <xsl:choose>
      <xsl:when test="count($it/def:Origin) &gt; 1">Several</xsl:when>
      <xsl:when test="contains('|Collected|Derived|Assigned|Predecessor|Protocol|Not Available|', concat('|', $t, '|')) and $t"><xsl:value-of select="$t"/></xsl:when>
      <xsl:when test="$it/def:Origin">Other</xsl:when>
      <xsl:when test="key('it', key('vl', $it/def:ValueListRef/@ValueListOID)/odm:ItemRef/@ItemOID)/def:Origin">Set by value</xsl:when>
      <xsl:otherwise>None given</xsl:otherwise>
    </xsl:choose>
  </xsl:template>

  <xsl:template name="mix">
    <xsl:param name="refs"/>
    <!-- One letter per variable: XSLT 1.0 cannot group on a computed value. -->
    <xsl:variable name="codes">
      <xsl:for-each select="$refs">
        <xsl:variable name="c"><xsl:call-template name="category"/></xsl:variable>
        <xsl:choose>
          <xsl:when test="$c='Collected'">C</xsl:when><xsl:when test="$c='Derived'">D</xsl:when>
          <xsl:when test="$c='Assigned'">A</xsl:when><xsl:when test="$c='Predecessor'">P</xsl:when>
          <xsl:when test="$c='Protocol'">R</xsl:when><xsl:when test="$c='Several'">S</xsl:when>
          <xsl:when test="$c='Set by value'">V</xsl:when><xsl:when test="$c='Not Available'">N</xsl:when>
          <xsl:when test="$c='Other'">O</xsl:when><xsl:otherwise>X</xsl:otherwise>
        </xsl:choose>
      </xsl:for-each>
    </xsl:variable>
    <div class="mix">
      <div class="bar" aria-hidden="true"><xsl:call-template name="mixparts"><xsl:with-param name="codes" select="$codes"/><xsl:with-param name="bar" select="true()"/></xsl:call-template></div>
      <div class="legend"><xsl:call-template name="mixparts"><xsl:with-param name="codes" select="$codes"/><xsl:with-param name="bar" select="false()"/></xsl:call-template></div>
    </div>
  </xsl:template>

  <xsl:template name="mixparts">
    <xsl:param name="codes"/><xsl:param name="bar"/>
    <xsl:param name="todo" select="'C1Collected|D2Derived|A3Assigned|P4Predecessor|R5Protocol|S6Several|V7Set by value|N0Not Available|O0Other|X0None given|'"/>
    <xsl:if test="$todo != ''">
      <xsl:variable name="name" select="substring(substring-before($todo, '|'), 3)"/>
      <xsl:variable name="n" select="string-length($codes) - string-length(translate($codes, substring($todo, 1, 1), ''))"/>
      <xsl:variable name="hue" select="concat('o', substring($todo, 2, 1))"/>
      <xsl:if test="$n &gt; 0">
        <xsl:choose>
          <xsl:when test="$bar"><span class="{$hue}" style="flex-grow:{$n}" title="{$name}: {$n}"></span></xsl:when>
          <xsl:otherwise><button type="button" data-cat="{$name}"><i class="dot {$hue}"></i><xsl:value-of select="$name"/><xsl:text> </xsl:text><b><xsl:value-of select="$n"/></b></button></xsl:otherwise>
        </xsl:choose>
      </xsl:if>
      <xsl:call-template name="mixparts"><xsl:with-param name="codes" select="$codes"/><xsl:with-param name="bar" select="$bar"/><xsl:with-param name="todo" select="substring-after($todo, '|')"/></xsl:call-template>
    </xsl:if>
  </xsl:template>

  <!-- =============================== css ============================== -->

  <xsl:template name="css"><xsl:text><![CDATA[
:root{color-scheme:light;
--bg:#f1f5f3;--card:#fff;--ink:#12211d;--dim:#53645e;--line:#d8e1dd;--link:#0a6a58;--soft:#e6eeea;--mark:#fff1b8;--warn:#9a3412;
--deep:#0f2620;--deep2:#1a3a32;--ondeep:#eaf4f0;--ondeepdim:#a3bdb4;
--k0:#c3cfca;--k1:#f8c33c;--k2:#5fd0b4;--k3:#ff9478;--k4:#80bdff;--k5:#b9dc62;--k6:#cbb0ff;
--o1:#257de0;--o2:#f47230;--o3:#00b894;--o4:#f2a600;--o5:#ee7fac;--o6:#008a17;--o7:#6a4ce2;--o0:#8a9893;
--disp:"Avenir Next Condensed","DIN Condensed",Bahnschrift,"Roboto Condensed","Arial Narrow","Liberation Sans Narrow",system-ui,sans-serif;
--text:system-ui,-apple-system,"Segoe UI",Roboto,"Noto Sans",Arial,sans-serif;
--mono:ui-monospace,"Cascadia Mono",SFMono-Regular,Menlo,Consolas,"DejaVu Sans Mono",monospace}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){color-scheme:dark;
--bg:#0d1613;--card:#14201c;--ink:#e4eeea;--dim:#9db0a9;--line:#293933;--link:#6bdcc1;--soft:#1c2b26;--mark:#4a3f12;--warn:#ffa981;--deep:#081310;--deep2:#16302a;
--o1:#338ced;--o2:#e76624;--o3:#00a888;--o4:#d28e05;--o5:#e24d8b;--o6:#0aac23;--o7:#9887ef;--o0:#74847e}}
:root[data-theme=dark]{color-scheme:dark;
--bg:#0d1613;--card:#14201c;--ink:#e4eeea;--dim:#9db0a9;--line:#293933;--link:#6bdcc1;--soft:#1c2b26;--mark:#4a3f12;--warn:#ffa981;--deep:#081310;--deep2:#16302a;
--o1:#338ced;--o2:#e76624;--o3:#00a888;--o4:#d28e05;--o5:#e24d8b;--o6:#0aac23;--o7:#9887ef;--o0:#74847e}
*{box-sizing:border-box}
html{scroll-padding-top:16px;-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 var(--text);display:grid;grid-template-columns:256px minmax(0,1fr)}
a{color:var(--link);text-underline-offset:.18em;text-decoration-thickness:1px}
a:hover{text-decoration-thickness:2px}
:focus-visible{outline:3px solid var(--o1);outline-offset:2px;border-radius:3px}
button,input{font:inherit;color:inherit}
button{cursor:pointer}
[hidden]{display:none!important}
html:not(.js) .needs-js{display:none}
.skip{position:absolute;left:-999px;z-index:9;background:var(--card);padding:8px 14px}.skip:focus{left:8px;top:8px}
code,.code,.keys{font-family:var(--mono);font-size:.9em}
.code{font-weight:700;overflow-wrap:anywhere}
small{display:block;color:var(--dim);font-size:13px}
.dim{color:var(--dim)}
.txt{white-space:pre-wrap;overflow-wrap:anywhere}
.k0{--k:var(--k0)}.k1{--k:var(--k1)}.k2{--k:var(--k2)}.k3{--k:var(--k3)}.k4{--k:var(--k4)}.k5{--k:var(--k5)}.k6{--k:var(--k6)}
.o0{--o:var(--o0)}.o1{--o:var(--o1)}.o2{--o:var(--o2)}.o3{--o:var(--o3)}.o4{--o:var(--o4)}.o5{--o:var(--o5)}.o6{--o:var(--o6)}.o7{--o:var(--o7)}

/* rail */
#rail{position:sticky;top:0;height:100vh;overflow-y:auto;background:var(--deep);color:var(--ondeep);padding:20px 14px 28px;scrollbar-width:thin;scrollbar-color:var(--deep2) transparent}
#rail a{color:inherit;text-decoration:none}
.rail-top{display:flex;gap:12px;align-items:center;justify-content:space-between}
.brand{font:700 21px/1.15 var(--disp);overflow-wrap:anywhere;padding:0 8px}
#menu{display:none}
#open-find,#theme,#menu{background:var(--deep2);border:0;border-radius:6px;color:var(--ondeep);padding:8px 12px}
#open-find{display:flex;justify-content:space-between;width:100%;margin:16px 0 4px}
html:not(.js) #open-find{display:none}
#open-find:hover,#theme:hover,#menu:hover{background:#285247}
#theme{margin:22px 8px 0;font-size:13px}
kbd{font:12px var(--mono);border:1px solid var(--ondeepdim);border-radius:4px;padding:0 6px;color:var(--ondeepdim)}
#rail h2{font:600 14px var(--text);color:var(--ondeepdim);margin:20px 8px 4px}
#rail ul{list-style:none;margin:0;padding:0}
#rail li a,#rail li>span{display:flex;gap:8px;align-items:center;padding:4px 8px;border-radius:5px;font-size:14px;min-width:0}
#rail li a:hover{background:var(--deep2)}
#rail li a[aria-current]{background:var(--ondeep);color:#12211d}
#rail li a[aria-current] :is(span,em){color:#3d514a}
#rail li i{flex:none;width:9px;height:9px;border-radius:2px;background:var(--k)}
#rail li b{font:700 13px var(--mono)}
#rail li a>span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#rail li b+span{color:var(--ondeepdim);font-size:13px}
#rail li em{font-style:normal;margin-left:auto;color:var(--ondeepdim);font-variant-numeric:tabular-nums}

/* hero */
.hero{background:var(--deep);color:var(--ondeep);padding:44px clamp(16px,3.2vw,48px) 48px;border-left:1px solid var(--deep2)}
.hero h1{font:700 clamp(40px,6.4vw,84px)/.98 var(--disp);letter-spacing:-.015em;margin:0;overflow-wrap:anywhere;text-wrap:balance}
.lede{font-size:18px;margin:12px 0 0;max-width:62ch}
.meta{display:flex;flex-wrap:wrap;gap:4px 20px;color:var(--ondeepdim);margin:12px 0 0}
.meta b{color:var(--ondeep);margin-left:-14px}
.ptable{display:flex;flex-wrap:wrap;gap:26px 30px;margin-top:38px}
.family{min-width:0}
.family h2{font:600 13px var(--text);color:var(--ondeepdim);margin:0 0 8px;text-transform:lowercase}
.family h2::first-letter{text-transform:uppercase}
.tiles{display:flex;flex-wrap:wrap;gap:6px}
.tile{width:124px;height:132px;padding:9px 10px;display:flex;flex-direction:column;background:var(--k);color:#0f1f1a;text-decoration:none;border-radius:3px;transition:transform .16s cubic-bezier(.2,.8,.3,1),box-shadow .16s}
.tile small{color:inherit;font-size:12px;font-variant-numeric:tabular-nums}
.tile b{font:700 45px/1.05 var(--disp);letter-spacing:-.02em;margin-top:2px}
.tile.long b{font-size:26px;line-height:1.8}.tile.xlong b{font-size:20px;line-height:2.35;letter-spacing:-.03em}
.tile span{margin-top:auto;font-size:12px;line-height:1.25;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.tile.empty{background:none;color:var(--k);box-shadow:inset 0 0 0 2px var(--k)}
.tile:hover{transform:translateY(-4px) scale(1.04);box-shadow:0 12px 24px rgba(0,0,0,.45)}
.tile.empty:hover{box-shadow:inset 0 0 0 2px var(--k),0 12px 24px rgba(0,0,0,.45)}
.tile:focus-visible{outline-color:#fff}

/* blocks */
.page{padding:12px clamp(16px,3.2vw,48px) 96px}
.block{margin-top:56px}
.block>h2,.ds-title{font:700 32px/1.1 var(--disp);letter-spacing:-.01em}
.block>h2{margin:0 0 16px}
.ds-head h2{display:flex;flex-wrap:wrap;gap:10px 16px;align-items:center;margin:0 0 16px}
.plate{background:var(--k);color:#0f1f1a;font:700 32px/1 var(--disp);padding:12px 14px;border-radius:3px;min-width:68px;text-align:center}
.facts{display:flex;flex-wrap:wrap;gap:12px 32px;margin:0 0 14px}
.facts>div{min-width:0;max-width:44ch}.facts>.wide{max-width:70ch}
dt{color:var(--dim);font-size:13px}dd{margin:0;overflow-wrap:anywhere}
.tag{display:inline-block;font:500 12px/1.5 var(--text);border:1px solid var(--dim);color:var(--dim);border-radius:3px;padding:0 6px;margin:2px 4px 2px 0}
.code+.tag{margin-left:6px}
.tag.warn{border-color:var(--warn);color:var(--warn)}
.missing{color:var(--warn);font-weight:600;overflow-wrap:anywhere}
.note,.how,.origin,.doc{margin-top:3px}
.ds-head .note{max-width:80ch;margin-bottom:14px}

/* origin mix */
.mixbox{margin-bottom:22px}.mixbox h3{font:600 15px var(--text);margin:0 0 8px}
.bar{display:flex;gap:2px;height:12px}
.bar span{background:var(--o);flex-basis:0;min-width:3px}
.bar span:first-child{border-radius:4px 0 0 4px}.bar span:last-child{border-radius:0 4px 4px 0}.bar span:only-child{border-radius:4px}
.legend{display:flex;flex-wrap:wrap;gap:4px;margin:8px 0 0 -8px}
.legend button{background:none;border:1px solid transparent;border-radius:5px;padding:2px 8px;font-size:14px}
.legend b{font-variant-numeric:tabular-nums}
.ds .legend button:hover{background:var(--soft)}
.legend button[aria-pressed=true]{background:var(--card);border-color:var(--ink)}
.mixbox .legend button,html:not(.js) .legend button{cursor:default;pointer-events:none}
.dot{display:inline-block;width:10px;height:10px;border-radius:50%;background:var(--o);margin-right:7px}
.tools{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center;margin:12px 0 0}
.tools input{background:var(--card);border:1px solid var(--line);border-radius:6px;padding:6px 10px;width:240px;max-width:100%}
.vlall,.vltoggle{background:var(--soft);border:0;border-radius:6px;padding:6px 12px}
.shown{color:var(--dim)}

/* tables */
.grid{width:100%;border-collapse:separate;border-spacing:0;background:var(--card);border:1px solid var(--line);border-radius:6px;margin:14px 0 0}
.grid th{text-align:left;font-weight:600;font-size:13px;color:var(--dim);padding:9px 12px;border-bottom:1px solid var(--line);background:var(--card)}
.grid th:first-child{border-top-left-radius:6px}.grid th:last-child{border-top-right-radius:6px}
.grid td{padding:10px 12px;vertical-align:top;border-top:1px solid var(--line);overflow-wrap:anywhere}
.grid thead+tbody tr:first-child td{border-top:0}
.idx td:first-child .code,.idx .ext{white-space:nowrap}
.vars{table-layout:fixed;border-top:4px solid var(--k)}
.vars thead th{position:sticky;top:0;z-index:2}
.vars th:nth-child(1){width:18%}.vars th:nth-child(2){width:19%}.vars th:nth-child(3){width:12%}.vars th:nth-child(4){width:21%}
.vars tbody tr:not(.vlhead):hover td{background:var(--soft)}
.vars tbody:target>tr:first-child td,.vars tr:target td,.idx tr:target td{background:var(--mark)}
.key{display:inline-block;font-size:12px;line-height:1.5;background:var(--k);color:#0f1f1a;border-radius:3px;padding:0 6px;margin:0 4px 0 6px;white-space:nowrap}
.vlhead td{padding-block:6px;border-top-style:dashed}
.vltoggle{padding:3px 10px;font-size:14px}.vltoggle em{font-style:normal;color:var(--dim);margin-left:4px}
.js .vltoggle::before{content:"\25BE";display:inline-block;margin-right:6px;transition:transform .15s}
.shut .vltoggle::before{transform:rotate(-90deg)}
html:not(.js) .vltoggle{pointer-events:none}
.vl td{font-size:14px;border-top-style:dashed}
.vl td:first-child{padding-left:26px}
.shut .vl,.shut .vlhead~.vlhead{display:none}
.where code{overflow-wrap:anywhere}.boxed{border-left:3px solid var(--line);padding-left:8px}
.or,.and{color:var(--dim);font-style:italic}
.terms{list-style:none;margin:3px 0 0;padding:0;font-size:14px}
.terms code,.termtable code,.where code{background:var(--soft);border-radius:3px;padding:1px 5px}
.terms li{margin:2px 0}

/* cards */
.cards{columns:370px;column-gap:16px}
.card{break-inside:avoid;background:var(--card);border:1px solid var(--line);border-radius:6px;padding:14px 16px;margin:0 0 16px}
.card:target,.display:target,.result:target{outline:3px solid var(--o4);outline-offset:-1px}
.card h3{font:700 17px/1.3 var(--text);margin:0;overflow-wrap:anywhere}.card h3.oid{font:600 13px var(--mono);color:var(--dim)}
.sub{display:flex;flex-wrap:wrap;gap:0 14px;color:var(--dim);font-size:13px;margin:2px 0 8px}
.nci{font-family:var(--mono);font-size:12px;color:var(--dim)}
.dict{margin:6px 0}
summary{cursor:pointer;font-size:14px;color:var(--dim);padding:3px 0}summary:hover{color:var(--ink)}
.termtable{width:100%;border-collapse:collapse;font-size:14px}
.termtable td{padding:5px 8px 5px 0;vertical-align:top;border-top:1px solid var(--line);overflow-wrap:anywhere}
.termtable td:first-child{max-width:190px}.termtable td:last-child{text-align:right;padding-right:0;font-size:13px}
.used p,.usedline{font-size:13px;margin:6px 0 0;color:var(--dim)}
.use{display:inline-block;margin-right:8px;overflow-wrap:anywhere}
pre{font:13px/1.55 var(--mono);background:var(--deep);color:var(--ondeep);border-radius:5px;padding:12px 14px;margin:6px 0;white-space:pre-wrap;overflow-wrap:anywhere;tab-size:4}
h5{font:600 13px var(--text);color:var(--dim);margin:14px 0 2px}
.display{background:var(--card);border:1px solid var(--line);border-radius:6px;margin:0 0 20px}
.display>header{padding:18px 20px;background:var(--soft);border-radius:6px 6px 0 0}
.display h3{font:700 24px/1.2 var(--disp);margin:0 0 4px}
.result{padding:18px 20px}.result+.result{border-top:1px solid var(--line)}
.result h4{font:600 17px/1.35 var(--text);margin:0 0 12px;max-width:75ch}
.result>.txt{max-width:85ch}

/* search and preview */
#find{width:min(680px,calc(100vw - 24px));max-height:min(74vh,720px);margin:9vh auto auto;border:0;border-radius:10px;padding:0;background:var(--card);color:var(--ink);box-shadow:0 24px 80px rgba(0,0,0,.5);overflow:auto}
#find::backdrop{background:rgba(6,18,14,.62)}
#find-q{position:sticky;top:0;width:100%;border:0;border-bottom:1px solid var(--line);background:var(--card);padding:17px 20px;font-size:19px;outline:0}
#find-n{margin:8px 20px;color:var(--dim);font-size:13px}
#find-r a{display:grid;grid-template-columns:78px minmax(0,1fr);gap:0 10px;padding:8px 20px;color:inherit;text-decoration:none}
#find-r a[aria-selected=true]{background:var(--soft);box-shadow:inset 4px 0 0 var(--o3)}
#find-r em{font-style:normal;color:var(--dim);font-size:13px;line-height:22px}
#find-r b{font:700 14px/22px var(--mono);overflow-wrap:anywhere}
#find-r small{grid-column:2;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#peek{position:fixed;z-index:5;width:380px;max-height:340px;overflow:auto;background:var(--card);border-radius:8px;box-shadow:0 0 0 1px var(--line),0 16px 44px rgba(0,0,0,.32)}
#peek .card{border:0;margin:0}

@media screen and (max-width:1080px){
body{display:block}
#rail{position:sticky;z-index:4;height:auto;max-height:100vh;padding:10px 16px;display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.rail-top{flex:1;min-width:0}.brand{padding:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.js #menu{display:block}#open-find{width:auto;margin:0}#open-find kbd{display:none}
#rail-body{width:100%}.js #rail-body{display:none}.js #rail.open #rail-body{display:block}
html:not(.js) #rail{position:static}
.hero{border:0}html{scroll-padding-top:68px}.vars thead th{top:56px}
}
@media screen and (max-width:760px){
.tile{width:calc((100vw - 32px - 12px)/3);min-width:98px;height:120px}.tile b{font-size:36px}.tile.long b{font-size:20px;line-height:2}.tile.xlong b{font-size:17px}
.grid thead{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
.grid,.grid tbody,.grid tr{display:block}
.grid td{display:block;border:0;padding:3px 14px}.grid td:empty{display:none}
.grid td[data-h]::before{content:attr(data-h);display:block;font-size:12px;color:var(--dim)}
.grid td[data-h]:first-child::before{content:none}
.grid tr{padding:10px 0;border-top:1px solid var(--line)}.grid thead+tbody tr:first-child{border-top:0}
.vl td,.vl td:first-child{padding-left:28px}
.cards{columns:auto}
}
@media (prefers-reduced-motion:reduce){*{transition:none!important}.tile:hover{transform:none}}
@media print{
body{display:block;font-size:10pt;background:#fff}
small,.terms,.termtable,.vl td{font-size:9pt}
#rail,.tools,.skip,#peek,#find{display:none!important}
.hero{padding:16px}.page{padding:0}.grid{font-size:8.5pt}.grid td,.grid th{padding:5px 7px}.block{margin-top:24px}.vars thead th{position:static}
.tile,.plate,.key,.bar span,.dot,.hero,pre{print-color-adjust:exact;-webkit-print-color-adjust:exact}
tr{break-inside:avoid}.ds-head{break-after:avoid}.shut .vl{display:table-row}
}
]]></xsl:text></xsl:template>

  <!-- =============================== js =============================== -->

  <xsl:template name="js"><xsl:text><![CDATA[
(function(){
"use strict";
var $=function(s,r){return (r||document).querySelector(s)},$$=function(s,r){return Array.prototype.slice.call((r||document).querySelectorAll(s))};
var root=document.documentElement;
function byHash(h){try{return document.getElementById(decodeURIComponent(h.slice(1)))}catch(e){return document.getElementById(h.slice(1))}}

/* theme */
$("#theme").addEventListener("click",function(){
  var now=root.getAttribute("data-theme")||(matchMedia("(prefers-color-scheme:dark)").matches?"dark":"light");
  var next=now==="dark"?"light":"dark";
  root.setAttribute("data-theme",next);
  try{localStorage.setItem("define-theme",next)}catch(e){}
});

/* small-screen contents */
var rail=$("#rail"),menu=$("#menu");
function setMenu(open){rail.classList.toggle("open",open);menu.setAttribute("aria-expanded",open)}
menu.addEventListener("click",function(){setMenu(!rail.classList.contains("open"))});
rail.addEventListener("click",function(e){if(e.target.closest("a"))setMenu(false)});

/* value-level rows */
function shut(body,yes){body.classList.toggle("shut",yes);$$(".vltoggle",body).forEach(function(b){b.setAttribute("aria-expanded",!yes)})}
$$(".vltoggle").forEach(function(b){b.addEventListener("click",function(){var t=b.closest("tbody");shut(t,!t.classList.contains("shut"))})});

/* per-dataset filters: text and origin */
$$(".ds").forEach(function(ds){
  var rows=$$(".vars>tbody",ds),q=$(".rowfilter",ds),out=$(".shown",ds),cat=null,texts=null;
  if(!q)return;
  function apply(){
    var s=q.value.trim().toLowerCase(),n=0;
    if(s&&!texts)texts=rows.map(function(r){return r.textContent.toLowerCase()});
    rows.forEach(function(r,i){var ok=(!cat||r.dataset.cat===cat)&&(!s||texts[i].indexOf(s)>=0);r.hidden=!ok;if(ok)n++});
    out.textContent=(s||cat)?n+" of "+rows.length+" variables shown":"";
  }
  q.addEventListener("input",apply);
  var chips=$$(".legend button",ds);
  function press(){chips.forEach(function(c){c.setAttribute("aria-pressed",c.dataset.cat===cat)})}
  press();
  chips.forEach(function(c){c.addEventListener("click",function(){cat=cat===c.dataset.cat?null:c.dataset.cat;press();apply()})});
  ds.clearFilter=function(){q.value="";cat=null;press();apply()};
  var all=$(".vlall",ds);
  if(all)all.addEventListener("click",function(){
    var hide=all.textContent.indexOf("Hide")===0;
    rows.forEach(function(r){if($(".vltoggle",r))shut(r,hide)});
    all.textContent=hide?"Show value level":"Hide value level";
  });
});
$$(".mixbox .legend button").forEach(function(b){b.tabIndex=-1});

/* a link must never lead to something a filter or a closed list hides */
function reveal(el){
  if(!el)return;
  var body=el.closest("tbody"),ds=el.closest(".ds");
  if(ds&&body&&body.hidden)ds.clearFilter();
  if(body&&el!==body)shut(body,false);
  if(el.classList.contains("card"))$$("details:not(.used)",el).forEach(function(d){d.open=true});
}
document.addEventListener("click",function(e){var a=e.target.closest('a[href^="#"]');if(a&&a.hash.length>1){hidePeek();reveal(byHash(a.hash))}},true);
function onHash(){var el=location.hash.length>1&&byHash(location.hash);if(el){reveal(el);el.scrollIntoView()}}
addEventListener("hashchange",onHash);onHash();

/* where am I */
var links={};$$('#rail li a[href^="#"]').forEach(function(a){links[a.getAttribute("href").slice(1)]=a});
if("IntersectionObserver" in window){
  var current=null,io=new IntersectionObserver(function(es){es.forEach(function(e){
    if(!e.isIntersecting)return;
    var a=links[e.target.id]||links[encodeURI(e.target.id)];
    if(current&&current!==a)current.removeAttribute("aria-current");
    if(a&&a!==current){a.setAttribute("aria-current","true");
      if(rail.scrollHeight>rail.clientHeight&&innerWidth>1080){var y=a.offsetTop;if(y<rail.scrollTop+60||y>rail.scrollTop+rail.clientHeight-60)rail.scrollTop=y-rail.clientHeight/2}}
    current=a||null;
  })},{rootMargin:"-15% 0px -80% 0px"});
  $$(".hero,.block,.display").forEach(function(s){io.observe(s)});
}

/* preview a codelist or method without leaving the row */
var peek=$("#peek"),timer=0,anchor=null;
function hidePeek(){clearTimeout(timer);peek.hidden=true;anchor=null}
function showPeek(a){
  var card=byHash(a.hash);if(!card)return;
  var c=card.cloneNode(true);c.removeAttribute("id");
  $$("details",c).forEach(function(d){if(d.classList.contains("used"))d.remove();else d.open=true});
  peek.textContent="";peek.appendChild(c);peek.hidden=false;peek.scrollTop=0;anchor=a;
  var r=a.getBoundingClientRect(),w=peek.offsetWidth,h=peek.offsetHeight;
  peek.style.left=Math.max(8,Math.min(r.left,innerWidth-w-8))+"px";
  peek.style.top=(r.bottom+h+10>innerHeight&&r.top>h+10?r.top-h-4:Math.min(r.bottom+4,Math.max(8,innerHeight-h-8)))+"px";
}
if(matchMedia("(hover:hover)").matches)document.addEventListener("mouseover",function(e){
  var a=e.target.closest("a.peek");
  if(a){clearTimeout(timer);if(a!==anchor)timer=setTimeout(showPeek,220,a)}
  else if(peek.contains(e.target))clearTimeout(timer);
  else{clearTimeout(timer);if(anchor)timer=setTimeout(hidePeek,220)}
});
addEventListener("scroll",function(){if(anchor)hidePeek()},{passive:true});

/* search */
var dlg=$("#find"),q=$("#find-q"),list=$("#find-r"),count=$("#find-n"),index=null,sel=0,MAX=60;
function openFind(){
  if(!index)index=$$("[data-find]").map(function(e){var t=e.dataset.t,d=e.dataset.d||"";return{id:e.id,k:e.dataset.find,t:t,d:d,tl:t.toLowerCase(),dl:d.toLowerCase()}});
  hidePeek();if(!dlg.open)dlg.showModal();q.select();search();
}
function score(x,s){
  var name=x.tl.slice(x.k==="Variable"?x.tl.indexOf(".")+1:0);
  if(name===s||x.tl===s)return x.k==="Dataset"?0:1;
  if(name.indexOf(s)===0||x.tl.indexOf(s)===0)return 2;
  if(x.tl.indexOf(s)>=0)return 3;
  return x.dl.indexOf(s)>=0?4:9;
}
function search(){
  var s=q.value.trim().toLowerCase(),hits=[];
  if(s)hits=index.map(function(x,i){return[score(x,s),i,x]}).filter(function(h){return h[0]<9}).sort(function(a,b){return a[0]-b[0]||a[1]-b[1]});
  list.textContent="";sel=0;
  count.textContent=!s?"Type a name or a word from a label.":!hits.length?"Nothing here matches \u201C"+q.value.trim()+"\u201D.":hits.length>MAX?"First "+MAX+" of "+hits.length+" matches":hits.length+(hits.length===1?" match":" matches");
  hits.slice(0,MAX).forEach(function(h){
    var x=h[2],a=document.createElement("a");a.href="#"+encodeURIComponent(x.id);a.tabIndex=-1;
    [["em",x.k],["b",x.t],["small",x.d]].forEach(function(p){if(p[1]){var n=document.createElement(p[0]);n.textContent=p[1];a.appendChild(n)}});
    a.addEventListener("click",function(){dlg.close()});
    list.appendChild(a);
  });
  mark(0);
}
function mark(i){var as=list.children;if(!as.length)return;if(as[sel])as[sel].removeAttribute("aria-selected");sel=(i+as.length)%as.length;as[sel].setAttribute("aria-selected","true");as[sel].scrollIntoView({block:"nearest",behavior:"instant"})}
q.addEventListener("input",search);
q.addEventListener("keydown",function(e){
  if(e.key==="ArrowDown"){e.preventDefault();mark(sel+1)}
  else if(e.key==="ArrowUp"){e.preventDefault();mark(sel-1)}
  else if(e.key==="Enter"&&list.children[sel]){e.preventDefault();list.children[sel].click()}
});
dlg.addEventListener("click",function(e){if(e.target===dlg)dlg.close()});
$("#open-find").addEventListener("click",openFind);
document.addEventListener("keydown",function(e){
  if(e.key==="Escape"){hidePeek();return}
  var typing=/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName||"");
  if((e.key==="/"&&!typing&&!e.ctrlKey&&!e.metaKey&&!e.altKey)||((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k")){e.preventDefault();openFind()}
});

/* paper shows everything */
var closed=[];
addEventListener("beforeprint",function(){closed=$$("details:not([open])");closed.forEach(function(d){d.open=true})});
addEventListener("afterprint",function(){closed.forEach(function(d){d.open=false})});
})();
]]></xsl:text></xsl:template>
</xsl:stylesheet>
