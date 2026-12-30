# Contrato de dados do Garimpo Rural

Este arquivo define o que o coletor publica, o que o app guarda e as regras de filtro
compartilhadas entre Python e JavaScript. A fonte de verdade dos campos do imóvel é
`collector/garimpo/modelo.py`.

## 1. Arquivos publicados pelo coletor (`data/`)

| Arquivo | Conteúdo |
|---|---|
| `imoveis.json` | Array JSON, um imóvel por linha (campos de `Imovel.para_dict()`), só imóveis rurais em SP. Campos vazios são omitidos. |
| `meta.json` | `{"versao_esquema":1,"gerado_em":ISO,"base_em":ISO,"total":n,"abertos":n,"contagem":{"lidos","unicos","fora","anteriores"},"fontes":[SaudeFonte...],"exemplo":bool}`. `exemplo: true` indica dados fictícios de demonstração. `base_em` é o momento da primeira coleta: o que ela trouxe é a base inicial, não novidade. `contagem` explica os totais (abaixo). |
| `mudancas.json` | Array de `Mudanca` dos últimos 120 dias, mais recente primeiro. |
| `feed.json` | Resumo compacto para o widget (ver seção 4). |
| `manifesto.json` | Só na publicação: `{"gerado_em":ISO,"arquivos":{"data/...":sha256}}` dos arquivos de `data/`, para publicar apenas o que mudou. |

Regras gerais:
- `id` só tem `[a-z0-9-]` e é estável entre coletas.
- Datas e horas em ISO 8601 com `-03:00`. Datas simples em `AAAA-MM-DD`.
- `pracas` é a verdade sobre datas e lances. `proxima_data`, `lance_min`, `desagio_pct` e
  `preco_ha` são fotografias do momento da coleta; app e widget recalculam com o relógio atual.
- Imóvel cuja fonte falhou em uma coleta não é marcado como removido.
- Um registro é uma venda de um bem. Os outros anúncios da mesma venda ficam em `outras_fontes`:
  `[{"fonte", "url", "id"?, "lance_min"?, "proxima_data"?}]`. `id` existe quando o anúncio foi
  coletado como registro próprio e fundido; `lance_min` e `proxima_data` são os que aquele
  anúncio mostra e podem divergir do registro principal (confira no site antes de decidir).
- `relacionados` (lista de ids, omitida quando vazia) aponta outros registros da mesma matrícula
  no mesmo município que ficaram separados: outro leilão do mesmo imóvel, outra fração ou um
  anúncio repetido com valores diferentes.
- Novidade: é novo o que surgiu depois de `meta.base_em` e depois da última visita
  (`config/app.visto_ate`). A primeira coleta nunca é novidade.

### Por que os totais diferem (`meta.contagem`)

| Campo | Significado |
|---|---|
| `lidos` | Soma de `fontes[].itens`: anúncios rurais lidos nas fontes nesta coleta (`fontes[].brutos` conta tudo o que cada fonte devolveu, antes de descartar o que não é rural em SP). |
| `unicos` | Imóveis depois de juntar os anúncios repetidos desta coleta. |
| `fora` | Imóveis desta coleta que não entraram na base (encerrados antigos, sem registro anterior). |
| `anteriores` | Imóveis da base que não vieram nesta coleta (mantidos de coletas anteriores). |

`total = unicos - fora + anteriores`; `abertos` é quantos do `total` ainda podem ser disputados. Com
`fora` e `anteriores` iguais a zero, a tela escreve: "218 lidos nas fontes, 173 depois de juntar
repetidos, 172 abertos". `meta.json` sem `contagem` é de coleta anterior a ela: a tela não adivinha.

Onde os dados ficam:
- A pasta `data/` da raiz do repositório guarda o resultado real das coletas e está fora do git
  (`.gitignore`): anúncios e fotos são conteúdo de terceiros e o repositório é público.
- O estado durável dos dados reais é o banco do artefato privado do app, coleção `dados`
  (gravada por `tools/plano_banco.py`, lida por `app/js/nucleo/dados-banco.js`). Os anúncios
  nunca vão como arquivos da página:

  | Documento | Conteúdo |
  |---|---|
  | `dados/meta` | `{"versao", "partes", "total", "gravado_em", "meta"}`. `meta` é o `meta.json` da coleta. É gravado por último: o app só troca de coleta quando ele chega com todas as partes da mesma `versao`. |
  | `dados/imoveis-NNN` | `{"versao", "parte", "partes", "imoveis": [...]}`, em partes de até 180 KB. |
  | `dados/mudancas` | `{"versao", "mudancas": [...]}`, as 600 mais recentes. |
  | `dados/feed` | `{"versao", "feed"}` (seção 4). |
  | `dados/capas` | `{"folhas": {id: {"asset", "colunas", "linhas", "largura", "altura", "total"}}, "capas": {imovelId: [folha, posição]}}`. |
  | `dados/widget` | `{"versao", "widget"}`: o resumo que a tarefa do widget copia para o `data.json` dele (`tools/dados_widget.py`). |

