# Due diligence no Garimpo Rural

Define como a análise de um imóvel é pedida, produzida, guardada e exibida. Vale para o motor
automático (`collector/garimpo/dd/`), para a análise aprofundada feita em sessão de trabalho e para
a tela do app.

## 1. Princípios (valem para qualquer nível de análise)

1. **Nada é inventado.** Todo fato aponta a evidência (trecho e fonte). Toda referência legal traz o
   dispositivo exato (lei, artigo, parágrafo, inciso) e o link da fonte oficial. Jurisprudência só entra
   com tribunal, órgão julgador, número e link; quando o número não foi confirmado, o texto diz
   "Número do julgado não localizado: confirme no site do tribunal antes de usar".
2. **Resumo não é transcrição.** O campo `nota` de uma referência legal é sempre resumo ou
   interpretação e é rotulado assim na tela. Texto de lei só aparece entre aspas quando copiado da
   fonte oficial.
3. **Dúvida fica visível.** O que depende de confirmação fica na lista `confirmar` da regra ou do achado,
   em frases simples, sem colchetes: a tela mostra a lista sob o título "O que falta conferir" (padrão de
   redação na seção 5). No
   relatório em Markdown e no memorando, documentos para o advogado, cada pendência vai entre colchetes, no
   formato `[CONFIRMAR: frase]` (em Python, `garimpo.dd.catalogo.pendencia_em_markdown`). Entendimento
   controvertido ou em evolução é sinalizado como tal e vem com uma linha (`controversia`) que diz qual é o
   ponto em discussão.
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
 "processo_informado": "NNNNNNN-DD.AAAA.J.TR.OOOO",
 "resumo": {"titulo": "...", "municipio": "...", "url": "..."}}
