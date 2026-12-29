# Coletor do Garimpo Rural

Reúne anúncios de leilão de imóveis rurais (sítios, chácaras, fazendas, glebas) no estado de
São Paulo, padroniza os campos, junta anúncios repetidos, guarda o histórico e publica os
arquivos que o app lê. O formato está em [`docs/contrato-de-dados.md`](../docs/contrato-de-dados.md).

A classificação, os sinais de atenção e a nota são **triagem automática** sobre o texto do
anúncio. Não substituem a leitura do edital, da matrícula e do processo.

## Preparo

```sh
python3 -m venv .venv                       # Python 3.11 ou mais novo, na raiz do repositório
.venv/bin/pip install -r collector/requirements-dev.txt
```

## Comandos

Rode de dentro de `collector/` (ou com `PYTHONPATH=collector`). Por isso os exemplos usam
`../data`: a pasta de dados reais fica na raiz do repositório e fora do git.

```sh
cd collector
../.venv/bin/python -m garimpo fontes                          # lista as fontes
../.venv/bin/python -m garimpo coletar --dados ../data         # coleta, baixa capas e consolida
../.venv/bin/python -m garimpo coletar --dados ../data --fontes caixa,radar-oak --sem-capas
../.venv/bin/python -m garimpo coletar --dados ../data --capas-publicadas ../manifesto.json
../.venv/bin/python -m garimpo validar --dados ../data         # confere contra o contrato
../.venv/bin/python -m garimpo relatorio --dados ../data --dias 7 [--buscas b.json] [--catalogo c.json]
../.venv/bin/python -m garimpo exemplo --dados ../.exemplo     # dados fictícios de demonstração
../.venv/bin/python -m garimpo dd ID --dados ../data --doc edital=edital.pdf --doc matricula=matricula.pdf
cd ..
.venv/bin/python tools/rotina.py preparar --trabalho PASTA --dados ARQ   # rodada automática (docs/operacao.md)
.venv/bin/python tools/rotina.py fechar --trabalho PASTA --gatilho trig_...
```

- `dd` faz a análise automática de um imóvel e grava `data/dd/ID.json`. O resultado é privado: nunca
  vai para o git. A consulta ao DataJud precisa da chave em `GARIMPO_DATAJUD_CHAVE`; com `--sem-rede`
  nada é baixado nem consultado, e a análise usa só o anúncio e os documentos informados com `--doc`.
- `tools/rotina.py` é o que a tarefa agendada roda todo dia: recria a base a partir do banco do app,
  coleta, confere e prepara o que vai ser gravado no banco (`tools/plano_banco.py`), o resumo do widget
  (`tools/dados_widget.py`), o relatório e a due diligence pedida no app. `tools/montar_publicacao.py` e
  `tools/plano_publicacao.py` servem só para publicar os dados como arquivos, fora do artefato.

- `coletar` grava `imoveis.json`, `meta.json`, `mudancas.json`, `feed.json` e `fotos/`. Fonte que
  falha, não roda ou devolve zero itens não remove nada. Erros e avisos de cada fonte ficam em
  `meta.json`: **olhe os avisos**, eles indicam base parada ou registros descartados.
- Fonte que tinha 10 ou mais imóveis abertos e devolve menos da metade também não remove nada
  ("lista muito menor que a anterior"). Se a redução for verdadeira, o aviso se repete a cada
  rodada, até as praças passarem: confira na fonte.
- `--capas-publicadas` (rodada em máquina limpa) recebe o `data/manifesto.json` publicado, ou
  uma lista JSON de nomes; essas capas não são baixadas de novo.
- Um cartão é uma venda de um bem. "Site" é o endereço do anúncio (sem `www.`), não o
  agregador que o trouxe. Dois anúncios do mesmo site só viram um cartão quando têm a mesma URL
  ou são réplicas (mesmo município, mesmo lance, mesmas praças, mesma avaliação e mesma área; o
  mesmo agregador ainda exige o mesmo título). Entre sites diferentes valem as regras de
  processo, matrícula, área, lance e data descritas em `garimpo/deduplicar.py`. Matrículas ou
  processos diferentes nunca se juntam. Os demais anúncios do cartão ficam em `outras_fontes`,
  cada um com o lance e a data que mostra; registros separados da mesma matrícula no mesmo
  município ficam ligados em `relacionados`.
