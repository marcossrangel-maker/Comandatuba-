# Operação do Garimpo Rural

Como o monitoramento roda sozinho, o que cada rodada grava e como refazer um passo à mão.

## 1. O que roda sozinho

Duas tarefas agendadas na conta do usuário (em Claude, "Agendadas"):

| Tarefa | Quando | O que faz |
|---|---|---|
| Garimpo Rural: coleta, conferência e relatório | todo dia de manhã (horário de Brasília), no ambiente "Comandatuba-" | Coleta as fontes, confere cada anúncio na página do leiloeiro, atualiza o banco do app, o resumo do widget e a due diligence pedida no app. Às segundas e quintas grava o relatório do período e avisa por notificação. |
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
   Recria a base a partir do banco, coleta, confere data, valor e situação na página de cada leiloeiro
   (seção 4), confere o resultado contra o contrato de dados e monta as folhas de capas novas. Recusa a
   rodada se a coleta falhar ou se os anúncios abertos caírem para menos da metade. A conferência nos
   sites leva até 4 minutos (`--oficial-segundos`) e pode ser dispensada com `--sem-paginas-oficiais`.
   Por isso a tarefa roda o comando com limite de 10 minutos e grava a saída em arquivo, em vez de
   depender do limite padrão de uma chamada.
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
python -m garimpo coletar --dados ../data --paginas-oficiais   # e confere cada anúncio no site do leiloeiro
python -m garimpo validar --dados ../data
python -m garimpo relatorio --dados ../data --dias 4
python -m garimpo dd ID --dados ../data --doc edital=edital.pdf --doc matricula=matricula.pdf
```

O resultado da due diligence (`data/dd/ID.json`) é privado. A consulta ao DataJud precisa do site liberado
na rede e da chave pública do CNJ, que nunca fica no código. Há dois jeitos de entregá-la, ambos nas
configurações do ambiente de nuvem:

- segredo de rede para o site `api-publica.datajud.cnj.jus.br`, cabeçalho `Authorization`, valor
  `APIKey <chave>`, com a variável `GARIMPO_DATAJUD_CHAVE` valendo `segredo-de-rede` (um marcador, não
  uma chave): o pedido sai com o marcador e a rede do ambiente põe a chave no lugar;
- ou a própria chave na variável de ambiente `GARIMPO_DATAJUD_CHAVE`.

Sem nenhum dos dois, a análise diz "chave do DataJud não configurada" e segue sem a consulta. Com o
marcador e sem o segredo salvo, diz que o DataJud recusou o acesso. `--sem-rede` não baixa documentos nem
consulta nada.

A leitura do anúncio e dos documentos passa pelo piso de segurança (`collector/garimpo/piso.py`): cada texto é
lido pela leitura atual e por uma cópia congelada da leitura anterior (`collector/garimpo/anterior/`, que não
é editada), e o risco que qualquer das duas acusa aparece; o que só a anterior acusa sai como "a confirmar".
"Desocupado" só vale quando as duas concordam. As regras estão na seção 4 de `docs/due-diligence.md`. Para
diagnóstico, `GARIMPO_SEM_PISO=1` desliga o piso; não use na rotina.

Para levar uma coleta local ao banco sem a rotina: `tools/plano_banco.py` (`restaurar`, `folhas`, `plano`).
Para o resumo do widget a partir de um relatório: `tools/dados_widget.py --documento`.

## 4. Fontes e conferência nos sites dos leiloeiros

A lista de anúncios vem de três bases públicas hospedadas no GitHub: uma cópia da lista de imóveis da
Caixa e duas bases que reúnem anúncios de vários leiloeiros e da PGFN. São cópias mantidas por terceiros,
que podem atrasar ou divergir dos sites oficiais.

Por isso a coleta tem uma segunda etapa (`collector/garimpo/oficial/`): para cada anúncio aberto, abre a
página do lote no site do leiloeiro e confere data, valor e situação. O que a página diz substitui o dado
da base, e o app mostra o que foi trocado no bloco "No site do leiloeiro". As regras estão na seção 1.2 de
`docs/contrato-de-dados.md`.

A etapa só funciona quando o ambiente da sessão alcança os sites. O ambiente "Comandatuba-" libera os
sites abaixo; em um ambiente sem essa liberação nada é conferido, os registros ficam como vieram das
bases e o relatório diz que as páginas não puderam ser lidas.

| Site | Leitura da página do lote | Documentos (edital, matrícula, laudo) |
|---|---|---|
| Mega Leilões | Leitor próprio | O endereço dos arquivos (`cdn1.megaleiloes.com.br`) veda robôs no `robots.txt`: não são baixados. |
| Superbid | Leitor próprio | Anexos em `s.superbid.net`, sem `robots.txt`: são baixados e lidos. |
| Leilões Judiciais | Leitor próprio | Ficam nos sites dos leiloeiros de cada leilão: só são baixados os de sites liberados no ambiente. |
| Portal Zuk | Leitor próprio | Os endereços dos arquivos vedam robôs ou recusam o acesso: não são baixados. |
| Leilão VIP | Leitor próprio | Ficam em endereço ainda não liberado no ambiente. |
| Grupo Lance | Leitor próprio | O `robots.txt` do site veda arquivos PDF a robôs: não são baixados. |
| D1 Lance | Leitor próprio | Conforme o lote. |
| Frazão, Kwara, Giordano, Maria Fixer, Alessandro Teixeira | Conferência simples: procura na página a data e o valor da base, sem corrigir nada | Conforme o site. |
| Caixa (`venda-imoveis.caixa.gov.br`) | O site recusa acesso automatizado (HTTP 403): nada é lido | Não são baixados. |
| PGFN (`comprei.pgfn.gov.br`) | Sem conexão a partir do ambiente | Não são baixados. |

Conduta com os sites (levantada em 30/12/2026; os sites podem mudar as regras a qualquer momento, e o
programa relê o `robots.txt` de cada um a cada rodada):

- O programa se identifica como `GarimpoRural/1.0 (monitor pessoal de leiloes; consulta individual de
  baixo volume)`, lê no máximo uma página por anúncio aberto por rodada e espera 3 segundos entre
  pedidos ao mesmo site.
- A leitura de um site para, naquela rodada, depois de 3 recusas ou falhas de conexão seguidas, ou
  quando o site deixa de devolver páginas de lote (3 páginas seguidas fora do padrão, ou 5 quando
  nenhum lote do site foi lido na rodada). Antes de parar, o programa relê um lote que tinha acabado
  de ler: se ele continua vindo, os lotes fora do padrão são tratados um a um e a leitura segue. O que
  ficou sem ler é retomado na rodada seguinte, e o resumo da coleta (`meta.oficial.interrompidos`), o
  relatório e a tela Ajustes dizem em que site a leitura parou.
- Em 30/12/2026 a Superbid passou a responder com a sua página de "não encontrado" (sem código de
  erro) a qualquer lote depois de umas 18 consultas seguidas, inclusive a lotes lidos minutos antes.
  Por isso a página de "não encontrado" só é registrada como lote retirado quando a releitura de
  controle mostra que o site continua respondendo normalmente; caso contrário, vale como leitura
  interrompida, sem alarme para o usuário.
- Ordem de leitura em cada site: primeiro os lotes com leilão em até 10 dias (do mais próximo para o
  mais distante), lidos em toda rodada; depois os demais, começando pelo que está há mais tempo sem
  conferência. Assim, se um site só atender às primeiras consultas, a cada rodada a vez é de outros
  lotes, e a leitura anterior continua valendo por 72 horas.
- O `robots.txt` é respeitado nas páginas e também nos arquivos. O que o site veda não é lido nem
  baixado: a análise mostra o link e pede o arquivo como anexo.
- Bloqueio (como o da Caixa) não é contornado, nem por outro caminho de rede.
- Leilão VIP, D1 Lance, Giordano e Alessandro Teixeira usam `robots.txt` gerido pela Cloudflare, que
  libera robôs em geral e veda os rastreadores de inteligência artificial que nomeia (coleta para
  treino). O programa não é um desses rastreadores, não treina modelo nenhum e segue a regra geral
  (`User-agent: *`). Se o usuário preferir não consultar esses sites, basta tirá-los da lista de sites
  liberados do ambiente.

A due diligence (`python -m garimpo dd`) relê a página do lote na hora da análise, para usar a descrição
inteira (a base guarda só o começo), a situação do dia e os documentos que a página oferece. O que não
pôde ser lido ou baixado aparece no resultado com o motivo; anexando os arquivos ao pedido no aplicativo,
eles são lidos na rodada seguinte.

Sempre confira data, valor e condições no edital e no site do leiloeiro antes de qualquer decisão.

## 5. Quando algo falha

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| Widget mostra "Coleta há N dias" | A rodada diária não gravou, ou a tarefa do widget não rodou | Ver a última execução em "Agendadas"; pedir uma rodada. |
| App mostra aviso de dados de demonstração | O banco ainda não tem `dados/meta` | Rodar a rotina uma vez. |
| App mostra erro com "tentar de novo" | O banco não respondeu | Tentar de novo; o app nunca troca dados reais por fictícios. |
| Rodada recusada por "coleta suspeita" | Uma fonte mudou de formato ou saiu do ar | Conferir `python -m garimpo coletar` à mão; `--forcar` só depois de entender a queda. |
| Gravação recusada (versão) | O usuário mexeu no app durante a rodada | Nada: a próxima rodada refaz. |
| Análise diz "não foi possível baixar o documento" | O site que guarda o arquivo veda robôs, bloqueia o acesso ou não está liberado no ambiente da rodada | Abrir o link, baixar o arquivo e anexar ao pedido no app. |
| Relatório diz que as páginas dos leiloeiros não puderam ser lidas | A rodada correu em ambiente sem acesso aos sites | Conferir em qual ambiente a tarefa agendada roda. Os dados continuam sendo os das bases. |
| Relatório acusa "leitura automática pareceu incorreta" em um site | O site mudou o desenho da página | Os dados da base continuam valendo para esse site. Ajustar o leitor em `collector/garimpo/oficial/` e os testes dele. |