```

`nivel`: `automatica` ou `aprofundada` (seção 2); sem o campo, vale `automatica`.
`status`: `pendente` (aguardando), `em_andamento`, `concluida`, `erro` (com `erro_msg`). Tipos de anexo:
`matricula`, `edital`, `laudo`, `ccir`, `car`, `outro`. Quem processa o pedido atualiza `status`,
`atualizado_em` e grava o resultado em `dd/<imovelId>`.

`aprofundada_rodadas`, `aprofundada_na_fila` e `aprofundada_vez_em` (opcionais): gravados pela rodada automática
em pedido de nível `aprofundada` que está `em_andamento`. Dizem quantas vezes o pedido foi entregue a uma sessão,
se ele espera a vez atrás de outro e quando foi entregue (a fila, a carência e o limite estão em
`docs/operacao.md`). O app não usa esses campos.

`disparado_em` (data ISO, opcional): gravado pelo app logo depois do pedido, quando a pessoa pôde chamar a
análise na hora. Sem ele, o pedido espera a atualização diária. O app usa o campo para dizer se o resultado deve
sair em minutos ou só na próxima atualização (`estadoDoPedido`, em `app/js/nucleo/dd.js`). Refazer um pedido parte
das observações e dos anexos do anterior.

`processo_informado` (opcional): número do processo no formato CNJ, digitado por quem pede a análise quando o
anúncio não traz nenhum. O motor confere o formato e os dígitos verificadores e só usa o número quando nem o
anúncio nem os documentos lidos têm um: ele serve para deduzir o ramo da Justiça e o tribunal e para a consulta
ao DataJud, quando houver rede. O resultado diz de onde o número veio, em `fatos.processo_origem` e em `limites`.
Número inválido é ignorado, com aviso em `limites` (sem repetir o que foi digitado); número diferente do que está
no anúncio ou no edital também é ignorado, e `limites` mostra os dois.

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
    "processo": "0000000-00.0000.8.26.0000", "processo_origem": "", "vara": "", "comarca": "",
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
      "em_resumo": "Uma ou duas frases em linguagem comum, copiadas da regra.",
      "por_que_importa": "Consequência prática para quem arremata.",
      "base_legal": [{"ref": "CPC, art. 843, § 2º", "url": "https://www.planalto.gov.br/...", "nota": "Resumo: ..."}],
      "jurisprudencia": [{"tribunal": "STJ", "orgao": "3ª Turma", "numero": "REsp 0.000.000/SP", "data": "AAAA-MM-DD", "tese": "Resumo da tese.", "url": "https://...", "confirmado": true}],
      "o_que_fazer": "Providência objetiva.",
      "confirmar": ["Frase simples com o que falta conferir."],
      "controvertido": false,
      "controversia": null
    }
  ],
  "checklist": [
    {"id": "ccir", "titulo": "CCIR emitido e sem pendências", "estado": "pendente",
     "onde": "Onde obter.", "por_que": "Para que serve.", "nota": "",
     "url": "https://...", "url_confirmada": true, "regra": "ccir_itr", "base": "Lei 4.947/1966, art. 22, § 1º"}
  ],
  "documentos": [{"tipo": "edital", "titulo": "Edital", "url": "https://...", "lido": true, "paginas": 12, "obs": ""}],
  "consultas": [{"base": "DataJud (CNJ)", "feita": false, "quando": null, "resultado": "", "motivo": "sem acesso de rede"},
                {"base": "Página do lote no site do leiloeiro", "feita": true, "quando": "2026-12-29T10:05:00-03:00",
                 "resultado": "Situação no site: aberto para lances. Próxima data no site: sex, 15/01 14h, lance mínimo R$ 750.000.",
                 "motivo": "", "url": "https://..."}],
  "custos": {"base": 0, "itens": [{"id": "itbi", "titulo": "ITBI", "valor": 0, "nota": "Texto simples.", "confirmar": "O que conferir."}], "total": 0},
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
  ou custo relevante), `info` (contexto), `favoravel` (ponto positivo verificado). O achado leva a gravidade da
  regra do catálogo, com uma exceção: quando a única base é leitura em tese (regra geral que o edital cita com a
  lei, meação, transmissão antiga contada pela matrícula), o título começa com "A confirmar:" e a gravidade é no
  máximo `atencao`. Leitura incerta por outro motivo (documento que não foi reconhecido, matrícula que não
  confirma o que o edital diz) também sai como "A confirmar:", mas mantém a gravidade da regra.
- `achados` vêm ordenados por gravidade (critico, atencao, info, favoravel) e, dentro dela, pela ordem do catálogo.
- **Documento de vários imóveis.** Quando o edital reúne vários lotes ou itens, a leitura procura o do anúncio
  (pela matrícula, pelos valores, pela área e pelos códigos CCIR e CIB do anúncio) e lê só o trecho dele e as
  cláusulas gerais. `documentos[].obs` diz o que foi lido ("Reúne 2 itens: foi lido o trecho do Lote 2, que
  corresponde ao anúncio, além das cláusulas gerais.") e o edital conta como lido. O laudo que trata de mais de
  um imóvel sem separá-los em itens é lido pelos trechos que citam a matrícula do anúncio e fica marcado em
  `obs` ("Trata de 2 imóveis sem separá-los em itens..."); os sinais que só aparecem fora desses trechos saem
  como "A confirmar:". Se o lote não é identificado, ou se o anúncio reúne mais de um item do documento, nenhum
  dado próprio do imóvel é extraído (matrícula, área, avaliação, ocupação, ônus), os sinais saem como
  "A confirmar:" e `obs` traz "Traz vários lotes: confira o que se refere a este imóvel."; nesses dois casos o
  semáforo não pode ser verde. As fichas de pesquisa de mercado do laudo (amostras de outros imóveis) não são
  analisadas, e `limites` informa as páginas.
- **Ônus.** `fatos.onus` marca o gravame do próprio processo ("Penhora (Av.2, a deste processo)", "Hipoteca
  (R.1, em favor do exequente)") e lista a ação de outro credor averbada na matrícula ("Averbação de ação
  (Av.5)"). O achado `penhoras_multiplas` não é gerado quando os únicos gravames lidos são os do próprio
  processo; ônus citado só em cláusula de praxe (baixa de penhoras, intimação de credores, hipoteca que garante
  o parcelamento) não entra na lista.
- **Avaliação atualizada.** Quando o documento traz o valor original e o atualizado, `fatos.avaliacao` é o
  atualizado e `fatos.avaliacao_data` é a data da avaliação original, se o documento a informa. O valor
  original não gera `divergencia_avaliacao` com o laudo.
- **Vegetação nativa.** Quando um documento ou o anúncio informa que metade ou mais da área é de vegetação
  nativa, o achado `passivo_ambiental` sai com o título "Vegetação nativa em grande parte da área: confira onde
  é possível construir" e com o percentual lido em `o_que_vimos`. O texto jurídico continua sendo o da regra.
- `fatos.processo_origem` (opcional) só existe quando o número do processo foi informado por quem pediu a análise:
  "número do processo informado por quem pediu a análise; não consta do anúncio". Nesse caso o item
  `tribunal_processo` da lista continua `pendente` até o número ser visto no edital.
- Campos de `fatos` vazios são omitidos. `evidencias`, `base_legal` e `jurisprudencia` podem ser listas vazias.
- `checklist.estado`: `pendente`, `feito`, `problema`, `nao_aplicavel`. O usuário pode marcar itens no app;
  as marcações ficam em `catalogo/<imovelId>.checklist` e não alteram o parecer. Cada item pode trazer `url`
  (consulta pública onde o documento é obtido) e `url_confirmada` (`false` quando o endereço não foi conferido).
- Itens de `base_legal` e `jurisprudencia` copiados do catálogo mantêm os marcadores `verificado`, `confirmado`,
  `conferencia`, `fonte_oficial`, `controvertido` e `controversia` (seção 5).
- Documento que não pôde ser baixado sai em `documentos[].obs` com o motivo e a orientação de anexar o arquivo
  ao pedido; em `limites`, os documentos não baixados pelo mesmo motivo saem numa linha só. O `robots.txt` do
  site que guarda o arquivo é respeitado: se ele veda robôs (caso dos endereços de arquivos da Mega Leilões e
  do Portal Zuk em 30/12/2026), o arquivo não é baixado e o motivo é "o site não permite que robôs baixem
  este arquivo".
- `consultas` tem sempre a do DataJud em primeiro lugar. Quando o anúncio tem endereço `https://`, vem depois a
  consulta "Página do lote no site do leiloeiro", com `url`: na hora da análise o comando relê a página (se o
  `robots.txt` do site permitir e houver leitor para ele), usa a descrição inteira do anúncio (a base guarda só
  o começo), os documentos que a página oferece e as datas e os valores do site. `resultado` traz a situação do
  lote no site, a próxima data com o lance mínimo e os tipos de documento oferecidos. Lote que o site mostra
  como suspenso, cancelado, encerrado ou arrematado gera uma frase em `limites`. Página que não pôde ser lida
  sai com `feita: false` e o motivo, e a análise segue com o texto guardado na base. A base não é alterada
  pela análise.
