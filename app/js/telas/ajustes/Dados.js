/** Ajustes, seção Dados: última atualização, situação das fontes, conferência nas páginas dos leiloeiros e pedido de nova coleta. */
import { html, useEffect, useState } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { colecao } from "../../nucleo/armazenamento.js";
import { dispararRotina, rotinaDisponivel, textoDaAgenda } from "../../nucleo/rotina.js";
import { dataHoraBreve, dataNumerica, plural } from "../../dominio/formato.js";
import { paraIso } from "../../dominio/imovel.js";
import { Botao } from "../../ui/Botao.js";
import { Esqueleto } from "../../ui/Esqueleto.js";
import { Icone } from "../../ui/icones.js";
import { fraseDasPaginasOficiais, fraseDosTotais, haQuanto, situacaoDasFontes } from "./fontes.js";

const FONTES_VISIVEIS = 4;

function Fonte({ fonte }) {
  return html`<li class=${`ajustes-fonte ajustes-fonte-${fonte.estado}`} data-teste="fonte" data-estado=${fonte.estado}>
    <${Icone} nome=${fonte.estado === "ok" ? "check" : "alerta"} tamanho=${20} />
    <div>
      <p class="ajustes-fonte-nome">${fonte.nome}</p>
      <p class="ajustes-fonte-detalhe">${fonte.rotulo}${fonte.quando ? ` · ${fonte.quando}` : ""}</p>
      ${fonte.origem ? html`<p class="ajustes-fonte-origem">${fonte.origem}</p>` : null}
      ${fonte.mensagem ? html`<p class="ajustes-fonte-mensagem">${fonte.mensagem}</p>` : null}
    </div>
  </li>`;
}

/** Uma linha com a conferência nas páginas dos leiloeiros; nada quando a coleta não trouxe o resumo. */
function PaginasOficiais({ meta }) {
  const frase = fraseDasPaginasOficiais(meta?.oficial);
  return frase ? html`<p class="ajustes-apoio" data-teste="paginas-oficiais">${frase}</p>` : null;
}

