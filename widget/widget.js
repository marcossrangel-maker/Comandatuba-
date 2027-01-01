// Garimpo Rural: achados novos e os próximos leilões de imóveis rurais em São Paulo.
// Os dados chegam pelo data.json que a rodada diária publica; o widget só lê e desenha.
const M = Modifier, P = ColorProvider, { Normal, SemiBold, Bold } = FontWeight, HOUR = 3600000, DAY = 86400000;
const K = { ground: P("#A5DDFE", "#012A3E"), ink: P("#012333", "#E5F4FE"), soft: P("#204E66", "#A5C0CF"), muted: P("#24536C", "#8EADBD"), box: P("#7DCFFE", "#003A54"), line: P("#5E8DA7", "#587787"), accent: P("#024E6E", "#85D2FE"), onAccent: P("#FFFFFF", "#012A3E"), track: P("#83B6D3", "#3A5D6E"), paper: P("#FFFFFF", "#EDEDED"), onMate: P("#012333", "#012A3E") };
const HOSTS = ["www.megaleiloes.com.br", "www.leiloesjudiciais.com.br", "www.superbid.net", "www.portalzuk.com.br", "venda-imoveis.caixa.gov.br", "www.leilaovip.com.br", "www.grupolance.com.br", "d1lance.com.br"];
const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"], SEMANA = ["D", "S", "T", "Q", "Q", "S", "S"];

// SYSTEM
const edge = ctx => (ctx.width < 150 || ctx.height < 130 ? 16 : 20);
const say = (text, size, weight, color, m = M, more) => Text(String(text), m, { fontSize: size, fontWeight: weight, color, letterSpacing: 0, maxLines: 1, overflow: TextOverflow.Ellipsis, ...(more?.maxLines > 1 && size < 20 ? { lineHeight: size * 1.3 } : {}), ...more });
const fits = (room, pitch, ctx) => Math.max(1, Math.floor(room / (pitch * Math.min(ctx.fontScale, 1.2)) + (ctx.fontScale > 1 ? 0.15 : 0)));
const text = v => (typeof v === "string" ? v.trim() : "");
const label = (K, text, icon, m = M) => Row(m, { verticalAlignment: Alignment.CenterVertically, horizontalArrangement: Arrangement.spacedBy(6) }, icon ? Icon(icon, M.size(20), { tint: K.ink }) : null, say(text, 15, Normal, K.soft));
const heroSize = (value, room, most = 34) => [48, 34, 28].find(s => s <= most && [...String(value)].reduce((w, c) => w + (/[a-z .,:]/.test(c) ? 0.52 : c > '\u2E7F' ? 1 : 0.6), 0) * s <= room * 0.92) ?? 20;
const hero = (K, value, room, m = M, most = 34) => say(value, heroSize(value, room, most), Bold, K.ink, m, { maxLines: 2 });
const well = (K, m, ...kids) => Column(m.background(K.box, RoundedCornerShape(16)).padding({ horizontal: 14, vertical: 12 }), ...kids);
const tile = (K, icon) => Box(M.size(36).background(K.box, RoundedCornerShape(12)), { contentAlignment: Alignment.Center }, Icon(icon, M.size(20), { tint: K.ink }));
const leaf = (K, month, day, large) => Column(M.width(large ? 72 : 44).clip(RoundedCornerShape(large ? 16 : 10)).background(K.paper), { horizontalAlignment: Alignment.CenterHorizontally }, Box(M.fillMaxWidth().background(K.accent).padding({ vertical: large ? 6 : 4 }), { contentAlignment: Alignment.Center }, say(month, large ? 15 : 13, SemiBold, K.onAccent)), say(day, large ? 34 : 15, Bold, K.onMate, M.padding({ vertical: large ? 6 : 4 })));
// Largura estimada de um texto: 0,55 da fonte por letra, 0,6 por algarismo e 0,7 por maiúscula.
const larg = (t, size) => [...t].reduce((w, c) => w + (/\d/.test(c) ? 0.6 : /\p{Lu}/u.test(c) ? 0.7 : 0.55), 0) * size;
// Duas partes na mesma linha se couberem; senão cada uma na sua, sem palavra solta na segunda.
const frase = (a, b, room) => a + (larg(a + " " + b, 13) <= room * 0.95 ? " " : "\n") + b;