- **Modalidade e ramo da Justiça.** O achado leva só o texto e as referências da regra que valem para a
  modalidade da venda e, no leilão judicial, só as referências do ramo da Justiça (`estadual`, `trabalho` ou
  `federal`). `em_resumo`, `por_que_importa` e `o_que_fazer` saem com as partes gerais e as da modalidade (seção 5,
  `por_que_partes`). O ramo vem do campo `ramo` do imóvel ou, na falta dele, do número CNJ do processo (dígito 8,
  5 ou 4 depois do ano). Quando
  a regra tem parágrafo próprio para o ramo (`notas_ramo`), ele vem no fim de `por_que_importa`. Sem ramo
  conhecido, nada é escondido e `limites` avisa. A regra `leilao_trabalhista` só vira achado em leilão da
  Justiça do Trabalho.
- `em_resumo` (na parte da modalidade, quando a regra traz `em_resumo_partes`) e `controversia` de cada achado são
  cópia da regra; em achado sem regra no catálogo
  (divergências, pontos favoráveis, movimentos do processo) valem `""` e `null`.
- `checklist` segue a mesma lógica: itens com `ramos` só aparecem no leilão judicial daquele ramo (Justiça do
  Trabalho não recebe a consulta do TJSP, e vice-versa); com o tribunal identificado, sai a consulta dos outros
  tribunais; sem ramo conhecido, aparecem todos. `regra` e `base`, quando presentes, dizem em que regra e em
  que dispositivo está a base legal do que o item afirma.
- Em `custos.itens`, `nota` é texto simples e `confirmar` (opcional) diz o que o usuário ainda precisa conferir;
  a tela mostra esse texto com a etiqueta "A confirmar". Nenhum dos dois traz colchetes.
- Links sempre `https://`. Tamanho máximo do documento: 200 KB (o banco aceita 256 KiB).

## 5. Catálogo de regras (`collector/garimpo/dd/regras.json`)

Fonte única dos textos jurídicos usados pelos sinais, pelo motor automático e pelo app (o app recebe
uma cópia idêntica em `app/data/regras.json`). As telas não escrevem texto jurídico próprio. Cada regra:

