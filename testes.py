"""Testes com dados fictícios, sem OCR: python testes.py"""
import contextlib, hashlib, io, json, os, sys, tempfile, unittest, zipfile

import openpyxl

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [RAIZ, os.path.join(RAIZ, 'exemplo')]
import gravar, regras
from gerar_exemplo import gerar

CONFIG = os.path.join(RAIZ, 'config.exemplo.json')


def resumo(caminho):
    with open(caminho, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def rodar(conversa, planilha, saida):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        gravar.main(conversa, planilha, saida, CONFIG, '01/03/2026', '31/03/2026')
    return json.loads(buf.getvalue())


class Fluxo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.conversa, cls.planilha = gerar(cls.tmp.name)
        cls.hash = resumo(cls.planilha)
        cls.saida = os.path.join(cls.tmp.name, 'saida.xlsx')
        cls.rel1 = rodar(cls.conversa, cls.planilha, cls.saida)
        cls.ws = openpyxl.load_workbook(cls.saida)['MAR']
        cls.linhas = [[c.value for c in r[:6]] for r in cls.ws.iter_rows(min_row=3)]
        cls.rel2 = rodar(cls.conversa, cls.planilha, cls.saida)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_lancamentos(self):
        self.assertEqual(self.linhas[1:5], [
            ['05/03', 350, 'EMPRESA', 'ABASTECIMENTO', 'AAA0A00', 'CARLOS'],
            ['05/03', 120.5, 'EMPRESA', 'PEÇAS EXEMPLO', None, None],
            ['05/03', 200, None, 'VALE JOÃO', None, 'JOÃO'],
            ['05/03', 80, 'SÓCIO B', 'PNEU', 'BBB0B00', None]])
        self.assertEqual(self.rel1['adicionadas'], 4)

    def test_duvida_fica_vermelha_e_comentada(self):
        c = self.ws['C6']
        self.assertEqual(c.fill.fgColor.rgb, 'FFFFC7CE')
        self.assertIn('PESSOA DESCONHECIDA', c.comment.text)
        self.assertEqual(self.rel1['celulas_vermelhas'], 1)

    def test_total_cobre_todas_as_linhas(self):
        self.assertEqual(self.linhas[5][:2], ['TOTAL', '=SUM(B3:B7)'])

    def test_nao_repete(self):
        self.assertEqual(self.rel1['ja_lancadas_na_planilha'], 1)
        self.assertEqual((self.rel2['adicionadas'], self.rel2['ja_processadas']), (0, 5))
        depois = openpyxl.load_workbook(self.saida)['MAR']
        self.assertEqual([[c.value for c in r[:6]] for r in depois.iter_rows(min_row=3)], self.linhas)

    def test_original_e_outras_abas_intactas(self):
        self.assertEqual(resumo(self.planilha), self.hash)
        with zipfile.ZipFile(self.planilha) as a, zipfile.ZipFile(self.saida) as b:
            for n in range(1, 13):
                if n != 3:
                    p = f'xl/worksheets/sheet{n}.xml'
                    self.assertEqual(a.read(p), b.read(p))


class Regras(unittest.TestCase):
    def test_valor_brasileiro(self):
        self.assertEqual(regras.num('1.234,56'), 1234.56)
        self.assertIsNone(regras.num('12.34'))

    def test_agendamento_nao_e_pagamento(self):
        self.assertFalse(regras.parse_doc('Comprovante de agendamento Valor R$ 10,00')['efetivo'])


if __name__ == '__main__':
    unittest.main()
