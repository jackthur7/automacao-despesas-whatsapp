"""Regras de classificação dos comprovantes enviados no grupo.

Gera itens no formato usado pelo gravador: k='D', att, data, valor, pag, desc, placa, mot, duv{col: motivo}, nota.
Colunas com dúvida ficam em branco e vermelhas (B VALOR, C PAGANTE, D DESCRIÇÃO, E PLACA, F MOTORISTA).
"""
import re, unicodedata
from datetime import datetime, timedelta

MESES = {'JAN': 1, 'FEV': 2, 'MAR': 3, 'ABR': 4, 'MAI': 5, 'JUN': 6, 'JUL': 7, 'AGO': 8, 'SET': 9, 'OUT': 10, 'NOV': 11, 'DEZ': 12}
# Preenchidos por configurar() a partir do config.json: nada específico da empresa fica no código.
AUTORES, PLACA_ATUAL, ALIAS, TITULARES, FORNECEDORES = {}, {}, {}, {}, {}
MOTORISTAS, PAGANTES, TITULARES_AMBIGUOS = [], [], []
NAO_MOTORISTA = set()
STMT = None

EMPRESAS_TOK = re.compile(r'(?i)\b(LTDA|S\.?A\.?|ME|EIRELI|POSTO|COMERCIO|COMÉRCIO|AUTO|PECAS|PEÇAS|DISTRIBUI|TRANSPORT|SEGUROS|'
                          r'ASSISTENCIA|PNEUS|TRUCK|CENTER|COMBUST|PETROLEO|PETRÓLEO|SOLUC|SERVIC|INSTITUI|BANCO|CIA|DIESEL|FREIOS|MOLAS)\b')


def sem_acento(s):
    return ''.join(c for c in unicodedata.normalize('NFD', s or '') if unicodedata.category(c) != 'Mn').upper()


def configurar(cfg):
    """Carrega nomes, contas, placas e fornecedores do arquivo de configuração."""
    global STMT
    for destino, chave in ((AUTORES, 'autores'), (PLACA_ATUAL, 'placa_atual'), (ALIAS, 'alias_motoristas'),
                           (TITULARES, 'titulares'), (FORNECEDORES, 'fornecedores')):
        destino.clear()
        destino.update(cfg.get(chave, {}))
    MOTORISTAS[:] = cfg.get('motoristas', [])
    PAGANTES[:] = cfg['pagantes']
    TITULARES_AMBIGUOS[:] = cfg.get('titulares_ambiguos', [])
    NAO_MOTORISTA.clear()
    NAO_MOTORISTA.update({sem_acento(p) for p in PAGANTES} | {'PAGOU', 'DE', 'DO', 'DA'})
    nomes = '|'.join(re.escape(n) for p in PAGANTES for n in {p, sem_acento(p)})
    STMT = re.compile(rf'(?i)\b({nomes})\s+pagou\b|\beu paguei\b|\bpaguei\b|\bpagou\b')


def num(s):
    s = (s or '').strip().replace(' ', '')
    if not re.fullmatch(r'\d{1,3}(\.\d{3})*,\d{2}|\d+,\d{2}', s):
        return None
    return float(s.replace('.', '').replace(',', '.'))


def flat(t):
    return re.sub(r'\s+', ' ', t or '')


def g(p, t, i=1, flags=0):
    m = re.search(p, t, flags)
    return m.group(i).strip() if m else None


