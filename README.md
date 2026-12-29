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
  fontes, grava a coleta nova, processa os pedidos de due diligence feitos no aplicativo e, às segundas e
  quintas, grava o relatório do período e avisa por notificação.
- **Widget**, todo dia depois da coleta: copia o resumo do dia para o widget.

O passo a passo está em `docs/operacao.md`.

## Rodar à mão

```sh
python3 -m venv .venv
.venv/bin/pip install -r collector/requirements-dev.txt

cd collector
../.venv/bin/python -m garimpo fontes                    # fontes registradas
../.venv/bin/python -m garimpo coletar --dados ../data   # coleta (a pasta data/ fica fora do git)
../.venv/bin/python -m garimpo validar --dados ../data   # confere a coleta contra o contrato de dados
```

## Testes

```sh
.venv/bin/python -m pytest collector/tests -q          # coletor e due diligence, sem rede
node --test "app/tests/unidade/*.test.mjs"             # regras do aplicativo
node app/tests/e2e/jornada.mjs                         # um dos roteiros de navegador (Playwright)
```

## Dados e privacidade

- O repositório guarda só código e dados de demonstração inventados (`app/data/`).
- A coleta real, as fotos e as amostras de terceiros não são versionadas (`.gitignore`). A coleta fica no
  banco privado do aplicativo, junto com o estado de quem usa (buscas, catálogo, pedidos e resultados de
  due diligence).
- Chaves de API nunca entram em código, variável de ambiente versionada ou script.

## Limites conhecidos

- As três fontes atuais são bases abertas mantidas por terceiros e hospedadas no GitHub. Elas reúnem
  anúncios de vários leiloeiros, da Caixa e da PGFN, mas não foram conferidas contra as páginas oficiais.
  Confira sempre o anúncio e o edital no site de origem antes de decidir.
- A due diligence automática lê o que está no anúncio e aplica um catálogo de regras. Ela aponta riscos
  e o que conferir; não substitui a leitura do edital, da matrícula e do processo.
- As referências legais do catálogo de regras foram redigidas com cuidado, mas precisam de conferência na
  fonte oficial antes de qualquer uso profissional.
