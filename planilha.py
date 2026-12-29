"""Edição do .xlsx direto no XML, sem regravar o arquivo inteiro.

Bibliotecas que reescrevem a planilha perdem gráficos e formatações. Aqui só mudam as abas que recebem
linhas, os estilos (vermelho) e os comentários; o resto do pacote continua byte a byte igual.
"""
import os, re, zipfile
from datetime import date, datetime
from xml.sax.saxutils import escape

RED_RGB = 'FFFFC7CE'


def col_idx(c):
    n = 0
    for ch in c:
        n = n * 26 + ord(ch) - 64
    return n


class Pacote:
    def __init__(self, path):
        with zipfile.ZipFile(path) as z:
            self.order = [i.filename for i in z.infolist()]
            self.parts = {n: z.read(n) for n in self.order}
        self.changed = set()

    def get(self, n):
        return self.parts[n].decode('utf-8')

    def put(self, n, s):
        if n not in self.parts:
            self.order.append(n)
        self.parts[n] = s.encode('utf-8') if isinstance(s, str) else s
        self.changed.add(n)

    def save(self, path):
        tmp = path + '.tmp'
        with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as z:
            for n in self.order:
                z.writestr(n, self.parts[n])
        os.replace(tmp, path)

    # --- mapas do workbook ---
    def sheet_paths(self):
        wb, rels = self.get('xl/workbook.xml'), self.get('xl/_rels/workbook.xml.rels')
        rid2t = dict(re.findall(r'Id="(rId\d+)"[^>]*Target="([^"]+)"', rels))
        rid2t.update({a: b for b, a in re.findall(r'Target="([^"]+)"[^>]*Id="(rId\d+)"', rels)})
        out = {}
        for name, rid in re.findall(r'<sheet [^>]*name="([^"]+)"[^>]*r:id="(rId\d+)"', wb):
            out[name] = 'xl/' + rid2t[rid].lstrip('/').replace('xl/', '')
        return out


class Estilos:
    def __init__(self, pk):
        self.pk = pk
        self.xml = pk.get('xl/styles.xml')
        self.red_fill = None
        self.cache = {}
        m = re.search(r'<cellXfs count="(\d+)">(.*?)</cellXfs>', self.xml, re.S)
        self.xfs = re.findall(r'<xf [^>]*?/>|<xf [^>]*?>.*?</xf>', m.group(2), re.S)
        fills = re.search(r'<fills count="(\d+)">(.*?)</fills>', self.xml, re.S)
        allf = re.findall(r'<fill>.*?</fill>', fills.group(2), re.S)
        for i, f in enumerate(allf):  # reaproveita o vermelho claro se já existir (reexecução)
            if RED_RGB in f:
                self.red_fill = i
        if self.red_fill is None:
            self.red_fill = len(allf)
            nf = f'<fill><patternFill patternType="solid"><fgColor rgb="{RED_RGB}"/><bgColor rgb="{RED_RGB}"/></patternFill></fill>'
            self.xml = self.xml.replace(fills.group(0), f'<fills count="{len(allf) + 1}">{fills.group(2)}{nf}</fills>')

    def _add(self, xf):
        self.xfs.append(xf)
        return len(self.xfs) - 1

    def red(self, s):
        key = ('red', s)
        if key not in self.cache:
            base = self.xfs[int(s)]
            if f'fillId="{self.red_fill}"' in base:
                self.cache[key] = int(s)
            else:
                xf = re.sub(r'fillId="\d+"', f'fillId="{self.red_fill}"', base, 1)
                if 'applyFill' not in xf:
                    xf = xf.replace('<xf ', '<xf applyFill="1" ', 1)
                self.cache[key] = self._add(xf)
        return self.cache[key]

    def flush(self):
        m = re.search(r'<cellXfs count="\d+">.*?</cellXfs>', self.xml, re.S)
        self.xml = self.xml.replace(m.group(0), f'<cellXfs count="{len(self.xfs)}">{"".join(self.xfs)}</cellXfs>')
        self.pk.put('xl/styles.xml', self.xml)