```json
{
  "id": "recurso_pendente",
  "grupo": "processo",
  "sinal": "recurso_pendente",
  "gravidade": "atencao",
  "titulo": "Há indicação de recurso ou ação pendente",
  "resumo": "Uma linha, para o cartão e para a explicação do sinal.",
  "em_resumo": "Uma ou duas frases para o leigo: o que pode acontecer com quem compra e com o dinheiro, e se é caso de desistir, pesquisar mais ou só reservar verba. Sem jargão e sem citar lei.",
  "por_que_importa": "Parágrafo curto, para o advogado (o texto inteiro).",
  "por_que_partes": [
    {"texto": "Frase que vale para toda venda.", "modalidades": null},
    {"texto": "Frase só do leilão judicial.", "modalidades": ["judicial"]}
  ],
  "o_que_fazer": "Providências.",
  "base_legal": [
    {"id": "cpc-675", "ref": "CPC, art. 675, caput e parágrafo único", "url": "https://...", "nota": "Resumo: ...",
     "verificado": true, "controvertido": true, "controversia": "Uma linha com o que é controvertido."},
    {"id": "clt-897-a", "ref": "CLT, art. 897, alínea \"a\"", "url": "https://...", "nota": "Resumo: ...",
     "verificado": true, "ramos": ["trabalho"]}
  ],
  "jurisprudencia": [{"id": "...", "tribunal": "...", "orgao": "...", "numero": "...", "data": "...", "tese": "Resumo: ...", "url": "...", "confirmado": true, "fonte_oficial": false}],
  "confirmar": ["Frase simples, sem colchetes."],
  "controvertido": false,
  "controversia": null,
  "modalidades": ["judicial"],
  "notas_ramo": {"trabalho": "Parágrafo exibido só em leilão da Justiça do Trabalho.", "federal": "..."}
}
```

`grupo`: `titulo` (o que se compra), `rural` (regularidade fundiária e ambiental), `onus` (dívidas e
gravames), `processo` (validade do leilão), `posse` (ocupação), `extrajudicial`, `custos`.

