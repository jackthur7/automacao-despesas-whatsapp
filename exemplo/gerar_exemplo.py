"""Cria uma conversa e uma planilha fictícias para testar sem OCR: python exemplo/gerar_exemplo.py PASTA"""
import os, sys, zipfile

import openpyxl
from openpyxl.styles import Font

ABAS = ['JAN', 'FEV', 'MAR', 'ABR', 'MAIO', 'JUN', 'JUL', 'AGO', 'SET', 'OUT', 'NOV', 'DEZ']


def pix(valor, favorecido, doc, n, pagador='TRANSPORTADORA EXEMPLO LTDA', dia='05/03/2026'):
    return (f'Pix enviado R$ {valor} {dia} Quem recebeu Nome {favorecido} {doc} '
            f'Quem pagou Nome {pagador} CPF/CNPJ 00.000.000/0000-00 ID da transação E{n:020d}ABCDEFGHIJK')


EMPRESA, PESSOA = 'CPF/CNPJ 00.000.000/0000-00', 'CPF/CNPJ ***.000.000-**'
# hora, autor, anexo, texto do comprovante, mensagem seguinte
CONVERSA = [
    ('08:00:00', 'Sócio A', '00000001-comprovante.txt', pix('350,00', 'POSTO FICTICIO LTDA', EMPRESA, 1), 'Abastecimento AAA0A00 Carlos'),
    ('09:00:00', 'Sócio A', '00000002-comprovante.txt', pix('120,50', 'AUTO PECAS EXEMPLO LTDA', EMPRESA, 2), None),
    ('10:00:00', 'Sócio B', '00000003-comprovante.txt', pix('200,00', 'JOAO FICTICIO', PESSOA, 3, 'PESSOA DESCONHECIDA'), 'Vale Joao'),
    ('11:00:00', 'Sócio B', '00000004-comprovante.txt', pix('80,00', 'BORRACHARIA MODELO', EMPRESA, 4, 'PESSOA DESCONHECIDA'), 'Pneu BBB0B00\nSócio B pagou'),
    ('12:00:00', 'Sócio A', '00000005-comprovante.txt', pix('350,00', 'POSTO FICTICIO LTDA', EMPRESA, 1), 'Reenviado'),  # mesmo Pix
    ('13:00:00', 'Sócio A', '00000006-comprovante.txt', pix('999,00', 'TRANSPORTADORA EXEMPLO', EMPRESA, 6), 'Recebi do cliente'),
    ('14:00:00', 'Sócio A', '00000007-comprovante.txt', pix('60,00', 'LAVAGEM MODELO', EMPRESA, 7), 'Lavagem'),  # já lançada à mão
]


def gerar(pasta):
    os.makedirs(pasta, exist_ok=True)
    conversa, planilha = os.path.join(pasta, 'conversa.zip'), os.path.join(pasta, 'planilha.xlsx')
    linhas = []
    with zipfile.ZipFile(conversa, 'w') as z:
        for hora, autor, nome, texto, msg in CONVERSA:
            z.writestr(nome, texto)
            linhas.append(f'[05/03/2026, {hora}] {autor}: \u200e<anexado: {nome}>')
            for i, parte in enumerate((msg or '').splitlines(), 1):
                linhas.append(f'[05/03/2026, {hora[:-2]}{i * 10:02d}] {autor}: {parte}')
        z.writestr('_chat.txt', '\n'.join(linhas))
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for aba in ABAS:
        ws = wb.create_sheet(aba)
        ws['A1'] = f'DESPESAS {aba}'
        for c, t in enumerate(('DATA', 'VALOR', 'PAGANTE', 'DESCRIÇÃO', 'PLACA', 'MOTORISTA'), 1):
            ws.cell(2, c, t).font = Font(bold=True)
        ws.append(['05/03', 60, 'EMPRESA', 'LAVAGEM', None, None] if aba == 'MAR' else ['', None, None, None, None, None])
        for c in range(1, 7):
            ws.cell(3, c).number_format = '#,##0.00' if c == 2 else 'General'
        ws['A5'], ws['B5'] = 'TOTAL', '=SUM(B3:B3)'
    wb.save(planilha)
    return conversa, planilha


if __name__ == '__main__':
    print(*gerar(sys.argv[1] if len(sys.argv) > 1 else 'saida'), sep='\n')