ROW_RE = re.compile(r'<row r="(\d+)"[^>]*?(?:/>|>.*?</row>)', re.S)
CELL_RE = re.compile(r'<c r="([A-Z]+)(\d+)"([^>]*?)(?:/>|>(.*?)</c>)', re.S)


class Aba:
    """Edição de células de uma aba por substituição textual (preserva o resto do XML)."""

    def __init__(self, pk, path):
        self.pk, self.path = pk, path
        self.xml = pk.get(path)
        m = re.search(r'<sheetData>(.*)</sheetData>|<sheetData/>', self.xml, re.S)
        self.rows = {int(r.group(1)): r.group(0) for r in ROW_RE.finditer(m.group(1) or '')}
        self.comments = []
        self.originais = set(self.rows)  # linhas que já existiam (com estilo próprio)

    def style_of(self, ref_row, col):
        row = self.rows.get(ref_row, '')
        m = re.search(rf'<c r="{col}{ref_row}"[^>]*?s="(\d+)"', row)
        return m.group(1) if m else None

    def shift_from(self, start, k):
        """Desloca as linhas >= start em k posições (abre espaço antes do TOTAL)."""
        new = {}
        for r, x in self.rows.items():
            if r >= start:
                x = re.sub(r'<row r="\d+"', f'<row r="{r + k}"', x, 1)
                x = re.sub(r'(<c r="[A-Z]+)(\d+)"', lambda m: f'{m.group(1)}{int(m.group(2)) + k}"', x)
                new[r + k] = x
            else:
                new[r] = x
        self.rows = new
        self.originais = {(r + k if r >= start else r) for r in self.originais}

    def set(self, r, col, value, style, kind):
        row = self.rows.get(r) or f'<row r="{r}"></row>'
        if row.endswith('/>'):
            row = row[:-2] + '></row>'
        sattr = f' s="{style}"' if style not in (None, 'None') else ''
        if value is None:
            cell = f'<c r="{col}{r}"{sattr}/>'
        elif kind == 'n':
            cell = f'<c r="{col}{r}"{sattr}><v>{repr(float(value))}</v></c>'
        else:
            cell = f'<c r="{col}{r}"{sattr} t="inlineStr"><is><t xml:space="preserve">{escape(str(value))}</t></is></c>'
        cells = [(m.group(1), m.group(0)) for m in CELL_RE.finditer(row)]
        cells = [c for c in cells if c[0] != col] + [(col, cell)]
        cells.sort(key=lambda c: col_idx(c[0]))
        head = re.match(r'<row [^>]*>', row).group(0)
        self.rows[r] = head + ''.join(c[1] for c in cells) + '</row>'

    def comment(self, ref, text):
        self.comments.append((ref, text))

    def flush(self):
        body = ''.join(self.rows[r] for r in sorted(self.rows))
        self.xml = re.sub(r'<sheetData>.*</sheetData>|<sheetData/>', lambda m: f'<sheetData>{body}</sheetData>', self.xml, 1, re.S)
        dim = re.search(r'<dimension ref="([A-Z]+)(\d+):([A-Z]+)(\d+)"/>', self.xml)
        if dim and self.rows and max(self.rows) > int(dim.group(4)):
            self.xml = self.xml.replace(dim.group(0), f'<dimension ref="{dim.group(1)}{dim.group(2)}:{dim.group(3)}{max(self.rows)}"/>')
        self.pk.put(self.path, self.xml)