// DATES
const dayAt = (year, month, day) => Date.UTC(year, month - 1, day) / DAY;
const FORMATS = new Map(), formatOf = (locale, options) => { const key = locale + JSON.stringify(options); if (!FORMATS.has(key)) FORMATS.set(key, new Intl.DateTimeFormat(locale, options)); return FORMATS.get(key); };
const dayOf = (when, zone) => {
  if (typeof when === "string" && /^\d{4}-\d{2}-\d{2}([T ][\d:.]+)?$/.test(when)) return dayAt(+when.slice(0, 4), +when.slice(5, 7), +when.slice(8, 10));
  if (typeof when === "number" && Math.abs(when) < 1e7) return when;
  const date = new Date(typeof when === "number" && when >= 1e9 && when < 4e9 ? when * 1000 : when ?? NaN), p = {};
  if (isNaN(date)) return NaN;
  for (const { type, value } of formatOf("en-US", { timeZone: zone, year: "numeric", month: "numeric", day: "numeric" }).formatToParts(date)) p[type] = +value;
  return dayAt(p.year, p.month, p.day);
};
const partsOf = day => { const d = new Date(day * DAY); return { year: d.getUTCFullYear(), month: d.getUTCMonth() + 1, n: d.getUTCDate(), weekday: d.getUTCDay() }; };
const midnights = (now, n = 3) => Array.from({ length: n }, (_, i) => { const d = new Date(now); return { at: new Date(d.getFullYear(), d.getMonth(), d.getDate() + i + 1).getTime() + 1000, state: {} }; });

// A rodada é diária: os dados ficam velhos depois de duas esperas e uma hora.
const WAIT = DAY, OLD = 2 * WAIT + HOUR, PASSOU = 2 * HOUR;
const idade = (age, curto) => (curto ? "Há " : "Coleta há ") + Math.floor(age / DAY) + " dias";
const emDias = n => (n <= 0 ? "hoje" : n === 1 ? "amanhã" : "em " + n + " dias");
const linkDe = u => (typeof u === "string" && u.length <= 400 && HOSTS.some(h => u.startsWith("https://" + h + "/")) ? u : null);
const inteiro = v => (typeof v === "number" && isFinite(v) && v >= 0 ? Math.floor(v) : 0);
const hora = v => (typeof v === "string" ? Date.parse(v) : NaN);
const vivos = (s, now) => s.itens.filter(i => i.t > now - PASSOU);
// Palavra que não cabe na coluna quebra numa fronteira de sílaba, com hífen, e nunca no meio dela (Pindamo-nhangaba).
const VOGAL = /[aeiouáàâãéêíóôõúü]/i, DUPLA = /^(?:[cln]h|[bcdfgptv][lr])$/i;
const hifenar = (nome, room) => {
  const max = Math.max(6, Math.floor((room - 4) / 7.6));
  return nome.split(" ").map(p => {
    if (p.length <= max || p.includes("-")) return p;
    for (let i = Math.min(max - 1, p.length - 3); i >= 3; i--) {
      if (VOGAL.test(p[i]) || !VOGAL.test(p[i + 1])) continue;
      const j = DUPLA.test(p.slice(i - 1, i + 1)) ? i - 1 : i;
      if (j >= 2) return p.slice(0, j) + "-\n" + p.slice(j);
    }
    return p;
  }).join(" ");
};

