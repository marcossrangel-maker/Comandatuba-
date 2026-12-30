/**
 * Folha "pedir-dd": `dados = {id, nivel?}`. Nível, processo, observações e anexos do pedido de análise (due diligence), e o
 * que aconteceu depois de confirmar. Aberta pela tela de detalhe e pela tela da análise.
 */
import { html, useEffect, useRef, useState } from "../../lib/preact-htm.js";
import { usarEstado } from "../../nucleo/estado.js";
import { usarDocumento } from "../../nucleo/colecoes.js";
import { ALCANCE_DD, DICA_DE_ANEXO, ENTREGA_DD, NIVEIS_DD, TIPOS_ANEXO, estadoDoPedido, pedirDd, situacaoDd } from "../../nucleo/dd.js";
import { lerProcesso } from "../../dominio/imovel.js";
import { usar } from "../../nucleo/plataforma.js";
import { rotinaDisponivel } from "../../nucleo/rotina.js";
import { tituloCurto } from "../../dominio/formato.js";
import { Botao, BotaoIcone } from "../../ui/Botao.js";
import { Campo } from "../../ui/Campo.js";
import { Folha } from "../../ui/Folha.js";
import { Termo } from "../../ui/Glossario.js";
import { Icone } from "../../ui/icones.js";
import { usarId } from "../../ui/util.js";
import { documentosDe } from "./calculos.js";
import { anexoAceito, documentosEmFrase, exemploDeProcesso, faltaParaAprofundada, imovelDoPedido, textoDoPrazo, tipoPeloNome } from "./dd-calculo.js";
import { aoTeclarNoGrupo } from "./opcoes.js";
import { usarEstadoDoPedido } from "./usarEstadoDoPedido.js";

const MAX_ANEXOS = 12;
const MAX_OBS = 4000;
let contador = 0;

const PROBLEMA_DO_PROCESSO = {
  "": () => "",
  formato: (exemplo) => `O número do processo tem 20 algarismos, neste formato: ${exemplo}. Corrija ou deixe em branco.`,
  digito: () => "Este número não confere: algum algarismo está trocado. Corrija ou deixe em branco.",
};

function Nivel({ nivel, aoMudar }) {
  const grupo = useRef(null);
  return html`<div class="pedir-dd-niveis" role="radiogroup" aria-label="Nível da análise" ref=${grupo} onKeyDown=${(e) => aoTeclarNoGrupo(e, grupo.current)}>
    ${NIVEIS_DD.map(
      (n) => html`<button
        type="button"
        key=${n.id}
        role="radio"
        class="pedir-dd-nivel"
        aria-checked=${n.id === nivel ? "true" : "false"}
        onClick=${() => aoMudar(n.id)}
        data-teste=${`nivel-${n.id}`}
      >
        <span class="pedir-dd-nivel-texto"><strong>${n.rotulo}</strong><span>${n.ajuda}</span></span>
        <${Icone} nome="check" tamanho=${22} />
      </button>`,
    )}
  </div>`;
}

function Anexo({ anexo, aoMudarTipo, aoTirar, aoRepetir }) {
  const id = usarId("pedir-dd-tipo");
  return html`<li class="pedir-dd-anexo" data-teste="anexo" data-situacao=${anexo.situacao}>
    <p class="pedir-dd-anexo-nome">
      <${Icone} nome=${anexo.situacao === "erro" ? "alerta" : "documento"} tamanho=${20} /><span>${anexo.nome}</span>
    </p>
    <${BotaoIcone} icone="fechar" tamanho=${20} rotulo=${`Tirar ${anexo.nome}`} onClick=${aoTirar} data-teste="tirar-anexo" />
    ${anexo.situacao === "erro"
      ? html`<p class="pedir-dd-anexo-erro" role="alert">
          Não foi enviado.
          <${Botao} variante="fantasma" tamanho="pequeno" onClick=${aoRepetir} data-teste="repetir-anexo">Tentar de novo<//>
        </p>`
      : html`<div class="pedir-dd-anexo-tipo">
          <label class="so-leitor" for=${id}>Tipo de ${anexo.nome}</label>
          <select id=${id} value=${anexo.tipo} onChange=${(e) => aoMudarTipo(e.target.value)}>
            ${TIPOS_ANEXO.map((t) => html`<option key=${t.id} value=${t.id} selected=${t.id === anexo.tipo}>${t.rotulo}</option>`)}
          </select>
          <span class="texto-apoio" role="status">${anexo.situacao === "enviando" ? "Enviando" : "Enviado"}</span>
        </div>`}
  </li>`;
}

