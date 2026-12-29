"""Lança as despesas de uma conversa exportada do WhatsApp em uma cópia da planilha mensal.

Uso: python gravar.py CONVERSA.zip PLANILHA.xlsx SAIDA.xlsx config.json DD/MM/AAAA DD/MM/AAAA

- A planilha original nunca é alterada; SAIDA é criada na primeira execução.
- Rodar de novo com o mesmo ZIP não repete linhas (controle em SAIDA.controle.json).
- Campo duvidoso fica vazio, em vermelho e com um comentário que explica a dúvida e cita a origem.
"""
import json, os, re, shutil, sys
from datetime import datetime

import openpyxl

import regras as RG
from fonte import DEST_PATS, ORIG_PATS, Fonte, chave, grab
from planilha import Aba, Estilos, Pacote, add_comments, norm, parse_data

ABAS = ['JAN', 'FEV', 'MAR', 'ABR', 'MAIO', 'JUN', 'JUL', 'AGO', 'SET', 'OUT', 'NOV', 'DEZ']
COLS = {'A': 'DATA', 'B': 'VALOR', 'C': 'PAGANTE', 'D': 'DESCRIÇÃO', 'E': 'PLACA', 'F': 'MOTORISTA'}


def canon_desc(d):
    if not d:
        return d
    for p, v in RG.FORNECEDORES.items():
        if re.match(re.escape(RG.sem_acento(p)), RG.sem_acento(d)):
            return v
    if re.match(r'(VALE|SALDO|ADIANTAMENTO|RESTANTE)\b', RG.sem_acento(d)):  # VALE JOAO -> VALE JOÃO
        canon = {RG.sem_acento(m): m for m in RG.MOTORISTAS}
        d = ' '.join(canon.get(RG.sem_acento(w), w) for w in d.split())
    return d


def ajustar_total(aba, total_row, ult_dado, rel, nome):
    """Garante que o TOTAL (=SUM(B3:Bn)) cubra todas as linhas de dados."""
    row = aba.rows[total_row]
    m = re.search(r'<f>SUM\(B3:B(\d+)\)</f>', row)
    if m and int(m.group(1)) < ult_dado:
        novo = total_row - 1
        row = row.replace(m.group(0), f'<f>SUM(B3:B{novo})</f>')
        row = re.sub(r'(<f>SUM\(B3:B\d+\)</f>)<v>[^<]*</v>', r'\1', row)
        aba.rows[total_row] = row
        rel.setdefault('totais_ajustados', {})[nome] = f'linha {total_row}: SUM(B3:B{m.group(1)}) -> SUM(B3:B{novo})'


