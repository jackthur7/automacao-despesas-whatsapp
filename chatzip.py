"""Leitura do ZIP exportado do WhatsApp: mensagens, vínculo com anexos, extração de texto/OCR."""
import hashlib, os, re, subprocess, tempfile, unicodedata, zipfile
from datetime import datetime

MSG_RE = re.compile(r'^‎?\[(\d{2}/\d{2}/\d{4}), (\d{2}:\d{2}:\d{2})\] ([^:]+): (.*)$')
ATT_RE = re.compile(r'<anexado: ([^>]+)>')


def nfc(s):
    return unicodedata.normalize('NFC', s)


def fix_name(info):
    """Nome real do arquivo. Sem a flag UTF-8, o zipfile decodifica em cp437; recupera os bytes UTF-8."""
    n = info.filename
    if not info.flag_bits & 0x800:
        try:
            n = n.encode('cp437').decode('utf-8')
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    return nfc(n)


class ChatZip:
    def __init__(self, path):
        self.path = path
        self.z = zipfile.ZipFile(path)
        self.infos = {}            # nome corrigido (NFC) -> ZipInfo
        self.raw = {}              # nome cru -> ZipInfo
        self.by_prefix_ext = {}    # (prefixo numérico, extensão) -> [ZipInfo]
        chat = None
        for i in self.z.infolist():
            if i.is_dir():
                continue
            name = fix_name(i)
            self.infos[name] = i
            self.raw[i.filename] = i
            if name.endswith('_chat.txt'):
                chat = i
            m = re.match(r'^(\d{8})-.*\.([A-Za-z0-9]+)$', name)
            if m:
                self.by_prefix_ext.setdefault((m.group(1), m.group(2).lower()), []).append(i)
        self.chat_text = self.z.read(chat).decode('utf-8')
        self.messages = self._parse()

    def _parse(self):
        msgs = []
        for ln, line in enumerate(self.chat_text.splitlines(), 1):
            m = MSG_RE.match(line)
            if m:
                d, t, author, body = m.groups()
                msgs.append(dict(line=ln, dt=datetime.strptime(d + ' ' + t, '%d/%m/%Y %H:%M:%S'),
                                 author=author.strip(), body=body))
            elif msgs:  # continuação de mensagem multilinha
                msgs[-1]['body'] += '\n' + line
        for m in msgs:
            m['attachments'] = ATT_RE.findall(m['body'])
            text = ATT_RE.sub('', m['body']).replace('‎', '').strip()
            text = re.sub(r'^\S+\.pdf • \d+ página(s)?\s*', '', text)  # "file.pdf • 1 página"
            m['text'] = text.strip()
            m['omitted'] = 'documento omitido' in m['body'] or 'imagem ocultada' in m['body']
        return msgs

    def resolve(self, ref):
        """Retorna (ZipInfo, método) ou (None, motivo)."""
        if ref in self.raw:
            return self.raw[ref], 'nome exato'
        if nfc(ref) in self.infos:
            return self.infos[nfc(ref)], 'nome exato após corrigir codificação do ZIP'
        m = re.match(r'^(\d{8})-.*\.([A-Za-z0-9]+)$', nfc(ref))
        if m:
            cands = self.by_prefix_ext.get((m.group(1), m.group(2).lower()), [])
            if len(cands) == 1:
                return cands[0], 'prefixo+extensão'
            if len(cands) > 1:
                return None, 'prefixo+extensão ambíguo (%d arquivos)' % len(cands)
        return None, 'não encontrado no ZIP'

    def read(self, info):
        return self.z.read(info)


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def extract_text(data, ext):
    """Texto de PDF (pdftotext) ou OCR local (tesseract por+eng) para imagens e PDFs digitalizados."""
    ext = ext.lower()
    if ext == 'txt':  # usado pelo exemplo e pelos testes, que não dependem de OCR
        return data.decode('utf-8'), 'texto'
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, 'f.' + ext)
        with open(p, 'wb') as f:
            f.write(data)
        if ext == 'pdf':
            out = subprocess.run(['pdftotext', '-layout', p, '-'], capture_output=True, text=True).stdout
            if len(out.strip()) >= 40:
                return out, 'pdftotext'
            subprocess.run(['pdftoppm', '-r', '300', '-png', p, os.path.join(td, 'pg')], capture_output=True)
            pages = sorted(f for f in os.listdir(td) if f.startswith('pg'))
            txt = ''.join(_ocr(os.path.join(td, f)) for f in pages)
            return txt, 'ocr-pdf'
        if ext in ('jpg', 'jpeg', 'png', 'webp'):
            return _ocr(p), 'ocr'
    return '', 'sem extração'


def _ocr(path):
    return subprocess.run(['tesseract', path, '-', '-l', 'por+eng', '--psm', '6'],
                          capture_output=True, text=True).stdout
