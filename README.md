# Automação de despesas do WhatsApp para a planilha

Lê a conversa exportada de um grupo do WhatsApp, reconhece os comprovantes e lança as despesas na planilha mensal. O que não dá para confirmar fica em vermelho, com um comentário explicando a dúvida.

## O problema

Em uma transportadora, os motoristas informavam os gastos em um grupo do WhatsApp. Uma pessoa lia mensagem por mensagem e digitava tudo na planilha, um trabalho que levava dias ou até semanas.

## O resultado

São mais de 50 lançamentos por mês, entre abastecimento, peças, consertos, acessórios e borracharia. A automação lê a conversa exportada e preenche a planilha em poucos minutos. Menos de 5 lançamentos por mês costumam ficar em vermelho, às vezes só 1, para uma pessoa conferir. Está em uso na empresa.

## Como usei IA

Identifiquei o problema, defini o que a automação precisava entregar e pedi à IA que a construísse. A solução técnica foi proposta e programada por ela.

**O que não funcionou de primeira:** às vezes a automação não reconhecia do que se tratava o lançamento. Em outras, o próprio motorista mandava só o valor, sem dizer com o que gastou.

**Como resolvi:** nesses casos a informação não estava clara ou nem existia, então pedi que a célula ficasse em vermelho para correção manual. A automação cuida do volume, e uma pessoa decide os casos duvidosos.

## Sobre esta versão

Esta é a versão pública: nomes, placas, valores, contas e fornecedores reais foram retirados, e as regras da empresa passaram para um arquivo de configuração. Os dados do exemplo são fictícios.

## O que faz

- Liga cada anexo à mensagem certa, mesmo quando o ZIP estraga os acentos do nome do arquivo.
- Extrai o texto de PDFs e imagens no próprio computador, com Poppler e Tesseract.
- Reconhece modelos de comprovante de Inter, Bradesco, Nubank, Santander, Itaú, Banco do Brasil e C6, além de boletos e notas.
- Preenche data, valor, pagante, descrição, placa e motorista a partir do comprovante e da legenda.
- Não repete despesas: usa o identificador do Pix ou o hash do arquivo e guarda um controle entre execuções.
- Edita só as abas necessárias dentro do `.xlsx`. A planilha original nunca é alterada.

## Testar com dados fictícios

Python 3.9 ou mais novo. O exemplo não precisa de OCR.

```sh
pip install -r requirements.txt
python exemplo/gerar_exemplo.py saida
python gravar.py saida/conversa.zip saida/planilha.xlsx saida/resultado.xlsx config.exemplo.json 01/03/2026 31/03/2026
python testes.py
```

Abra `saida/resultado.xlsx` na aba MAR. Há quatro lançamentos novos e uma célula vermelha com a dúvida sobre quem pagou.

## Usar com uma conversa real

1. Instale o Tesseract com o idioma português e o Poppler (`tesseract` e `pdftotext` no terminal).
2. Copie `config.exemplo.json` para `config.json` e preencha pagantes, titulares das contas, motoristas, placas e fornecedores.
3. Exporte a conversa com mídia pelo iPhone e rode o `gravar.py` com o período desejado.
4. Confira as células vermelhas antes de usar os números.

Os arquivos `config.json`, `.zip`, `.xlsx`, o controle e o cache de OCR ficam fora do Git pelo `.gitignore`. O cache contém o texto dos comprovantes. Trate-o como dado financeiro.

## Formato da planilha

Uma aba por mês (`JAN`, `FEV`, `MAR`, `ABR`, `MAIO`, `JUN`, `JUL`, `AGO`, `SET`, `OUT`, `NOV`, `DEZ`), dados a partir da linha 3 e as colunas DATA, VALOR, PAGANTE, DESCRIÇÃO, PLACA e MOTORISTA. A linha de total usa `=SUM(B3:Bn)`.

## Limites

- Grava em arquivo Excel. Não escreve direto no Google Sheets.
- Lê o formato de exportação do iPhone em português. O do Android é diferente.
- O reconhecimento depende da qualidade da imagem e do modelo de cada banco. A conferência humana continua necessária.
- Os testes cobrem o fluxo com um modelo de comprovante em texto. O OCR e os outros bancos não têm teste automático nesta versão.
- Use um período dentro do mesmo ano.

## Arquivos

| Arquivo | Função |
| --- | --- |
| `chatzip.py` | Lê o ZIP, liga anexos a mensagens e extrai o texto |
| `fonte.py` | Indexa os anexos do período e guarda o cache |
| `regras.py` | Interpreta comprovantes e legendas |
| `planilha.py` | Edita o XML do `.xlsx` |
| `gravar.py` | Junta tudo e grava os lançamentos |

## Direitos

Código disponível para leitura e avaliação. Sem licença de uso, cópia ou redistribuição.
