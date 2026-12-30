# Garimpo Rural

Monitor de leilões de imóveis rurais no estado de São Paulo (sítios, chácaras, fazendas, haras e glebas).
Coleta os anúncios todo dia, dá nota a cada imóvel, guarda um catálogo do que se quer acompanhar, organiza
a due diligence e entrega um relatório duas vezes por semana.

## Partes

| Pasta | O que é |
|---|---|
| `collector/` | Coletor em Python: fontes, normalização, deduplicação, nota, relatório e motor de due diligence. Ver `collector/README.md`. |
| `app/` | Aplicativo: página web pensada para o celular (módulos ES, Preact e htm embutidos, sem etapa de build). É publicado como artefato privado do Claude e lê a coleta do banco privado desse artefato. Ver `app/ARQUITETURA.md`. |
| `widget/` | Widget Android do aplicativo Claude, com o resumo do dia. É atualizado uma vez por dia, não em tempo real. |
| `tools/` | Rotina da tarefa agendada (`rotina.py`), geração das regras e das referências, cópia de segurança do código. |
| `docs/` | `operacao.md` (como a rotina roda e como refazer um passo à mão), `contrato-de-dados.md` (formatos), `due-diligence.md` (princípios, níveis e catálogo de regras). |

## Como roda sozinho

Duas tarefas agendadas na conta do Claude do dono do projeto:

- **Coleta e relatório**, todo dia de manhã: baixa este repositório, lê o banco do aplicativo, coleta as
  fontes, confere cada anúncio aberto na página do leiloeiro (data, valor e situação), grava a coleta nova,
  processa os pedidos de due diligence feitos no aplicativo e, às segundas e quintas, grava o relatório do
  período e avisa por notificação.
- **Widget**, todo dia depois da coleta: copia o resumo do dia para o widget.

O passo a passo está em `docs/operacao.md`.

## O que o aplicativo faz

- **Explorar**: lista e mapa com filtros e buscas salvas. O perfil de busca, em Ajustes, preenche os filtros
  com um toque ("Usar meu perfil").
- **Busca no mapa**: no mapa do estado, a busca pode ser fechada por cidade (campo com sugestões), por região
  (as 15 mesorregiões do IBGE, marcadas no próprio mapa) e por distância da capital (régua em km, medida em
  linha reta até a sede do município). Tocar em qualquer cidade oferece buscar só nela ou na região dela.
- **Imóvel**: leilão, custos, pontos de atenção com base legal e pedido de análise. O bloco "No site do
  leiloeiro" diz quando a página oficial foi conferida e o que ela corrigiu em relação à base.
- **Catálogo**: o que está sendo acompanhado, com o bloco "Precisa de decisão" para leilões em até 7 dias (a
  aba mostra quantos são) e a lista "Vistos recentemente".
- **Novidades**: o que entrou nas buscas, o que mudou nos acompanhados e os relatórios.

## Rodar à mão

```sh
python3 -m venv .venv
.venv/bin/pip install -r collector/requirements-dev.txt

cd collector
../.venv/bin/python -m garimpo fontes                    # fontes registradas
../.venv/bin/python -m garimpo coletar --dados ../data   # coleta (a pasta data/ fica fora do git)
../.venv/bin/python -m garimpo coletar --dados ../data --paginas-oficiais   # e confere nos sites dos leiloeiros
../.venv/bin/python -m garimpo validar --dados ../data   # confere a coleta contra o contrato de dados
```

## Testes

```sh
.venv/bin/python -m pytest collector/tests -q          # coletor, rotina e due diligence, sem rede
node --test "app/tests/unidade/*.test.mjs"             # regras do aplicativo
node collector/tests/conferir_vetores_js.mjs           # filtros do coletor e do aplicativo dão o mesmo resultado
for r in casca folhas pecas fumaca banco ajustes-dd catalogo detalhe mapa mapa-busca novidades-buscas jornada; do
  node "app/tests/e2e/$r.mjs" || break                 # roteiros de navegador (Playwright), um por vez
done
```

Os roteiros de navegador usam só os dados de demonstração de `app/data/`. O `jornada.mjs` percorre o uso
de ponta a ponta em celular e em tela larga, no tema claro e no escuro.

## Dados e privacidade

- O repositório guarda só código e dados de demonstração inventados (`app/data/`).
- A coleta real, as fotos e as amostras de terceiros não são versionadas (`.gitignore`). A coleta fica no
  banco privado do aplicativo, junto com o estado de quem usa (buscas, catálogo, pedidos e resultados de
  due diligence).
- Chaves de API nunca entram em código, variável de ambiente versionada ou script.

## Limites conhecidos

- A lista de anúncios vem de três bases abertas mantidas por terceiros e hospedadas no GitHub, que reúnem
  anúncios de vários leiloeiros, da Caixa e da PGFN. Data, valor e situação de cada anúncio aberto são
  conferidos na página do leiloeiro quando o ambiente da rodada alcança o site e o site permite a leitura
  automática (`docs/operacao.md`, seção 4). A Caixa recusa acesso automatizado e a PGFN não é alcançada:
  para esses, valem os dados das bases. Confira sempre o anúncio e o edital no site de origem antes de decidir.
- Editais, matrículas e laudos só são baixados quando o site que guarda o arquivo permite robôs. Mega Leilões
  e Portal Zuk não permitem: a análise mostra o link e lê o arquivo quando ele é anexado ao pedido.
- O mesmo imóvel pode aparecer em mais de um anúncio, com datas diferentes. O aplicativo junta os anúncios,
  mostra a data mais próxima e avisa quando ela vem de outro anúncio ou quando outro anúncio tem lance mínimo
  menor; a data e o valor que valem são os do edital. Quem acompanhava um anúncio que foi juntado a outro
  continua acompanhando o imóvel.
- A due diligence automática lê o que está no anúncio e nos documentos que conseguir baixar ou que forem
  anexados ao pedido, e aplica um catálogo de regras. Ela aponta riscos e o que conferir; não substitui a
  leitura do edital, da matrícula e do processo. Quando um documento não pôde ser baixado, o resultado diz
  qual e pede o anexo.
- O ramo da Justiça (estadual, do trabalho ou federal) é deduzido do número do processo ou do texto do
  anúncio. Sem o número, o tribunal do trabalho (2ª ou 15ª Região) sai da sede da vara, quando ela não deixa
  dúvida; nos demais casos fica em branco. Quando o anúncio não traz o número, dá para informá-lo no pedido de análise. Execução fiscal que corre na Justiça Estadual não é reconhecida como tal: as notas próprias da
  Lei 6.830/1980 só aparecem para a Justiça Federal.
- As referências legais do catálogo de regras precisam de conferência na fonte oficial antes de qualquer uso
  profissional. As marcadas com "Não conferido na fonte oficial" foram conferidas apenas em resultado de
  busca na internet, sem abrir a página oficial; as marcadas como não verificadas trazem o que falta
  confirmar. Detalhes em `docs/due-diligence.md`.
- O widget é atualizado uma vez por dia. Ele não recebe avisos em tempo real.