- Capas: o coletor guarda uma miniatura por anúncio em `data/fotos/<id>.webp`. Para o app, elas são
  reunidas em folhas (mosaicos de 8 colunas, peças de 336 x 224, até 40 por folha), enviadas como
  arquivos do artefato e servidas em `/_blob/<asset>`. Cada imóvel aponta para uma peça de uma folha.
  No banco, os itens de `fotos` que não começam com `https://` são ignorados pelo app.
- `app/data/` no repositório contém apenas dados fictícios de demonstração (`"exemplo": true`). No
  artefato eles só aparecem, com aviso, enquanto o banco não tem coleta. Se o banco não responde, o
  app mostra erro com "tentar de novo": dado fictício nunca toma o lugar do dado real.
- Fora do artefato (desenvolvimento e testes), o app lê `data/*` como arquivos. No campo `fotos`, um
  item que não começa com `https://` é um caminho relativo à pasta `data/` (por exemplo
  `fotos/ld-ab12cd.webp`). Imagens de outros endereços não carregam dentro do artefato.

## 1.1. Campos apurados do anúncio

Todos são opcionais: ausente ou `null` quer dizer "não informado". O coletor os calcula em
`collector/garimpo/enriquecer.py` e recalcula ramo, tribunal e data divergente sempre que junta
anúncios.

| Campo | Tipo | Regra |
|---|---|---|
| `tem_construcao` | `true`, `false` ou `null` | `true`: o anúncio menciona casa, sede, residência, galpão, barracão, edificação, construção e semelhantes, ou `area_construida_m2 > 0`. `false`: só quando o anúncio nega de forma expressa ("sem benfeitorias", "s/ benfeitorias", "terra nua", "sem construção"). `null` nos demais casos. "Benfeitorias", sozinha, não afirma construção (pode ser cerca ou pasto). Não contam: finalidade ou possibilidade ("ideal para construir"), proibição, nome de lugar e sede de terceiro. A menção positiva vale sobre a negação. É o mesmo teste do fator `benfeitorias` da nota. |
| `area_construida_m2` | número | Da fonte ou do título e da descrição ("casa de 180 m²", "125 m² (área construída)"), sem confundir com a área do terreno. |
| `ramo` | `"estadual"`, `"trabalho"`, `"federal"` ou `null` | Só em `modalidade: "judicial"`. Pelo número CNJ (dígito `J`: 8 estadual, 5 trabalho, 4 federal) e, sem número, pelo texto de `origem` ("Vara do Trabalho", "Vara Federal", "Vara Cível", "Foro de"). |
| `tribunal` | sigla ou `null` | Só em leilão judicial: `TJSP` (e `TJ` + UF, `TJDFT`), `TRT1` a `TRT24`, `TRF1` a `TRF6`. Pelo campo `TR` do número CNJ; sem número, só quando o texto diz o tribunal ou a região, ou quando é vara estadual ou federal com sede declarada em SP. "Vara do Trabalho de São Paulo" não basta: fica `ramo` sem `tribunal`. |
| `sinais_trechos` | objeto `{sinal: texto}` | Uma entrada para cada item de `sinais`, com até 200 caracteres: o trecho do anúncio (com reticências quando cortado) ou a frase do campo ou cálculo: "Campo de ocupação informado pela fonte: ocupado", "Lance mínimo de R$ 4.500.000 é 30% da avaliação de R$ 15.000.000", "Área de 0,10 ha, abaixo da fração mínima de parcelamento de 2 ha do município". Registro antigo sem o texto de origem: "Sinal registrado em coleta anterior; o trecho não está no texto guardado do anúncio". |
| `data_divergente` | `{"data", "fonte", "url", "lance_min"}` ou `null` | Outro anúncio do mesmo imóvel (`outras_fontes`) indica data futura cujo dia de calendário (Brasília) é anterior ao da próxima praça do registro principal. Guarda a mais próxima. `data` é ISO com `-03:00`, `fonte` o nome legível do site (ou o host), `url` o outro anúncio, `lance_min` número ou `null`. Sem próxima praça com data, fica `null`. |

Sinais (`sinais`), além dos que já existiam:

| Sinal | Quando | Peso na nota |
|---|---|---|
| `indisponibilidade` | O anúncio menciona indisponibilidade de bens. Essa menção não acende mais `penhoras_multiplas`. | -3 |
| `maior_area` | O anúncio descreve o lote como parte de área maior ("em maior área", "destacada de área maior", "a desmembrar", "sem matrícula individualizada", "parte de gleba maior"). | -8 |
| `penhoras_multiplas` | Várias penhoras, hipoteca ou outros credores. | -3 |