- A nota (0 a 100) mede aderência ao objetivo de casa de campo: tipo, distância da capital,
  área, deságio, benfeitorias e os alertas do anúncio. Os pesos estão em `PESOS_PADRAO`
  (`garimpo/enriquecer.py`). Preço não entra na nota, a não ser acima de R$ 10 milhões.
- `meta.json` guarda em `base_em` o momento da primeira coleta: o que ela trouxe é a base
  inicial e não conta como novidade no app nem nos relatórios seguintes.
- `relatorio` grava `relatorio.json` e `relatorio.md` em `<dados>/relatorios` (ou em `--saida`).
  Pode conter informação privada do catálogo: não aponte para pasta versionada.
- `montar_publicacao.py` junta o app e os dados validados numa pasta nova e grava
  `data/manifesto.json`.
- `plano_publicacao.py` compara a pasta de dados com o manifesto anterior e grava o que enviar
  e o que apagar (até 250 arquivos por rodada), além do `manifesto-novo.json`.
- Saída dos comandos: 0 sucesso, 1 falha, 2 uso incorreto.

## Fontes

| id | O que é | Limitações |
|---|---|---|
| `caixa` | Espelho público da lista de imóveis da Caixa | Sem data de leilão nem indicação da praça |
| `leiloes-dados` | Base aberta de anúncios de leiloeiros e da Caixa, com fotos | Terceiro; campos de área às vezes errados |
| `radar-oak` | Página de um radar de leilões | Terceiro; muitos sem descrição e sem avaliação |

Cada módulo de `garimpo/fontes/` é carregado sozinho. Uma fonte nova é um arquivo como este:

```python
"""garimpo/fontes/minha_fonte.py"""
from ..modelo import Imovel, Praca, fazer_id
from .base import Fonte, registrar

URL = "https://exemplo.invalid/leiloes.json"


@registrar
class MinhaFonte(Fonte):
    id = "minha-fonte"
    nome = "Minha fonte"
    url_base = "https://exemplo.invalid"
    prioridade = 60          # menor = preferida quando o imóvel se repete

    def coletar(self, cliente):
        self.aviso = None    # texto opcional: vai para meta.json
        for item in cliente.get_json(URL)["itens"]:
            yield Imovel(
                id=fazer_id(self.id, item["codigo"]), fonte=self.id,
                url=item["link"],  # um endereço por lote: URLs iguais são fundidas
                titulo=item["titulo"], descricao=item.get("texto", ""),
                municipio=item.get("cidade"), categoria_fonte=item.get("categoria"),
                modalidade="judicial", avaliacao=item.get("avaliacao"),
                pracas=[Praca(n=1, data=item.get("data"), lance_min=item.get("lance"))])
```

A fonte só entrega candidatos: localização, área, classificação, sinais e nota são preenchidos
depois. Dado desconhecido fica `None`, nunca um palpite. Todo acesso à rede passa pelo `cliente`.

## Testes e amostras

```sh
.venv/bin/python -m pytest collector/tests -q     # na raiz
```

- Nenhum teste usa a rede: `garimpo.rede.ClienteFalso` responde a partir de dados locais.
- `tests/amostras/` contém apenas dados **inventados**, no formato de cada fonte.
- `tests/amostras_reais/` está no `.gitignore`. Os testes que dependem dela são pulados quando
  a pasta não existe. Nunca copie dados reais para arquivos versionados.
- `tests/vetores_filtros.json` é compartilhado com o app (`node tests/conferir_vetores_js.mjs`).
- `tests/test_regressoes_reais.py` guarda, com frases inventadas, erros vistos em coletas reais.

## Política de coleta respeitosa

- Só dados públicos, sem login, sem contornar bloqueios, CAPTCHA ou proteção contra robôs.
- Um bloqueio é respeitado: a fonte falha com mensagem clara e os dados anteriores são mantidos.
- Intervalo mínimo entre pedidos ao mesmo servidor, poucas tentativas e limite de tamanho
  (`garimpo/rede.py`). Não reduza esses limites para "ir mais rápido".
- Antes de acrescentar uma fonte, leia os termos de uso dela. Anúncios e fotos são conteúdo de
  terceiros: ficam na pasta de dados e no app privado, nunca no repositório.