widget = {
  initialState: { at: 0, base: 0, novos: 0, dias: [], itens: [] }, refreshMinutes: 60,
  // O telefone põe o data.json mais recente em "data" e então roda load(). Cada nível é testado.
  // "at" é o momento da publicação, e dele conta a idade dos dados: a rotina só publica coleta recente.
  // "coleta" é o momento da coleta: "dias" começa no dia dela.
  async load(ctx) {
    const d = storage.get("data", null), at = d ? hora(d.at) : NaN, coleta = d ? hora(d.coleta) : NaN;
    ctx.state.at = isNaN(at) ? 0 : at;
    ctx.state.base = isNaN(coleta) ? ctx.state.at : coleta;
    ctx.state.novos = d ? inteiro(d.novos) : 0;
    ctx.state.dias = (d && Array.isArray(d.dias) ? d.dias : []).slice(0, 15).map(inteiro);
    ctx.state.itens = (d && Array.isArray(d.itens) ? d.itens : []).filter(i => i && typeof i === "object")
      .map(i => { const [cidade, km] = (text(i.local) || text(i.cidade)).split(" · "); return { t: hora(i.quando), tipo: text(i.tipo), cidade: text(cidade), km: text(km), lance: text(i.lance), seguido: i.seguido === true, link: linkDe(i.link) }; })
      .filter(i => !isNaN(i.t) && i.cidade).sort((a, b) => a.t - b.t).slice(0, 30);
  },
  // A cada meia-noite a contagem de dias muda; depois de cada leilão a lista anda.
  timeline(ctx) {
    const s = ctx.state, fim = ctx.now + DAY, passos = midnights(ctx.now, 3);
    for (const i of s.itens) if (i.t + PASSOU > ctx.now && i.t + PASSOU < fim && passos.length < 8) passos.push({ at: i.t + PASSOU + 1000, state: {} });
    if (s.at && s.at + OLD > ctx.now && s.at + OLD < fim) passos.push({ at: s.at + OLD + 1000, state: {} });
    return passos.sort((a, b) => a.at - b.at);
  },
  render(ctx) {
    const W = ctx.width, H = ctx.height, f = ctx.size, s = ctx.state, E = edge(ctx), zona = ctx.timeZone, fs = Math.min(ctx.fontScale, 1.2);
    const hoje = dayOf(ctx.now, zona), lista = vivos(s, ctx.now), n = lista.length, px = lista[0];
    const velho = s.at > 0 && ctx.now - s.at >= OLD, baixo = H < 160, estreito = W < 250;
    const dia = i => dayOf(i.t, zona), partes = i => partsOf(dia(i)), folha = (i, grande) => leaf(K, MESES[partes(i).month - 1], partes(i).n, grande);
    const faltam = i => emDias(dia(i) - hoje);
    // Leilões por dia, de hoje em diante: a conta da coleta (dias) inclui os que não couberam na lista.
    const dias = Array.isArray(s.dias) ? s.dias : [], d0 = s.base ? hoje - dayOf(s.base, zona) : 0;
    const noDia = d => (d0 >= 0 && d0 + d < dias.length ? dias[d0 + d] : lista.filter(i => dia(i) - hoje === d).length);
    // Os que ainda vêm: os de hoje que já passaram saem da conta, e ela nunca fica abaixo da lista.
    const idos = s.itens.filter(i => i.t <= ctx.now - PASSOU && dia(i) === hoje).length;
    const total = Math.max(n, Array.from({ length: 15 }, (_, d) => noDia(d)).reduce((a, b) => a + b, 0) - idos);
    const conta = total === 1 ? "1 leilão" : total + " leilões";
    const titulo = room => (!s.at ? (room < 115 ? "Em breve" : "Aguardando coleta") : s.novos + (s.novos === 1 ? " novo" : " novos"));
    // A linha de apoio: quantos leilões vêm em 14 dias ou, com dados velhos (duas rodadas perdidas), a idade deles.
    const resumo = room => (!s.at ? "" : velho ? idade(ctx.now - s.at, room < 125) : n ? frase(conta, "em 14 dias", room) : "");
    // O nome do município, em até duas linhas; room é a largura que ele tem.
    const nome = (i, room) => Row({ verticalAlignment: Alignment.CenterVertically, horizontalArrangement: Arrangement.spacedBy(4) },
      i.seguido ? Icon("bookmarkFilled", M.size(14), { tint: K.accent, contentDescription: "Acompanhado" }) : null,
      say(hifenar(i.cidade, room - (i.seguido ? 18 : 0)), 13, SemiBold, K.ink, M.weight(1, false), { maxLines: 2 }));
    // Etiqueta com a data, para as células estreitas, onde a folha não deixa lugar ao nome.
    const etiqueta = i => Box(M.background(K.paper, RoundedCornerShape(8)).padding({ horizontal: 6, vertical: 4 }), say(partes(i).n + " " + MESES[partes(i).month - 1], 13, SemiBold, K.onMate));
    const valor = i => say(i.lance || faltam(i), 13, Normal, K.soft);
    // Nas linhas largas: o tipo do imóvel e, se couber, a distância até a capital ("346 km de SP").
    const meta = (i, room) => [[i.tipo, i.km && i.km + " de SP"], [i.tipo, i.km], [i.tipo]].map(p => p.filter(Boolean).join(" · ")).find(t => t && larg(t, 13) <= room) || i.tipo || i.km;
    // Linha de um leilão: a data, o município e o lance. Toca e abre o anúncio no site do leiloeiro.
    // lw é a largura da lista: com 210 ou mais cabe a folha ao lado do nome; abaixo disso a data vira etiqueta sob o nome.
    const linha = (k, lw, alto, comValor) => (idx, i) => lw < 210
      ? Column(M.fillMaxWidth().fillParentMaxHeight(1 / k).clickable(openUrl(i.link)).padding({ horizontal: E - 4 }), { verticalArrangement: Arrangement.Center },
          nome(i, lw - 2 * E),
          lw >= 166 ? Row(M.padding({ top: 4 }), { verticalAlignment: Alignment.CenterVertically, horizontalArrangement: Arrangement.spacedBy(6) }, etiqueta(i), valor(i))
            : Column(M.padding({ top: 4 }), { verticalArrangement: Arrangement.spacedBy(4) }, etiqueta(i), alto >= 84 * fs ? valor(i) : null))
      : Row(M.fillMaxWidth().fillParentMaxHeight(1 / k).clickable(openUrl(i.link)).padding({ horizontal: 12 }), { verticalAlignment: Alignment.CenterVertically, horizontalArrangement: Arrangement.spacedBy(10) },
          folha(i, false),
          Column(M.weight(1), { verticalArrangement: Arrangement.spacedBy(4) }, nome(i, lw - 86 - (comValor ? 82 : 0)), !comValor ? valor(i) : meta(i, lw - 178) ? say(meta(i, lw - 178), 13, Normal, K.soft) : null),
          comValor ? Column({ horizontalAlignment: Alignment.End, verticalArrangement: Arrangement.spacedBy(4) }, i.lance ? say(i.lance, 13, SemiBold, K.ink) : null, say(faltam(i), 13, Normal, K.soft)) : null);
    const rol = (m, room, lw, comValor) => {
      const k = Math.min(n, fits(room, lw < 210 ? 64 : 58, ctx));
      return LazyColumn(m.padding({ horizontal: 4, bottom: 8 }), itemsIndexed(lista, { key: (idx, i) => i.t + "-" + idx }, linha(k, lw, room / k, comValor)));
    };
    // Os próximos 14 dias: uma marca por dia, mais alta onde há mais leilões.
    const faixa = (m, alto) => {
      const marcas = Array.from({ length: 14 }, (_, d) => ({ d, q: noDia(d) })), maior = Math.max(1, ...marcas.map(x => x.q));
      return Row(m.fillMaxWidth().semantics({ contentDescription: "Leilões por dia nos próximos 14 dias" }), { horizontalArrangement: Arrangement.SpaceBetween, verticalAlignment: Alignment.Bottom },
        marcas.map(x => Column({ horizontalAlignment: Alignment.CenterHorizontally, verticalArrangement: Arrangement.spacedBy(4) },
          Box(M.size(8, Math.max(8, Math.round(x.q / maior * alto))).background(x.q ? K.accent : K.track, CircleShape)),
          say(SEMANA[partsOf(hoje + x.d).weekday], 13, x.d === 0 ? Bold : Normal, x.d === 0 ? K.ink : K.muted))));
    };
    // Sem leilão na lista, ou antes da primeira coleta: os 14 dias que vêm, com hoje marcado.
    const aviso = !s.at ? "Primeira coleta em breve" : total ? conta + " em 14 dias" : "Nenhum leilão em 14 dias";
    const vazio = m => well(K, m.fillMaxWidth(), { verticalArrangement: Arrangement.Center },
      estreito ? Column({ verticalArrangement: Arrangement.spacedBy(8) }, tile(K, "calendar"), say(aviso, 13, Normal, K.ink, M, { maxLines: 4 }))
        : Row({ verticalAlignment: Alignment.CenterVertically, horizontalArrangement: Arrangement.spacedBy(10) }, tile(K, "calendar"), say(aviso, 13, Normal, K.ink, M.weight(1), { maxLines: 3 })),
      H >= 280 && W >= 300 ? faixa(M.padding({ top: 16 }), 8) : null);
    const cabeca = (room, m = M, most = 34, cheio = true) => {
      const r = cheio || velho ? resumo(room) : "";
      return Column(m, label(K, "Garimpo Rural", room >= 150 ? "binoculars" : null), hero(K, titulo(room), room, M.padding({ top: 4 }), most),
        r ? say(r, 13, velho ? SemiBold : Normal, velho ? K.ink : K.soft, M.padding({ top: 4 }), { maxLines: cheio ? 2 : 1 }) : null);
    };
    // Altura do cabeçalho: o rótulo, a contagem e a linha de apoio, em uma ou duas linhas.
    const altoCab = (room, most, cheio) => { const r = cheio || velho ? resumo(room) : ""; return 24 + heroSize(titulo(room), room, most) * 1.17 + (r ? (r.includes("\n") ? 44 : 20) : 0); };

    let corpo;
    if (baixo) {
      // Uma linha só: a contagem e o próximo leilão.
      const rw = W - 2 * E - 128;
      corpo = Row(M.fillMaxSize().padding({ horizontal: E, vertical: 8 }), { verticalAlignment: Alignment.CenterVertically, horizontalArrangement: Arrangement.spacedBy(12) },
        cabeca(116, M.width(116), 28, false),
        !px ? say(aviso, 13, Normal, K.soft, M.weight(1), { maxLines: 2 })
          : rw >= 200 ? Row(M.weight(1).clickable(openUrl(px.link)), { verticalAlignment: Alignment.CenterVertically, horizontalArrangement: Arrangement.spacedBy(10) }, folha(px, false),
              Column(M.weight(1), { verticalArrangement: Arrangement.spacedBy(4) }, nome(px, rw - 54), valor(px)))
            : Column(M.weight(1).clickable(openUrl(px.link)), { verticalArrangement: Arrangement.Center }, nome(px, rw),
                Row(M.padding({ top: 4 }), { verticalAlignment: Alignment.CenterVertically, horizontalArrangement: Arrangement.spacedBy(6) }, etiqueta(px), rw >= 126 ? valor(px) : null)));
    } else if (f === "wide" && W >= 340) {
      // A coluna da contagem tem a largura do rótulo; a lista fica com o resto.
      const cw = Math.max(140, Math.round(W * 0.4)), lw = W - cw;
      corpo = Row(M.fillMaxSize(),
        Column(M.width(cw).fillMaxHeight().padding({ start: E, top: E, bottom: E }), cabeca(cw - E)),
        n ? rol(M.weight(1).fillMaxHeight().padding({ top: E - 8 }), H - E, lw, lw >= 300)
          : vazio(M.weight(1).fillMaxHeight().padding({ start: 12, end: 16, top: 16, bottom: 16 })));
    } else if (f === "small" || f === "wide") {
      // Pequeno, e largo de pouca largura: a contagem em cima, a lista embaixo, na largura toda.
      // Com largura, a conta dos leilões fica à direita, na linha de base da contagem; sem ela, vai sob a contagem enquanto sobra altura para a lista.
      const lado = W >= 250 && n ? conta : "", cr = W - 2 * E - (lado ? 87 : 0);
      const comConta = !lado && n > 0 && H - E - (altoCab(cr, 28, true) + 10) * ctx.fontScale >= 64 * fs;
      // Com dados velhos a linha da idade tira altura da lista: onde a linha do leilão não caberia inteira, a contagem diminui.
      const most = n > 0 && velho && H - E - (altoCab(cr, 28, comConta) + 10) * ctx.fontScale < (W < 210 ? 64 : 56) * fs ? 20 : 28;
      corpo = Column(M.fillMaxSize(),
        Row(M.padding({ horizontal: E, top: E }), { verticalAlignment: Alignment.Bottom, horizontalArrangement: Arrangement.spacedBy(12) },
          cabeca(cr, M.weight(1), most, comConta), lado ? say(lado, 13, Normal, K.soft, M.padding({ bottom: 4 })) : null),
        n ? rol(M.weight(1).fillMaxWidth().padding({ top: 4 }), H - E - (altoCab(cr, most, comConta) + 10) * ctx.fontScale, W, false)
          : say(aviso, 13, Normal, K.soft, M.weight(1).padding({ horizontal: E, top: 8 }), { maxLines: 3 }));
    } else {
      // Alto e grande: a contagem com a folha do próximo leilão; de 500 de altura em diante, a faixa dos 14 dias; depois a lista.
      const comFolha = px && !estreito, comFaixa = n > 0 && H >= 500 && !estreito, rw = W - 2 * E - (comFolha ? 84 : 0);
      const topo = E + Math.max(altoCab(rw, 34, true), comFolha ? 104 : 0) * ctx.fontScale + (comFaixa ? (velho ? 92 : 68) : 0);
      corpo = Column(M.fillMaxSize(),
        Row(M.padding({ horizontal: E, top: E }), { verticalAlignment: Alignment.Top, horizontalArrangement: Arrangement.spacedBy(12) },
          cabeca(rw, M.weight(1)),
          comFolha ? Column({ horizontalAlignment: Alignment.CenterHorizontally, verticalArrangement: Arrangement.spacedBy(4) }, folha(px, true), say(faltam(px), 13, SemiBold, K.ink)) : null),
        // A faixa fica logo abaixo da conta "N leilões em 14 dias". Com dados velhos essa linha diz a idade, e a faixa ganha legenda.
        comFaixa ? Column(M.padding({ horizontal: E, top: 16 }), velho ? say("Leilões nos próximos 14 dias", 13, Normal, K.soft, M.padding({ bottom: 8 })) : null, faixa(M, 28)) : null,
        n ? rol(M.weight(1).fillMaxWidth().padding({ top: 12 }), H - topo - 20, W, W >= 330)
          : vazio(M.weight(1).padding({ horizontal: 16, top: 16, bottom: 16 })));
    }
    return Surface({ color: K.ground, contentColor: K.ink }, corpo);
  },
  // Tela de bloqueio: a contagem de novos e a data do próximo leilão.
  lockScreen: {
    circular: ctx => Box(M.fillMaxSize().padding(8).semantics({ contentDescription: "Garimpo Rural, " + ctx.state.novos + (ctx.state.novos === 1 ? " novo" : " novos") }), { contentAlignment: Alignment.Center },
      Column({ horizontalAlignment: Alignment.CenterHorizontally }, Icon("binoculars", M.size(14)), Text(String(ctx.state.novos), { fontSize: 18, fontWeight: 700, lineHeight: 20, maxLines: 1 }))),
    rectangular: ctx => {
      const px = vivos(ctx.state, ctx.now)[0], p = px ? partsOf(dayOf(px.t, ctx.timeZone)) : null;
      return Column(M.fillMaxSize().padding({ start: 18, end: 12, top: 8, bottom: 8 }), { verticalArrangement: Arrangement.Center },
        Text(ctx.width < 150 ? "Leilão" : "Próximo leilão", { fontSize: 12, maxLines: 1 }),
        Text(px ? p.n + " " + MESES[p.month - 1] : "Nenhum", { fontSize: ctx.width < 150 ? 14 : 18, fontWeight: 700, maxLines: 1 }));
    },
  },
};