Frase negada ("não consta indisponibilidade"), hipotética ("se houver") ou de possibilidade ("pode ser
desmembrada") não acende sinal.

Limpeza dos textos: `cartorio` sem identificação ("RI local", "CRI", "Cartório local") fica vazio
("1º RI local" permanece, porque informa o ofício); `titulo`, `endereco` e `descricao` saem sem
escapes de barra invertida.

Nota: quando há o fator `classificacao` ("não é certo que seja imóvel rural"), não entra o bônus
genérico do fator `tipo` ("imóvel rural").

## 2. Busca salva (filtro)

Campos e padrões em `filtro_padrao()` (`collector/garimpo/filtros.py`), com a mesma regra em
`app/js/dominio/filtros.js`; os vetores em `collector/tests/vetores_filtros.json` conferem os dois.

`com_construcao`: o imóvel tem construção quando `area_construida_m2` é um número maior que zero ou
`tem_construcao === true`. `com_construcao: true` exige que tenha; `false` exige que não tenha (o que
não informa conta como "não tem"); `null` não filtra. `incluir_incompletos` não muda essa regra.

## 3. Estado privado do app

Guardado no banco do artefato (`db`) ou, fora dele, em `localStorage` com as mesmas chaves.
Nunca vai para o repositório.

| Coleção/documento | Campos |
|---|---|
| `buscas/<id>` | Busca salva (seção 2) + `criada_em`. |
| `catalogo/<imovelId>` | `{"id","etapa","lance_max","notas","adicionado_em","atualizado_em","foto"?,"capa"?,"resumo":{titulo,municipio,area_ha,lance_min,proxima_data,url,tipo?,modalidade?,ibge?,ramo?,tribunal?},"checklist":{chave:bool},"custos"?:{idDoItem:number},"alertas_vistos"?:{"dd":gerado_em da análise ou "sem data","saiu":"ausente"|"removido"}}`. `capa` é a peça da folha de capas (`{url,colunas,linhas,coluna,linha,largura,altura}`) guardada para o item continuar com imagem se sair dos dados. Em `custos`, o valor é percentual nos itens `pct_lance` de `regras.json` e reais nos itens `valor`. `etapa`: `interesse`, `analise`, `aprovado`, `lance_dado`, `arrematado`, `descartado`. |
| `dd_pedidos/<imovelId>` | `{"id","pedido_em","status","nivel","obs","anexos":[{"id","nome","tipo"}],"resumo":{titulo,municipio,url},"disparado_em"?: ISO}`. `nivel`: `automatica` (padrão) ou `aprofundada`. `status`: `pendente`, `em_andamento`, `concluida`, `erro` (com `erro_msg`). Ver `docs/due-diligence.md`, seção 3. |
| `dd/<imovelId>` | Resultado da due diligence (ver `docs/due-diligence.md`). |
| `relatorios/<AAAA-MM-DD>` | `{"gerado_em","periodo":{de,ate},"resumo":{...},"novos":[...],"proximos":[...],"mudancas":[...],"texto":"markdown"}`. Cada item de `novos` e `proximos` traz `proxima_data` (a do registro principal), `data_divergente` (acima) e `data_alerta` (a mais próxima das duas), que manda na lista dos próximos, nos alertas, nas contagens e em `dias`. O texto diz quando a data é a de outro anúncio e de que dia partem as contagens ("hoje", "em N dias"). O widget e o aviso de "leilão em até 3 dias" seguem a mesma data. |
| `config/app` | `{"visto_ate": ISO, "tema": "auto|claro|escuro", "ordenacao": "...", "perfil": {orcamento_max, dist_max_km, area_min_ha, area_max_ha, preferencia: "casa"|"terreno"|"indiferente", atualizado_em}}`. O perfil fica guardado para uso futuro: hoje não altera a nota nem a lista. |
| `config/rotina` | `{"coleta": "trig_...", "dd": "trig_...", "agenda": "...", "atualizado_em": ISO}`. Gravado pela rodada automática (`tools/rotina.py`), nunca pelo app, que o usa para oferecer "atualizar agora". |

## 4. Feed compacto (`data/feed.json`)

```json
{"g":"2026-12-29T07:00:00-03:00","n":412,"ex":false,
 "itens":[{"i":"caixa-123","t":"sitio","m":"Atibaia","k":49,"a":12.1,"l":750000,"v":1500000,
           "d":"2027-01-15T14:00:00-03:00","p":2,"o":"j","s":82,"x":"2026-12-28","u":"https://..."}]}
```
`i` id, `t` tipo, `m` município, `k` distância da capital (km), `a` área (ha), `l` lance mínimo
vigente, `v` avaliação, `d` próxima data, `p` número da praça, `o` modalidade (`j` judicial,
`e` extrajudicial, `v` venda direta, `l` licitação, `o` outro), `s` nota, `x` primeira vez visto,
`u` url. Só imóveis abertos, ordenados por `d` crescente (sem data por último). Limite de 400 KB:
se passar, cortam-se os de menor nota.