Campos e convenções:
- **Regras com `sinal`** têm título e resumo neutros quanto à fonte ("Há indicação de ...", "Não há indicação
  de ..."): o catálogo não sabe se a indicação veio do anúncio, do edital ou da matrícula. Quem diz a fonte
  é a tela ou o achado da análise (`o_que_vimos`).
- `em_resumo` existe em todas as regras e não afirma nada que o resto da regra não sustente.
- `controversia`: texto quando `controvertido` é `true`, `null` quando não é. Vale o mesmo dentro de cada
  item de `base_legal` e de `jurisprudencia` marcado como controvertido. As linhas das referências vêm das
  observações das fichas de pesquisa.
- `modalidades` (na regra, na referência e no item da lista): em que modalidades de venda vale
  (`judicial`, `extrajudicial`, `venda_direta`, `licitacao`). Na referência o campo só aparece quando ela
  vale para menos modalidades que a regra: dispositivos do CPC sobre arrematação só no leilão judicial, a
  Lei 9.514/1997 só no extrajudicial, as páginas da Caixa só nas modalidades em que a Caixa vende.
- `ramos` (na regra, na referência e no item da lista): lista de `estadual`, `trabalho`, `federal`. Só
  restringe o leilão judicial: o que tem `ramos` não vale para as outras modalidades; no leilão judicial sem
  ramo conhecido, vale (na dúvida, mostra-se tudo). As referências da Lei 6.830/1980 e as Súmulas 121 e 128
  do STJ estão marcadas com `federal` e os textos dizem que valem "se o processo for execução fiscal".
- `por_que_partes` (nas regras com mais de uma modalidade): o mesmo texto de `por_que_importa` dividido em partes,
  na ordem de leitura. `modalidades` diz a que tipos de venda a parte se aplica; `null` vale para todos. As partes
  unidas por espaço formam exatamente `por_que_importa`. Quem conhece a modalidade do imóvel mostra as partes
  gerais e as dela (em Python, `garimpo.dd.catalogo.texto_da_venda`). Fica o texto inteiro quando a regra não traz
  o campo, quando a modalidade não é conhecida ou quando nenhuma parte vale para ela, o que hoje acontece em
  `preco_vil_risco` na venda direta e na licitação e, só em `por_que_importa`, em `penhoras_multiplas` fora do
  leilão judicial (as três frases tratam da arrematação em execução, inclusive a da hipoteca, que vem do
  Código Civil, art. 1.501). Frases sobre "vendas da Caixa" valem para venda direta e
  licitação, e também para o leilão extrajudicial quando a regra lista a referência da Caixa para ele.
- `o_que_fazer_partes` (opcional): mesmo formato, para `o_que_fazer`. Só existe quando há providência própria de um
  tipo de venda.
- `em_resumo_partes` e `o_que_e_partes` (opcionais): mesmo formato, para `em_resumo` e para `resumo` (o "O que é" da
  tela). Só existem quando há frase própria de um tipo de venda, hoje na regra `ocupado`. Em Python,
  `texto_da_venda(regra, "em_resumo", modalidade)` e `texto_da_venda(regra, "resumo", modalidade)`.
- Tamanho: para cada tipo de venda, `em_resumo` tem no máximo 2 frases e `por_que_importa` no máximo 5 (o gerador
  confere). Uma ideia por parte, com o dispositivo dela; a ressalva de conferência fica só em `confirmar`.
- `notas_ramo`: parágrafo adicional da regra para o leilão daquele ramo, exibido depois de `por_que_importa`.
- `base` (opcional, nas regras `parcelamento_judicial` e `comissao_leiloeiro` e no bloco
  `custos.parcelamento_judicial`): dispositivos para exibir ao lado dos números. Na comissão, são os rótulos
  exatos das referências da própria regra, montados pelo gerador, e a tela tira os que não valem para o tipo de
  venda do imóvel.
- `confirmar`: frases simples. A tela põe o título; o relatório em Markdown põe os colchetes (seção 1).
  Padrão de redação: um item por pendência, curto e impessoal, dizendo o que falta e onde confirmar. Modelos:
  "Não conferido no texto oficial: <dispositivo>. Confirme a numeração e a redação vigentes."; "Conferido só em
  reproduções: confirme no texto oficial."; "Número do julgado não localizado: confirme no site do tribunal antes de
  usar."; "Inteiro teor não conferido: confirme no site do tribunal antes de usar.". Nada de contar como a pesquisa foi
  feita (busca, página que não abriu, primeira pessoa): isso fica nas fichas de `docs/pesquisa/` e no campo `obs` de
  `referencias.json`, que não vão para a tela. O gerador para com erro se uma dessas expressões aparecer em regra,
  item da lista, custo ou glossário.
- Referência nova só entra com `verificado: true` quando a fonte foi vista na pesquisa, com endereço e
  trecho registrados na ficha em `docs/pesquisa/`. Sem isso entra com `verificado: false` e a afirmação
  correspondente vai para `confirmar`.

Significado dos marcadores, que a tela sempre mostra:
- `verificado: true`: o teor foi conferido durante a pesquisa (data em `conferido_em`) em reprodução do
  texto ou em fonte oficial. O link aponta para a fonte, que deve ser consultada antes de citar.
- `verificado: false`: referência "a conferir" (citada de memória ou vista só em parte).
- `conferencia: "busca"` (opcional, ao lado de `verificado: true` ou `confirmado: true`): o teor foi visto em
  resultado de busca na internet, em reprodução do texto, sem abrir a página oficial indicada no link. É o caso
  das referências incluídas ou reconferidas em 30/12/2026 (36 ao todo: fichas de `docs/pesquisa/` e referências
  escritas em `tools/gerar_regras.py` com `conferencia="busca"`), quando o ambiente de pesquisa não conseguia
  abrir os sites oficiais. A observação de cada uma diz o que foi exibido literalmente e o que veio só em resumo
  da busca. A tela mostra o selo "Não conferido na fonte oficial".
- Estado em 30/12/2026: das 135 referências, 6 continuam `verificado: false` (5 delas usadas em regras):
  `caixa-debitos-venda-online-licitacao`, `cc-1322`, `cnj-cnn-320g-indisponibilidade`, `cnj-prov-195-2025`,
  `lei9514-26-par3-4` e `geo-carta-arrematacao`. A observação de cada uma registra o que a busca mostrou e o
  que falta. Número de julgado visto só em busca não vira jurisprudência do catálogo: aparece em `confirmar`
  como pista, com o aviso de confirmar no site do tribunal antes de usar.
- Jurisprudência com `confirmado: true` teve tribunal, órgão e número confirmados em pelo menos uma
  fonte; `fonte_oficial: false` avisa que o link é de fonte secundária e que o inteiro teor deve ser
  conferido no site do tribunal. Precedente sem número confirmado não entra como jurisprudência: vira
  item de `confirmar`, com a frase "Número do julgado não localizado: confirme no site do tribunal antes de usar".
- `controvertido: true`: entendimento disputado ou em evolução, sempre com a linha `controversia`.

### Lista de verificação (`checklist`)

Itens de conferência antes do lance, com onde obter cada documento e o link da consulta pública:

```json
{"id": "recursos_trt", "titulo": "Recursos no Tribunal Regional do Trabalho", "por_que": "...", "onde": "...",
 "modalidades": ["judicial"], "ramos": ["trabalho"], "tribunal": "TRT15", "url": "https://...", "url_confirmada": true,
 "precisa": "número do processo", "regra": "leilao_trabalhista", "base": "CLT, art. 897, alínea \"a\""}
```

- `ramos`: o item só aparece em leilão judicial daquele ramo. As consultas do TJSP (`autos_processo`,
  `autos_eproc`, `recursos_2grau`) são da Justiça Estadual; `autos_trt2`, `autos_trt15` e `recursos_trt` são da
  Justiça do Trabalho; `autos_trf3` é da Justiça Federal. O item `tribunal_processo`, sem ramo, manda
  identificar o tribunal e o número do processo no edital.
- `tribunal` (opcional): tribunal da consulta (`TJSP`, `TRT2`, `TRT15`, `TRF3`). O motor em Python tira o item
  quando o tribunal do leilão é conhecido e é outro; quem não usa o campo pode ignorá-lo. No item sem
  `tribunal` que cita "2ª ou 15ª Região" (`recursos_trt`), o motor e o Catálogo deixam só a região do leilão.
- `regra` e `base` (opcionais): regra do catálogo e dispositivo curto que sustentam a afirmação do item. `base`
  só usa referência já conferida da regra apontada (o gerador confere). Única exceção: o item
  `tribunal_processo` não aponta regra e cita direto a referência `cnj-res65-1` (Resolução CNJ 65/2008, numeração
  única dos processos), que fica só no banco de referências.
- `url_confirmada: false` indica endereço não conferido. Os endereços conferidos na pesquisa estão em
  `docs/pesquisa/verificacao-enderecos.json` (em 30/12/2026, os seis endereços da lista estavam conferidos por
  resultado de busca em site do próprio órgão ou operador, sem abrir a página).

### Custos (`custos`)

Itens da estimativa de custo total, todos editáveis no app; percentuais são ponto de partida. Cada item tem
`nota` (texto simples) e, quando há algo a conferir, `confirmar` (a tela mostra com a etiqueta "A confirmar").
`base` (opcional, em `itbi` e `registro`) traz em uma linha os dispositivos do item; as leis citadas têm de estar,
já conferidas, na base legal da regra apontada. A da comissão está na própria regra (`comissao_leiloeiro`).
O bloco `parcelamento_judicial` traz os números do parcelamento do CPC, a `regra` e a `base`.

### Glossário (`glossario`)

Lista de termos para leigos: `{"id", "termo", "curto", "texto", "regra"?}`. `curto` cabe em uma linha (até 90
caracteres), `texto` tem de 1 a 3 frases em linguagem comum e `regra`, quando presente, é o id da regra que
traz a base legal do que o texto diz. A nota de 0 a 100 do app está explicada lá como triagem automática, e
não como recomendação.

### Geração

O catálogo é gerado por `tools/gerar_regras.py` a partir das fichas de verificação em `docs/pesquisa/`
(cada afirmação com dispositivo, fonte, trecho conferido e observações) e grava também
`referencias.json`, o banco completo de referências para a análise aprofundada. Nunca edite os dois JSON à
mão. Depois de gerar, copie `collector/garimpo/dd/regras.json` para `app/data/regras.json`: os testes conferem
que os dois arquivos são idênticos. O gerador para com erro se faltar `em_resumo`, se algo controvertido não
disser qual é a controvérsia, se as partes não somarem o texto inteiro, se uma frase que nomeia o tipo de venda
ficar sem marca, se uma pendência vier com colchetes ou se um item da lista apontar dispositivo de
referência não conferida.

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