/** Documentos que o anúncio já traz: a análise tenta baixá-los sem que a pessoa precise anexar. */
function DoAnuncio({ docs }) {
  const nomes = documentosEmFrase(docs);
  return nomes
    ? html`<p class="texto-apoio" data-teste="dd-do-anuncio">
        O anúncio traz ${nomes}. A análise tenta baixar o que está no anúncio, mas alguns sites bloqueiam. Se você já tem os arquivos, anexe.
      </p>`
    : html`<p class="texto-apoio" data-teste="dd-do-anuncio">
        O anúncio não traz documentos. Sem o edital e a matrícula, a análise fica limitada ao texto do anúncio.
      </p>`;
}

/** O que aconteceu com o pedido, nas mesmas palavras do cartão da tela do imóvel. */
function Resultado({ resultado, pedido, titulo }) {
  const ref = useRef(null);
  useEffect(() => ref.current?.focus({ preventScroll: true }), []);
  const estado = usarEstadoDoPedido(pedido ?? resultado.pedido);
  const { disparado, motivo } = resultado;
  const porque = {
    recusado: "O início imediato não foi autorizado.",
    erro: "Não foi possível começar a análise agora.",
  }[motivo];
  const anexou = (tipo) => resultado.pedido.anexos.some((a) => a.tipo === tipo);
  return html`<div class="pedir-dd-resultado" data-teste="dd-resultado" data-disparado=${disparado ? "sim" : "nao"}>
    <${Icone} nome=${disparado ? "check" : "relogio"} tamanho=${32} />
    <h3 class="titulo-secao" tabindex="-1" ref=${ref}>${estado?.titulo ?? "A análise terminou"}</h3>
    ${titulo ? html`<p class="texto-apoio">${titulo}</p>` : null}
    <p>${!disparado && porque ? `${porque} ` : ""}${estado?.texto ?? "O resultado já está na tela do imóvel."}</p>
    <p class="texto-apoio" data-teste="dd-alcance">${ALCANCE_DD}${anexou("edital") && anexou("matricula") ? "" : ` ${DICA_DE_ANEXO}`}</p>
  </div>`;
}

