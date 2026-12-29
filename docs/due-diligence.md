# Due diligence no Garimpo Rural

Define como a análise de um imóvel é pedida, produzida, guardada e exibida. Vale para o motor
automático (`collector/garimpo/dd/`), para a análise aprofundada feita em sessão de trabalho e para
a tela do app.

## 1. Princípios (valem para qualquer nível de análise)

1. **Nada é inventado.** Todo fato aponta a evidência (trecho e fonte). Toda referência legal traz o
   dispositivo exato (lei, artigo, parágrafo, inciso) e o link da fonte oficial. Jurisprudência só entra
   com tribunal, órgão julgador, número e link; quando o número não foi confirmado, o texto diz
   "não tenho o número do julgado, confirme no site do tribunal antes de usar".
2. **Resumo não é transcrição.** O campo `nota` de uma referência legal é sempre resumo ou
   interpretação e é rotulado assim na tela. Texto de lei só aparece entre aspas quando copiado da
   fonte oficial.
3. **Dúvida fica visível.** O que depende de confirmação vem marcado com colchetes, no padrão
   `[VERIFICAR: ...]` (fato ou redação vigente) ou `[CONFIRMAR: ...]` (entendimento jurisprudencial).
   Entendimento controvertido ou em evolução é sinalizado como tal.
4. **Ausência de dado não é sinal verde.** Quando um documento não foi lido ou uma base não foi
   consultada, isso aparece em `documentos`, `consultas` e `limites`, e o semáforo não pode ser verde.
5. **Data de corte.** Toda análise informa a data em que foi feita e alerta que legislação e
   jurisprudência podem ter mudado.
6. A análise é apoio à decisão de quem vai dar o lance. Não substitui a leitura do edital, da matrícula
   atualizada e dos autos.

## 2. Níveis

| Nível | Quem faz | Entrada | Saída |
|---|---|---|---|
| Sinais (triagem) | coletor, em todo imóvel | título e descrição do anúncio | `sinais` e `nota` no próprio imóvel |
| `automatica` | motor em Python (`python -m garimpo dd <id>`) | anúncio + edital, matrícula e laudo quando disponíveis (texto extraído de PDF) + consulta processual quando houver rede | parecer estruturado (seção 4), sem pesquisa livre |
| `aprofundada` | sessão de trabalho, a pedido do usuário | parecer automático + leitura integral dos documentos (inclusive digitalizados) + pesquisa do processo e de precedentes | parecer estruturado + memorando |

## 3. Pedido

O app grava `dd_pedidos/<imovelId>`:

```json
{"id": "<imovelId>", "pedido_em": "2026-12-29T10:00:00-03:00", "status": "pendente",
 "nivel": "automatica",
 "obs": "texto livre do usuário (o que mais preocupa, o que já sabe)",
 "anexos": [{"id": "<id do arquivo enviado>", "nome": "matricula.pdf", "tipo": "matricula"}],
 "resumo": {"titulo": "...", "municipio": "...", "url": "..."}}
```

`nivel`: `automatica` ou `aprofundada` (seção 2); sem o campo, vale `automatica`.
`status`: `pendente` (aguardando), `em_andamento`, `concluida`, `erro` (com `erro_msg`). Tipos de anexo:
`matricula`, `edital`, `laudo`, `ccir`, `car`, `outro`. Quem processa o pedido atualiza `status`,
`atualizado_em` e grava o resultado em `dd/<imovelId>`.

## 4. Resultado (`dd/<imovelId>`)

```json
{
  "id": "<imovelId>",
  "versao": 1,
  "nivel": "automatica",
  "gerado_em": "2026-12-29T10:05:00-03:00",
  "parecer": {
    "semaforo": "vermelho",
    "titulo": "Risco alto: leilão de fração ideal e imóvel ocupado",
    "resumo": "De duas a cinco frases, diretas, com o que decide."
  },
  "fatos": {
    "processo": "0000000-00.0000.8.26.0000", "vara": "", "comarca": "",
    "exequente": "", "executado": "", "natureza": "",
    "matricula": "", "cartorio": "", "area_ha": 0, "area_origem": "edital",
    "avaliacao": 0, "avaliacao_data": "AAAA-MM-DD",
    "lance_minimo_pct": 50, "comissao_pct": 5, "parcelamento": "",
    "ocupacao": "", "onus": ["..."], "debitos": "", "car": "", "ccir": "", "cib": "",
    "georreferenciado": null
  },
  "achados": [
    {
      "id": "fracao_ideal",
      "gravidade": "critico",
      "titulo": "O que vai a leilão é uma fração ideal de 50%",
      "o_que_vimos": "Descrição factual do que foi encontrado.",
      "evidencias": [{"trecho": "\"parte ideal correspondente a 50% do imóvel\"", "fonte": "Edital, p. 2", "url": "https://..."}],
      "por_que_importa": "Consequência prática para quem arremata.",
      "base_legal": [{"ref": "CPC, art. 843, § 2º", "url": "https://www.planalto.gov.br/...", "nota": "Resumo: ..."}],
      "jurisprudencia": [{"tribunal": "STJ", "orgao": "3ª Turma", "numero": "REsp 0.000.000/SP", "data": "AAAA-MM-DD", "tese": "Resumo da tese.", "url": "https://...", "confirmado": true}],
      "o_que_fazer": "Providência objetiva.",
      "confirmar": ["[VERIFICAR: ...]"],
      "controvertido": false
    }
  ],
  "checklist": [
    {"id": "matricula_atualizada", "titulo": "Certidão de matrícula atualizada", "estado": "pendente",
     "onde": "Onde obter.", "por_que": "Para que serve.", "nota": ""}
  ],
  "documentos": [{"tipo": "edital", "titulo": "Edital", "url": "https://...", "lido": true, "paginas": 12, "obs": ""}],
  "consultas": [{"base": "DataJud (CNJ)", "feita": false, "quando": null, "resultado": "", "motivo": "sem acesso de rede"}],
  "custos": {"base": 0, "itens": [{"id": "comissao", "titulo": "Comissão do leiloeiro", "valor": 0, "nota": ""}], "total": 0},
  "memorando_md": "Texto corrido em Markdown (só na análise aprofundada).",
  "limites": ["O que esta análise não cobriu."],
  "data_corte": "Análise feita em 29/12/2026. Confirme a redação vigente das normas e a jurisprudência antes de usar."
}
```