def add_comments(pk, aba, autor='Automação despesas'):
    if not aba.comments:
        return
    n = re.search(r'sheet(\d+)\.xml', aba.path).group(1)
    cpath, vpath = f'xl/comments/comment{n}.xml', f'xl/drawings/vmlDrawing{n}.vml'
    old = {}
    if cpath in pk.parts:  # reexecução: mantém comentários anteriores (inclusive editados por humanos)
        for ref, body in re.findall(r'<comment ref="([A-Z]+\d+)"[^>]*>(.*?)</comment>', pk.get(cpath), re.S):
            old[ref] = body
    for ref, text in aba.comments:
        if ref not in old:
            old[ref] = f'<text><t xml:space="preserve">{escape(text)}</t></text>'
    refs = sorted(old, key=lambda x: (int(re.sub(r'\D', '', x)), col_idx(re.sub(r'\d', '', x))))
    cxml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><comments xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<authors><author>{escape(autor)}</author></authors><commentList>'
            + ''.join(f'<comment ref="{r}" authorId="0">{old[r]}</comment>' for r in refs) + '</commentList></comments>')
    shapes = []
    for i, r in enumerate(refs):
        c, row = col_idx(re.sub(r'\d', '', r)) - 1, int(re.sub(r'\D', '', r)) - 1
        shapes.append(
            f'<v:shape id="_x0000_s{1025 + i}" type="#_x0000_t202" style="position:absolute;margin-left:80pt;margin-top:2pt;'
            f'width:320pt;height:130pt;z-index:{i + 1};visibility:hidden" fillcolor="#ffffe1" o:insetmode="auto">'
            '<v:fill color2="#ffffe1"/><v:shadow color="black" obscured="t"/><v:path o:connecttype="none"/>'
            '<v:textbox style="mso-direction-alt:auto"><div style="text-align:left"></div></v:textbox>'
            f'<x:ClientData ObjectType="Note"><x:MoveWithCells/><x:SizeWithCells/><x:AutoFill>False</x:AutoFill>'
            f'<x:Row>{row}</x:Row><x:Column>{c}</x:Column></x:ClientData></v:shape>')
    vml = ('<xml xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office" '
           'xmlns:x="urn:schemas-microsoft-com:office:excel"><o:shapelayout v:ext="edit"><o:idmap v:ext="edit" data="' + n + '"/>'
           '</o:shapelayout><v:shapetype id="_x0000_t202" coordsize="21600,21600" o:spt="202" path="m,l,21600r21600,l21600,xe">'
           '<v:stroke joinstyle="miter"/><v:path gradientshapeok="t" o:connecttype="rect"/></v:shapetype>' + ''.join(shapes) + '</xml>')
    pk.put(cpath, cxml)
    pk.put(vpath, vml)
    relp = aba.path.replace('worksheets/', 'worksheets/_rels/') + '.rels'
    rels = pk.get(relp) if relp in pk.parts else \
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"></Relationships>'
    if 'Id="rIdCmt"' not in rels:
        rels = rels.replace('</Relationships>',
                            '<Relationship Id="rIdCmt" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments" '
                            f'Target="../comments/comment{n}.xml"/>'
                            '<Relationship Id="rIdVml" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/vmlDrawing" '
                            f'Target="../drawings/vmlDrawing{n}.vml"/></Relationships>')
        pk.put(relp, rels)
        x = pk.get(aba.path)
        if '<legacyDrawing' not in x:
            if '<drawing ' in x:
                x = re.sub(r'(<drawing [^>]*/>)', r'\1<legacyDrawing r:id="rIdVml"/>', x, 1)
            else:
                x = x.replace('</worksheet>', '<legacyDrawing r:id="rIdVml"/></worksheet>')
            if 'xmlns:r=' not in x:  # planilhas simples não declaram o prefixo usado em r:id
                x = x.replace('<worksheet ', '<worksheet xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" ', 1)
            pk.put(aba.path, x)
    ct = pk.get('[Content_Types].xml')
    if 'Extension="vml"' not in ct:
        ct = ct.replace('<Override ', '<Default ContentType="application/vnd.openxmlformats-officedocument.vmlDrawing" Extension="vml"/><Override ', 1)
    if f'/xl/comments/comment{n}.xml' not in ct:
        ct = ct.replace('</Types>', '<Override ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.comments+xml" '
                                    f'PartName="/xl/comments/comment{n}.xml"/></Types>')
    pk.put('[Content_Types].xml', ct)


def parse_data(v, ano):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, str):
        m = re.match(r'\s*(\d{1,2})/(\d{1,2})', v)
        if m:
            try:
                return date(ano, int(m.group(2)), int(m.group(1)))
            except ValueError:
                return None
    return None


def norm(s):
    return re.sub(r'\s+', ' ', str(s or '')).strip().upper()