function Fontes({ meta }) {
  const [todas, definirTodas] = useState(false);
  const { fontes, comProblema } = situacaoDasFontes(meta?.fontes);
  if (fontes.length === 0) {
    return html`<p class="ajustes-apoio" data-teste="sem-fontes">A última coleta não informou a situação das fontes.</p>
      <${PaginasOficiais} meta=${meta} />`;
  }
  // As com problema vêm primeiro e nunca ficam escondidas.
  const limite = Math.max(FONTES_VISIVEIS, comProblema);
  const visiveis = todas ? fontes : fontes.slice(0, limite);
  return html`<div class="ajustes-fontes">
    <h3 class="ajustes-subtitulo">Fontes</h3>
    <p class="ajustes-apoio" data-teste="resumo-das-fontes">
      ${comProblema === 0
        ? `${plural(fontes.length, "fonte lida", "fontes lidas")} sem falhas.`
        : `${comProblema} de ${plural(fontes.length, "fonte", "fontes")} com problema. Quando uma fonte falha, os imóveis dela continuam aqui com os dados da coleta anterior.`}
    </p>
    <ul>${visiveis.map((f) => html`<${Fonte} key=${f.id} fonte=${f} />`)}</ul>
    ${fontes.length > limite
      ? html`<${Botao} variante="fantasma" aria-expanded=${todas ? "true" : "false"} onClick=${() => definirTodas(!todas)} data-teste="todas-as-fontes">
          ${todas ? "Mostrar menos" : `Ver as ${fontes.length} fontes`}
        <//>`
      : null}
    <${PaginasOficiais} meta=${meta} />
  </div>`;
}

const MOTIVO_INDISPONIVEL = {
  sem_gatilho: "Pedir uma coleta na hora ainda não está ligado: falta o registro da tarefa agendada.",
  sem_conector: "Para pedir uma coleta na hora, abra o app dentro do Claude com o conector Claude Code Remote ativo.",
};

const RESULTADO = {
  recusado: "O pedido não foi autorizado e nada foi iniciado.",
  erro: "Não foi possível iniciar a coleta. Tente de novo mais tarde.",
  sem_gatilho: MOTIVO_INDISPONIVEL.sem_gatilho,
  sem_conector: MOTIVO_INDISPONIVEL.sem_conector,
};

function Rotina() {
  const [rotina, definirRotina] = useState(null);
  const [envio, definirEnvio] = useState({ fase: "parado" });

  useEffect(() => {
    let vivo = true;
    let lida = null;
    const avaliar = async () => {
      const r = await rotinaDisponivel("coleta");
      if (vivo) definirRotina(r);
    };
    // Sem esperar o banco, uma rotina configurada pareceria não configurada.
    colecao("config").aguardar(6000).then(() => vivo && avaliar());
    // A rotina pode ser registrada com esta tela aberta.
    const parar = colecao("config").assinar((lista) => {
      const texto = JSON.stringify(lista.find((d) => d.id === "rotina") ?? null);
      if (lida !== null && texto !== lida) avaliar();
      lida = texto;
    });
    return () => {
      vivo = false;
      parar();
    };
  }, []);

  const pedir = async () => {
    if (envio.fase === "enviando" || envio.fase === "ok") return;
    definirEnvio({ fase: "enviando" });
    const r = await dispararRotina("coleta", { texto: "Coleta pedida pelo app, na tela Ajustes." });
    definirEnvio(r.ok ? { fase: "ok", quando: dataHoraBreve(paraIso(Date.now())) } : { fase: "falha", texto: RESULTADO[r.motivo] ?? RESULTADO.erro, tecnico: r.mensagem });
  };

  return html`<div class="ajustes-rotina" data-teste="rotina">
    <h3 class="ajustes-subtitulo">Atualização automática</h3>
    <p class="ajustes-apoio">
      Cada atualização procura leilões nas fontes, recalcula as notas e processa os pedidos de análise. Às segundas e quintas ela também escreve o relatório que aparece em Novidades.
    </p>
    ${rotina === null
      ? html`<${Esqueleto} largura="70%" altura="18px" />`
      : html`<p data-teste="agenda">${rotina.agenda ? html`<strong>Agenda:</strong> ${textoDaAgenda(rotina.agenda)}` : "A agenda das atualizações ainda não foi registrada."}</p>
          ${rotina.disponivel
            ? html`<${Botao} variante="secundario" icone="atualizar" onClick=${pedir} disabled=${envio.fase === "enviando" || envio.fase === "ok"} data-teste="atualizar-agora">
                ${envio.fase === "enviando" ? "Pedindo..." : envio.fase === "ok" ? "Coleta pedida" : "Atualizar agora"}
              <//>`
            : html`<p class="ajustes-apoio" data-teste="rotina-indisponivel">${MOTIVO_INDISPONIVEL[rotina.motivo] ?? MOTIVO_INDISPONIVEL.sem_gatilho}</p>`}`}
    <div role="status" data-teste="resultado-rotina">
      ${envio.fase === "ok"
        ? html`<p class="ajustes-resultado"><${Icone} nome="check" tamanho=${20} /><span>Coleta pedida em ${envio.quando}. Ela roda fora do app; os dados novos aparecem aqui quando terminar.</span></p>`
        : envio.fase === "falha"
          ? html`<p class="ajustes-resultado ajustes-resultado-erro">
              <${Icone} nome="alerta" tamanho=${20} />
              <span>${envio.texto}${envio.tecnico ? html` <span class="ajustes-tecnico">Resposta recebida: ${envio.tecnico}</span>` : null}</span>
            </p>`
          : null}
    </div>
  </div>`;
}

export function Dados() {
  const { dados, agora, acoes } = usarEstado();
  const meta = dados.meta;
  const quando = dataNumerica(meta?.gerado_em);
  return html`<div class="ajustes-cartao">
    ${dados.fase === "carregando"
      ? html`<div role="status"><span class="so-leitor">Carregando</span><${Esqueleto} largura="60%" altura="24px" /></div>`
      : dados.fase === "erro"
        ? html`<div class="ajustes-falha" data-teste="ajustes-erro-dados">
            <p><strong>Não foi possível carregar os dados.</strong> Verifique a conexão. Seu catálogo e suas buscas continuam guardados.</p>
            <${Botao} variante="secundario" icone="atualizar" onClick=${acoes.recarregarDados} data-teste="tentar-de-novo">Tentar de novo<//>
          </div>`
        : html`${meta?.exemplo === true
              ? html`<p class="faixa faixa-ouro" data-teste="faixa-exemplo"><${Icone} nome="info" tamanho=${20} /><span>Dados de demonstração: os imóveis são fictícios.</span></p>`
              : null}
            <div data-teste="atualizado">
              <p class="ajustes-apoio">Última atualização</p>
              <p class="ajustes-destaque">${quando ? dataHoraBreve(meta.gerado_em) : "Data não informada"}</p>
              <p class="ajustes-apoio">
                ${[quando && haQuanto(meta.gerado_em, agora), plural(dados.imoveis.length, "imóvel", "imóveis")].filter(Boolean).join(" · ")}
              </p>
              <p class="ajustes-totais" data-teste="totais">${fraseDosTotais({ meta, imoveis: dados.imoveis, agora })}</p>
              <p class="ajustes-apoio">Filtro padrão: o que Explorar mostra sem você escolher nada. Ficam de fora os terrenos e os leilões encerrados.</p>
            </div>
            <${Fontes} meta=${meta} />`}
    <${Rotina} />
  </div>`;
}
