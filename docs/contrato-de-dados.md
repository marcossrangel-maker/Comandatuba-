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
  (`.gitignore`): anúncios e fotos são conteúdo de terceiros e o repositório é público. O estado
  durável dos dados reais é a cópia publicada no artefato privado do app (arquivos `data/*`).
- `app/data/` no repositório contém apenas dados fictícios de demonstração (`"exemplo": true`).
- Capas: `data/fotos/<id>.webp` (miniatura local do anúncio, quando a fonte permite obtê-la).
  No campo `fotos` do imóvel, um item que não começa com `https://` é um caminho relativo à pasta
  `data/` (por exemplo `fotos/ld-ab12cd.webp`); a página só exibe imagens locais, porque imagens
  remotas não carregam dentro do artefato. Itens `https://` servem apenas como link.

### Próxima praça (regra única, usada em Python e JS)
Dado o instante `agora`:
1. Considere as praças com `data` definida e `data >= agora`. A próxima praça é a de menor data.
2. Se não houver praça futura mas houver praças sem data, a próxima é a de menor `n` sem data.
3. Se todas as praças têm data e todas já passaram, não há próxima praça (leilão encerrado).
4. `lance_min` vigente = `lance_min` da próxima praça; se ela não tiver valor, o menor
   `lance_min` conhecido entre as praças; se não houver praças, o `lance_min` do imóvel.
5. `desagio_pct = (1 - lance_min / avaliacao) * 100`, só quando ambos existem e `avaliacao > 0`,
   arredondado para inteiro. Valores negativos são mantidos (lance acima da avaliação).
6. `preco_ha = lance_min / area_ha`, só quando ambos existem e `area_ha > 0`.

## 2. Busca salva (filtro)

```json
{
  "id": "b1", "nome": "Sítios até 150 km", "ativo": true, "notificar": true,
  "tipos": ["sitio", "chacara"],
  "modalidades": [],
  "preco_min": null, "preco_max": 1500000,
  "area_min_ha": 1, "area_max_ha": 50,
  "dist_max_km": 150,
  "mesorregioes": [], "municipios": [],
  "desagio_min_pct": null,
  "dias_ate_leilao_max": null,
  "ocupacao": "qualquer",
  "com_construcao": null,
  "nota_min": null,
  "excluir_sinais": ["fracao_ideal", "direitos_possessorios"],
  "texto_inclui": [], "texto_exclui": [],
  "incluir_incompletos": true,
  "incluir_encerrados": false
}
```

Regras de correspondência (todas precisam passar):
- `tipos`: vazio aceita todos **exceto** `terreno`; para incluir `terreno` ele precisa estar na lista.
- `modalidades`, `mesorregioes`: vazio aceita todos. `municipios` é lista de códigos IBGE; vazio aceita todos.
  Se `mesorregioes` e `municipios` vierem preenchidos, basta o imóvel estar em um dos dois conjuntos.
- `preco_min`/`preco_max` comparam com o `lance_min` vigente (regra da seção 1). `area_*` com `area_ha`.
  `dist_max_km` com `dist_capital_km`. `desagio_min_pct` com `desagio_pct`. `nota_min` com `nota`.
- Quando o imóvel não tem o dado exigido por uma restrição numérica: passa se
  `incluir_incompletos` for `true`, falha se for `false`.
- `dias_ate_leilao_max`: a próxima praça precisa ter data e ocorrer em até N dias (contados em
  dias corridos a partir de `agora`, fração conta: 3,5 dias passa em N=4). Sem data: segue `incluir_incompletos`.
- `ocupacao`: `"qualquer"` aceita todos; `"desocupado"` exige `ocupacao == "desocupado"`;
  `"nao_ocupado"` aceita desocupado ou não informado.
- `com_construcao`: `null` ignora; `true` exige `area_construida_m2 > 0`; `false` exige ausência ou zero.
- `excluir_sinais`: falha se o imóvel tiver qualquer um dos sinais listados.
- `texto_inclui`: cada termo precisa aparecer em título + descrição + município + bairro
  (comparação sem acentos e sem diferenciar maiúsculas). `texto_exclui`: nenhum termo pode aparecer.
- `incluir_encerrados`: se `false`, só passam imóveis com `status == "aberto"` **e** com próxima
  praça (regras 1 e 2 da seção 1) ou sem nenhuma praça cadastrada.

Vetores de teste compartilhados: `collector/tests/vetores_filtros.json`
(`{"agora": ISO, "casos": [{"nome":..., "imovel": {...}, "filtro": {...}, "passa": true|false}]}`),
lidos pelos testes do Python e do JavaScript.

### Ordenações
`relevancia` (nota desc, depois data asc), `data` (próxima praça asc, sem data por último),
`preco_asc`, `preco_desc`, `preco_ha` (asc), `desagio` (desc), `novos` (`primeira_vez` desc),
`distancia` (asc). Em toda ordenação, valores ausentes vão para o fim e o desempate é por `id`.

## 3. Estado privado do app

Guardado no banco do artefato (`db`) ou, fora dele, em `localStorage` com as mesmas chaves.
Nunca vai para o repositório.

| Coleção/documento | Campos |
|---|---|
| `buscas/<id>` | Busca salva (seção 2) + `criada_em`. |
| `catalogo/<imovelId>` | `{"id","etapa","lance_max","notas","adicionado_em","atualizado_em","foto"?,"resumo":{titulo,municipio,area_ha,lance_min,proxima_data,url},"checklist":{chave:bool}}`. `etapa`: `interesse`, `analise`, `aprovado`, `lance_dado`, `arrematado`, `descartado`. |
| `dd_pedidos/<imovelId>` | `{"id","pedido_em","status","obs","anexos":[{"id","nome","tipo"}]}`. `status`: `pendente`, `em_andamento`, `concluida`, `erro`. |
| `dd/<imovelId>` | Resultado da due diligence (ver `docs/due-diligence.md`). |
| `relatorios/<AAAA-MM-DD>` | `{"gerado_em","periodo":{de,ate},"resumo":{...},"novos":[...],"proximos":[...],"mudancas":[...],"texto":"markdown"}`. |
| `config/app` | `{"visto_ate": ISO, "tema": "auto|claro|escuro", "ordenacao": "...", "perfil": {...}}`. |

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
