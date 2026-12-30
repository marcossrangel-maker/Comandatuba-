# Operação do Garimpo Rural

Como o monitoramento roda sozinho, o que cada rodada grava e como refazer um passo à mão.

## 1. O que roda sozinho

Duas tarefas agendadas na conta do usuário (em Claude, "Agendadas"):

| Tarefa | Quando | O que faz |
|---|---|---|
| Garimpo Rural: coleta e relatório | todo dia de manhã (horário de Brasília) | Coleta as fontes, atualiza o banco do app, o resumo do widget e a due diligence pedida no app. Às segundas e quintas grava o relatório do período e avisa por notificação. |
| Widget: Garimpo Rural | todo dia, 7h16 | Copia o resumo `dados/widget` do banco do app para o `data.json` do widget. Não coleta nada. |

A coleta roda antes da tarefa do widget, que só publica resumo com coleta de até 20 horas. Se a coleta
falhar num dia, o widget mantém os dados anteriores e, depois de 49 horas sem publicação, mostra a idade
deles ("Coleta há 2 dias").

Cada execução conta no plano de uso do usuário. Para parar, mudar o horário ou trocar o modelo, basta
pedir ou editar a tarefa em "Agendadas".

## 2. A rodada diária

A sessão agendada não tem estado próprio: tudo o que ela precisa está no repositório (código) e no
banco privado do app (dados e estado do usuário). O roteiro tem dois comandos de `tools/rotina.py`;
o resto são chamadas de ferramenta que só a sessão pode fazer.

1. Baixar o código (este repositório) e criar o ambiente:
   `python3 -m venv .venv && .venv/bin/pip install -r collector/requirements.txt`.
2. Ler o banco do app para arquivos: `db_list` com `as_file: true` nas coleções `dados`, `buscas`,
   `catalogo`, `config`, `dd_pedidos`, `dd` e `relatorios`. Coleção vazia não devolve arquivo.
3. `python tools/rotina.py preparar --trabalho PASTA --dados ARQ [--buscas ARQ] [--catalogo ARQ]
   [--config ARQ] [--pedidos ARQ] [--dd ARQ] [--relatorios ARQ]`
   Recria a base a partir do banco, coleta, confere contra o contrato de dados e monta as folhas de capas
   novas. Recusa a rodada se a coleta falhar ou se os anúncios abertos caírem para menos da metade.
4. Olhar cada folha de capas (são miniaturas de fotos de terceiros) e enviá-la com `upload_asset`.
   Baixar os anexos dos pedidos de due diligence, se houver (`read_asset`).
5. `python tools/rotina.py fechar --trabalho PASTA --gatilho trig_... [--folha ID=ASSET ...]
   [--anexo IMOVEL:TIPO=ARQUIVO ...]`
   Prepara os documentos e imprime, em JSON, as chamadas de gravação na ordem certa (`gravar`), o que
   apagar (`apagar`), o aviso ao usuário (`notificar`, só quando há o que avisar) e os pedidos de
   análise aprofundada (`dd_aprofundadas`).
6. Gravar com `db_write_files` (uma chamada por lista, na ordem, 2 segundos entre elas) e apagar com
   `db_write`. O documento `dados/meta` vai por último na coleta: o app só troca de versão quando ele chega.
7. Enviar a notificação, se houver, e encerrar com o resumo em uma linha.

`PASTA` fica fora do repositório: guarda anúncios de terceiros e o estado privado do usuário.

### O que `fechar` prepara

- `dados/*`: a coleta (`imoveis-NNN`, `mudancas`, `feed`, `capas`, `meta`), como em `tools/plano_banco.py`.
- `dados/widget`: `{versao, widget}`. `novos` conta os anúncios abertos, dentro das buscas que notificam,
  vistos pela primeira vez depois do que o usuário já viu no app (`config/app.visto_ate`) ou, se ele ainda
  não abriu as novidades, depois da base inicial (`meta.base_em`). É a mesma regra do selo "Novo".
- `relatorios/<AAAA-MM-DD>`: às segundas e quintas (ou com `--relatorio sim`). O período começa no relatório
  anterior; no primeiro, na base inicial. Ficam os 30 mais recentes.