def parse_doc(text):
    """Identifica o comprovante e extrai valor, data, pagador, favorecido, ID e se é pagamento efetivado."""
    t = flat(text)
    d = dict(tipo=None, valor=None, quando=None, pagador=None, favorecido=None, fav_pessoa=False, pix=None, efetivo=True)
    pid = re.findall(r'E\d{20}[A-Za-z0-9]{11}', re.sub(r'\s', '', t))
    d['pix'] = pid[-1] if pid else None

    def data_br(p):
        m = re.search(p, t)
        if not m:
            return None
        try:
            return datetime.strptime(m.group(1), '%d/%m/%Y')
        except ValueError:
            return None

    if 'aguardando aprova' in t:
        d.update(tipo='inter_aguardando', valor=num(g(r'aprovação R\$ ?([\d.,]+)', t)), quando=data_br(r'(\d{2}/\d{2}/\d{4})'),
                 pagador=g(r'Quem vai pagar Nome (.+?) CPF', t), favorecido=g(r'Quem vai receber Nome (?:\| )?(.+?) CPF', t))
        d['fav_pessoa'] = bool(re.search(r'Quem vai receber Nome .{3,60}? CPF/CNPJ \*', t))
    elif 'Confirmação de Operação' in t:
        d.update(tipo='bradesco_op', valor=num(g(r'Valor: R\$ ([\d.,]+)', t)), quando=data_br(r'Data da operação: (\d{2}/\d{2}/\d{4})'),
                 pagador=g(r'Empresa: (.+?) Dados', t), favorecido=g(r'Dados de quem recebeu Nome: (.+?) CPF', t))
        d['fav_pessoa'] = bool(re.search(r'recebeu Nome: .{3,60}? CPF/CNPJ: \*', t))
    elif 'Comprovante de Transação Bancária' in t:
        d.update(tipo='bradesco_boleto', valor=num(g(r'Valor total: R\$ ([\d.,]+)', t)), quando=data_br(r'Data da operação: (\d{2}/\d{2}/\d{4})'),
                 pagador=g(r'Empresa: (.+?) \|', t), favorecido=g(r'Razão Social (.+?) Benefici', t))
    elif 'Comprovante de transferência Pix' in t and 'bradesco' in t.lower():
        d.update(tipo='bradesco_pf', valor=num(g(r'Valor: R\$ ([\d.,]+)', t)), quando=data_br(r'Pix (\d{2}/\d{2}/\d{4})'),
                 pagador=g(r'quem fez a transação Nome (.+?) (?:cer|CPF|\*)', t), favorecido=g(r'quem recebeu Nome (.+?) CPF', t))
    elif 'Comprovante de agendamento' in t:
        d.update(tipo='agendamento', efetivo=False, valor=num(g(r'Valor ?R\$ ?([\d.,]+)', t)), pagador=g(r'Pagador (.+?) Ag', t),
                 favorecido=g(r'Favorecido (.+?) (?:Emissor|Código)', t))
        m = re.search(r'(\d{2}) (\w{3}) (\d{4}) -', t)
        if m and m.group(2).upper() in MESES:
            d['quando'] = datetime(int(m.group(3)), MESES[m.group(2).upper()], int(m.group(1)))
    elif re.search(r'Comprovante de (transfer|pagamento)', t) and re.search(r'(?i)nu pagamentos', t):
        d.update(tipo='nubank', valor=num(g(r'(?i)Valor ?R\$ ?([\d.,]+)', t)), pagador=g(r'(?i)Origem (?:\S+ )?Nome (.+?) Institui', t))
        m = re.search(r'(?i)Destino (?:\S+ )?(?:Nome|Hom|Ne|x) (.+?) (CPF|CNPJ|NPJ|Nps|NPI|Institui|ome|eme|Chave)', t)
        if m:
            d['favorecido'] = m.group(1).strip()
            d['fav_pessoa'] = m.group(2) == 'CPF' or (m.group(2).startswith('Institui') and not EMPRESAS_TOK.search(m.group(1)))
        m = re.search(r'(\d{2}) (\w{3}) (\d{4}) -', t)
        if m and m.group(2).upper() in MESES:
            d['quando'] = datetime(int(m.group(3)), MESES[m.group(2).upper()], int(m.group(1)))
    elif 'Comprovante do Pix' in t:
        d.update(tipo='santander', valor=num(g(r'Valor pago R\$ ([\d.,]+)', t)), quando=data_br(r'Comprovante do Pix (\d{2}/\d{2}/\d{4})'),
                 pagador=g(r'Dados do pagador De (.+?) CPF', t), favorecido=g(r'Dados do recebedor Para (.+?) (?:CPF|CNPJ)', t))
        d['fav_pessoa'] = bool(re.search(r'Para .{3,60}? CPF', t))
    elif 'Comprovante de Pix' in t and 'Realizado em' in t:
        d.update(tipo='itau', valor=num(g(r'Comprovante de Pix R\$ ([\d.,]+)', t)), quando=data_br(r'Realizado em (\d{2}/\d{2}/\d{4})'),
                 pagador=g(r' De (.+?) CPF', t), favorecido=g(r' Para (.+?) CPF', t))
    elif 'Comprovante BB' in t:
        d.update(tipo='bb', valor=num(g(r'Comprovante BB R\$ ([\d.,]+)', t)), quando=data_br(r'(\d{2}/\d{2}/\d{4})'),
                 pagador=g(r'Pagador (.+?) CPF', t), favorecido=g(r'Recebedor (.+?) CNPJ', t))
    elif 'Pix enviado' in t:
        d.update(tipo='inter_pix', valor=num(g(r'Pix enviado R\$ ([\d.,]+)', t)), quando=data_br(r'(\d{2}/\d{2}/\d{4})'),
                 pagador=g(r'Quem pagou Nome (.+?) (?:CPF|Institui)', t), favorecido=g(r'Quem recebeu Nome (?:- )?(.+?) CPF', t))
        d['fav_pessoa'] = bool(re.search(r'Quem recebeu Nome .{3,60}? CPF/CNPJ \*', t))
    elif 'Pagamento de Título' in t or 'Pagamento realizado' in t:
        d.update(tipo='inter_titulo', valor=num(g(r'(?:Pagamento de Título|Pagamento realizado!) R\$ ([\d.,]+)', t)),
                 quando=data_br(r'Data d[ao] (?:transação|Pagamento) \S*?,? ?(\d{2}/\d{2}/\d{4})'),
                 pagador=g(r'Quem pagou Nome (.+?) (?:Agência|CPF|Institui)', t),
                 favorecido=g(r'Beneficiário (.+?) Data', t) or g(r'Descrição (.+?) Quem', t))
    elif 'C6' in t and 'Pix' in t and 'realizado' in t:
        d.update(tipo='c6', valor=num(g(r'R\$ ([\d.,]+)', t)), quando=data_br(r'(\d{2}/\d{2}/\d{4})'),
                 pagador=g(r'Conta de origem \S*,? ?\S* ?(.+?) Banco', t), favorecido=g(r'(POSTO [A-Z ]+?) Banco', t))
    elif re.search(r'(?i)comprovante de entrega|recibo de entrega|recibo do pagador|banco exclusivo para empresas|DAE SEFAZ|'
                   r'boleto|mensalidade|fatura', t):
        d.update(tipo='cobranca', efetivo=False, valor=None)
    elif re.search(r'(?i)documento auxiliar|nfc-?e|nota fiscal|consumidor', t):
        v = None
        for p in (r'(?i)valor pago R?\$? ?([\d.,]+)', r'(?i)valor a pagar R?\$? ?([\d.,]+)', r'(?i)valor total R?\$? ?([\d.,]+)'):
            v = num(g(p, t))
            if v:
                break
        d.update(tipo='nota', valor=v, efetivo=None)
    return d


