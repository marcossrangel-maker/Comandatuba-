# Contrato de dados do Garimpo Rural

Este arquivo define o que o coletor publica, o que o app guarda e as regras de filtro
compartilhadas entre Python e JavaScript. A fonte de verdade dos campos do imóvel é
`collector/garimpo/modelo.py`.

## 1. Arquivos publicados pelo coletor (`data/`)

| Arquivo | Conteúdo |
|---|---|
| `imoveis.json` | Array JSON, um imóvel por linha (campos de `Imovel.para_dict()`), só imóveis rurais em SP. Campos vazios são omitidos. |
| `meta.json` | `{"versao_esquema":1,"gerado_em":ISO,"base_em":ISO,"total":n,"abertos":n,"fontes":[SaudeFonte...],"exemplo":bool}`. `exemplo: true` indica dados fictícios de demonstração. `base_em` é o momento da primeira coleta: o que ela trouxe é a base inicial, não novidade. |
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

## 3. Estado privado do app

Guardado no banco do artefato (`db`) ou, fora dele, em `localStorage` com as mesmas chaves.
Nunca vai para o repositório.

| Coleção/documento | Campos |
|---|---|
| `buscas/<id>` | Busca salva (seção 2) + `criada_em`. |
| `catalogo/<imovelId>` | `{"id","etapa","lance_max","notas","adicionado_em","atualizado_em","foto"?,"capa"?,"resumo":{titulo,municipio,area_ha,lance_min,proxima_data,url,tipo?,modalidade?,ibge?},"checklist":{chave:bool},"custos"?:{idDoItem:number},"alertas_vistos"?:{"sem_lance":ISO da praça,"dd":gerado_em da análise ou "sem data","saiu":"ausente"|"removido"}}`. `capa` é a peça da folha de capas (`{url,colunas,linhas,coluna,linha,largura,altura}`) guardada para o item continuar com imagem se sair dos dados. Em `custos`, o valor é percentual nos itens `pct_lance` de `regras.json` e reais nos itens `valor`. `etapa`: `interesse`, `analise`, `aprovado`, `lance_dado`, `arrematado`, `descartado`. |
| `dd_pedidos/<imovelId>` | `{"id","pedido_em","status","nivel","obs","anexos":[{"id","nome","tipo"}],"resumo":{titulo,municipio,url}}`. `nivel`: `automatica` (padrão) ou `aprofundada`. `status`: `pendente`, `em_andamento`, `concluida`, `erro` (com `erro_msg`). Ver `docs/due-diligence.md`, seção 3. |
| `dd/<imovelId>` | Resultado da due diligence (ver `docs/due-diligence.md`). |
| `relatorios/<AAAA-MM-DD>` | `{"gerado_em","periodo":{de,ate},"resumo":{...},"novos":[...],"proximos":[...],"mudancas":[...],"texto":"markdown"}`. |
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