- `dd/<imovelId>` e `dd_pedidos/<imovelId>`: até 5 pedidos novos por rodada passam pela análise automática
  (`python -m garimpo dd`). Pedido de nível `aprofundada` recebe a análise automática, fica `em_andamento`
  e segue o roteiro da seção 6 de `docs/due-diligence.md`.
  A sessão que conduz a rodada faz UMA análise aprofundada por rodada, e `dd_aprofundadas` traz só o id dela.
  A fila está em `_fila_de_dd` (`tools/rotina.py`) e usa três campos do pedido:
  - `aprofundada_na_fila: true`: o pedido ficou atrás de outro e espera a vez. Entra na rodada seguinte, qualquer
    que seja (a diária ou a que o app dispara a cada pedido), antes dos pedidos novos; o mais antigo primeiro.
  - `aprofundada_vez_em`: quando o pedido foi entregue a uma sessão. Durante 2 horas (`CARENCIA_APROFUNDADA`) nenhuma
    outra rodada toca nele, para não refazer a análise que a sessão ainda está fazendo. Passado esse tempo sem
    conclusão, ele volta a ser entregue, com a análise automática refeita com os dados do dia.
  - `aprofundada_rodadas`: quantas vezes o pedido foi entregue. Depois de 3 sem conclusão, é fechado com o parecer
    automático e um aviso em `limites`, e pode ser refeito no app.
  Pedido `em_andamento` cuja análise aprofundada já está gravada em `dd/<imovelId>` (com `gerado_em` igual ou
  posterior ao `pedido_em`) só é fechado. Os anexos do pedido entregue voltam em `pedidos_de_dd`.
- `config/rotina`: `{coleta, dd, agenda, atualizado_em}`, com o id da tarefa, para o app oferecer "rodar agora".

### Avisos

- Segunda e quinta: resumo do relatório (achados novos nas buscas, leilões em 14 dias, acompanhados com
  leilão em 7 dias, fontes com falha). Sem busca salva ativa vale o filtro padrão "Todos os rurais", e o
  aviso e o relatório dizem "filtro padrão" em vez de "suas buscas".
- Qualquer dia: imóvel que você acompanha com leilão em até 3 dias.
- Qualquer dia: mudança em imóvel que você acompanha (preço, data, situação, saída ou volta ao site) registrada nas
  últimas 30 horas, para cada mudança ser avisada uma vez. Havendo leilão próximo e mudança, vai um aviso só.
  Em dia de relatório, o que é urgente abre o texto do aviso do relatório.
- Falha da rodada: aviso com o motivo. Nos demais dias a rodada termina sem avisar.

## 3. Rodar à mão

```bash
cd collector
python -m garimpo fontes                      # fontes cadastradas e a prioridade de cada uma
python -m garimpo coletar --dados ../data     # coleta para a pasta local (fora do git)
python -m garimpo validar --dados ../data
python -m garimpo relatorio --dados ../data --dias 4
python -m garimpo dd ID --dados ../data --doc edital=edital.pdf --doc matricula=matricula.pdf
```

O resultado da due diligence (`data/dd/ID.json`) é privado. A consulta ao DataJud precisa da chave em
`GARIMPO_DATAJUD_CHAVE` e do site liberado na rede; `--sem-rede` não baixa documentos nem consulta nada.

Para levar uma coleta local ao banco sem a rotina: `tools/plano_banco.py` (`restaurar`, `folhas`, `plano`).
Para o resumo do widget a partir de um relatório: `tools/dados_widget.py --documento`.

## 4. Fontes

Hoje a coleta usa três bases públicas hospedadas no GitHub: uma cópia da lista de imóveis da Caixa e duas
bases que reúnem anúncios de vários leiloeiros e da PGFN. São cópias mantidas por terceiros, que podem
atrasar ou divergir dos sites oficiais, e não foram conferidas contra eles. Não há adaptador que consulte
diretamente os sites de leiloeiros, da Caixa ou da PGFN: o ambiente das rodadas só alcança o GitHub. Para
criar esses adaptadores é preciso antes liberar os sites na rede do ambiente e conferir a primeira consulta
de cada um.

Pelo mesmo motivo, a due diligence das rodadas automáticas não consegue baixar editais, matrículas e
laudos dos sites dos leiloeiros. O resultado diz quais documentos faltaram; anexando os arquivos ao pedido
no aplicativo, eles são lidos na rodada seguinte.

Sempre confira data, valor e condições no edital e no site da fonte antes de qualquer decisão.

## 5. Quando algo falha

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| Widget mostra "Coleta há N dias" | A rodada diária não gravou, ou a tarefa do widget não rodou | Ver a última execução em "Agendadas"; pedir uma rodada. |
| App mostra aviso de dados de demonstração | O banco ainda não tem `dados/meta` | Rodar a rotina uma vez. |
| App mostra erro com "tentar de novo" | O banco não respondeu | Tentar de novo; o app nunca troca dados reais por fictícios. |
| Rodada recusada por "coleta suspeita" | Uma fonte mudou de formato ou saiu do ar | Conferir `python -m garimpo coletar` à mão; `--forcar` só depois de entender a queda. |
| Gravação recusada (versão) | O usuário mexeu no app durante a rodada | Nada: a próxima rodada refaz. |
| Análise diz "não foi possível baixar o documento" | O site do leiloeiro não é alcançado pelo ambiente da rodada | Abrir o link, baixar o arquivo e anexar ao pedido no app; ou liberar o site na rede do ambiente. |