def pagante_por_titular(nome):
    n = sem_acento(nome)
    return next((pag for titular, pag in TITULARES.items() if sem_acento(titular) in n), None)


def declaracao(textos, autor):
    """Quem pagou, segundo a própria mensagem ("Fulano pagou", "eu paguei")."""
    t = sem_acento(' '.join(textos))
    for p in PAGANTES:
        if re.search(rf'\b{re.escape(sem_acento(p))} PAGOU\b', t):
            return p
    if re.search(r'\b(EU PAGUEI|PAGUEI)\b', t):
        return AUTORES.get(autor)
    return None


def campos_legenda(legenda):
    """DESCRIÇÃO, PLACA e MOTORISTA a partir da legenda."""
    s = STMT.sub(' ', legenda or '')
    s = re.sub(r'\s+', ' ', s).strip(' -–.,')
    if not s:
        return None, None, None
    placas = []
    for m in re.finditer(r'\b([A-Za-z]{3})\s?(\d[A-Za-z0-9]\d{2})\b', s):
        p = (m.group(1) + m.group(2)).upper()
        placas.append(PLACA_ATUAL.get(p, p))
    s2 = re.sub(r'\b[A-Za-z]{3}\s?\d[A-Za-z0-9]\d{2}\b', ' ', s)
    up = sem_acento(s2)
    mots = []
    for w in re.findall(r'[A-Z]+', up):
        w = sem_acento(ALIAS.get(w, w))
        for m in MOTORISTAS:
            if sem_acento(m) == w and m not in mots:
                mots.append(m)
    if re.search(r'ABASTEC|COMBUST', up):
        desc = 'ABASTECIMENTO'
    elif re.match(r'\s*(VALE|SALDO|ADIANTAMENTO|RESTANTE)', up):
        desc = re.sub(r'\s+', ' ', s2).strip(' -.,').upper()
    else:
        tmp = ' ' + up + ' '
        for m in MOTORISTAS:
            tmp = re.sub(rf'\b{sem_acento(m)}\b', ' ', tmp)
        tmp = re.sub(r'\s+', ' ', tmp).strip(' -.,')
        desc = s2.upper().strip() if not tmp else re.sub(r'\s+', ' ', ' '.join(
            w for w in s2.upper().split() if sem_acento(w).strip('.,') not in [sem_acento(x) for x in MOTORISTAS])).strip(' -.,')
    return desc or None, placas, mots


def nome_fornecedor(fav):
    if not fav:
        return None
    s = re.sub(r'\b\d[\d.\-/ ]{5,}\b', ' ', fav)
    s = re.sub(r'(?i)\b(LTDA|S\.?A\.?|ME|EIRELI|EPP)\b\.?', ' ', s)
    return re.sub(r'\s+', ' ', s).strip(' -.,').upper() or None