def main(zpath, orig, out, config, de, ate):
    with open(config, encoding='utf-8') as f:
        RG.configurar(json.load(f))
    ano = datetime.strptime(ate, '%d/%m/%Y').year
    ledger_path = out + '.controle.json'
    first = not os.path.exists(out)
    if first:
        shutil.copyfile(orig, out)
    ledger = {'despesas': {}}
    if os.path.exists(ledger_path):
        with open(ledger_path, encoding='utf-8') as f:
            ledger = json.load(f)
    rel = dict(primeira_execucao=first)
    pk = Pacote(out)

    fonte = Fonte(zpath, out + '.ocr_cache.json', (de, ate))
    itens = RG.classificar(fonte, de, ate)
    for it in itens:
        it['desc'] = canon_desc(it.get('desc'))
    itens.sort(key=lambda i: datetime.strptime(i['data'], '%d/%m/%Y'))

    leitura = openpyxl.load_workbook(out)
    est = Estilos(pk)
    paths = pk.sheet_paths()
    abas, info = {}, {}

    def aba(nome):
        if nome not in abas:
            ws = leitura[nome]
            total = next((r for r in range(3, ws.max_row + 1)
                          if isinstance(ws.cell(r, 2).value, str) and ws.cell(r, 2).value.startswith('=')), None)
            ult = max([r for r in range(3, (total or ws.max_row + 1)) if any(
                ws.cell(r, c).value not in (None, '') for c in range(1, 7))] or [2])
            auto = {v['linha'] for v in ledger['despesas'].values() if v.get('aba') == nome}
            exist = [(r, parse_data(ws.cell(r, 1).value, ano), ws.cell(r, 2).value, norm(ws.cell(r, 3).value), norm(ws.cell(r, 4).value))
                     for r in range(3, ult + 1) if r not in auto]
            a = Aba(pk, paths[nome])
            modelo = 3 if 3 in a.rows else min(r for r in a.rows if r >= 3)
            abas[nome] = a
            info[nome] = dict(total=total, prox=ult + 1, exist=exist, usadas=set(), modelo=modelo,
                              base={c: a.style_of(modelo, c) for c in 'ABCDEF'})  # estilo limpo, capturado antes de escrever
        return abas[nome], info[nome]

    st = dict(adicionadas=0, ja_processadas=0, ja_lancadas_na_planilha=0, celulas_vermelhas=0, linhas_com_vermelho=0,
              linhas_deslocadas=0)
    por_aba = {}
    for it in itens:
        key = chave(it, fonte)
        if key in ledger['despesas']:
            st['ja_processadas'] += 1
            continue
        d = datetime.strptime(it['data'], '%d/%m/%Y').date()
        nome = ABAS[d.month - 1]
        a, inf = aba(nome)
        def igual_valor(e):
            if it.get('valor') is None:
                return e[2] is None
            return isinstance(e[2], (int, float)) and abs(e[2] - it['valor']) < 0.005
        exatos = [e for e in inf['exist'] if e[0] not in inf['usadas'] and e[1] == d and igual_valor(e)
                  and e[3] == norm(it.get('pag')) and e[4] == norm(it.get('desc'))]
        if exatos:
            inf['usadas'].add(exatos[0][0])
            ledger['despesas'][key] = dict(aba=nome, linha=exatos[0][0], att=it['att'], origem='já estava na planilha')
            st['ja_lancadas_na_planilha'] += 1
            continue
        r = inf['prox']
        if inf['total'] and r >= inf['total']:
            a.shift_from(inf['total'], 1)
            inf['total'] += 1
            st['linhas_deslocadas'] += 1
        vals = {'A': d.strftime('%d/%m'), 'B': it.get('valor'), 'C': it.get('pag'), 'D': it.get('desc'), 'E': it.get('placa'), 'F': it.get('mot')}
        prim = fonte.att[it['att'][0]]
        for c in 'ABCDEF':
            s = (a.style_of(r, c) if (r in a.originais and r not in inf.get('escritas', ())) else None) or inf['base'][c]
            if c in it['duv']:
                a.set(r, c, None, est.red(s or 0), 's')
                extra = ''
                if c == 'B' and it.get('valor_doc'):
                    extra = f"\nValor no documento: R$ {it['valor_doc']:,.2f}".replace(',', 'X').replace('.', ',').replace('X', '.')
                a.comment(f'{c}{r}', f"DÚVIDA ({COLS[c]}): {it['duv'][c]}{extra}\nOrigem: {fonte.ref(it['att'])}\n"
                                     f"Titular: {grab(prim.get('text'), ORIG_PATS) or '?'} → Favorecido: "
                                     f"{grab(prim.get('text'), DEST_PATS) or '?'}\nID: {key}")
                st['celulas_vermelhas'] += 1
            else:
                a.set(r, c, vals[c], s, 'n' if c == 'B' else 's')
        if it['duv']:
            st['linhas_com_vermelho'] += 1
        ledger['despesas'][key] = dict(aba=nome, linha=r, att=it['att'], ref=fonte.ref(it['att']),
                                       origem='automático')
        inf.setdefault('escritas', set()).add(r)
        inf['prox'] = r + 1
        st['adicionadas'] += 1
        por_aba[nome] = por_aba.get(nome, 0) + 1

    for nome, a in abas.items():
        if info[nome]['total']:
            ajustar_total(a, info[nome]['total'], info[nome]['prox'] - 1, rel, nome)
        a.flush()
    for a in abas.values():
        add_comments(pk, a)
    est.flush()
    for parte in list(pk.changed):
        if parte.startswith('xl/worksheets/sheet') and parte in pk.parts:
            x = pk.get(parte)
            y = re.sub(r'(<f>[^<]*</f>)<v>[^<]*</v>', r'\1', x)  # sem valor em cache: o app recalcula ao abrir
            if y != x:
                pk.put(parte, y)
    wb = pk.get('xl/workbook.xml')
    if 'fullCalcOnLoad' not in wb:
        pk.put('xl/workbook.xml', re.sub(r'<calcPr\s*/>', '<calcPr fullCalcOnLoad="1"/>', wb))
    pk.save(out)
    with open(ledger_path, 'w', encoding='utf-8') as f:
        json.dump(ledger, f, ensure_ascii=False, indent=1)
    print(json.dumps(dict(rel, por_aba=por_aba, **st, total_linha={n: i['total'] for n, i in info.items()},
                          partes_alteradas=sorted(pk.changed)), ensure_ascii=False, indent=1, default=str))


if __name__ == '__main__':
    if len(sys.argv) != 7:
        sys.exit(__doc__)
    main(*sys.argv[1:])
