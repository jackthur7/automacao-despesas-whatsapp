"""Índice dos anexos do ZIP no período, com texto extraído e cache por hash."""
import json, os, re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from chatzip import ChatZip, extract_text, sha256


def pix_id(text):
    t = re.sub(r'\s+', '', text or '')
    ids = re.findall(r'E\d{20}[A-Za-z0-9]{11}', t)
    return ids[-1] if ids else None


def grab(text, pats):
    t = re.sub(r'\s+', ' ', text or '')
    for p in pats:
        m = re.search(p, t)
        if m:
            return m.group(1).strip(' .:-')
    return ''


ORIG_PATS = [r'Quem vai pagar Nome (.+?) CPF', r'Quem pagou Nome (.+?) (?:CPF|Institui)', r'Origem Nome (.+?) Institui',
             r'Empresa: (.+?) Dados', r'Pagador:? ([A-Z][a-zA-Z ]+?) Ag', r'Nome do Pagador (.+?) CPF']
DEST_PATS = [r'entregadora\) (.+?), CNPJ', r'Quem vai receber Nome (?:\| )?(.+?) CPF', r'Quem recebeu Nome (.+?) CPF', r'Dados de quem recebeu Nome: (.+?) CPF',
             r'Destino (?:\S+ )?Nome (.+?) (?:CPF|CNPJ|Institui)', r'Razão Social (.+?) Benefici', r'Favorecido (.+?) Código',
             r'Beneficiário (.+?) Data']


class Fonte:
    """Índice dos anexos do ZIP no período, com texto extraído (cache por hash)."""

    def __init__(self, zpath, cache_path, periodo, threads=8):
        self.cz = ChatZip(zpath)
        self.cache = {}
        if os.path.exists(cache_path):
            with open(cache_path, encoding='utf-8') as f:
                self.cache = json.load(f)
        self.cache_path = cache_path
        d0, d1 = (datetime.strptime(x, '%d/%m/%Y') for x in periodo)
        d1 = d1.replace(hour=23, minute=59, second=59)
        self.msgs = [m for m in self.cz.messages if d0 <= m['dt'] <= d1]
        self.att = {}
        for i, m in enumerate(self.msgs):
            for ref in m['attachments']:
                info, how = self.cz.resolve(ref)
                pref = ref[:8]
                rec = dict(ref=ref, method=how, msg=m, idx=i, info=info)
                if info is not None:
                    rec['sha'] = sha256(self.cz.read(info))
                self.att[pref] = rec
        pend = {}
        for rec in self.att.values():
            if rec['info'] is not None and rec['sha'] not in self.cache:
                pend[rec['sha']] = rec
        def work(rec):
            ext = rec['ref'].rsplit('.', 1)[-1].lower()
            return rec['sha'], (extract_text(self.cz.read(rec['info']), ext)[0] if ext not in ('opus', 'mp4', 'vcf') else '')
        with ThreadPoolExecutor(threads) as ex:
            for h, t in ex.map(work, pend.values()):
                self.cache[h] = t
        for rec in self.att.values():
            if rec['info'] is not None:
                rec['text'] = self.cache[rec['sha']]
        with open(cache_path, 'w', encoding='utf-8') as f:
            json.dump(self.cache, f, ensure_ascii=False)

    def ref(self, prefs):
        out = []
        for p in prefs:
            r = self.att[p]
            out.append(f"L{r['msg']['line']} {r['msg']['dt']:%d/%m %H:%M} {r['msg']['author']}: {r['ref']} [{r['method']}]")
        return ' | '.join(out)


def chave(item, fonte):
    prim = fonte.att[item['att'][0]]
    pid = pix_id(prim.get('text'))
    return ('PIX:' + pid) if pid else ('SHA256:' + prim['sha'][:16])