LIXO = re.compile(r'(?i)^(mensagem apagada|documento omitido|imagem ocultada|figurinha omitida|áudio omitido|null)$')


def _txt(m):
    t = (m['text'] or '').replace('\u200e', '').strip()
    return '' if LIXO.match(t) else t


def contexto(fonte, pref):
    """Legenda: texto do próprio anexo ou mensagens de texto seguintes do mesmo autor (até 2 min, sem outro anexo).
    Declarações ("Fulano pagou"): também valem quando vêm logo depois de uma sequência de anexos sem legenda."""
    r = fonte.att[pref]
    m = r['msg']
    textos = [_txt(m)] if _txt(m) else []
    linhas = [m['line']]
    decl = []
    i, anexo_no_meio = r['idx'] + 1, False
    while i < len(fonte.msgs):
        n = fonte.msgs[i]
        if n['author'] != m['author'] or (n['dt'] - m['dt']).total_seconds() > 120:
            break
        if n['attachments']:
            if _txt(n) or textos:
                break
            anexo_no_meio = True
        elif _txt(n):
            if anexo_no_meio:
                decl.append(_txt(n))
            else:
                textos.append(_txt(n)); linhas.append(n['line'])
        i += 1
    return textos, linhas, decl


def classificar(fonte, de, ate):
    for msg in fonte.msgs:
        t = _txt(msg)
        for nome in re.findall(r'(?i)\b(?:vale|saldo)\s+([A-Za-zÀ-ú]{3,})\b', t) + \
                re.findall(r'(?i)(?:abastecimento|combust[ií]vel)\b.*?\b[a-z]{3}\s?\d[a-z0-9]\d{2}\.?\s+([A-Za-zÀ-ú]{3,})\s*$', t):
            n = sem_acento(ALIAS.get(sem_acento(nome), nome))
            if n not in NAO_MOTORISTA and n not in [sem_acento(x) for x in MOTORISTAS]:
                MOTORISTAS.append(nome.upper())
    d0, d1 = datetime.strptime(de, '%d/%m/%Y'), datetime.strptime(ate, '%d/%m/%Y') + timedelta(days=1)
    docs = []
    for p, r in sorted(fonte.att.items()):
        if r['info'] is None or not (d0 <= r['msg']['dt'] < d1):
            continue
        if r['ref'].rsplit('.', 1)[-1].lower() in ('opus', 'mp4', 'vcf', 'webp'):
            continue
        textos, linhas, decl_bloco = contexto(fonte, p)
        if any(re.match(r'(?i)\s*recebi\b', x) for x in textos):
            continue  # "Recebi" = entrada de dinheiro, não é despesa
        doc = parse_doc(r.get('text'))
        doc.update(pref=p, autor=r['msg']['author'], msgdt=r['msg']['dt'], textos=textos, linhas=linhas, sha=r['sha'], decl_bloco=decl_bloco)
        docs.append(doc)

    itens, vistos_pix, vistos_sha = [], {}, {}
    pagos = [x for x in docs if x['tipo'] not in (None, 'cobranca', 'nota', 'agendamento')]
    for doc in docs:
        tipo = doc['tipo']
        if tipo is None:
            continue
        legenda = ' '.join(doc['textos'])
        decl = declaracao(doc['textos'], doc['autor']) or declaracao(doc['decl_bloco'], doc['autor'])
        desc, placas, mots = campos_legenda(legenda)
        it = dict(k='D', att=[doc['pref']], valor=doc['valor'], duv={}, nota='', auto=True)
        quando = doc['quando'] or doc['msgdt']
        if doc['quando'] and abs((doc['quando'] - doc['msgdt']).days) > 5:
            quando = doc['msgdt']  # data lida errada no OCR
        it['data'] = quando.strftime('%d/%m/%Y')

        if tipo == 'nota':
            # nota/cupom: só vira lançamento quando há declaração de quem pagou e não há comprovante do mesmo valor
            if not decl and not doc['textos']:
                continue
            par = [x for x in pagos if doc['valor'] and x['valor'] and abs(x['valor'] - doc['valor']) < 0.01
                   and abs((x['msgdt'] - doc['msgdt']).total_seconds()) < 86400 * 2]
            if par:
                continue
            it['pag'] = decl
            if not decl:
                it['duv']['C'] = 'Só há cupom/nota fiscal, sem comprovante de pagamento nem "X pagou" na mensagem.'
            if doc['valor'] is None:
                it['duv']['B'] = 'Cupom/nota com "{}"; valor não lido com segurança pelo OCR — conferir na imagem.'.format(legenda[:60])
        elif tipo in ('cobranca', 'agendamento'):
            # boleto/fatura/agendamento: só lança se não existir pagamento do mesmo valor no período
            v = doc['valor']
            if tipo == 'cobranca':
                v = num(g(r'(?:Valor do Documento|Valor Cobrado|Valor)\D{0,40}?R?\$ ?([\d.,]+)', flat(fonte.att[doc['pref']].get('text'))))
            if not v:
                continue
            par = [x for x in pagos if x['valor'] and abs(x['valor'] - v) < 0.01 and abs((x['msgdt'] - doc['msgdt']).days) <= 20]
            if par:
                continue
            it['valor'] = v
            it['pag'] = decl or pagante_por_titular(doc.get('pagador') or '')
            it['duv']['B'] = ('Só há {} (R$ {:.2f}), sem comprovante de pagamento no ZIP.'.format(
                'agendamento' if tipo == 'agendamento' else 'boleto/cobrança', v)).replace('.', ',', 1)
            if not it['pag']:
                it['duv']['C'] = 'Não há comprovante; pagante desconhecido.'
        else:
            tit = pagante_por_titular(doc.get('pagador') or '')
            ambiguo = any(sem_acento(f) in sem_acento(doc.get('pagador') or '') for f in TITULARES_AMBIGUOS)
            if decl:
                it['pag'] = decl
            elif tit:
                it['pag'] = tit
            else:
                it['pag'] = None
                quem = doc.get('pagador') or 'não identificado'
                it['duv']['C'] = (f'Titular do pagamento: {quem}. ' +
                                  ('Esta conta é usada por mais de uma pessoa; ' if ambiguo else '') +
                                  'não há "X pagou" na mensagem.')
            if it['valor'] is None:
                it['duv']['B'] = 'Comprovante identificado, mas o valor não foi lido com segurança — conferir no anexo.'
            # duplicidade: mesmo ID Pix ou mesma imagem
            key = doc['pix'] or doc['sha']
            if doc['pix'] and doc['pix'] in vistos_pix:
                continue
            if doc['sha'] in vistos_sha:
                continue
            if doc['pix']:
                vistos_pix[doc['pix']] = it
            vistos_sha[doc['sha']] = it
            # mesmo valor/favorecido/dia já lançado por outro comprovante -> possível duplicata
            for o in itens:
                if o.get('_fav') and doc.get('favorecido') and it['valor'] and o['valor'] and abs(o['valor'] - it['valor']) < 0.01 \
                        and sem_acento(o['_fav'])[:12] == sem_acento(doc['favorecido'])[:12] and o['data'] == it['data']:
                    it['duv']['B'] = (f'Possível duplicata: mesmo valor, favorecido e dia do lançamento do anexo {o["att"][0]} '
                                      f'(R$ {it["valor"]:.2f}).').replace('.', ',')
                    break
        fav = doc.get('favorecido')
        it['_fav'] = fav
        # descrição / placa / motorista
        if desc is None:
            if fav and re.search(r'(?i)posto|combust|petr[oó]leo|diesel', fav):
                desc = 'ABASTECIMENTO'
            elif fav and not doc['fav_pessoa']:
                desc = nome_fornecedor(fav)
            else:
                it['duv']['D'] = f'Pagamento sem legenda nem mensagem relacionada (favorecido: {fav or "?"}).'
        it['desc'] = desc
        it['placa'] = placas[0] if placas and len(placas) == 1 else None
        if placas and len(placas) > 1:
            it['duv']['E'] = 'Legenda cita mais de uma placa: ' + ', '.join(placas) + ' (rateio não informado).'
        mot = mots[0] if mots and len(mots) == 1 else None
        if mots and len(mots) > 1:
            it['duv']['F'] = 'Legenda cita mais de um motorista: ' + ', '.join(mots) + ' (rateio não informado).'
        if not mot and fav and doc['fav_pessoa']:
            first = sem_acento(fav).split()
            for m in MOTORISTAS:
                if sem_acento(m) in first[:2]:
                    mot = m
                    break
        it['mot'] = mot
        it['nota'] = 'Classificado automaticamente; contexto: ' + ' | '.join(doc['textos'])[:120]
        itens.append(it)
    for it in itens:
        it.pop('_fav', None)
        for c in it['duv']:
            it[{'B': 'valor_doc', 'C': 'pag', 'D': 'desc', 'E': 'placa', 'F': 'mot'}[c]] = None if c != 'B' else it['valor']
            if c == 'B':
                it['valor'] = None
    return itens