export function FolhaPedirDd({ dados, aoFechar, inerte }) {
  const { dados: publicados, catalogo, campos, agora, banco, acoes } = usarEstado();
  const id = dados?.id;
  const { doc: pedido } = usarDocumento("dd_pedidos", id);
  const publicado = publicados.porId.get(id);
  const imovel = imovelDoPedido(id, publicado, catalogo.get(id)?.resumo, pedido?.resumo);
  const chave = `pedir-dd-${id}`;
  const rascunho = campos[chave];
  // Refazer um pedido parte do que o anterior já tinha: anexar mais um documento não pode perder os outros.
  const partida = rascunho ?? pedido;

  const [nivel, definirNivel] = useState(() => rascunho?.nivel ?? (dados?.nivel === "aprofundada" ? "aprofundada" : "automatica"));
  const [obs, definirObs] = useState(() => (typeof partida?.obs === "string" ? partida.obs : ""));
  const [processo, definirProcesso] = useState(() => (typeof partida?.processo_informado === "string" ? partida.processo_informado : ""));
  const [cobrarProcesso, definirCobrarProcesso] = useState(false); // o erro só aparece depois de sair do campo
  const [anexos, definirAnexos] = useState(() => (Array.isArray(partida?.anexos) ? partida.anexos : []).filter((a) => a?.id).map((a) => ({ ...a, chave: a.id, situacao: "enviado" })));
  const [envio, definirEnvio] = useState("verificando"); // capacidade de receber arquivos: verificando, sim ou nao
  const [rotina, definirRotina] = useState(null);
  const [aviso, definirAviso] = useState("");
  const [fase, definirFase] = useState("formulario"); // formulario, pedindo, falhou ou feito
  const [resultado, definirResultado] = useState(null);
  const entrada = useRef(null);
  const vivo = useRef(true);
  const idObs = usarId("pedir-dd-obs");
  const idProcesso = usarId("pedir-dd-processo");

  useEffect(() => {
    usar("assets").then((a) => vivo.current && definirEnvio(a && typeof a.upload === "function" ? "sim" : "nao"));
    rotinaDisponivel("dd").then((r) => vivo.current && definirRotina(r));
    return () => {
      vivo.current = false;
    };
  }, []);

  // Rascunho: sobrevive a fechar a folha sem querer e à recarga de versão. Só o que já foi enviado é guardado.
  const enviados = anexos.filter((a) => a.situacao === "enviado").map(({ id: ident, nome, tipo }) => ({ id: ident, nome, tipo }));
  const textoEnviados = JSON.stringify(enviados);
  const feito = fase === "feito";
  const inicial = useRef(true);
  useEffect(() => {
    if (inicial.current) {
      inicial.current = false;
      return;
    }
    if (!feito) acoes.guardarCampo(chave, { nivel, obs, processo_informado: processo, anexos: JSON.parse(textoEnviados) });
  }, [nivel, obs, processo, textoEnviados]);

  const falha = useRef(null);
  useEffect(() => {
    if (fase === "falhou") falha.current?.scrollIntoView({ block: "nearest" });
  }, [fase]);

  const mudarAnexo = (ident, parcial) => definirAnexos((l) => l.map((a) => (a.chave === ident ? { ...a, ...parcial } : a)));
  const enviar = async (anexo) => {
    try {
      const assets = await usar("assets");
      const guardado = await assets.upload(anexo.arquivo);
      if (!guardado || typeof guardado.id !== "string") throw new Error("sem id");
      if (vivo.current) mudarAnexo(anexo.chave, { situacao: "enviado", id: guardado.id, arquivo: null });
    } catch {
      if (vivo.current) mudarAnexo(anexo.chave, { situacao: "erro" });
    }
  };
  const escolher = (evento) => {
    const escolhidos = [...evento.target.files];
    evento.target.value = "";
    const aceitos = escolhidos.filter(anexoAceito).slice(0, Math.max(0, MAX_ANEXOS - anexos.length));
    const recusados = escolhidos.length - aceitos.length;
    definirAviso(
      recusados ? `${recusados === 1 ? "1 arquivo ficou" : `${recusados} arquivos ficaram`} de fora: só PDF ou imagem, até ${MAX_ANEXOS} no total.` : "",
    );
    const novos = aceitos.map((arquivo) => ({
      chave: `novo-${(contador += 1)}`,
      nome: arquivo.name || "arquivo",
      tipo: tipoPeloNome(arquivo.name),
      situacao: "enviando",
      arquivo,
    }));
    definirAnexos((l) => [...l, ...novos]);
    novos.forEach(enviar);
  };

  const enviando = anexos.some((a) => a.situacao === "enviando");
  const comErro = anexos.some((a) => a.situacao === "erro");
  const estadoEm = (doc) => estadoDoPedido(doc, { agora, agenda: rotina?.agenda ?? "", local: banco.modo === "local" });
  // Só em leilão judicial cujo anúncio não traz o número: nos outros casos ele não serviria para nada.
  const perguntarProcesso = publicado?.modalidade === "judicial" && !String(publicado.processo ?? "").trim();
  const exemplo = exemploDeProcesso(publicado);
  const lido = lerProcesso(processo);
  const pedir = async () => {
    if (perguntarProcesso && lido.problema) {
      definirCobrarProcesso(true);
      const campo = document.getElementById(idProcesso);
      campo?.scrollIntoView({ block: "center" });
      campo?.focus({ preventScroll: true });
      return;
    }
    definirFase("pedindo");
    // Imóvel que saiu dos dados: o número que já estava no pedido anterior continua nele.
    const processo_informado = perguntarProcesso || !publicado ? lido.valor : "";
    const r = await pedirDd(imovel, { obs, anexos: enviados, nivel, processo_informado });
    if (r.ok) acoes.guardarCampo(chave, undefined);
    if (!vivo.current) {
      // A folha foi fechada antes da resposta: o desfecho vira aviso.
      if (!r.ok) acoes.avisar("O pedido de análise não foi registrado. Tente de novo.", { tom: "erro" });
      else acoes.avisar(estadoEm(r.pedido).titulo, { tom: "ok" });
      return;
    }
    if (!r.ok) {
      definirResultado({ codigo: r.erro?.codigo ?? "" });
      definirFase("falhou");
      return;
    }
    definirResultado({ disparado: r.disparado, motivo: r.motivo, pedido: r.pedido });
    definirFase("feito");
  };

  const nome = publicado ? tituloCurto(publicado) : imovel?.titulo ?? "";
  if (!imovel) {
    return html`<${Folha} titulo="Pedir análise do imóvel" aoFechar=${aoFechar} inerte=${inerte} idTeste="folha-pedir-dd"
      rodape=${html`<${Botao} largo onClick=${aoFechar}>Fechar<//>`}>
      <p>${publicados.fase === "carregando" ? "Carregando os dados do imóvel." : "Este imóvel não está mais nos dados e não há resumo guardado dele."}</p>
    <//>`;
  }
  if (feito) {
    return html`<${Folha} titulo="Análise do imóvel" aoFechar=${aoFechar} inerte=${inerte} idTeste="folha-pedir-dd"
      rodape=${html`<${Botao} largo onClick=${aoFechar} data-teste="dd-pronto">Pronto<//>`}>
      <${Resultado} resultado=${resultado} pedido=${pedido} titulo=${nome} />
    <//>`;
  }

  const naFila = situacaoDd(pedido, null);
  const local = banco.modo === "local";
  const falta = faltaParaAprofundada({
    nivel,
    temProcesso: Boolean(String(publicado?.processo ?? "").trim() || ((perguntarProcesso || !publicado) && lido.valor)),
    temAnexo: anexos.some((a) => a.situacao !== "erro"),
    perguntaProcesso: perguntarProcesso,
    aceitaAnexo: envio !== "nao",
  });
  const pedindo = fase === "pedindo";
  const rotuloBotao = pedindo ? "Registrando" : enviando ? "Enviando arquivos" : "Pedir análise do imóvel";
  return html`<${Folha}
    titulo="Pedir análise do imóvel"
    aoFechar=${aoFechar}
    inerte=${inerte}
    cheia
    idTeste="folha-pedir-dd"
    rodape=${html`<div class="pedir-dd-rodape">
      <div role="status">
        ${falta
          ? html`<p class="pedir-dd-falta" data-teste="dd-falta-material"><${Icone} nome="alerta" tamanho=${18} /><span>${falta}</span></p>`
          : null}
      </div>
      <${Botao} largo disabled=${pedindo || enviando} onClick=${pedir} data-teste="confirmar-dd">${rotuloBotao}<//>
    </div>`}
  >
    <div class="pedir-dd">
      <div class="pedir-dd-abertura texto-apoio">
        ${nome ? html`<p>${nome}</p>` : null}
        <p>Também chamada de <${Termo} id="due_diligence">due diligence<//>.</p>
      </div>
      ${naFila === "pendente" || naFila === "em_andamento"
        ? html`<p class="faixa" data-teste="dd-substitui">
            <${Icone} nome="info" tamanho=${20} /><span>Já existe um pedido ${naFila === "pendente" ? "na fila" : "em andamento"}. Este substitui o anterior e já começa com o que você preencheu nele.</span>
          </p>`
        : null}
      <section class="pedir-dd-parte" data-teste="dd-entrega">
        <h3 class="titulo-secao">O que você recebe</h3>
        <ul class="pedir-dd-entrega">
          ${ENTREGA_DD.map((linha) => html`<li key=${linha}>${linha}</li>`)}
        </ul>
        <p class="texto-apoio" data-teste="dd-alcance">${ALCANCE_DD} ${DICA_DE_ANEXO}</p>
      </section>
      <section class="pedir-dd-parte">
        <h3 class="titulo-secao">Nível</h3>
        <${Nivel} nivel=${nivel} aoMudar=${definirNivel} />
      </section>
      ${perguntarProcesso
        ? html`<section class="pedir-dd-parte">
            <${Campo}
              id=${idProcesso}
              rotulo="Número do processo, se você souber"
              valor=${processo}
              aoMudar=${definirProcesso}
              onBlur=${() => {
                definirCobrarProcesso(true);
                if (lido.valor) definirProcesso(lido.valor);
              }}
              marcador=${exemplo}
              inputmode="text"
              autocomplete="off"
              maxlength="40"
              ajuda=${html`<span>O anúncio não traz o número. Com ele, dá para saber em que Justiça o leilão corre e consultar os <${Termo} id="autos">autos<//>.</span>`}
              erro=${cobrarProcesso ? PROBLEMA_DO_PROCESSO[lido.problema](exemplo) : ""}
              data-teste="dd-processo"
            />
          </section>`
        : null}
      <section class="pedir-dd-parte">
        <div class="campo">
          <label class="campo-rotulo" for=${idObs}>Observações (opcional)</label>
          <textarea
            id=${idObs}
            class="campo-area"
            rows="4"
            maxlength=${MAX_OBS}
            placeholder="O que preocupa ou o que você já sabe do imóvel"
            value=${obs}
            onInput=${(e) => definirObs(e.target.value)}
            data-teste="dd-obs"
          />
        </div>
      </section>
      <section class="pedir-dd-parte">
        <h3 class="titulo-secao">Documentos</h3>
        ${publicado ? html`<${DoAnuncio} docs=${documentosDe(publicado)} />` : null}
        ${envio === "nao"
          ? html`<p class="texto-apoio" data-teste="sem-anexos">O envio de arquivos não está disponível aqui: serão usados os documentos do anúncio.</p>`
          : null}
        ${envio === "sim"
          ? html`${anexos.length
                ? html`<ul class="pedir-dd-anexos">
                    ${anexos.map(
                      (a) => html`<${Anexo}
                        key=${a.chave}
                        anexo=${a}
                        aoMudarTipo=${(tipo) => mudarAnexo(a.chave, { tipo })}
                        aoTirar=${() => definirAnexos((l) => l.filter((x) => x.chave !== a.chave))}
                        aoRepetir=${() => {
                          mudarAnexo(a.chave, { situacao: "enviando" });
                          enviar(a);
                        }}
                      />`,
                    )}
                  </ul>`
                : null}
              <input ref=${entrada} type="file" accept="application/pdf,image/*" multiple hidden onChange=${escolher} data-teste="dd-arquivo" />
              ${anexos.length < MAX_ANEXOS
                ? html`<${Botao} variante="secundario" icone="mais" onClick=${() => entrada.current?.click()} data-teste="dd-anexar">Anexar PDF ou imagem<//>`
                : null}
              ${aviso ? html`<p class="campo-erro" role="alert">${aviso}</p>` : null}`
          : null}
      </section>
      ${comErro ? html`<p class="campo-erro">Os arquivos que não foram enviados ficam fora do pedido.</p>` : null}
      ${rotina && fase !== "falhou"
        ? html`<p class="texto-apoio" data-teste="dd-quando">
            ${textoDoPrazo({ nivel, disponivel: rotina.disponivel, agora, agenda: rotina.agenda, local })}
          </p>`
        : null}
      ${fase === "falhou"
        ? html`<p class="faixa pedir-dd-falha" role="alert" ref=${falha} data-teste="dd-falhou">
            <${Icone} nome="alerta" tamanho=${20} />
            <span>
              ${resultado?.codigo === "somente_leitura"
                ? "O pedido não foi registrado: este acesso é somente leitura."
                : "O pedido não foi registrado. O que você preencheu continua aqui: tente de novo em instantes."}
            </span>
          </p>`
        : null}
    </div>
  <//>`;
}
