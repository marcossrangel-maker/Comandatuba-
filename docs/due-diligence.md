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
7. **Piso de segurança.** Cada texto (anúncio, edital, matrícula, laudo) é lido duas vezes: pela leitura atual e
   por uma cópia congelada da leitura anterior. Risco vale pela união das duas leituras; fato favorável só vale
   quando as duas concordam. Uma correção da leitura pode acrescentar cautela, mas não consegue esconder um risco
   que a leitura anterior acusava (regra completa na seção 4, "Piso de segurança").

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
  analisadas, e `limites` informa as páginas. Regras do recorte por imóvel:
  - a frase que dá a situação de cada lote é dividida por oração, e cada oração fica com o seu lote; se não dá
    para dividir com segurança, o risco sai como "A confirmar:" para todos os lotes que a frase cita;
  - "os demais lotes", "os outros" e "os restantes" valem para todos menos os citados na frase ou na anterior; a
    ressalva ("todos os lotes, exceto o lote 3, estão ocupados") vale para todos menos o ressalvado, e o lote
    ressalvado recebe o risco como "A confirmar:", porque a ressalva não prova o contrário;
  - o risco dito de "o imóvel", sem dizer qual, depois do último lote e mesmo sob título geral ("DOS ÔNUS",
    "VISITAÇÃO"), sai como "A confirmar:" para os outros lotes, com o aviso de trecho sem dono certo; comissão,
    parcelamento e débitos de praxe continuam cláusula geral;
  - o confrontante citado com a matrícula e a área dele não é outro imóvel do documento: as divisas (pontos
    cardeais, frente, fundos, lista sob o título CONFRONTANTES) não apagam o imóvel do anúncio;
  - a rede de segurança ("Traz vários lotes") dispara também em tabela de matrícula, área e valor e em frase que
    apresenta dois imóveis lado a lado; não dispara por matrícula citada como reserva legal, compensação,
    servidão, acesso, vizinho ou unificação;
  - lotes sem matrícula própria são partes de um imóvel só quando o texto diz que ele é formado, composto ou
    dividido neles, ou quando as áreas somam a área dada antes ou a do anúncio; nesse caso não há aviso de
    vários lotes nem rebaixamento dos riscos. Lotes com matrícula ou avaliação própria, ou com regra de venda por
    lote em qualquer ponto do documento, continuam tratados como vários; a proibição expressa de venda em
    separado ("não serão vendidos separadamente") mantém o imóvel único;
  - a área de gleba, quinhão ou parte com nome não é lida como a do imóvel: se o documento só traz a área das
    partes, `fatos.area_ha` fica vazio, com aviso para somar e conferir (a soma não é feita, porque pode estar
    incompleta);
  - matrícula, área, CCIR, CAR, CIB e cartório ditos do confrontante, confinante, vizinho ou lindeiro, do imóvel
    de origem (matrícula ou registro anterior, desmembramento, unificação) ou citados de passagem (a matrícula da
    reserva legal compensada) não são lidos como do imóvel, venham antes ou depois dos dados próprios. A área de
    origem igual à do anúncio é aceita. O dado ambíguo que é o único do documento é usado com aviso ("A medida
    de área vem junto da descrição de outro imóvel (confrontante ou de origem); confira se é a do imóvel."); se o
    documento só traz matrícula ou área de outro imóvel, o campo fica vazio e a análise avisa que a do imóvel não
    foi identificada. O imóvel declarado sem matrícula mantém esse risco mesmo que o texto cite a do vizinho;
  - na matrícula, a área remanescente, ou a que o imóvel "passa a ter" por averbação, substitui a da abertura, com
    aviso de que há mais de uma medida. "Matrícula atual: X" e o número do quadro "MATRÍCULA / FICHA" são lidos
    como a matrícula do imóvel; o "nº 2" de "Livro nº 2" não é;
  - arquivo de matrícula com mais de uma certidão: só é lida a que corresponde à matrícula do anúncio ou, na
    falta dela, à área, e `obs` informa ("O arquivo traz 2 matrículas: foi lido só o registro da matrícula
    22.222, que corresponde ao anúncio."). O arquivo só se divide quando o título abre de fato outra matrícula:
    se a numeração dos atos continua, a matrícula foi apenas citada num ato. Se não dá para saber qual certidão
    é a do anúncio, se o anúncio reúne várias ou se a divisão é duvidosa (título solto com atos numerados de
    novo, certidão sem os primeiros atos), matrícula, área, cartório e ônus não são extraídos, os riscos de
    todas as certidões saem como "A confirmar:", `obs` traz "Traz mais de uma matrícula: confira o que se
    refere a este imóvel." e o semáforo não pode ser verde;
  - no laudo, a lista numerada sob título de pesquisa de mercado (pesquisa de mercado, elementos comparativos,
    dados de mercado) é tratada como amostras quando todos os itens têm bem e preço; uma página pode sair só em
    parte, e `limites` informa a página. A página de conclusão, a que cita o imóvel avaliado e a que fala do
    valor de mercado fora de ficha ficam.
- **Carimbos.** O carimbo que o tribunal ou o cartório imprime em cada página ("Para conferir o original,
  acesse o site...", "Este documento é cópia do original, assinado digitalmente por...", "Solicitado por:",
  "Visualização disponibilizada...") sai do texto antes da leitura: o número de processo e o nome de quem
  assinou não são do documento e, lidos no meio de uma frase, passavam esses dados ao ato vizinho. Só sai a
  linha que começa pelo carimbo ou o carimbo na forma exata; na dúvida, a linha fica.
- **Fração ideal.** A venda de parte ideal afirmada pelo documento é `critico`. A penhora de parte ideal com
  venda do imóvel inteiro na mesma frase (CPC, art. 843) sai no máximo como "A confirmar:", com gravidade
  `atencao`; com o art. 843 citado e sem percentual, não gera achado. A cláusula de preferência do coproprietário
  ou do cônjuge, sem percentual e sem dizer que a parte é leiloada, não gera alerta quando cita o art. 843 e vale
  no máximo como leitura em tese sem ele. A frase com fração que não é do coproprietário e termo de venda nunca
  fica em tese: vale ao menos como "A confirmar:", com a gravidade da regra.
- **Ônus.** `fatos.onus` marca o gravame do próprio processo ("Penhora (Av.2, a deste processo)", "Hipoteca
  (R.1, em favor do exequente)") e lista a ação de outro credor averbada na matrícula ("Averbação de ação
  (Av.5)"). O achado `penhoras_multiplas` não é gerado quando os únicos gravames lidos são os do próprio
  processo; ônus citado só em cláusula de praxe (baixa de penhoras, intimação de credores, hipoteca que garante
  o parcelamento) não entra na lista. O sinal de outros credores que o coletor viu no anúncio só é dispensado
  quando a releitura do texto prova que todos os gravames citados são do próprio processo. Para isso:
  - o texto tem de estar inteiro: a base guarda só os primeiros 1.500 caracteres da descrição, e reticências em
    qualquer ponto (também antes de "Alertas da fonte:"), frase que para no meio ou parêntese aberto indicam corte;
  - cada penhora, hipoteca, ação averbada, arresto, sequestro, bloqueio, caução, penhor, cédula rural ou protesto
    contra alienação precisa trazer a marca do processo: o número dele (o do edital ou o do anúncio) ou uma fórmula
    como "destes autos" e "exequente da presente ação", desde que ela qualifique o gravame. Gravame sem marca nenhuma
    não prova nada;
  - não pode haver outros credores, outros ônus, concurso de credores ou crédito habilitado;
  - todo ato numerado (R.3, Av.3, "Registro 3", "Averbações nºs 5 e 6") tem de ser um gravame do processo.

  Não contam a menção negada, a hipótese ("eventual arresto", "caso existam outras penhoras") e a cláusula de praxe
  (intimação de credores, baixa de penhoras, ordem de pagamento), salvo se a frase afirma que o gravame existe ou diz
  de quem ele é. Faltando a prova, o achado sai como "A confirmar:" e `o_que_vimos` diz o motivo.

  O corte do texto do anúncio deixa de pesar quando o edital ou a matrícula foi lido por inteiro (sem página
  ilegível e com o lote identificado) e só mostra gravames do próprio processo: o que o anúncio cortou está no
  documento. A marca do processo exige que o credor seja o exequente (pelo nome inteiro, não só por "banco" ou
  "fazenda") ou que a fórmula qualifique o gravame: a hipoteca descrita só pelo nome de outro credor aparece sem
  a marca e gera `penhoras_multiplas`. "Conversão em penhora do arresto" conta como a penhora, não como arresto
  de outro credor.
- **De quem é cada gravame.** A matrícula não diz qual penhora é a do leilão. Por isso o motor entrega a cada
  leitura o que já sabe do leilão: o número do processo e o nome do exequente lido no edital. O número vale por
  níveis. É certo o da fonte de maior peso que trouxer número: o anúncio; na falta dele, o informado no pedido;
  depois os editais e, por fim, os laudos. É duvidoso o número que só uma fonte de menor peso dá (o laudo de
  outra execução, o edital que diverge do anúncio): não prova que o gravame é o do leilão nem que é de outro
  credor, e o achado sai como "A confirmar:". É aparentado o número que o edital liga ao seu processo
  (principal, origem da carta precatória, apenso, numeração antiga): não conta como outro credor. O edital é
  lido antes do laudo, e os dois antes da matrícula e dos demais documentos; a lista de documentos sai na ordem
  de entrada. O nome do exequente só serve para comparação: não entra em fato, trecho ou aviso. Com esse
  contexto:
  - o ato da matrícula (penhora, arresto, sequestro, ação averbada) que cita o número do leilão sai marcado
    ("Penhora (Av.5, processo N, a deste processo)") e não conta como outro credor;
  - o ato que só cita outro número de primeiro grau gera `penhoras_multiplas` com certeza alta. Não decidem o
    número de segundo grau, o da carta precatória, o dos embargos e o do incidente (são desdobramentos), nem o
    número diferente quando o credor nomeado no ato é o próprio exequente (pode ser o processo de origem ou o
    cumprimento de sentença);
  - sem número, o credor nomeado no ato ("em favor de", "movida por", "requerida por", "a requerimento de",
    "exequente:") que não é o exequente do leilão gera o achado como "A confirmar:", porque o crédito pode ter
    sido cedido; se a penhora do próprio processo está identificada em outro ato, a certeza é alta;
  - arresto e sequestro sem marca do processo geram "A confirmar:"; com número de outro processo, certeza alta;
  - a hipoteca cujo credor tem o nome do exequente do leilão sai marcada ("Hipoteca (R.3, em favor do exequente)")
    e não conta como outro credor, no edital e na matrícula: é o caso do banco que executa a própria garantia. A
    comparação é pelo nome inteiro ("Banco do Brasil" e "Banco Mercantil do Brasil" são dois); sem o exequente
    conhecido, ou com o credor dito fora das fórmulas, a hipoteca continua gerando o achado;
  - no edital, no laudo e no texto do anúncio valem as mesmas regras, e também: o ramo dito junto do gravame
    ("penhora trabalhista", "penhora em execução fiscal") quando o processo do leilão não é daquele ramo (o ramo
    só decide com o processo, a vara, a natureza ou o exequente do leilão conhecidos); "outro processo", "outro
    juízo" e "outro credor" junto da constrição; "há ainda penhora" e "consta também penhora" (a confirmar, ou
    alta com a penhora do processo identificada); "duas penhoras" ou "2 penhoras" afirmadas sobre um imóvel só
    (alta) e "constam penhoras" sem quantidade (a confirmar), salvo quando a frase trata de vários bens;
  - a penhora dita pelo verbo ("o imóvel foi também penhorado em outro processo") só entra na conta quando a
    oração a dá a outro processo, ramo ou credor: "imóvel penhorado" sozinho repete o que o edital já diz do bem;
  - o protesto contra alienação de bens entra em `fatos.onus` ("Protesto contra alienação de bens (Av.3)") e gera
    o achado como "A confirmar:";
  - o ato que abre o item seguinte de uma lista ("penhora em favor de X, Av.7 - penhora destes autos") não é
    atribuído à menção anterior; a penhora que o texto dá a outro credor fica em `fatos.onus` ainda que sem ato;
  - o número que decide é o que o ato liga ao gravame: o número do leilão citado no fecho da certidão, ou em
    outro ponto do ato, não faz do ato o do leilão; o desdobramento dito longe do número ("agravo", "embargos")
    não faz dele o número de um incidente; o cancelamento de outro ato não tira este;
  - a comparação do credor com o exequente aceita a sigla, a abreviatura, o órgão que representa o ente, mais de
    um exequente, o cônjuge dito junto da parte ("Fulano e sua mulher Beltrana") e o espólio no lugar da parte.
    O nome apenas parecido (o que contém o do exequente, o sobrenome em comum) sai como "A confirmar:", porque
    pode ser outra empresa do grupo ou outra pessoa. O credor lido dentro do próprio gravame ("ação movida por
    X", sem exequente no cabeçalho) não vira o exequente do leilão: o exequente nunca é lido de modo circular;
  - a fórmula que não dá nome a ninguém ("em favor da parte credora", "a requerimento do banco exequente") não
    acusa outro credor; quem aparece no ato sem ser o credor também não; as custas ditas no meio do ato não
    escondem o exequente dito depois delas;
  - sem número no padrão do CNJ, decidem o juízo e o ramo ditos no ato: a vara do trabalho, quando o leilão não é
    trabalhista, gera o achado com certeza alta; a vara de outra comarca e o número incompleto, "A confirmar:";
  - contam como constrição a averbação da execução (CPC, art. 828), a distribuição de ação averbada e a
    "constrição judicial"; a segunda averbação do próprio exequente (reforço de penhora, carta precatória,
    arresto) não é afirmada como de outro credor;
  - tabela com barra vertical: cada linha é uma menção; lista com parênteses: a marca da primeira penhora não
    passa para a segunda; uma menção com dois processos ou dois credores conta o que não é o do leilão; o plural
    com lista de atos ("penhoras das Av.5, Av.6 e Av.7") gera o achado ao menos como "A confirmar:";
  - não acusam outro credor: a cláusula de limpeza ("as penhoras em outros processos serão canceladas"), a
    descrição genérica, o plural que o texto dá ao próprio processo ("duas penhoras, ambas do mesmo processo"), o
    ramo ou o "outro processo" ditos de outra coisa ou de outros bens, e "ainda", "também" e "nova" na narrativa
    da própria penhora ("determinou-se, ainda, a penhora do imóvel"). "Há penhoras a serem canceladas" fica no
    máximo como "A confirmar:";
  - "estes autos", "em epígrafe" e "supramencionados" dão o gravame ao processo do leilão, também no rol de ônus
    ("Av.12 - Penhora: estes autos"), e o item sai com a marca do processo;
  - o laudo é lido com as mesmas regras. No texto do anúncio, o número que está na linha do gravame não é tomado
    como o processo do leilão, e sem processo conhecido o anúncio não afirma "outro processo";
  - a releitura do texto do anúncio com esse contexto gera qualquer sinal de texto que o coletor não tenha
    marcado (`penhoras_multiplas`, `indisponibilidade`, `direitos_possessorios` e os demais), com `o_que_vimos`
    começando por "O anúncio menciona". A ocupação é exceção: segue o campo do anúncio e os documentos.

  Limites: sem o número do processo do leilão (nem no anúncio, nem no pedido, nem no edital), a única penhora da
  matrícula continua presumida a do leilão; sem número no anúncio e com dois editais que divergem, os dois
  números ficam certos; o nome de pessoa física só é comparado quando vem depois de uma das fórmulas acima; de
  uma lista de exequentes separados por vírgula só o primeiro nome é lido (o segundo, quando ligado por "e", e o
  cônjuge são lidos); o mesmo credor com outro número de processo não gera achado; duas cópias da mesma
  matrícula num arquivo só, e o ato que transporta vários ônus, registram só parte dos itens em `fatos.onus` (o
  sinal aparece do mesmo jeito); "penhorado nestes autos e também nos autos nº X", na mesma oração, não é
  separado.
- **Gravames: regras da terceira verificação.** Valem para a matrícula, o edital, o laudo e o anúncio relido, e
  somam-se às dos itens "Ônus" e "De quem é cada gravame". Foram escritas depois de uma revisão independente da
  leitura, com comparação caso a caso contra a leitura anterior; sobre elas vale o piso de segurança (item próprio,
  adiante).
  - **Hipoteca pelo adjetivo.** Cédula rural hipotecária, cédula pignoratícia e hipotecária, garantia hipotecária e
    ônus hipotecário contam como hipoteca. A cédula só pignoratícia não conta, nem a garantia do lance parcelado ou do
    financiamento oferecido ao comprador.
  - **Certidão do juízo e custas.** "Conforme certidão expedida pela 3ª Vara..." é o título do ato, e o que vem depois
    é lido. O ato só termina no fecho da certidão do cartório ("Certifico que...", "O referido é verdade..."). Custas
    e selo no meio do ato não o encerram.
  - **Cancelamento.** O gravame só sai da lista quando o texto afirma, no passado e sobre aquele ato, que ele foi
    cancelado, baixado, levantado, desconstituído, revogado ou declarado sem efeito, e a decisão está de pé. Não
    cancelam:
    - o pedido, a ação, os embargos, o recurso, a exigência e o mandado devolvido;
    - a negativa ("não foi declarada insubsistente");
    - a decisão de cancelamento reformada, revogada, suspensa ou anulada, a provisória (liminar, tutela) e a que tem
      recurso pendente;
    - a promessa e a providência a cargo de alguém;
    - o cancelamento parcial ou só sobre uma fração. O cancelamento "sobre a parte ideal" só vale para o gravame que
      recaía na mesma parte;
    - a revogação de outra coisa (depositário, suspensão, expressão retificada);
    - o ato citado porque permanece ou porque a credora anuiu.

    A ligação se faz, nesta ordem, pelo ato citado, pelo número do processo, pelo credor e pelo tipo, quando há um só
    gravame dele. Sem ligação segura, o gravame continua na lista, com aviso. O ato posterior que desfaz o
    cancelamento, inclusive o que cancela o ato de cancelamento, devolve o gravame.
  - **Quitação.** "Hipoteca quitada" e "quitada e baixada" tiram o gravame. Se o texto diz que a baixa falta
    ("quitada, pendente de baixa", "mas não baixada"), que a quitação é parcial ou que é só alegada por alguém, o
    gravame fica e sai ao menos "A confirmar:".
  - **Pergunta e campo.** A resposta vale para o campo mais próximo, e o "não" vale para o que se perguntou:
    - "Existe hipoteca? Não.", "Resposta do perito: não" e "Outras penhoras: não há" negam o gravame.
    - "As hipotecas foram quitadas? Não.", "O imóvel está livre de hipoteca? Não." e "O usufruto foi extinto? Não." o
      afirmam.
    - O campo só nega com "não" seguido do fim, de "há", de "consta" ou de verbo de localização ("não localizado").
      "Não averbada", "não paga", "não cumprido" e "não cancelada" falam do que existe e não negam.
    - Quem não soube dizer, não teve acesso ou respondeu "Prejudicado" não nega: sai "A confirmar:". Se a pergunta era
      sobre a baixa, o gravame fica.
    - "Prejudicado" só cala quando o motivo dito é não haver o gravame ou quando a pergunta depende da anterior ("Em
      caso positivo, qual?").
  - **Rol com um rótulo só.** Em "Penhoras: Av.5 - Proc. A; Av.6 - Proc. B", cada item é uma penhora, julgada pelo que
    ele mesmo diz, com os itens na mesma linha, em linhas separadas ou juntos na linha de baixo do título. Em "R.3,
    R.4 e R.5 em favor do Banco X", o credor vale para os três.
  - **"Destes autos" como comparação.** Em "penhora anterior à deste processo", "além da destes autos" ou "a deste
    processo e a da Av.6", a outra penhora não é marcada como a do processo e sai ao menos "A confirmar:". "Não consta
    outra além da destes autos" não gera achado.
  - **Credor nomeado.** "Credor hipotecário: Banco X, R.3" afirma a hipoteca; só com o nome, sem ato, sai "A
    confirmar:". O nome de banco, cooperativa ou ente público colado ao ato ("Penhora: Av.6, Cooperativa X") vale como
    credor e sai "A confirmar:" quando não é o exequente. A intimação genérica dos credores continua sendo praxe.
  - **Ações averbadas.** Premonitória, execução, cumprimento de sentença e ação de cobrança que dão título ao ato
    contam como averbação de ação. A premonitória do próprio exequente não é de outro credor. Ação reipersecutória,
    real, anulatória ou civil pública sai no máximo "A confirmar:". Execução de desmembramento, de obra ou de plano, e
    ação de retificação ou partilha já cumprida, não contam.
  - **Nome do credor.** A letra ou o número que fecha o nome distingue ("Bloco A" e "Bloco B"). A forma societária não
    distingue (S.A., SA, Sociedade Anônima; Ltda., Limitada).
  - **Ato que só altera.** Aditivo, retificação, prorrogação, ampliação e troca de depositário seguem o gravame que
    alteram, salvo se trouxerem outro processo, outro credor ou gravame novo. Cessão, sub-rogação, transferência ou
    troca de credor deixa o gravame "A confirmar:", quer o crédito passe do exequente a outro, quer de outro ao
    exequente, e o gravame deixa de ser mostrado como do exequente.

  Limites, que já eram assim na leitura anterior e que o piso de segurança não alcança. Não são lidos, e por isso
  podem esconder gravame: a menção presa por vírgula a uma negação de outra coisa ("Sem ocupantes, hipoteca do R.3 em
  favor do Banco Outro S.A.", "O executado não possui outros bens, indisponibilidade averbada na Av.7."); "Não foram
  localizados documentos da hipoteca do R.3"; o nome de outro banco que contém o do exequente ("Banco Exemplo de
  Investimento S.A."), tomado pelo exequente; o ato que cita primeiro o processo do leilão e só depois o da própria
  penhora; o exequente pessoa física com letra solta no nome; "Ofício Cível de Campinas" sem a palavra vara; a cessão
  narrada dentro do registro da hipoteca com o exequente como devedor. A penhora do próprio exequente em outro
  processo e o arrolamento de bens sozinho não geram achado. Alarmes a mais: "Aceita financiamento bancário com
  hipoteca do imóvel."; "Penhora: não averbada (processo X)", com certeza alta; a hipoteca cancelada "conforme recibo
  parcial e final", que fica na lista pela palavra "parcial"; a hipoteca cancelada por liminar, que aparece afirmada
  porque existe até a decisão final. Numeração fora do padrão do CNJ sai "A confirmar:". Duas hipotecas do mesmo
  credor e um cancelamento que não diz qual: as duas ficam, com aviso. Texto artificial de 100 mil caracteres só com
  cancelamentos, ou em tabela sem pontuação, leva de 10 a 15 segundos.

  Limites que a segunda revisão independente achou na leitura atual e que o piso de segurança cobre. Nestes casos a
  leitura atual, sozinha, deixa de listar o gravame, e é a leitura anterior que o devolve como "a confirmar" (os
  exemplos estão em `tests/piso_divergencias.json`, casos P1 a P8). São eles: o cancelamento de um gravame seguido de
  outro que continua na mesma frase ("Foi cancelada a penhora da Av.4, mas consta hipoteca no R.3 em favor do Banco
  Outro S.A."); outra coisa cancelada, revogada ou extinta depois do gravame ("Hipoteca do R.3 em favor do Banco Outro
  S.A., primeira praça cancelada.", "Penhora da Av.5 [...], liminar revogada."); a decisão recorrida, condicionada ou
  por prazo ("Desconstituída a penhora da Av.5, decisão agravada pelo credor.", "Insubsistente a penhora da Av.5 até
  que se decida a apelação."); o cancelamento só alegado ou feito por engano ("cancelada segundo o executado, sem
  averbação na matrícula"); a indisponibilidade que permanece, dita em outra frase ("Cancelada a indisponibilidade da
  Av.7; permanece a da Av.8."); o usufruto ao lado de outro gravame cancelado ("Usufruto vitalício no R.4, hipoteca
  cancelada."); o arrendamento em andamento depois de "opção de renda com" ("Ótima opção de renda com arrendamento já
  contratado."); e a chácara em loteamento depois de "frente para [...] e". Com o piso desligado
  (`GARIMPO_SEM_PISO=1`), esses gravames e sinais não aparecem.

  Já eram cegos na leitura anterior, e continuam, porque o piso só devolve o que ela lia: na matrícula, "Cancelada a
  penhora da Av.5, decisão agravada." tira a penhora, e "hipoteca em favor da Cooperativa Exemplar, com anuência do
  Banco Exemplo S.A." é marcada como do exequente; "Ônus: usufruto vitalício, hipoteca cancelada." não acende o
  usufruto; no edital e no anúncio, "Não foi informado o motivo da indisponibilidade averbada na Av.7.", "Não há
  divergência quanto à penhora da Av.5." e "Não houve licitantes, havendo hipoteca no R.3." não listam o gravame. A
  matrícula juntada continua sendo a fonte que decide: o gravame que ela traz sem cancelamento é acusado, diga o
  edital o que disser.
- **Sinais lidos do texto (coletor, anúncio relido e documentos).** Regras da terceira verificação para usufruto,
  arrendamento, indisponibilidade, débitos do arrematante, fração ideal, posse, passivo ambiental e recurso pendente:
  - **Regra geral.** A frase é lida em todas as menções do sinal e vale a mais forte. A exclusão só vale para a
    própria menção: mesma oração e mesmo assunto. Na dúvida, o risco fica ou sai "A confirmar:". O trecho mostrado é
    recortado em volta da menção que fundou o sinal.
  - **Negação.** Cala antes ou depois do termo ("Usufruto: não há", "não se constatou arrendamento", "nada consta,
    inclusive servidão") quando se liga à menção só por palavras da própria enumeração de ônus. Não cala:
    - a negação de outra coisa ("não se localizou o devedor, e há indisponibilidade na Av.7");
    - a negação da baixa, do pagamento ou de um dado do gravame ("não há notícia do término do arrendamento", "não há
      comprovante de pagamento da multa ambiental");
    - a que é desfeita na frase ("mas há", "e consta").
  - **Hipótese.** "Se houver" e "eventual" calam a própria menção.
  - **Usufruto.** Conta a palavra com verbo que a afirme, em campo ou rol de ônus, ou com ato. Sem titular nem ato,
    sai "A confirmar:". "Não consta o cancelamento do usufruto" mantém o sinal: afirmado, se o texto diz o ato ou o
    titular; senão, "A confirmar:". Não contam nem entram nos ônus o usufruto de lago, piscina, quadra ou natureza e a
    enumeração legal de titulares de direitos reais. Solta numa enumeração, a palavra só é o direito real quando a
    frase tem rótulo de ônus, outro gravame, ato ou titular: ao lado de palavra de desfrute ("lazer, usufruto e
    descanso") ou dentro da enumeração do uso do imóvel ("ideal para pescaria, usufruto e churrasco", "área de lazer,
    usufruto e descanso") ela não conta, ainda que a frase traga "matrícula", "registrada" ou "averbada"; sem essas
    marcas de uso e sem gravame vizinho ("Sítio com matrícula, cavalgadas, usufruto e trilhas."), sai "A confirmar:".
    O campo respondido com a negativa, em branco ou zerado não conta, também entre parênteses e na célula ao lado da
    tabela ("Usufruto (não)", "Usufruto: N/A", "Usufruto: -", "Usufruto: 0", "Usufruto: livre", "Usufruto | Não"). Na
    tabela, a negativa não vale quando há coluna que pergunta pela baixa ou pela vigência ("Cancelado?"), nem quando a
    linha traz o ato ou uma célula de observação ("R.4 | Usufruto | Não", "Usufruto | Não | vitalício, em favor de
    Maria da Silva Fictícia"). O campo que não diz se há ("Usufruto: não informado", "Usufruto: a verificar") sai "A
    confirmar:".
  - **Cláusula de intimação.** A fórmula genérica (lista do art. 889 do CPC, "se houver") não afirma usufruto,
    arrendamento nem fração. A pessoa certa, sem nome ("o arrendatário do imóvel", "a usufrutuária", "os
    coproprietários de fração ideal", "foram intimados"), sai "A confirmar:". Com nome, ato, contrato ou ocupação, o
    sinal é afirmado.
  - **Arrendamento possível.** "Ideal para", "potencial", "apto a" e "pode ser arrendado" só calam quando regem
    diretamente o arrendamento. Contrato, preço, prazo, ato ou usina definida mantêm o sinal.
  - **Indisponibilidade.** Vale o substantivo e o adjetivo, só para o imóvel, o patrimônio ou os bens, e nunca para
    site, fotos, financiamento, horário, dia da semana, água ou área de lazer. "Indisponível para venda por ordem
    judicial" conta; "indisponível para visitação" não. "Imóvel indisponível", sem juízo, ato ou processo, sai "A
    confirmar:" nos documentos. Vale para ela a mesma regra do cancelamento. A cláusula de praxe que enumera gravames
    no plural, sem prender nenhum a ato, processo ou quantidade, não afirma indisponibilidade: "o MM. Juízo
    determinará a baixa/cancelamento de penhoras, arrestos, hipotecas e indisponibilidades que recaiam sobre o(s)
    bem(ns)", "serão canceladas as penhoras, hipotecas e indisponibilidades que recaiam sobre o imóvel", "caberá ao
    arrematante requerer a baixa de penhoras, hipotecas e indisponibilidades". A lista presa a um gravame certo
    afirma: "as indisponibilidades averbadas na matrícula", "inclusive a da Av.7", "as duas indisponibilidades", "que
    constam da matrícula", "sobre o imóvel pesam penhoras e indisponibilidades". A indisponibilidade dita sozinha, sem
    a lista, também afirma ("as indisponibilidades serão baixadas pelo juízo").
  - **Débitos do arrematante.** Contam na ativa, na passiva, em campo e em "os débitos são do arrematante". O verbo no
    presente (paga, assume, arca, é responsável) precisa ter a dívida como objeto. Não contam os negados, os
    sub-rogados ou pagos com o preço e os só a vencer; "vencidos e a vencer" conta. A isenção do leiloeiro, do banco,
    do vendedor ou do exequente não nega a dívida do comprador. "Livre de ônus" ou "livre de pessoas" também não a
    nega; "livre de ônus e débitos" nega. A cláusula em hipótese ("eventuais débitos", "havendo débitos", "caso
    existam") não diz que a dívida existe e sai "A confirmar:", também quando a fórmula só vem no fim de uma
    enumeração longa ("Eventuais débitos de IPTU, taxas de condomínio, tarifas e encargos de serviços públicos, bem
    como quaisquer tributos, multas e encargos legais, correrão por conta do arrematante").
  - **Fração ideal.** É a do direito posto à venda, penhorado ou do executado. O preço da fração afirma ("Valor de 50%
    do imóvel: R$"). "Lance mínimo de 50% do imóvel: R$" admite duas leituras e sai "A confirmar:". Percentual de
    lance, entrada, relevo, uso do solo e medida aproximada só excluem quando estão colados à fração.
  - **Posse.** "Imóvel de posse", sem registro, conta, também seguido de lugar, área, contrato ou recibo. Não contam a
    posse com propriedade, domínio, matrícula ou escritura, nem a seguida de qualidade (plena, mansa, exclusiva,
    imediata). "Imóvel de posse." seguido, na frase seguinte, da matrícula, da escritura ou do registro do imóvel diz
    as duas coisas: o coletor mantém o sinal, e a análise o dá como "A confirmar:". A matrícula negada, a da área
    maior e a escritura de cessão de posse não rebaixam.
  - **Vizinhança.** O que se diz do vizinho, da região ou do entorno não é fato do imóvel, mas a exclusão não
    atravessa vírgula nem verbo que volte ao imóvel.
  - **Ambiental.** A supressão de vegetação negada, proibida ou apenas prevenida não conta. A recuperação de área
    degradada que não foi feita conta.
  - **Hipoteca do parcelamento.** A hipoteca do próprio bem em garantia do lance parcelado não é gravame existente.
  - **Anúncio cortado.** O sinal que o coletor não marcou e que só aparece na frase cortada no fim da descrição sai "A
    confirmar:".
  - **Certeza no anúncio.** O sinal que o coletor já marcou no anúncio sai com título afirmado. "A confirmar:" aparece
    no que a análise lê dos documentos e no que só a releitura do anúncio encontra.
  - **Trecho do coletor.** Quando o alerta vem da soma de várias penhoras, o trecho mostrado é o da primeira penhora
    contada.
  - **Tempo.** A leitura cresce na proporção do texto, também em frase sem ponto final.

  Limites, que já eram assim na leitura anterior e que o piso de segurança não alcança. Não são lidos, e por isso
  podem esconder o risco: a pessoa que não foi achada ("Não foi localizada a usufrutuária Maria da Silva Fictícia.",
  "Não foi localizado o arrendatário do imóvel."); o passivo ambiental em forma sem verbo ou preso por vírgula a uma
  negação ("Área degradada: não recuperada.", "Há área degradada a recuperar.", "Termo de compromisso ambiental não
  cumprido.", "Não foi apresentada licença, havendo embargo ambiental sobre a área."); a fração dita sem o termo de
  venda ("Quinhão de 1/4 pertencente ao executado.", "Cinquenta por cento do imóvel rural.", "Parte do imóvel: 50%.",
  "12,5% de uma área de terras."); a posse dita sem "imóvel de posse" ("Não há matrícula, tratando-se de posse." e "A
  venda é da posse do imóvel, sem matrícula." só acendem, no coletor, o sinal de falta de matrícula; "O leilão recai
  somente sobre os direitos do executado." não acende nada); o recurso sem o verbo ("Agravo em andamento no TJSP."); e
  o débito atribuído em duas frases ou depois de outra oração ("O leiloeiro não responde pelos débitos de ITR. Eles
  são do arrematante.", "Há dívida de condomínio. Responsabilidade do arrematante."). O coletor fica mudo em "Constam
  outras penhoras", "Hipoteca ainda não quitada", "Usufruto de Maria da Silva Fictícia." e "O usufruto foi instituído
  em favor da mãe do executado e não há averbação de óbito.", que a análise dos documentos lê; "Falta
  georreferenciamento." não é lido por todos os caminhos. Alarmes a mais: "Terreno apto ao plantio, à pecuária ou ao
  arrendamento."; "O contrato de arrendamento foi rescindido em 2022."; "Lance inicial correspondente a 50% do imóvel
  penhorado."; "50% do terreno murado e gramado"; "O recurso pendente não suspende o leilão."; "Destacado de área
  maior, com matrícula própria". O sinal que o coletor marca no anúncio sai sempre com título afirmado, também na
  leitura duvidosa. "Imóvel de posse, pronto para morar, livre de débitos." é lido como venda de posse, afirmada. O
  usufruto solto entre palavras de lazer que a regra não conhece, sem "para" nem "área de" antes e com "matrícula" ou
  "registrada" na frase, sai "A confirmar:" e mantém o vermelho até a conferência. Na matrícula, "Registro: lazer,
  usufruto e descanso." conta como usufruto, como já contava. No coletor, "Usufruto vitalício em favor da mãe do
  executado | Não" (tabela em que o "não" responde a outra coluna) só fica aceso pelo piso.
- **Avaliação atualizada.** Quando o documento traz o valor original e o atualizado, `fatos.avaliacao` é o
  atualizado e `fatos.avaliacao_data` é a data da avaliação original, se o documento a informa. A data da
  atualização nunca é gravada como data da avaliação ("R$ X, atualizado até DD/MM/AAAA" não grava data); quando
  a avaliação original só informa mês e ano, `avaliacao_data` fica ausente e `limites` diz isso. O valor
  atualizado só substitui a avaliação quando o complemento de "atualizado" traz data, índice ou a própria
  avaliação: saldo de contrato, de cédula ou valor "devido a" alguém não entram. O valor original não gera
  `divergencia_avaliacao` com o laudo ou o anúncio que o repete. O valor escolhido entra sempre na comparação,
  ainda que a correção tenha sido pequena.
- **Ocupação.** Três leitores usam as mesmas regras: o coletor, que lê o anúncio e alimenta a nota, e o motor, que lê
  o edital e o laudo. O coletor devolve "ocupado", "desocupado" ou nada. O motor grava o fato (ocupado ou desocupado),
  emite o achado "A confirmar:" ou não diz nada. Na dúvida sobre se uma exclusão se aplica, ela não se aplica: o
  coletor fica com "ocupado" e o motor com "A confirmar:". "Desocupado" só sai de afirmação clara, atual e do próprio
  imóvel; na dúvida, não sai.
  - **O que afirma a ocupação.** O adjetivo ("imóvel ocupado", "sítio invadido por terceiros"); o substantivo
    ("constatou-se ocupação por posseiros", "há invasão no imóvel", "foram encontrados posseiros"); o verbo de moradia
    ou de posse ("o executado reside no imóvel", "posseiros ocupam a área", "o imóvel encontra-se na posse do
    executado", "há inquilino no imóvel"); o morador ouvido ou presente na vistoria ("fomos recebidos pelo morador do
    imóvel"); o ocupante atual ("o atual ocupante é o caseiro"); e os campos "Ocupação:", "Posse:", "Ocupantes:" e
    "Uso:" que apontam alguém. "Não foi possível vistoriar o imóvel, que está ocupado pelo executado" afirma a
    ocupação.
  - **Condição e constatação.** "Estando o imóvel ocupado" no começo da frase é condição; depois de vírgula, no fim da
    frase e com quem ocupa, afirma. "Lá estando" e "estando no local" dizem do oficial: "Lá estando, constatei que o
    imóvel está ocupado" afirma. Depois de "tratando-se de imóvel ocupado", vale o que a frase afirma em seguida.
  - **Pergunta, quesito, campo e formulário.** A pergunta nunca afirma sozinha; vale o que a resposta diz dela:
    a) "ocupado" perguntado e resposta afirmativa: ocupado;
    b) "desocupado", "livre" ou "vazio" perguntado e resposta negativa: ocupado, quando se trata do estado do imóvel,
       com qualquer sujeito e qualquer complemento ("no ato da penhora", "após a reintegração de posse"). Quando se
       trata da entrega futura, da garantia de entrega ou do que um papel ou o vendedor diz: ocupado no coletor e "A
       confirmar:" no motor. "Livre", sem dizer de quê, e a garantia de que o imóvel esteja vazio: nada no coletor e
       "A confirmar:" no motor. Nunca sai desocupado dessa resposta;
    c) "ocupado" perguntado e resposta negativa: desocupado só na forma direta e atual ("O imóvel está ocupado? Não.",
       "Imóvel ocupado: não"); fora dela, nada. "Ocupado por terceiros? Não." nega os terceiros, e não a ocupação;
    d) "desocupado" perguntado e resposta afirmativa: desocupado só na forma direta e atual ou no que o oficial ou o
       perito viu; fora dela, nada;
    e) pergunta de outro assunto, com a ocupação como condição ou complemento ("Posso financiar imóvel ocupado?"):
       nada;
    f) resposta que continua: vale o que a continuação afirma ("Não, salvo o caseiro" é ocupado; "Não, por terceiros"
       é ocupado).
    A pergunta com sujeito antes do imóvel ("O oficial encontrou o imóvel ocupado?") é pergunta sobre a ocupação.
    Também o é a que abre com a circunstância ("Quando da vistoria, o imóvel estava ocupado?", "Quanto à posse: o
    imóvel está ocupado?", "Mesmo após a intimação, o imóvel continua ocupado?"): "quando da", "quanto a" e "mesmo
    após" dizem o tempo ou o assunto, e não a condição. No formulário vale a caixa assinalada. Sem marca, em branco,
    "não informado", "a verificar" e "prejudicado" não dizem nada. O "não" de outro campo ("Imóvel desocupado. Aceita
    FGTS? Não") não é resposta sobre a ocupação; se não se sabe de qual é, fica o risco.
  - **Cada oração vale por si.** Pergunta, regra geral, condição, falta de garantia e cláusula não calam a afirmação
    de outra oração da mesma linha: "Imóveis ocupados não poderão ser visitados - Imóvel ocupado pelo executado" e
    "IMÓVEL OCUPADO PELO EXECUTADO - Será entregue desocupado? Não." são ocupado.
  - **Regra geral.** "Imóveis ocupados não poderão ser visitados", "alguns imóveis podem estar ocupados", "os imóveis
    podem estar ocupados" e a cláusula que nega direito ao arrematante por estar o imóvel ocupado não dizem nada deste
    imóvel. Continuam valendo o plural que afirma ("os imóveis estão ocupados") e o título "IMÓVEL OCUPADO:", que
    seguido só da providência é ocupado no coletor e "A confirmar:" no motor. Num edital com série de títulos de
    cláusula em maiúsculas, esse título não gera achado, e `limites` diz que o documento trata da desocupação por
    cláusula geral.
  - **Construção, lavoura e medida.** "Ocupado por casa de alvenaria", "área ocupada por pastagem" e "área ocupada: 12
    ha" não são ocupação por alguém. Passam a ser quando a frase fala de gente, de uso em curso, de contrato, de posse
    ou de quem ergueu a obra: "por uma casa, cujo morador não quis se identificar", "por casas de um assentamento",
    "por galpão onde funciona oficina", "por casas erguidas sem autorização", "por pastagem do vizinho", "com soja por
    Fulano". Se só a frase seguinte mostra o morador ou o uso em curso ("Ali funciona uma oficina mecânica", "No local
    opera uma transportadora", "A empresa que ali funciona paga aluguel"), o coletor dá ocupado e o motor "A
    confirmar:".
  - **Passado.** A ocupação passada só é encerrada quando acabou por inteiro e nada depois diz quem está lá: nada no
    coletor, "A confirmar:" no motor e, se a frase diz que hoje está vazio, desocupado. Saída em parte ("já retirados
    do lote 2"), volta ("alguns voltaram") ou alguém hoje no imóvel ("Hoje mora ali o caseiro") mantêm ocupado no
    coletor e, no mínimo, "A confirmar:" no motor.
  - **Negação.** "Nunca foi ocupado", "nenhuma ocupação foi constatada" e "não está ocupado por ninguém" são
    desocupado. Negar o modo ("não está ocupado irregularmente") não nega a ocupação: ocupado no coletor e "A
    confirmar:" no motor. O mesmo vale para o desmentido seguido de quem ocupa ("não procede que esteja ocupado pelo
    executado, pois o ocupa o irmão dele"). Negar só a pessoa ("não está ocupado pelo executado") e o desmentido sem
    continuação não geram nada no coletor e saem "A confirmar:" no motor. A negação com ressalva é ocupado ("não há
    ocupantes, salvo o caseiro"). Negar a invasão ou a locação não diz nada, como "não consta que o imóvel está
    ocupado".
  - **"Desocupado" negado.** "Não permaneceu desocupado", "o oficial não encontrou o imóvel desocupado" e "não foi
    entregue desocupado" são ocupado no coletor e "A confirmar:" no motor. "Não entregamos o imóvel desocupado" e "não
    é verdade que esteja desocupado" não geram nada no coletor e saem "A confirmar:" no motor. Essas frases, a entrega
    negada e a resposta em dúvida ("Não. Há contudo um caseiro") calam o "desocupado" dito noutro ponto do texto: nada
    no coletor e "A confirmar:" no motor. "Supõe-se", "não confirmado" e "sem garantia" não dão o imóvel por vazio.
  - **O que não é deste imóvel.** O imóvel vizinho, lindeiro ou confrontante ("ao norte, com terras ocupadas por
    posseiros"), o bairro e a região, a faixa de domínio, a taxa de ocupação, o uso e ocupação do solo, a capacidade
    de ocupação e a invasão de capim, mato ou gado não contam. "Há posseiros na região do imóvel" sai "A confirmar:"
    no motor.
  - **Só "A confirmar:" no motor, e nada no coletor.** A frase que supõe gente sem afirmar ("nenhum posseiro concordou
    em sair", "não foi possível contato com os moradores do imóvel"); o lugar que pode não ser o imóvel do leilão
    ("reside no Sítio Exemplo", "moradores do local"); o passado de moradia ("residia no imóvel"); a suposição ("há
    indícios de que"); a posse sem moradia ("explora o imóvel"); e a condição que diz quem ocupa. Esse "A confirmar:"
    não aparece quando outra frase afirma que o imóvel está desocupado, salvo nos casos do item anterior sobre
    "desocupado" negado.
  - **Contradição.** Quando o texto afirma ocupação e desocupação, o motor emite "A confirmar:" com a evidência da
    ocupação e avisa em `limites`. O coletor não declara nada, salvo quando o "desocupado" vem só da resposta a uma
    pergunta ou a um campo e o texto afirma a ocupação: então fica ocupado.
  - **O ocupante dito.** "O ocupante é o executado." e "Os ocupantes são parentes do executado." afirmam a ocupação,
    em frase própria. Depois de "Não há posseiros no imóvel.", o coletor não declara nada e o motor emite "A
    confirmar:". Não afirmam o ocupante do imóvel vizinho, a condição ("Se o ocupante é o executado, ...") e a
    cláusula ("O ocupante será intimado para desocupar").
  - **Regra no plural e trecho do imóvel.** "Visitas somente em imóveis desocupados", "Financiamento apenas para
    imóveis desocupados" e "Venda de imóveis desocupados" dizem a regra ou a categoria, e não o estado deste imóvel:
    não dão "desocupado". "A parte frontal está desocupada", "Parte do imóvel está desocupada" e "O pavimento superior
    está desocupado" falam de um trecho e também não dão. Continuam dando "Os imóveis estão desocupados" e "Trata-se
    de imóveis desocupados".
  - **Fórmula de praxe.** "Livre ou não de ocupantes", "com ou sem ocupantes" e "ocupado ou não" não dizem nada.
  - **Evidência.** O trecho mostrado é o da frase que fundou o sinal; na pergunta e no campo, ele traz a pergunta com
    a resposta. O nome de quem ocupa é omitido.

  Limites: "o imóvel pode estar ocupado por terceiros" conta como ocupado no coletor e não gera achado no motor;
  "Ocupantes: Fulano de Tal", "Ocupação: irregular", "Ocupação: vago", "Moradores: não há" e o contrato de
  arrendamento vigente sem menção a ocupante não são lidos; "o imóvel estava desocupado em 2015" ainda é lido como
  desocupado; "Não. Há um caseiro que cuida do local", em frase à parte e sem "no imóvel", não desfaz o "não"; a
  célula "Não" com outro texto colado na mesma linha ("Imóvel ocupado - Não lote urbano") é lida como resposta; o
  verbo de moradia não distingue gente de bicho; a frase do documento de vários imóveis que não diz de qual deles fala
  sai "A confirmar:". A negação de posseiros ou invasores ("Não há posseiros no imóvel.", "Imóvel sem invasores") é
  lida como desocupado, embora não diga que o dono ou o executado saiu. "O imóvel está desocupado; nos fundos mora o
  caseiro." é lido como desocupado: "nos fundos" não é tomado como o próprio imóvel. Em texto de guia ou de perguntas
  frequentes sobre imóveis em geral, a resposta a "Imóvel ocupado vale mais a pena?" ou a "Os imóveis da Caixa são
  entregues desocupados? Nem sempre." conta como ocupado no coletor (alarme a mais, e não risco escondido). "Galpão
  ocupado por máquinas e implementos" e "Ocupado na data da penhora: Não" dão ocupado.
  Sobre essas regras vale o piso de segurança (item próprio, adiante): o imóvel fica "ocupado" quando qualquer das
  duas leituras o diz, e só fica "desocupado" quando as duas concordam.
- **Usufruto.** Quando a matrícula lida não mostra usufruto em vigor, o que outra fonte afirma sai como
  "A confirmar:"; a menção em tese continua em tese, com a gravidade limitada a `atencao`.
- **Vegetação nativa.** Quando um documento lido ou o anúncio informa que metade ou mais da área é de vegetação
  nativa, sai o achado `vegetacao_nativa` (gravidade `atencao`), com o título e o texto jurídico da regra própria.
  Vale o maior percentual entre as fontes, e `o_que_vimos` cita as demais: "O edital informa vegetação nativa em
  cerca de 99% da área do imóvel; o laudo, em cerca de 30%.". Abaixo da metade em todas as fontes, não há achado.
  O achado `passivo_ambiental` e o item `embargos` da lista de verificação tratam só de pendência ambiental
  (embargo, autuação, passivo); havendo as duas coisas, saem os dois achados. O percentual de uma parte do
  imóvel (reserva legal, APP) e o do imóvel vizinho não contam como vegetação do imóvel. O que custaria
  desmatar ("os custos e processos para desmatamento deverão ser computados") e o desmatamento que depende de
  licença futura não são pendência; o desmatamento já feito com licença vencida, cassada ou não obtida é.
- **Piso de segurança (`garimpo.piso`).** Cada texto é lido pela leitura atual e, de novo, por uma cópia congelada
  da leitura anterior (`collector/garimpo/anterior/`, cópia do commit `39ced84`, que não é editada). O resultado
  combina as duas:
  - **risco vale pela união.** No motor, o sinal que só a leitura anterior acende entra como "A confirmar:", com a
    gravidade da regra e o trecho que a leitura anterior apontou; o que ela só lia em tese continua em tese; o
    sinal que a leitura atual rebaixou a tese e a anterior afirmava volta a "A confirmar:". No coletor, onde não
    existe "A confirmar", o sinal entra na lista do imóvel (e pesa na nota), e basta uma das leituras dizer
    "ocupado" para o imóvel ficar como ocupado;
  - **fato favorável exige acordo.** "Desocupado" só é gravado, no imóvel e em `fatos.ocupacao`, quando as duas
    leituras dizem desocupado; se só uma diz, o campo fica vazio e o ponto favorável não sai. O gravame só deixa
    `fatos.onus` quando nenhuma das duas o lista: o que só a leitura anterior lista volta marcado "a confirmar"
    ("Indisponibilidade (Av.7, a confirmar)");
  - **a união nunca apaga** o que a leitura atual acusa nem muda a certeza do que as duas afirmam. Se a leitura
    anterior falhar, vale a atual sozinha;
  - na análise, o sinal guardado no imóvel que só a leitura anterior sustenta no texto guardado sai como
    "A confirmar:". O que as duas sustentam, e o que nenhuma vê no texto guardado (veio da fonte ou de trecho que a
    base não guarda), sai afirmado;
  - quando o piso muda a leitura de um documento, `limites` traz a frase "<Documento>: Piso de segurança: a leitura
    anterior deste texto acusava [o ponto] e a atual não; o ponto foi mantido como "a confirmar". Confira o
    trecho.", ou, para o fato favorável, "só a leitura atual deu o imóvel como desocupado; sem o acordo da leitura
    anterior, isso não foi afirmado";
  - **custo declarado.** O alarme que a leitura anterior dava sem razão e que a atual deixou de dar continua
    aparecendo, agora como "A confirmar:" (no coletor, como sinal). A leitura de cada documento leva cerca do dobro do
    tempo. Em texto artificial de 60 mil caracteres sem pontuação (o mesmo trecho repetido), a leitura anterior leva
    de 7 a 52 segundos, contra cerca de 1 segundo da atual; com o piso ligado vale o tempo da anterior, que é o mesmo
    de antes do piso. O piso não cuida do alarme novo (a leitura atual acusa o que a anterior não acusava): esse
    depende de correção da regra. Medida do custo em 1º de janeiro de 2027: nas 155 páginas e nos 171 anúncios reais
    guardados, o resultado com o piso e sem ele é o mesmo; na bateria, ligar o piso muda 635 das 12.767 expectativas,
    todas nos testes da terceira verificação (alarme antigo mantido como "A confirmar:", "desocupado" sem o acordo
    das duas leituras e 17 testes de tempo);
  - `GARIMPO_SEM_PISO=1` desliga o piso, para teste e diagnóstico. A bateria de testes mede a leitura atual, com
    o piso desligado; os testes do piso (`tests/test_piso.py` e `tests/test_piso_divergencias.py`) ligam-no com
    a marca `com_piso`, e `GARIMPO_TESTES_COM_PISO=1` liga o piso na bateria inteira.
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
  do STJ estão marcadas com `estadual` e `federal`, porque a lei rege a cobrança da dívida ativa da União, dos
  Estados, do Distrito Federal e dos Municípios (art. 1º) e a execução fiscal estadual e municipal corre na
  Justiça Estadual; o art. 98 da Lei 8.212/1991 (dívida ativa da União e do INSS) fica só com `federal`. Os
  textos dizem que valem "se o processo for execução fiscal", e a nota do ramo `estadual` começa por essa
  condição, porque nem o anúncio nem a leitura dizem se o processo é execução fiscal.
- `por_que_partes` (nas regras com mais de uma modalidade): o mesmo texto de `por_que_importa` dividido em partes,
  na ordem de leitura. `modalidades` diz a que tipos de venda a parte se aplica; `null` vale para todos. As partes
  unidas por espaço formam exatamente `por_que_importa`. Quem conhece a modalidade do imóvel mostra as partes
  gerais e as dela (em Python, `garimpo.dd.catalogo.texto_da_venda`). Fica o texto inteiro quando a regra não traz
  o campo, quando a modalidade não é conhecida ou quando nenhuma parte vale para ela, o que hoje acontece em
  `preco_vil_risco` na venda direta e na licitação. Em `penhoras_multiplas` cada tipo de venda tem frase
  própria: as da arrematação em execução (inclusive a da hipoteca, do Código Civil, art. 1.501) só no leilão
  judicial, a do art. 27, §§ 11 e 12, da Lei 9.514/1997 no extrajudicial e a do cancelamento dos registros pelas
  vias da Lei 6.015/1973 na venda direta e na licitação. Frases sobre "vendas da Caixa" valem para venda direta e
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
  correspondente vai para `confirmar`. Referência de lei com página no Planalto só entra depois de lida na página
  oficial e registrada em `docs/pesquisa/conferencia-oficial.json` (ver "Leitura das páginas oficiais", abaixo).

Significado dos marcadores, que a tela sempre mostra:
- `verificado: true`: o teor foi conferido (data em `conferido_em`) em fonte oficial ou em reprodução do
  texto. O link aponta para a fonte, que deve ser consultada antes de citar.
- `verificado: false`: referência "a conferir" (citada de memória ou vista só em parte).
- `conferencia: "busca"` (opcional, ao lado de `verificado: true` ou `confirmado: true`): o teor foi visto em
  resultado de busca na internet, em reprodução do texto, sem abrir a página oficial indicada no link. A
  observação de cada uma diz o que foi exibido literalmente e o que veio só em resumo da busca. A tela mostra o
  selo "Não conferido na fonte oficial". Em 30/12/2026 eram 36; depois da leitura das páginas oficiais, em
  01/01/2027, restam 6, todas de sites que o ambiente não abre: `caixa-responsabilidade-ambiental`, `cnj-res65-1`,
  `lei-sp-11331-2002`, `tst-in39-3-XX` e as Súmulas 121 e 128 do STJ.
- Estado em 01/01/2027: das 162 referências, 129 são dispositivos de lei relidos na página oficial do Planalto;
  4 continuam `verificado: false` (3 delas usadas em regras): `caixa-debitos-venda-online-licitacao`,
  `cnj-cnn-320g-indisponibilidade`, `cnj-prov-195-2025` e `geo-carta-arrematacao`. A observação de cada uma
  registra o que a busca mostrou e o que falta. Número de julgado visto só em busca não vira jurisprudência do
  catálogo: aparece em `confirmar` como pista, com o aviso de confirmar no site do tribunal antes de usar.
- Jurisprudência com `confirmado: true` teve tribunal, órgão e número confirmados em pelo menos uma
  fonte; `fonte_oficial: false` avisa que o link é de fonte secundária e que o inteiro teor deve ser
  conferido no site do tribunal. Precedente sem número confirmado não entra como jurisprudência: vira
  item de `confirmar`, com a frase "Número do julgado não localizado: confirme no site do tribunal antes de usar".
- `controvertido: true`: entendimento disputado ou em evolução, sempre com a linha `controversia`.

### Leitura das páginas oficiais (`docs/pesquisa/conferencia-oficial.json`)

Em 01/01/2027 as 26 páginas do Planalto citadas pelo catálogo foram abertas por inteiro, uma de cada vez, no
navegador do ambiente (o site não responde a requisição direta), e o texto vigente foi separado do texto riscado.
Cada dispositivo citado foi relido na redação vigente e comparado com o rótulo e a nota da referência; o que
divergiu passou por segunda leitura antes de ser corrigido. O arquivo registra:

```json
{"data": "2027-01-01", "como": "...",
 "paginas": [{"url": "https://www.planalto.gov.br/ccivil_03/leis/l9514.htm", "norma": "Lei 9.514/1997 (...)"}],
 "referencias": [{"id": "lei9514-27-par1", "pagina": "https://...", "resultado": "corrigida",
                  "o_que_mudou": "...", "observacao": "...", "ref": "...", "nota": "Resumo: ..."}]}
```

- `resultado`: `confere` (a nota já dizia o que o texto diz; 74 referências), `corrigida` (rótulo ou nota
  ajustados; 35) ou `nova` (referência criada a partir da leitura; 20). Nenhuma nota foi contrariada em
  substância; as correções acrescentam parágrafos, exceções e condições, acertam numeração e separam o que é
  texto da lei do que é leitura do catálogo.
- Depois da primeira leitura, os textos finais das regras, da lista de verificação, dos custos e do glossário
  passaram por conferência independente contra as mesmas páginas (três leituras separadas: processo e
  arrematação, garantias e venda de bancos, imóvel rural; cada apontamento foi depois submetido a tentativa de
  refutação). Os 26 apontamentos confirmados foram aplicados: 12 referências novas e correções em cerca de 20
  regras (execução fiscal de Estado e Município na Justiça Estadual, evicção fora do leilão judicial,
  constrições sobre o direito do devedor fiduciante, efeito da apelação, débitos de condomínio, locação e
  arrendamento do imóvel ocupado, terceiro que deu o imóvel em garantia, título da hipoteca, áreas consolidadas
  do Código Florestal, imóvel rural objeto de ação judicial, preferência do condômino).
- Para as referências listadas, a leitura oficial prevalece no gerador sobre o estado anterior (das fichas ou
  das chamadas de `lei()`): o `url` passa a ser o da página lida, a referência fica `verificado: true`, perde
  `conferencia` e ganha `oficial_em` (a data da leitura). `obs` guarda o que mudou, o link anterior, quando era
  de outro site, e a anotação da pesquisa anterior.
- `ref` e `nota` aparecem no arquivo só para as referências vindas das fichas (as fichas ficam como registro da
  pesquisa e não são reescritas). As referências escritas em `tools/gerar_regras.py` se corrigem lá, e o gerador
  recusa texto delas neste arquivo, para não haver duas fontes.
- `oficial_em` fica só em `referencias.json`; `regras.json`, que vai para o app, não o repete. Na tela, a
  referência relida simplesmente deixa de ter o selo "Não conferido na fonte oficial".
- Ficaram de fora, por estarem em sites que o ambiente não abre: atos do CNJ, Instrução Normativa do TST,
  súmulas do STJ, lei estadual de emolumentos e páginas da Caixa. Também não foram lidos, e estão ditos em
  `confirmar` nas regras: o teor da ADI 4.903 (remissão no art. 4º, IV, da Lei 12.651/2012), o das ações a que
  a página remete nos arts. 61-A, 67 e 68 da mesma lei (ADC 42 e ADIs 4.901, 4.902 e 4.937) e os atos a que o
  art. 20 da Lei 9.393/1996 remete. Questões de aplicação sem resposta no texto também ficam em `confirmar`:
  se os arts. 27, § 7º, e 37-B da Lei 9.514/1997 alcançam o arrendamento rural, se o Registro de Imóveis aplica
  à carta de arrematação a regra do imóvel rural objeto de ação judicial (Decreto 5.570/2005, art. 2º, I) e se a
  averbação de indisponibilidade é cancelada com a venda do art. 27, §§ 11 e 12, da Lei 9.514/1997.
- Ponto sensível registrado na regra `itbi_registro`: a Lei Complementar 227/2026 deu nova redação aos
  arts. 35 e 41 do CTN e incluiu os §§ 1º a 4º no art. 38 (valor venal como preço à vista em condições normais de
  mercado, estimado por critérios técnicos e contestável por avaliação contraditória). A regra manda confirmar a
  redação vigente e como os tribunais aplicam esses parágrafos à arrematação.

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
(cada afirmação com dispositivo, fonte, trecho conferido e observações) e do registro da leitura das páginas
oficiais (`conferencia-oficial.json`), e grava também `referencias.json`, o banco completo de referências para a
análise aprofundada. Nunca edite os dois JSON à mão. Depois de gerar, copie `collector/garimpo/dd/regras.json` para `app/data/regras.json`: os testes conferem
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