Regras:
- `semaforo`: `vermelho` quando há pelo menos um achado `critico`; `amarelo` quando há `atencao` ou
  quando faltou ler documento essencial (edital ou matrícula); `verde` só com edital e matrícula lidos e
  nenhum achado `critico` ou `atencao`; `indefinido` quando não há material mínimo para opinar.
- `gravidade`: `critico` (pode inviabilizar a compra ou o uso pretendido), `atencao` (exige providência
  ou custo relevante), `info` (contexto), `favoravel` (ponto positivo verificado).
- `achados` vêm ordenados por gravidade (critico, atencao, info, favoravel) e, dentro dela, pela ordem do catálogo.
- Campos de `fatos` vazios são omitidos. `evidencias`, `base_legal` e `jurisprudencia` podem ser listas vazias.
- `checklist.estado`: `pendente`, `feito`, `problema`, `nao_aplicavel`. O usuário pode marcar itens no app;
  as marcações ficam em `catalogo/<imovelId>.checklist` e não alteram o parecer. Cada item pode trazer `url`
  (consulta pública onde o documento é obtido) e `url_confirmada` (`false` quando o endereço não foi conferido).
- Itens de `base_legal` e `jurisprudencia` copiados do catálogo mantêm os marcadores `verificado`, `confirmado`,
  `fonte_oficial` e `controvertido` (seção 5).
- Links sempre `https://`. Tamanho máximo do documento: 200 KB (o banco aceita 256 KiB).

## 5. Catálogo de regras (`collector/garimpo/dd/regras.json`)

Fonte única dos textos jurídicos usados pelos sinais, pelo motor automático e pelo app (o app recebe
uma cópia em `data/regras.json`). Cada regra:

```json
{
  "id": "fracao_ideal",
  "grupo": "titulo",
  "sinal": "fracao_ideal",
  "gravidade": "critico",
  "titulo": "Fração ideal do imóvel",
  "resumo": "Uma linha, linguagem simples, para o cartão e para a explicação do sinal.",
  "por_que_importa": "Parágrafo curto.",
  "o_que_fazer": "Providências.",
  "base_legal": [{"ref": "...", "url": "https://...", "nota": "Resumo: ...", "verificado": true}],
  "jurisprudencia": [{"tribunal": "...", "orgao": "...", "numero": "...", "data": "...", "tese": "...", "url": "...", "confirmado": true}],
  "confirmar": ["[VERIFICAR: ...]"],
  "controvertido": false,
  "modalidades": ["judicial"]
}
```

`grupo`: `titulo` (o que se compra), `rural` (regularidade fundiária e ambiental), `onus` (dívidas e
gravames), `processo` (validade do leilão), `posse` (ocupação), `extrajudicial`, `custos`.

Significado dos marcadores, que a tela sempre mostra:
- `verificado: true`: o teor foi conferido durante a pesquisa (data em `conferido_em`) em reprodução do
  texto ou em fonte oficial. O link aponta para a fonte, que deve ser consultada antes de citar.
- `verificado: false`: referência "a conferir" (citada de memória ou vista só em parte).
- Jurisprudência com `confirmado: true` teve tribunal, órgão e número confirmados em pelo menos uma
  fonte; `fonte_oficial: false` avisa que o link é de fonte secundária e que o inteiro teor deve ser
  conferido no site do tribunal. Precedente sem número confirmado não entra como jurisprudência: vira
  item de `confirmar`, com a frase "não tenho o número do julgado, confirme no site do tribunal antes de usar".
- `controvertido: true`: entendimento disputado ou em evolução.

O arquivo traz ainda `checklist` (itens de conferência antes do lance, com onde obter cada documento e
o link da consulta pública; `url_confirmada: false` indica endereço não conferido) e `custos`
(itens da estimativa de custo total, todos editáveis no app; percentuais são ponto de partida).

O catálogo é gerado por `tools/gerar_regras.py` a partir das fichas de verificação em `docs/pesquisa/`
(cada afirmação com dispositivo, fonte, trecho conferido e observações) e grava também
`referencias.json`, o banco completo de referências para a análise aprofundada.

## 6. Roteiro da análise aprofundada

1. Ler o pedido (`obs` e anexos) e o registro do imóvel; rodar o nível automático.
2. Ler integralmente edital, matrícula e laudo (inclusive PDFs digitalizados).
3. Consultar o processo (DataJud e portal do tribunal, quando acessíveis) e registrar o que foi e o que
   não foi possível consultar.
4. Para cada risco: fato, evidência, consequência, base legal conferida, providência.
5. Pesquisar precedentes do STJ (3ª e 4ª Turmas, e 1ª Seção em matéria tributária) e do TJSP apenas
   sobre as questões efetivamente presentes; citar só o que foi confirmado, com link.
6. Redigir o memorando: síntese e recomendação; o que se compra; situação registral; regularidade
   rural e ambiental; ônus e dívidas; processo; posse; custos estimados; providências antes do lance;
   pontos a confirmar. Tom técnico e direto, sem excesso de formalismo.
7. Gravar `dd/<imovelId>`, atualizar `dd_pedidos/<imovelId>` e avisar o usuário.
