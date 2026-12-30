"""Gera o catálogo jurídico da due diligence: collector/garimpo/dd/regras.json e referencias.json.

Entradas: as fichas de verificação em docs/pesquisa/ (cada afirmação com dispositivo, fonte, trecho
conferido e observações), as referências adicionais conferidas em 29/12/2026 e as regras escritas aqui.
As fichas verificacao-ramos.json (Justiça do Trabalho, execução fiscal e indisponibilidade) e
verificacao-enderecos.json (endereços da lista de verificação) foram conferidas em 30/12/2026.
Uso: python3 tools/gerar_regras.py [pasta das fichas] [pasta de saída]
Ao mudar uma regra ou referência, edite este arquivo (ou as fichas) e gere de novo. Depois copie
collector/garimpo/dd/regras.json para app/data/regras.json: os dois arquivos têm de ser idênticos.

Formato do catálogo: seção 5 de docs/due-diligence.md. Em resumo, cada regra traz o texto para o
advogado (resumo, por_que_importa, o_que_fazer, base_legal, jurisprudencia, confirmar) e o texto para
o leigo (em_resumo); o que é controvertido diz em uma linha qual é a controvérsia; referências e itens
da lista podem valer só para uma modalidade de venda ou para um ramo da Justiça.
Os textos resumo, em_resumo, por_que e o_que_fazer aceitam partes marcadas com as modalidades a que se aplicam, para que quem
vê um leilão judicial não leia a frase do extrajudicial (ver ``partes``).
"""
import json
import pathlib
import re
import sys
import urllib.parse

RAIZ = pathlib.Path(__file__).resolve().parent.parent
NOTAS = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else RAIZ / "docs" / "pesquisa"
SAIDA = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else RAIZ / "collector" / "garimpo" / "dd"
CONFERIDO_EM = "2026-12-30"  # data da última conferência (ver o texto acima)

OFICIAIS = ("planalto.gov.br", "camara.leg.br", "senado.leg.br", "stj.jus.br", "stf.jus.br", "tjsp.jus.br",
            "trf3.jus.br", "cnj.jus.br", "caixa.gov.br", "gov.br", "jus.br")


def oficial(url: str) -> bool:
    host = urllib.parse.urlparse(url).netloc.lower()
    return any(host == o or host.endswith("." + o) for o in OFICIAIS)


def ordinal(n: str) -> str:
    return f"{n}º" if int(n) <= 9 else n


def normalizar_ref(s: str) -> str:
    """Padroniza a grafia das notas rurais (escritas por extenso): 'art. 8, parágrafo 3' vira 'art. 8º, § 3º'."""
    def lista(m):
        nums = re.findall(r"\d+", m.group(1))
        partes = re.split(r"(\d+)", m.group(1))
        out = "".join(ordinal(p) if p.isdigit() else p for p in partes)
        return ("§§ " if len(nums) > 1 else "§ ") + out
    s = re.sub(r"\b[Pp]arágrafos? ((?:\d+)(?:(?:, | e | a )\d+)*)", lista, s)
    s = re.sub(r"\b(arts?\.) (\d)(?![\dº.])", lambda m: f"{m.group(1)} {m.group(2)}º", s)
    s = re.sub(r"\b(\d)a (Turma|Vara|Seção|Câmara)", r"\1ª \2", s)
    return s


def nota_resumo(afirmacao: str) -> str:
    t = re.sub(r"^\s*Resumo( da tese)?:\s*", "", afirmacao.strip())
    return "Resumo: " + t[0].lower() + t[1:] if t and t[0].isupper() and not re.match(r"[A-Z]{2}", t) else "Resumo: " + t


# --- 1. Banco de referências vindas das notas -------------------------------------------------
JURIS_CAMPOS = {
    "stj-remicao-ate-auto": ("STJ", "3ª Turma", "REsp 1.862.676/SP, Rel. Min. Nancy Andrighi (no mesmo sentido, AgInt no AREsp 2.303.895)", ""),
    "stf-tema-982": ("STF", "Plenário", "Tema 982 da repercussão geral (RE 860.631, Rel. Min. Luiz Fux)", "2023-10-26"),
    "stj-tema-1288": ("STJ", "2ª Seção", "Tema Repetitivo 1.288 (REsp 2.126.726/SP, Rel. Min. Ricardo Villas Bôas Cueva)", "2025-12-10"),
    "stj-leilao-intimacao-pessoal": ("STJ", "3ª e 4ª Turmas", "AgInt no AREsp 1.109.712 (4ª Turma, Rel. Min. Luis Felipe Salomão, 2017) e REsp 1.447.687 (3ª Turma)", ""),
    "stj-resp-2096465": ("STJ", "3ª Turma", "REsp 2.096.465/SP, Rel. Min. Ricardo Villas Bôas Cueva", "2024-05-14"),
    "stj-resp-1649595": ("STJ", "3ª Turma", "REsp 1.649.595/RS (2020) e REsp 1.462.210/RS (2014)", "2020-10-13"),
    "stj-resp-2167979": ("STJ", "3ª Turma", "REsp 2.167.979/PB, Rel. Min. Nancy Andrighi", "2025-09-09"),
    "stf-tema-249": ("STF", "Plenário", "Tema 249 da repercussão geral (RE 627.106, Rel. Min. Dias Toffoli)", "2021-04-07"),
    "stf-adi-7600-7601-7608": ("STF", "Plenário", "ADIs 7.600, 7.601 e 7.608, Rel. Min. Dias Toffoli", "2025-06-30"),
    "jfma-acao-popular-liminar-2026": ("Justiça Federal (SJMA)", "3ª Vara Federal Cível", "Ação Popular 1086967-47.2025.4.01.3700 (decisão liminar)", "2026-05-07"),
    "csm-sp-geo-tempus-regit-actum": ("TJSP", "Conselho Superior da Magistratura", "Apelação Cível 1036685-67.2024.8.26.0577, Rel. Desa. Silvia Rocha", "2026"),
    "stj-resp-1123850-usucapiao-geo": ("STJ", "3ª Turma", "REsp 1.123.850/RS, Rel. Min. Nancy Andrighi", "2013"),
    "stj-resp-1646179-possessoria-geo": ("STJ", "3ª Turma", "REsp 1.646.179/MT", "2018"),
    "stj-sumula-128": ("STJ", "1ª Seção", "Súmula 128", "1995-03-14"),
    "stj-sumula-121": ("STJ", "1ª Seção", "Súmula 121", "1994-11-29"),
}
# Entradas das notas que são síntese do pesquisador, não um precedente: viram item "a confirmar".
SINTESES = {"geo-carta-arrematacao"}

REFS: dict[str, dict] = {}


def carregar(nome: str, normalizar: bool = False) -> None:
    for x in json.loads((NOTAS / nome).read_text(encoding="utf-8")):
        url = x.get("fonte_url") or ""
        if isinstance(url, list):
            url = url[0]
        disp = normalizar_ref(x["dispositivo"]) if normalizar else x["dispositivo"]
        afirm = normalizar_ref(x["afirmacao"]) if normalizar else x["afirmacao"]
        obs = normalizar_ref(x.get("observacao") or "") if normalizar else (x.get("observacao") or "")
        r = {"id": x["id"], "tipo": x["tipo"], "tema": x.get("tema") or "", "url": url,
             "verificado": x["status"] == "confirmado", "controvertido": bool(x.get("controvertido")),
             "fonte_oficial": oficial(url), "obs": obs}
        if x.get("conferencia"):
            r["conferencia"] = x["conferencia"]  # "busca": teor visto em resultado de busca, sem abrir a página oficial
        if x["id"] in SINTESES:
            r.update(tipo="sintese", ref=disp, nota=nota_resumo(afirm))
        elif x["tipo"] == "jurisprudencia":
            trib, orgao, numero, data = JURIS_CAMPOS[x["id"]]
            r.update(tribunal=trib, orgao=orgao, numero=numero, data=data, tese=nota_resumo(afirm))
        else:
            r.update(ref=disp, nota=nota_resumo(afirm))
        assert x["id"] not in REFS, x["id"]
        REFS[x["id"]] = r


carregar("verificacao-processo.json")
carregar("verificacao-fiduciaria.json")
carregar("verificacao-rural.json", normalizar=True)
carregar("verificacao-ramos.json")

# Endereços da lista de verificação conferidos na pesquisa: id -> (endereço, confirmado).
ENDERECOS = {x["id"]: (x["fonte_url"], x["status"] == "confirmado")
             for x in json.loads((NOTAS / "verificacao-enderecos.json").read_text(encoding="utf-8"))}

# Ajustes de redação: tira dos textos exibidos as anotações de bastidor da pesquisa.
REFS["lei5868-8-par3-nulidade"]["ref"] = "Lei 5.868/1972, art. 8º, § 3º (redação da Lei 10.267/2001)"
REFS["lei5868-8-par4-excecoes"]["nota"] = (
    "Resumo: a vedação não se aplica: (I) à alienação destinada comprovadamente à anexação a prédio rústico "
    "confrontante, desde que o imóvel de origem permaneça com área igual ou superior à FMP; (II) à emissão de "
    "concessão de direito real de uso ou de título de domínio em programas de regularização fundiária de interesse "
    "social em áreas rurais; (III) a imóveis "
    "cujos proprietários sejam agricultores familiares nos termos da Lei 11.326/2006; (IV) ao imóvel rural "
    "incorporado à zona urbana do município.")
REFS["lrp-176-par5-certificacao-incra"]["ref"] = "Lei 6.015/1973, art. 176, § 5º; Decreto 4.449/2002, art. 9º"
REFS["lei14711-9-hipoteca"]["ref"] = "Lei 14.711/2023, art. 9º"
REFS["caixa-responsabilidade-ambiental"]["ref"] = (
    "Caixa Econômica Federal: editais de Licitação Aberta para Venda de Imóveis (modelo 19.185), item 23.6 nas versões "
    "de 2026 (a numeração muda entre versões)")
REFS["caixa-debitos-venda-online-licitacao"]["nota"] = REFS["caixa-debitos-venda-online-licitacao"]["nota"].replace(
    "Em editais de Licitação Aberta de 2025 e 2026 exibidos em busca, uma", "Em editais de Licitação Aberta de 2025 e 2026, uma")
REFS["cnj-cnn-320g-indisponibilidade"]["nota"] = (
    "Resumo: na arrematação, alienação ou adjudicação, a autoridade judicial que a determinou deve prever expressamente o "
    "cancelamento das demais constrições vindas de outros processos, e o interessado paga os emolumentos (art. 320-G). "
    "Não conferido no texto oficial: confirme a numeração e a redação vigentes, inclusive as mudanças dos Provimentos CNJ "
    "217/2026 (art. 320-I, § 2º) e 224/2026 (arts. 320-X a 320-AJ).")

# --- 2. Referências adicionais (conferidas em 29/12/2026, salvo indicação) ---------------------
PL = "https://www.planalto.gov.br/ccivil_03/"


# Prefixo das observações de referências cujo teor foi visto em resultado de busca, sem abrir a página oficial.
BUSCA = "Conferido em 30/12/2026 por busca na internet, sem abrir a página oficial: "


def lei(id_, ref, url, nota, verificado, obs="", controvertido=False, conferencia=None):
    REFS[id_] = {"id": id_, "tipo": "lei", "tema": "", "ref": ref, "url": url, "nota": "Resumo: " + nota,
                 "verificado": verificado, "controvertido": controvertido, "fonte_oficial": oficial(url), "obs": obs}
    if conferencia:
        REFS[id_]["conferencia"] = conferencia  # "busca": teor visto em resultado de busca


def juris(id_, tribunal, orgao, numero, data, tese, url, confirmado, obs="", controvertido=False):
    REFS[id_] = {"id": id_, "tipo": "jurisprudencia", "tema": "", "tribunal": tribunal, "orgao": orgao,
                 "numero": numero, "data": data, "tese": "Resumo: " + tese, "url": url, "verificado": confirmado,
                 "controvertido": controvertido, "fonte_oficial": oficial(url), "obs": obs}


lei("ctn-130", "CTN (Lei 5.172/1966), art. 130, caput e parágrafo único", PL + "leis/l5172compilado.htm",
    "os créditos tributários de impostos cujo fato gerador é a propriedade, o domínio útil ou a posse de imóvel "
    "sub-rogam-se na pessoa do adquirente, salvo prova de quitação no título; na arrematação em hasta pública, a "
    "sub-rogação ocorre sobre o preço (parágrafo único).", True,
    "Vale para ITR e IPTU. Não alcança, por si, dívidas não tributárias (condomínio, associação).")
lei("cflorestal-2-par2", "Lei 12.651/2012 (Código Florestal), art. 2º, § 2º", PL + "_ato2011-2014/2012/lei/l12651.htm",
    "as obrigações previstas na lei têm natureza real e são transmitidas ao sucessor, de qualquer natureza, no caso "
    "de transferência de domínio ou posse do imóvel rural.", True)
lei("cflorestal-12", "Lei 12.651/2012, art. 12, caput e incisos I e II", PL + "_ato2011-2014/2012/lei/l12651.htm",
    "todo imóvel rural deve manter área com vegetação nativa a título de reserva legal; fora da Amazônia Legal o "
    "percentual mínimo é de 20% da área do imóvel (inciso II). O caput ressalva casos previstos em outro artigo da "
    "própria lei.", True,
    BUSCA + "o inciso II (\"localizado nas demais regiões do País: 20% (vinte por cento)\") apareceu no texto "
    "atualizado da Câmara dos Deputados; do caput só apareceu o trecho da ressalva (\"excetuados os casos previstos "
    "no art.\"), cortado antes do número do artigo.", conferencia="busca")
lei("cflorestal-4", "Lei 12.651/2012, art. 4º", PL + "_ato2011-2014/2012/lei/l12651.htm",
    "define as áreas de preservação permanente, em zonas rurais ou urbanas: entre outras, as faixas marginais de "
    "cursos d'água (de 30 a 500 metros, conforme a largura do curso; 30 metros para cursos com menos de 10 metros de "
    "largura), o entorno de nascentes e olhos d'água perenes (raio mínimo de 50 metros), as encostas com declividade "
    "superior a 45 graus e os topos de morro com altura mínima de 100 metros e inclinação média maior que 25 graus.",
    True,
    BUSCA + "trechos do art. 4º exibidos no texto atualizado da Câmara dos Deputados (30 metros para cursos d'água de "
    "menos de 10 metros de largura e 500 metros na última faixa; raio mínimo de 50 metros no entorno de nascentes e "
    "olhos d'água perenes; declividade superior a 45 graus; topo de morros com altura mínima de 100 metros e "
    "inclinação média maior que 25 graus). As demais faixas e hipóteses devem ser lidas no texto oficial; segundo "
    "resumo da busca, os cursos d'água efêmeros ficam fora, e há decisões do STF sobre o artigo (ADC 42 e ADI 4.903) "
    "cujo teor não foi exibido.",
    conferencia="busca")
lei("lei12651-29", "Lei 12.651/2012, art. 29, caput e § 2º", PL + "_ato2011-2014/2012/lei/l12651.htm",
    "cria o Cadastro Ambiental Rural (CAR), registro público eletrônico de âmbito nacional, obrigatório para todos os "
    "imóveis rurais; o cadastro não é título de reconhecimento de propriedade ou posse (§ 2º).", True,
    BUSCA + "a criação do CAR e a obrigatoriedade (caput) e o § 2º (\"O cadastramento não será considerado título para "
    "fins de reconhecimento do direito de propriedade ou posse\") apareceram em reproduções da lei em sites jurídicos "
    "(fontes secundárias).", conferencia="busca")
lei("lei12651-51", "Lei 12.651/2012, art. 51, caput", PL + "_ato2011-2014/2012/lei/l12651.htm",
    "ao tomar conhecimento de desmatamento em desacordo com a lei, o órgão ambiental competente deve embargar a obra "
    "ou a atividade que deu causa ao uso alternativo do solo.", True,
    BUSCA + "o caput do art. 51 apareceu em resultado que reproduz o texto da lei; os parágrafos do artigo não "
    "apareceram e não são citados.", conferencia="busca")
lei("cnj-res65-1", "Resolução CNJ 65/2008, art. 1º, caput e § 4º", "https://atos.cnj.jus.br/atos/detalhar/119",
    "institui a numeração única dos processos, no formato NNNNNNN-DD.AAAA.J.TR.OOOO; o campo J, de um dígito, "
    "identifica o órgão ou segmento do Poder Judiciário: 4 para a Justiça Federal, 5 para a Justiça do Trabalho e 8 "
    "para a Justiça dos Estados e do Distrito Federal e Territórios.", True,
    BUSCA + "a estrutura do número (art. 1º) apareceu em resultado do texto compilado no portal de atos do CNJ; os "
    "códigos 5 e 8 do campo J apareceram em tabela de implantação do TJSP e o código 4 em página do TRF3.",
    conferencia="busca")
lei("cc-504", "Código Civil (Lei 10.406/2002), art. 504, caput e parágrafo único", PL + "leis/2002/l10406compilada.htm",
    "o condômino de coisa indivisível não pode vender a sua parte a estranhos se outro consorte a quiser, tanto por "
    "tanto; o condômino preterido pode, depositando o preço, haver para si a parte vendida, se o requerer em 180 dias.",
    True)
lei("cc-1322", "Código Civil, art. 1.322", PL + "leis/2002/l10406compilada.htm",
    "quando a coisa é indivisível e os consortes não querem adjudicá-la a um só, ela é vendida e o apurado é "
    "repartido, com preferência do condômino sobre o estranho em igualdade de oferta.", False,
    "Em 30/12/2026 a busca na internet exibiu literalmente só o início do artigo (\"Quando a coisa for indivisível, "
    "e os consortes não quiserem adjudicá-la a um só\"), em publicação da Câmara dos Deputados; a venda, a repartição "
    "do apurado e a preferência do condômino vieram em resumo da ferramenta de busca, no mesmo sentido da nota. "
    "Conferir a redação completa no texto oficial.")
lei("cc-1314-1320", "Código Civil, arts. 1.314 e 1.320", PL + "leis/2002/l10406compilada.htm",
    "cada condômino pode usar a coisa conforme a destinação, defender a posse e alienar ou gravar a sua parte ideal "
    "(art. 1.314); a qualquer tempo o condômino pode exigir a divisão da coisa comum (art. 1.320).", True,
    BUSCA + "o art. 1.320 (\"A todo tempo será lícito ao condômino exigir a divisão da coisa comum\") apareceu em "
    "publicação da Câmara dos Deputados; a redação do art. 1.314 (\"defender a sua posse e alhear a respectiva parte "
    "ideal, ou gravá-la\") apareceu em reproduções do Código em sites jurídicos (fontes secundárias).",
    conferencia="busca")
lei("cc-1499-1501", "Código Civil, arts. 1.499, VI, e 1.501", PL + "leis/2002/l10406compilada.htm",
    "a hipoteca extingue-se pela arrematação ou adjudicação (art. 1.499, VI), mas a arrematação não extingue a "
    "hipoteca registrada se os credores hipotecários que não forem partes na execução não tiverem sido notificados "
    "judicialmente (art. 1.501).", True)
lei("cc-447", "Código Civil, art. 447", PL + "leis/2002/l10406compilada.htm",
    "nos contratos onerosos o alienante responde pela evicção, e a garantia subsiste ainda que a aquisição tenha "
    "ocorrido em hasta pública.", True,
    "Contra quem a garantia pode ser exercida na arrematação judicial é ponto discutido.", controvertido=True)
lei("cc-1207", "Código Civil, art. 1.207", PL + "leis/2002/l10406compilada.htm",
    "o sucessor universal continua de direito a posse do antecessor; ao sucessor singular é facultado unir a sua "
    "posse à do antecessor, para os efeitos legais.", True)
lei("cc-1243", "Código Civil, art. 1.243", PL + "leis/2002/l10406compilada.htm",
    "para contar o tempo da usucapião, o possuidor pode acrescentar à sua posse a dos antecessores, desde que todas "
    "sejam contínuas e pacíficas e, nos casos do art. 1.242, com justo título e boa-fé.", True,
    BUSCA + "redação do artigo exibida em publicação da lei no site da Câmara dos Deputados.", conferencia="busca")
lei("cc-usufruto", "Código Civil, arts. 1.390, 1.394 e 1.410", PL + "leis/2002/l10406compilada.htm",
    "o usufruto pode recair sobre imóveis (art. 1.390); o usufrutuário tem direito à posse, ao uso, à administração "
    "e à percepção dos frutos (art. 1.394); as causas de extinção estão no art. 1.410 (entre elas, a renúncia e a "
    "morte do usufrutuário).", True,
    BUSCA + "os arts. 1.390 e 1.394 e o inciso I do art. 1.410 (renúncia ou morte do usufrutuário) apareceram em "
    "publicações do Código no site da Câmara dos Deputados; os demais incisos do art. 1.410 só apareceram em resumo.",
    conferencia="busca")
lei("et-92-par5", "Lei 4.504/1964 (Estatuto da Terra), art. 92, § 5º", PL + "leis/l4504.htm",
    "a alienação ou a imposição de ônus real ao imóvel não interrompe a vigência dos contratos de arrendamento ou de "
    "parceria, ficando o adquirente sub-rogado nos direitos e obrigações do alienante.", True,
    "A aplicação à arrematação judicial é controvertida.", controvertido=True)
lei("et-92-par3-4", "Lei 4.504/1964, art. 92, §§ 3º e 4º", PL + "leis/l4504.htm",
    "na alienação do imóvel arrendado, o arrendatário tem preferência para adquiri-lo em igualdade de condições, "
    "devendo o proprietário dar-lhe conhecimento da venda para que exerça a preferência em 30 dias da notificação "
    "(§ 3º); o arrendatário não notificado pode, depositando o preço, haver o imóvel para si se o requerer em seis "
    "meses, contados do registro do ato de alienação no Registro de Imóveis (§ 4º; o texto fala em transcrição).",
    True,
    BUSCA + "o § 3º apareceu literalmente no texto atualizado da Câmara dos Deputados; o prazo de seis meses do § 4º "
    "apareceu em resumo da busca, não em transcrição.", conferencia="busca")
lei("dec59566-26-VIII", "Decreto 59.566/1966, art. 26, VIII", PL + "decreto/antigos/d59566.htm",
    "o arrendamento se extingue pela perda do imóvel rural.", True,
    BUSCA + "o texto do inciso VIII (\"Pela perda do imóvel rural\") apareceu em resultados do Planalto e da Câmara "
    "dos Deputados. Atenção ao alcance: segundo as notícias exibidas, o precedente do STJ que aplicou o inciso tratou "
    "de perda da propriedade por decisão judicial e o distinguiu da alienação voluntária, em que o adquirente se "
    "sub-roga no contrato (Estatuto da Terra, art. 92, § 5º). O inciso não basta, sozinho, para afirmar que a "
    "arrematação extingue o arrendamento.", conferencia="busca")
lei("lei6766-3-53", "Lei 6.766/1979, arts. 3º e 53", PL + "leis/l6766compilado.htm",
    "o parcelamento do solo para fins urbanos só é admitido em zonas urbanas, de expansão urbana ou de urbanização "
    "específica, definidas pelo plano diretor ou aprovadas por lei municipal (art. 3º, redação da Lei 9.785/1999); a "
    "alteração de uso do solo rural para fins urbanos depende de prévia audiência do INCRA e do órgão metropolitano, "
    "se houver, e de aprovação da prefeitura ou do Distrito Federal, quando for o caso (art. 53).", True,
    BUSCA + "o art. 3º apareceu na versão compilada do Planalto; do art. 53, a audiência prévia do INCRA apareceu "
    "literalmente (texto atualizado da Câmara dos Deputados) e a aprovação municipal veio em resumo da busca.",
    conferencia="busca")
lei("incra-ie-5-2022", "Instrução Especial INCRA 5, de 29/07/2022",
    "https://www.gov.br/pt-br/servicos/consultar-indices-basicos",
    "fixa, por município, o módulo fiscal e a fração mínima de parcelamento (FMP); os valores são consultados na "
    "consulta de índices básicos do INCRA.", True,
    "Texto da instrução reproduzido em https://www.lex.com.br/instrucao-especial-incra-no-5-de-29-de-julho-de-2022/")
lei("lrp-195", "Lei 6.015/1973, art. 195", PL + "leis/l6015compilada.htm",
    "se o imóvel não estiver matriculado ou registrado em nome do outorgante, o oficial exige a prévia matrícula e o "
    "registro do título anterior, para manter a continuidade do registro.", True,
    BUSCA + "redação do artigo exibida na republicação atualizada da lei no site da Câmara dos Deputados.",
    conferencia="busca")

lei("cf-156-ii", "Constituição Federal, art. 156, II, e § 2º, II", PL + "constituicao/constituicao.htm",
    "compete aos municípios instituir imposto sobre a transmissão entre vivos, a qualquer título, por ato oneroso, de bens "
    "imóveis e de direitos reais sobre imóveis, com as exceções do próprio inciso (é o ITBI); o imposto cabe ao município "
    "da situação do bem (§ 2º, II).", True,
    BUSCA + "o § 2º, II (\"compete ao Município da situação do bem\") e o início do inciso II apareceram no texto "
    "consolidado do site do Senado; a redação do inciso II até a palavra \"exceto\" apareceu em fontes secundárias, e o "
    "trecho final (direitos de garantia e cessão de direitos) não foi exibido: releia no texto oficial.",
    conferencia="busca")
lei("lei-10169-2000", "Lei 10.169/2000, art. 1º", PL + "leis/l10169.htm",
    "normas gerais para a fixação de emolumentos: os Estados e o Distrito Federal fixam o valor dos emolumentos dos "
    "serviços notariais e de registro, que deve corresponder ao custo efetivo e à remuneração adequada e suficiente do "
    "serviço.", True,
    BUSCA + "o art. 1º e o parágrafo único apareceram literalmente no texto da lei no site da Câmara dos Deputados.",
    conferencia="busca")
lei("lei-sp-11331-2002", "Lei estadual de São Paulo 11.331/2002, art. 1º",
    "https://www.al.sp.gov.br/repositorio/legislacao/lei/2002/compilacao-lei-11331-26.12.2002.html",
    "trata dos emolumentos dos serviços notariais e de registro no Estado de São Paulo, devidos pela prestação desses "
    "serviços.", True,
    BUSCA + "o art. 1º (\"Os emolumentos relativos aos serviços notariais e de registro têm por fato gerador a prestação "
    "de serviços públicos notariais e de registro\") apareceu no site da Assembleia Legislativa de São Paulo. A lei foi "
    "alterada depois de 2002, e a tabela de valores vigente não foi conferida.", conferencia="busca")

juris("stj-tema-1134", "STJ", "1ª Seção",
      "Tema Repetitivo 1.134 (REsp 1.914.902/SP, REsp 1.944.757/SP e REsp 1.961.835/SP, Rel. Min. Teodoro Silva Santos)",
      "2024-10-09",
      "diante do art. 130, parágrafo único, do CTN, é inválida a previsão em edital de leilão que atribua ao "
      "arrematante a responsabilidade por débitos tributários que já incidiam sobre o imóvel na data da alienação.",
      "https://www.irib.org.br/noticias/detalhes/arrematante-nao-responde-por-debitos-tributarios-anteriores-a-alienacao-do-imovel",
      True, "Fontes secundárias coincidentes (IRIB, Migalhas, Dizer o Direito). A modulação dos efeitos não foi conferida.")
juris("stj-tema-1204", "STJ", "1ª Seção", "Tema Repetitivo 1.204, Rel. Min. Assusete Magalhães", "2023-09-13",
      "as obrigações ambientais têm natureza propter rem e podem ser exigidas, à escolha do credor, do proprietário "
      "ou possuidor atual, de qualquer dos anteriores, ou de ambos, ficando isento o alienante cujo direito real "
      "cessou antes do dano, desde que não tenha concorrido para ele.",
      "https://trf3.jus.br/documentos/nuge/DR/STJ/2023/Decisa_o-Tema-1204-STJ.pdf", True,
      "Os números dos recursos representativos não foram conferidos.")
juris("stj-sumula-623", "STJ", "1ª Seção", "Súmula 623", "2018",
      "as obrigações ambientais possuem natureza propter rem e podem ser cobradas do proprietário ou possuidor atual "
      "ou dos anteriores, à escolha do credor.",
      "https://www.irib.org.br/noticias/detalhes/repetitivo-estabelece-que-comprador-de-area-degradada-tambem-responde-pelo-dano-ambiental",
      True, "Enunciado resumido: conferir a redação no site do STJ.")
juris("stj-arrendamento-preferencia", "STJ", "3ª Turma", "REsp 2.140.209/SP", "2025-12",
      "o direito de preferência do arrendatário na alienação do imóvel rural depende do atendimento dos requisitos "
      "do Estatuto da Terra, em especial a exploração direta e familiar da terra.",
      "https://www.migalhas.com.br/quentes/446044/stj-arrendatario-deve-cumprir-requisitos-para-ter-preferencia", True,
      "Fontes secundárias coincidentes (Migalhas, ConJur, IRIB). Em sentido complementar, a 4ª Turma (REsp 1.175.438/PR) "
      "exige a notificação do arrendatário na alienação a terceiros.")

for r in REFS.values():
    assert r["url"].startswith("https://"), r["id"]

# --- 3. Regras ----------------------------------------------------------------------------------
# Revisão de 30/12/2026 (verificação independente): a modulação do Tema 1.134 foi vista em notícia do STJ.
REFS["stj-tema-1134"]["obs"] = (
    "Fontes secundárias coincidentes (IRIB, Migalhas, Dizer o Direito). Modulação dos efeitos vista em notícia do STJ de "
    "30/10/2024 exibida em busca (página não aberta): a tese vale para editais divulgados depois da publicação da ata "
    "do julgamento, ressalvados processos e pedidos pendentes. A data de publicação da ata não foi conferida.")

TODAS = ["judicial", "extrajudicial", "venda_direta", "licitacao"]
RAMOS = ["estadual", "trabalho", "federal"]
CAIXA = ["extrajudicial", "venda_direta", "licitacao"]  # modalidades em que a Caixa vende
# Marcas das partes de texto: (frase, marca). Frase sem marca vale para todo tipo de venda.
SO_NO_JUDICIAL = ["judicial"]
SO_NO_EXTRAJUDICIAL = ["extrajudicial"]
FORA_DO_JUDICIAL = ["extrajudicial", "venda_direta", "licitacao"]
# Regra e modalidade em que nenhuma frase de por_que se aplica: a tela e o motor mostram o texto inteiro.
SEM_PARTE_PROPRIA = {("preco_vil_risco", "venda_direta"), ("preco_vil_risco", "licitacao"),
                     ("penhoras_multiplas", "extrajudicial"), ("penhoras_multiplas", "venda_direta"),
                     ("penhoras_multiplas", "licitacao")}

# Alcance de cada referência: a modalidade de venda e, no leilão judicial, o ramo da Justiça em que
# ela vale. Uma regra pode trocar o alcance de uma referência escrevendo (id, {"modalidades": [...]}).
SO_JUDICIAL = {"stj-tema-1134", "stj-remicao-ate-auto", "cnj-res236-7", "lrp-225-par3-autos-judiciais"}
SO_EXTRAJUDICIAL = {"stj-leilao-intimacao-pessoal", "stj-tema-1288", "stf-tema-982", "stj-resp-2096465",
                    "stj-resp-2167979", "caixa-debitos-leilao"}
SO_TRABALHO = {"tst-in39-3-XX"}
SO_EXECUCAO_FISCAL = {"stj-sumula-121", "stj-sumula-128", "lei8212-98"}


def alcance_padrao(rid: str) -> dict:
    if rid.startswith("clt-") or rid in SO_TRABALHO:
        return {"modalidades": ["judicial"], "ramos": ["trabalho"]}
    if rid.startswith("lef-") or rid in SO_EXECUCAO_FISCAL:
        return {"modalidades": ["judicial"], "ramos": ["federal"]}
    if rid.startswith("cpc-") or rid in SO_JUDICIAL:
        return {"modalidades": ["judicial"]}
    if rid.startswith("lei9514-") or rid in SO_EXTRAJUDICIAL:
        return {"modalidades": ["extrajudicial"]}
    if rid == "caixa-debitos-venda-online-licitacao":
        return {"modalidades": ["venda_direta", "licitacao"]}
    if rid.startswith("caixa-") or rid == "fgts-imovel-rural":
        return {"modalidades": CAIXA}
    return {}


# O que é controvertido em cada referência marcada como controvertida nas fichas (uma linha, tirada das
# observações da pesquisa). Referência controvertida sem linha aqui faz o gerador parar.
CONTROVERSIA_REF = {
    "cpc-884-pu": "Discute-se o percentual devido (há leitura de que 5% é piso) e o ressarcimento da comissão ao "
                  "arrematante quando a arrematação é desfeita.",
    "cpc-891": "O limite de 50% não é absoluto: há decisões que aceitam lance menor pelas peculiaridades do caso e "
               "outras que reconhecem preço vil acima de 50% quando o laudo está defasado.",
    "cpc-908-par1": "Discute-se se a sub-rogação no preço vale para dívida de condomínio quando o edital a atribui ao "
                    "arrematante ou quando ele sabia da dívida.",
    "cpc-675": "O STJ admite, por exceção, contar os 5 dias da turbação ou do esbulho quando o terceiro não sabia da "
               "execução: possuidores e compradores sem registro podem embargar depois da carta.",
    "lei9514-27-par2": "Discute-se como o piso da dívida convive com a vedação de preço vil (metade da avaliação) no "
                       "segundo leilão.",
    "lei9514-27-par2a": "A lei fala em comunicação por correspondência, mas o STJ segue exigindo ciência efetiva do "
                        "devedor em vários julgados.",
    "stj-leilao-intimacao-pessoal": "Há divergência entre a 3ª e a 4ª Turmas sobre execuções anteriores à Lei "
                                    "13.465/2017 e sobre o que basta como prova de ciência do devedor.",
    "stj-resp-2096465": "É precedente de Turma, criticado em doutrina porque a lei fixa a dívida como referência do "
                        "segundo leilão.",
    "stj-resp-2167979": "Falta confirmar, no site do STJ, se há tema repetitivo sobre o que o edital do leilão "
                        "extrajudicial precisa informar (afetação noticiada em 2024).",
    "lrp-176-par13-confrontantes": "Discute-se o alcance da dispensa de anuência dos confrontantes: parte da doutrina "
                                   "e decisões de corregedorias a limitam aos casos dos §§ 3º e 4º e mantêm a anuência "
                                   "na retificação de área.",
    "lrp-225-par3-autos-judiciais": "Na prática, muitas execuções penhoram e vendem o imóvel com a descrição da "
                                    "matrícula, sem memorial georreferenciado. Falta confirmar, no texto "
                                    "oficial, se o Decreto 12.689/2025 alterou a regra para ações posteriores a 2005.",
    "dec12689-2025-prazo-unico-2029": "Discute-se se o decreto adiou só a certificação no INCRA ou toda a exigência de "
                                      "descrição georreferenciada; há liminar que suspende parte dele.",
    "jfma-acao-popular-liminar-2026": "Decisão provisória, sujeita a recurso; as fontes divergem sobre o limite de "
                                      "área (100 ou 101 hectares) e sobre o alcance nacional.",
    "csm-sp-geo-tempus-regit-actum": "A decisão trata de títulos apresentados antes do decreto. Falta confirmar, no site "
                                     "do TJSP, se há acórdão sobre título apresentado depois de 21/10/2025.",
    "cc-447": "Discute-se contra quem a garantia pode ser exercida na arrematação judicial (exequente ou executado) e "
              "com que extensão.",
    "et-92-par5": "Discute-se se a regra vale para a arrematação judicial.",
}


def partes(texto) -> list[dict]:
    """Texto da regra em partes: ``[{"texto", "modalidades"}]``, com ``None`` no que vale para toda venda.

    Entra o texto único ou a lista em que cada item é uma frase geral ou ``(frase, modalidades)``."""
    itens = [texto] if isinstance(texto, str) else texto
    return [{"texto": i, "modalidades": None} if isinstance(i, str) else {"texto": i[0], "modalidades": list(i[1])}
            for i in itens]


def texto_inteiro(texto) -> str:
    return " ".join(p["texto"] for p in partes(texto))


def rotulos(*rids: str) -> str:
    """Dispositivos no rótulo exato das referências, só das já conferidas (campo ``base`` da regra)."""
    assert all(REFS[rid]["verificado"] for rid in rids), rids
    return "; ".join(REFS[rid]["ref"] for rid in rids)


def regra(id_, grupo, gravidade, titulo, resumo, em_resumo, por_que, o_que_fazer, refs, sinal=None, confirmar=(),
          controversia=None, modalidades=None, ramos=None, notas_ramo=None, base=None):
    """``controversia`` (uma linha dizendo O QUE é controvertido) é o que marca a regra como controvertida.

    ``resumo``, ``em_resumo``, ``por_que`` e ``o_que_fazer`` são texto único ou lista de partes (ver ``partes``).
    As partes saem em ``por_que_partes`` nas regras com mais de uma modalidade e, em ``o_que_e_partes`` (do
    ``resumo``), ``em_resumo_partes`` e ``o_que_fazer_partes``, só quando alguma frase é própria de um tipo de venda."""
    r = {"id": id_, "grupo": grupo, "sinal": sinal, "gravidade": gravidade, "titulo": titulo,
         "resumo": texto_inteiro(resumo), "em_resumo": texto_inteiro(em_resumo), "por_que_importa": texto_inteiro(por_que), "o_que_fazer": texto_inteiro(o_que_fazer),
         "refs": list(refs),
         "confirmar": list(confirmar), "controvertido": controversia is not None, "controversia": controversia,
         "modalidades": modalidades or TODAS}
    if len(r["modalidades"]) > 1:
        r["por_que_partes"] = partes(por_que)
    for campo, texto in (("o_que_e_partes", resumo), ("em_resumo_partes", em_resumo), ("o_que_fazer_partes", o_que_fazer)):
        if any(p["modalidades"] for p in partes(texto)):
            r[campo] = partes(texto)
    if ramos:
        r["ramos"] = list(ramos)
    if notas_ramo:
        r["notas_ramo"] = dict(notas_ramo)
    if base:
        r["base"] = base
    return r


# Pendências em linguagem de quem lê: o que falta e onde confirmar, uma frase curta e impessoal por item. Como a pesquisa
# chegou a cada coisa fica nas fichas e no campo "obs" das referências, que não vão para a tela.
SEM_NUMERO = "Número do julgado não localizado: confirme no site do tribunal antes de usar"
SEM_INTEIRO_TEOR = "Inteiro teor não conferido: confirme no site do tribunal antes de usar"

REGRAS = [
    regra("fracao_ideal", "titulo", "critico",
          "Há indicação de venda de fração ideal (parte do imóvel)",
          "Há indicação de que vai a leilão uma cota (por exemplo, 50%) de um imóvel em condomínio com outras pessoas, "
          "sem área demarcada.",
          "Se a venda for mesmo de fração ideal, você compra uma parte do imóvel e vira sócio de quem tem o "
          "resto, sem área demarcada. Para uma casa de campo, em geral não serve: só siga se houver um plano "
          "claro para comprar as outras partes ou dividir a terra.",
          ["Quem arremata fração ideal torna-se condômino de terceiros: não recebe área certa, não tem matrícula "
           "própria e depende de acordo, de ação de divisão ou de extinção de condomínio para usar ou vender. Em imóvel "
           "rural, a divisão só é possível se cada parte respeitar a fração mínima de parcelamento do município.",
           ("No leilão judicial, quando o bem é indivisível e a penhora alcança só a cota do executado, o CPC manda "
            "alienar o todo e reservar ao coproprietário a parte dele no preço: confira no edital qual é o caso.",
            SO_NO_JUDICIAL)],
          "Confirmar no edital e na matrícula qual percentual é alienado e quem são os demais condôminos. Verificar se "
          "o imóvel comporta divisão acima da fração mínima de parcelamento. Lembrar que os condôminos têm preferência "
          "na arrematação em igualdade de condições. Para casa de campo, só avançar com plano claro de saída (compra "
          "das demais cotas ou divisão).",
          ["cpc-843", "cpc-889", "cpc-894", "cc-504", "cc-1322", "cc-1314-1320", "lei5868-8-caput-fmp",
           "et-65-indivisibilidade"], sinal="fracao_ideal"),
    regra("direitos_possessorios", "titulo", "critico",
          "Há indicação de venda de direitos possessórios (posse, sem propriedade registrada)",
          "Há indicação de que a venda é da posse ou de direitos sobre o imóvel, não da propriedade registrada. Nesse "
          "caso não há registro de propriedade em nome de quem compra.",
          "Se a venda for só da posse, você não compra a propriedade: o imóvel não passa para o seu nome no "
          "cartório e o dono registrado pode reclamar a área. Só vale a pena pesquisando muito e contando com um "
          "processo longo de regularização.",
          # redação sem termos próprios do leilão judicial: a regra vale para todo tipo de venda
          "Quem adquire direitos possessórios recebe a posse que o antigo possuidor tinha, com os mesmos vícios, e "
          "fica exposto a reivindicação do proprietário registral e a disputas com outros ocupantes. O título da "
          "aquisição (carta de arrematação ou contrato) não ingressa na matrícula como título de propriedade, o "
          "imóvel não serve de garantia para financiamento e a regularização depende, em regra, de usucapião, na "
          "qual a posse anterior pode ser somada se contínua e pacífica.",
          "Identificar se existe matrícula ou transcrição e quem é o titular. Levantar origem, tempo e natureza da "
          "posse (contratos, ITR, CCIR, CAR, contas, testemunhas) e ações possessórias ou reivindicatórias em curso. "
          "Visitar o imóvel e ouvir os vizinhos. Estimar custo e prazo da usucapião, que em imóvel rural exige memorial "
          "georreferenciado.",
          ["cc-1207", "cc-1243", "lrp-195", "stj-resp-1123850-usucapiao-geo"], sinal="direitos_possessorios",
          confirmar=["Se há matrícula ou transcrição da área e quem é o titular registral."]),
    regra("nua_propriedade", "titulo", "critico",
          "Há indicação de nua-propriedade (usufruto de terceiro)",
          "Há indicação de que se vende a propriedade sem o direito de usar: o usufrutuário continua com a posse, o "
          "uso e os frutos enquanto durar o usufruto.",
          "Se houver usufruto, você vira dono no papel, mas outra pessoa continua com o direito de usar o imóvel, "
          "às vezes pelo resto da vida. Para uso próprio agora, não serve.",
          # redação sem termos próprios do leilão judicial: a regra vale para todo tipo de venda
          "O usufruto registrado não desaparece com a aquisição da nua-propriedade. O adquirente só poderá ocupar o "
          "imóvel quando o usufruto terminar, o que pode levar muitos anos quando é vitalício.",
          ["Ler na matrícula o registro do usufruto (quem é o usufrutuário, se é vitalício, se há mais de um).",
           ("No leilão judicial, conferir se o usufrutuário foi intimado.", SO_NO_JUDICIAL),
           "Não serve para uso imediato."],
          ["cc-usufruto", "cpc-804", "cpc-889"], sinal="nua_propriedade"),
    regra("sem_matricula", "titulo", "atencao",
          "Não há indicação da matrícula do imóvel",
          "Não foi encontrado o número da matrícula nem o cartório. Sem isso não é possível conferir dono, área e ônus.",
          "Sem o número da matrícula não dá para saber quem é o dono, qual é a área e que dívidas pesam sobre o "
          "imóvel. Pesquise mais: procure o número no edital ou no laudo antes de qualquer decisão.",
          ["A matrícula define o que se compra: titular, descrição, área e gravames.",
           ("No leilão judicial, o edital deve trazer a remissão à matrícula e aos registros.", SO_NO_JUDICIAL),
           "A falta do dado pode ser simples omissão, mas também pode indicar imóvel sem registro (posse) ou "
           "transcrição antiga."],
          "Localizar a matrícula no edital ou no laudo de avaliação. Pedir certidão atualizada de inteiro teor, com "
          "ônus e ações, ao Registro de Imóveis da comarca. Enquanto a matrícula não for identificada, tratar o caso "
          "como direitos possessórios.",
          ["cpc-886", "lrp-176-par1-II-3a", "lrp-195"], sinal="sem_matricula"),
    regra("maior_area", "titulo", "atencao",
          "Há indicação de que o lote é parte de uma área maior",
          "Há indicação de que a área à venda está dentro de uma matrícula maior e ainda não foi desmembrada. Sem "
          "desmembramento, não há matrícula própria para o que se compra.",
          "O que está à venda pode ser um pedaço de um terreno maior, sem documento próprio. Antes de dar lance, "
          "descubra no cartório se dá para separar esse pedaço; se não der, você pode ficar sócio da área inteira ou "
          "sem registro em seu nome.",
          ["Quando o que se vende é um pedaço de uma gleba maior, o registro em nome do comprador depende de abrir "
           "matrícula própria para esse pedaço. Imóvel rural não pode ser desmembrado em área inferior à fração "
           "mínima de parcelamento do município (Lei 5.868/1972, art. 8º), e o desmembramento pede a descrição "
           "georreferenciada da parcela (Lei 6.015/1973, art. 176, §§ 3º e 4º), exigência cujo prazo foi adiado e "
           "está em discussão (veja o ponto sobre georreferenciamento e pergunte ao cartório o que vale hoje). Se "
           "o desmembramento não for possível, o comprador pode acabar como dono de uma fração ideal da matrícula "
           "inteira, em condomínio com os demais, ou só com a posse da área.",
           ("No leilão judicial, o CPC prevê a venda de parte do imóvel que admite cômoda divisão (art. 894): confira "
            "no edital e nos autos se foi esse o caso e quem arca com o desmembramento.", SO_NO_JUDICIAL)],
          "Ler na matrícula e no edital a descrição da área vendida e da área total. Perguntar ao Registro de Imóveis "
          "se o desmembramento é possível e o que será exigido. Conferir a fração mínima de parcelamento do município "
          "na consulta de índices básicos do INCRA. Orçar o levantamento topográfico. Se o desmembramento não for "
          "viável, tratar o caso como fração ideal.",
          ["lei5868-8-caput-fmp", "lei5868-8-par3-nulidade", "lei5868-8-par4-excecoes", "lrp-176-par3-memorial-georreferenciado",
           "lrp-176-par4-transferencia", "lrp-176-par1-II-3a", "lrp-225-par3-autos-judiciais", "cpc-894", "cpc-886",
           "incra-ie-5-2022", "dec12689-2025-prazo-unico-2029"], sinal="maior_area",
          confirmar=["Fração mínima de parcelamento do município na consulta de índices básicos do INCRA.",
                     "Com o Registro de Imóveis da comarca, se a área vendida pode ganhar matrícula própria e o que "
                     "será exigido para isso.",
                     "No leilão judicial, se o edital ou o juízo tratam do desmembramento e de quem paga por ele."]),
    regra("condominio_rural", "titulo", "atencao",
          "Há indicação de chácara em condomínio ou loteamento em zona rural",
          "Há indicação de lote de chácaras em área rural. Esses lotes costumam ser frações ideais de uma gleba maior, "
          "sem matrícula própria, ou parcelamento não aprovado.",
          "Chácara em loteamento rural muitas vezes não tem documento próprio: você pode acabar dono de um pedaço de "
          "um terreno coletivo, sem conseguir registrar o lote em seu nome. Pesquise na prefeitura e no cartório antes "
          "de dar lance.",
          "O parcelamento do solo para fins urbanos, como chácaras de lazer, só é admitido em zona urbana, de expansão "
          "urbana ou de urbanização específica definida pelo município, e o imóvel rural não pode ser dividido abaixo "
          "da fração mínima de parcelamento. Empreendimentos de chácaras em zona rural são frequentemente vendidos como "
          "fração ideal de uma única matrícula: o comprador não obtém matrícula individual, pode haver autuação e a "
          "regularização é incerta. Também é comum haver taxa de associação.",
          "Ver na matrícula se o lote tem matrícula própria ou se é fração de gleba. Consultar a prefeitura sobre o "
          "zoneamento e a aprovação do loteamento. Verificar se o imóvel paga ITR ou IPTU. Pesquisar ação civil pública "
          "ou inquérito sobre o empreendimento. Levantar taxas e débitos da associação.",
          ["lei6766-3-53", "lei5868-8-caput-fmp", "lei5868-8-par3-nulidade", "et-65-indivisibilidade",
           "incra-ie-5-2022"], sinal="condominio_rural",
          confirmar=["Zoneamento municipal da área e aprovação do loteamento na prefeitura e no Registro de Imóveis."]),
    regra("area_abaixo_fmp", "rural", "atencao",
          "Há indicação de área abaixo da fração mínima de parcelamento",
          "Há indicação de área menor que a fração mínima de parcelamento usual em São Paulo (em geral 2 hectares; a "
          "do município precisa ser confirmada).",
          "O terreno parece menor que o mínimo permitido para dividir terra rural. Se ele já tem matrícula própria, é "
          "só um ponto de atenção; se é pedaço de área maior, o registro em seu nome pode ser recusado, então pesquise "
          "antes.",
          "Imóvel rural não pode ser desmembrado em área inferior à fração mínima de parcelamento (FMP) do município. "
          "Se a área à venda já tem matrícula própria aberta regularmente, o tamanho não impede a compra, mas pode "
          "indicar parcelamento antigo, imóvel já inserido em perímetro urbano ou venda de parte de uma gleba maior. "
          "Se o que se vende é parte ainda não desmembrada, a carta de arrematação ou a escritura pode não ser "
          "registrada.",
          "Conferir a FMP do município na consulta de índices básicos do INCRA. Ver se há matrícula própria com a área "
          "anunciada. Confirmar se o imóvel é rural (ITR e CCIR) ou urbano (IPTU). Se for parte de área maior, tratar "
          "como fração ideal.",
          ["lei5868-8-caput-fmp", "et-65-indivisibilidade", "lei5868-8-par3-nulidade", "lei5868-8-par4-excecoes",
           "incra-ie-5-2022"], sinal="area_abaixo_fmp",
          confirmar=["Fração mínima de parcelamento do município na consulta de índices básicos do INCRA."]),
    regra("sem_georreferenciamento", "rural", "atencao",
          "Não há indicação de georreferenciamento do imóvel",
          "Não há indicação de que o imóvel esteja georreferenciado e certificado no INCRA, o que pode ser exigido para "
          "registrar a compra.",
          "O cartório pode exigir uma medição oficial do terreno (georreferenciamento) para passar o imóvel para o seu "
          "nome, e a regra está em discussão. Não é motivo para desistir: pergunte ao cartório e reserve dinheiro e "
          "tempo para a medição.",
          "A Lei de Registros Públicos exige a descrição georreferenciada do imóvel rural em qualquer transferência, nos "
          "prazos fixados por decreto. O Decreto 12.689/2025 adiou a exigência para 21/10/2029, mas a leitura é "
          "controvertida: há liminar da Justiça Federal que suspendeu parte do decreto, e o Conselho Superior da "
          "Magistratura de São Paulo manteve a exigência para títulos prenotados antes dele. Na prática, o registrador "
          "pode exigir o memorial georreferenciado, e o custo e o prazo do levantamento ficam com o comprador.",
          "Ver na matrícula se há averbação de georreferenciamento e certificação. Consultar a parcela no SIGEF. "
          "Perguntar ao Registro de Imóveis competente qual é a exigência atual para o título (carta de arrematação ou "
          "escritura). Orçar o levantamento topográfico e incluir no custo total.",
          ["lrp-176-par4-transferencia", "lrp-176-par3-memorial-georreferenciado", "lrp-176-par5-certificacao-incra",
           "dec12689-2025-prazo-unico-2029", "dec4449-10-calendario-anterior", "lrp-225-par3-autos-judiciais",
           "lrp-176-par13-confrontantes", "cnj-prov-195-2025", "jfma-acao-popular-liminar-2026",
           "csm-sp-geo-tempus-regit-actum", "stj-resp-1646179-possessoria-geo"], sinal="sem_georreferenciamento",
          confirmar=["Se a carta de arrematação pode ser registrada sem o georreferenciamento. O Conselho Superior da "
                     "Magistratura de São Paulo admitiu o registro da arrematação de fração ideal sem ele, exigível "
                     "quando houver alienação voluntária ou desmembramento da área (Apelação Cível 1001285-94.2019.8.26.0438, comarca "
                     "de Penápolis, julgada em 25/08/2022). Conferido só em reproduções: confirme no site do TJSP e com o "
                     "Registro de Imóveis da comarca.",
                     "Há notícia de decisões do mesmo Conselho que mantiveram a exigência para carta de adjudicação e "
                     "formal de partilha. Inteiro teor não conferido: confirme no site do TJSP antes de usar.",
                     "Situação atual da liminar na Ação Popular 1086967-47.2025.4.01.3700 (SJMA) e de eventual recurso "
                     "no TRF-1."],
          controversia="Discute-se se o Decreto 12.689/2025 adiou para 2029 toda a exigência de georreferenciamento ou "
                       "só a certificação no INCRA; há liminar que suspende parte do decreto, e as decisões "
                       "noticiadas sobre a exigência de georreferenciamento para registrar títulos judiciais (carta de "
                       "arrematação, carta de adjudicação, formal de partilha) não são uniformes."),
    regra("ccir_itr", "rural", "atencao",
          "CCIR e ITR em dia",
          "Sem CCIR e sem prova de quitação do ITR dos últimos cinco exercícios, o imóvel rural não pode ser vendido, "
          "desmembrado ou hipotecado, e o registro de atos fica travado.",
          "Imóvel rural precisa de cadastro no INCRA e imposto rural em dia para ser registrado e, depois, vendido. "
          "Confira os dois documentos e reserve dinheiro para regularizar o que faltar.",
          ["A lei condiciona a transmissão e o registro de imóvel rural à apresentação do CCIR e à comprovação do ITR "
           "dos cinco últimos exercícios. O adquirente responde pelo ITR como sucessor.",
           ("No leilão judicial (hasta pública), porém, a sub-rogação dos impostos sobre a propriedade ocorre sobre o "
            "preço.", SO_NO_JUDICIAL),
           "Para registrar o título e, depois, vender ou dar em garantia, o cadastro precisa estar regular."],
          "Com o código do imóvel no INCRA, emitir o CCIR e ver se há taxas em aberto. Com o CIB (antigo NIRF), emitir "
          "a certidão de débitos de imóvel rural na Receita Federal. Se o anúncio não traz os códigos, buscá-los na "
          "matrícula, no laudo ou no edital.",
          ["lei4947-22-par1-ccir", "lei4947-22-par3-itr", "lei9393-21-itr-cinco-exercicios", "lei9393-5-sucessor",
           "lei9393-4-contribuinte", "ctn-130", "lrp-176-par1-II-3a"]),
    regra("passivo_ambiental", "rural", "atencao",
          "Há indicação de pendência ambiental",
          "Há indicação de embargo, autuação, área degradada ou outra pendência ambiental. A obrigação de recuperar "
          "passa para quem compra.",
          "A obrigação de recuperar a área passa para quem compra, mesmo que o dano seja antigo, e um embargo "
          "pode continuar limitando o uso; a multa, em regra, é de quem cometeu a infração. Pesquise a situação "
          "ambiental antes do lance, porque o custo pode ser alto e limitar onde construir.",
          "As obrigações ambientais têm natureza real e acompanham o imóvel: o novo proprietário pode ser cobrado pela "
          "recomposição de reserva legal e de áreas de preservação permanente e pela reparação de dano causado por "
          "donos anteriores. Embargo ambiental restringe o uso da área embargada. Reserva legal e áreas de preservação "
          "permanente (margens de rios, nascentes, encostas íngremes) também limitam onde se pode construir.",
          "Consultar o CAR do imóvel (situação, reserva legal declarada, sobreposições). Pesquisar embargos do Ibama e "
          "autuações da CETESB e da Polícia Ambiental. Verificar termos de compromisso e ações civis públicas sobre a "
          "área. Na visita, observar cursos d'água, nascentes, declividade e vegetação nativa antes de planejar a casa.",
          ["cflorestal-2-par2", "stj-sumula-623", "stj-tema-1204", "cflorestal-12", "cflorestal-4", "lei12651-29",
           "lei12651-51", "caixa-responsabilidade-ambiental"], sinal="passivo_ambiental",
          confirmar=["Percentual de reserva legal e faixas de APP aplicáveis ao imóvel, conforme a redação "
                     "vigente dos arts. 4º e 12 da Lei 12.651/2012.",
                     "Se a multa ambiental depende de conduta de quem foi autuado. Segundo notícia do STJ, sim: a "
                     "responsabilidade administrativa é subjetiva, ao contrário da obrigação de reparar o dano (1ª Seção, EREsp "
                     "1.318.051/RJ, Rel. Min. Mauro Campbell Marques, julgado em 08/05/2019). "
                     f"{SEM_INTEIRO_TEOR} (notícia: "
                     "https://www.stj.jus.br/sites/portalp/Paginas/Comunicacao/Noticias/2019/Primeira-Secao-consolida-entendimento-de-que-responsabilidade-administrativa-ambiental-e-subjetiva.aspx).",
                     "Multa ambiental: segundo notícia do STJ, ela não se transmite com o imóvel, em caso de herdeiro (1ª "
                     f"Turma, REsp 1.823.083/AL, julgado em 11/06/2024). {SEM_INTEIRO_TEOR}, inclusive se o "
                     "entendimento alcança quem compra."]),
    regra("debitos_arrematante", "onus", "atencao",
          "Há indicação de dívidas por conta de quem compra",
          "Há indicação de que débitos do imóvel (impostos, taxas, condomínio ou outros) ficam por conta de quem "
          "arrematar ou comprar.",
          "Além do lance, você pode ter de pagar dívidas antigas do imóvel. Peça o valor atualizado e some ao custo; "
          "em leilão judicial, a cobrança de impostos antigos de quem arremata pode ser contestada.",
          [("No leilão judicial, os impostos sobre a propriedade (ITR ou IPTU) anteriores à arrematação se sub-rogam no "
            "preço, e o STJ fixou, no Tema Repetitivo 1.134, que é inválida a cláusula de edital que transfere esses "
            "débitos tributários ao arrematante. Ainda no leilão judicial, para dívidas não tributárias (condomínio, "
            "associação), a discussão é outra e a previsão do edital pesa.", SO_NO_JUDICIAL),
           ("No leilão extrajudicial e nas vendas diretas de bancos não há hasta pública: vale o que o edital e o "
            "contrato estabelecem, e é comum o comprador assumir os débitos.", FORA_DO_JUDICIAL)],
          ["Ler a cláusula de débitos do edital e pedir ao leiloeiro o valor atualizado das dívidas.",
           ("Em leilão judicial, conferir nos autos se a Fazenda habilitou crédito.", SO_NO_JUDICIAL),
           "Emitir a certidão de débitos do imóvel rural (ITR) e consultar a prefeitura. Somar ao custo total o que "
           "for de responsabilidade do comprador."],
          ["ctn-130", "stj-tema-1134", "cpc-908-par1", "lei9393-5-sucessor", "caixa-debitos-leilao",
           "caixa-debitos-venda-online-licitacao"], sinal="debitos_arrematante",
          confirmar=["Tema Repetitivo 1.134 do STJ (sessão de 09/10/2024): modulação dos efeitos e data de publicação da "
                     "ata, a partir da qual a tese se aplica aos editais. Acórdão não conferido: confirme no site do "
                     "tribunal.",
                     "Quem responde por débitos de condomínio e de associação quando o edital os atribui ao arrematante: "
                     "confirme no edital e nos precedentes atuais do tribunal."],
          controversia="Para impostos, o STJ definiu que o edital do leilão judicial não pode passar a dívida ao "
                       "arrematante (Tema 1.134) e limitou os efeitos no tempo: a tese vale para editais "
                       "divulgados depois da publicação da ata do julgamento de 09/10/2024, ressalvados os "
                       "processos e pedidos então pendentes. Para condomínio e associação, a questão segue "
                       "discutida."),
    regra("indisponibilidade", "onus", "atencao",
          "Há indicação de indisponibilidade de bens",
          "Há indicação de ordem de indisponibilidade sobre o imóvel ou sobre os bens do dono. Enquanto ela estiver "
          "averbada na matrícula, o registro em nome de quem compra pode sofrer exigência do cartório.",
          "Pode haver uma ordem que bloqueia os bens do dono e aparece na matrícula. O risco é o cartório demorar a "
          "passar o imóvel para o seu nome: pesquise de onde veio a ordem e quem pede o cancelamento antes de dar lance.",
          ["A indisponibilidade é uma ordem, em geral judicial, que bloqueia os bens de uma pessoa e é averbada na "
           "matrícula (Lei 6.015/1973, art. 247).",
           "Ela costuma vir de outro processo, às vezes de outro ramo da Justiça, como a execução fiscal em que o devedor "
           "citado não paga nem apresenta bens e não se encontram bens penhoráveis (CTN, art. 185-A).",
           "Enquanto ela estiver averbada, o cartório pode fazer exigências para registrar a compra.",
           ("No leilão judicial, o cancelamento depende de decisão da autoridade que a decretou ou do que o juízo da "
            "execução decidir sobre ela.", SO_NO_JUDICIAL),
           ("O edital do leilão judicial deve mencionar os ônus do bem: se houver ônus real ou gravame não mencionado, "
            "quem arrematou pode desistir, com devolução do depósito, se o provar nos 10 dias seguintes (CPC, arts. 886 "
            "e 903, § 5º).", SO_NO_JUDICIAL),
           ("No leilão extrajudicial e na venda direta, o cancelamento depende de decisão da autoridade que a "
            "decretou.", FORA_DO_JUDICIAL)],
          ["Pedir a certidão de matrícula atualizada e ler a averbação: quem decretou, em que processo e contra quem.",
           ("No leilão judicial, ver se a ordem veio do mesmo processo ou de outro e se o edital a menciona.",
            SO_NO_JUDICIAL),
           ("Pedir ao juízo da execução, com a carta de arrematação, decisão expressa que cite uma a uma as "
            "indisponibilidades e as penhoras de outros processos: o cartório pode não estender a ordem de umas às "
            "outras.", SO_NO_JUDICIAL),
           ("No leilão extrajudicial e na venda direta, perguntar ao vendedor quem providencia o cancelamento e em que "
            "prazo.", FORA_DO_JUDICIAL),
           "Consultar antes o Registro de Imóveis sobre o que será exigido."],
          ["lrp-247", "ctn-185a", "cnj-cnn-320g-indisponibilidade", "cpc-886", "cpc-903-par5"], sinal="indisponibilidade",
          confirmar=["Não conferido no texto oficial: Código Nacional de Normas do CNJ, art. 320-G (Provimento 188/2024), "
                     "sobre a ordem judicial expressa que cancela, na arrematação, as constrições vindas de outros "
                     "processos, com emolumentos por conta do interessado. Confirme a numeração e a redação vigentes.",
                     "Mudanças posteriores nos arts. 320-A a 320-N do mesmo Código, inclusive pelo Provimento CNJ "
                     "217/2026: confirme a versão compilada no site do CNJ.",
                     "A indisponibilidade não impediria a adjudicação do bem em outra execução (STJ, 3ª Turma, REsp "
                     "1.493.067/RJ, Rel. Min. Nancy Andrighi, julgado em 21/03/2017, DJe 24/03/2017). "
                     f"{SEM_INTEIRO_TEOR}, inclusive se o entendimento alcança a arrematação.",
                     "Exigência atual do Registro de Imóveis da comarca para registrar carta de arrematação ou "
                     "escritura de imóvel com indisponibilidade averbada."]),
    regra("penhoras_multiplas", "onus", "atencao",
          "Há indicação de outras penhoras, hipoteca ou outros credores",
          "Há indicação de outros credores com garantia ou penhora sobre o mesmo imóvel, além do que move a venda.",
          "Parece haver outros credores com direitos sobre o mesmo imóvel. Em leilão judicial isso em geral se "
          "resolve com o dinheiro do lance, mas limpar a matrícula pode exigir pedidos a outros juízes e atrasar "
          "o registro: pesquise a matrícula e reserve tempo.",
          [("No leilão judicial, os créditos que recaem sobre o bem se sub-rogam no preço, mas a alienação é ineficaz em "
            "relação ao credor com garantia real ou com penhora anterior averbada que não tenha sido intimado.",
            SO_NO_JUDICIAL),
           # Código Civil, art. 1.501: trata da arrematação ou adjudicação em execução, por isso só no judicial.
           ("A hipoteca registrada não se extingue pela arrematação se o credor hipotecário não foi notificado.",
            SO_NO_JUDICIAL),
           ("Na prática, ainda no leilão judicial, o cancelamento de cada gravame depende de ordem judicial e pode "
            "exigir pedidos a outros juízos, o que atrasa o registro e a revenda.", SO_NO_JUDICIAL)],
          ["Listar pela matrícula atualizada todos os registros e averbações de ônus.",
           ("Em leilão judicial, conferir nos autos a intimação de cada credor e pedir ao juízo, com a carta, a ordem "
            "de cancelamento dos gravames.", SO_NO_JUDICIAL),
           "Verificar penhoras de execuções fiscais e trabalhistas."],
          ["cpc-889", "cpc-804", "cpc-908-par1", "cc-1499-1501", "cpc-903-par1"], sinal="penhoras_multiplas"),
    regra("recurso_pendente", "processo", "atencao",
          "Há indicação de recurso ou ação pendente",
          "Há indicação de recurso, embargos ou outra ação que pode afetar a arrematação.",
          "Parece haver recurso ou ação em andamento sobre o leilão ou o imóvel. A compra pode demorar a se "
          "firmar e, em alguns casos, ser desfeita: leia o processo antes de dar lance.",
          "Assinado o auto, a arrematação é perfeita, acabada e irretratável, ainda que os embargos do executado venham a "
          "ser julgados procedentes. Mesmo assim, ela pode ser invalidada por preço vil ou outro vício, declarada "
          "ineficaz por falta de intimação de credor com garantia, ou resolvida por falta de pagamento. O executado pode "
          "remir a execução até a assinatura do auto, e terceiros podem opor embargos até cinco dias depois da "
          "arrematação, antes da assinatura da carta. Litígio pendente significa prazo maior até a posse e o registro.",
          "Ler no edital a menção a recurso ou processo pendente. Consultar os autos e o tribunal (recursos contra a "
          "penhora, a avaliação ou o leilão) e verificar se há efeito suspensivo. Lembrar que o arrematante pode "
          "desistir, com devolução do depósito, nas hipóteses do art. 903, § 5º, do CPC.",
          ["cpc-886", "cpc-903-caput", "cpc-903-par1", "cpc-903-par2-3", "cpc-903-par4", "cpc-903-par5", "cpc-675",
           "cpc-826", "cpc-902", "stj-remicao-ate-auto", "clt-897-a", "clt-769", "clt-889",
           ("cpc-15", {"ramos": ["trabalho"]}), "lef-1"],
          sinal="recurso_pendente", modalidades=["judicial"],
          notas_ramo={
              "trabalho": 'Na Justiça do Trabalho, o recurso próprio da execução é o agravo de petição, em 8 dias '
                          '(CLT, art. 897, alínea "a"). Procure o recurso no Tribunal Regional do Trabalho indicado '
                          "no edital (2ª ou 15ª Região, em São Paulo), e não no TJSP. As regras do CPC "
                          "sobre o auto de arrematação e os embargos de terceiro entram de forma subsidiária, no que a "
                          "CLT não dispõe (CLT, arts. 769 e 889; CPC, art. 15): confirme no processo qual regra o "
                          "juízo adotou.",
              "federal": "Na Justiça Federal de São Paulo, os recursos sobem ao Tribunal Regional Federal da 3ª "
                         "Região: consulte o processo lá, e não no TJSP. Se o processo for execução fiscal (cobrança "
                         "de dívida ativa), vale a Lei 6.830/1980 e, de forma subsidiária, o CPC (art. 1º da lei).",
          }),
    regra("preco_vil_risco", "processo", "atencao",
          "Há indicação de lance mínimo muito abaixo da avaliação",
          "Há indicação de lance mínimo igual ou inferior à metade da avaliação, ou de avaliação antiga. Há risco de "
          "discussão sobre preço vil.",
          "Pode ser oportunidade, mas no leilão judicial o devedor pode pedir a anulação da compra se o preço for vil, "
          "isto é, baixo demais: menor que o mínimo fixado pelo juiz ou, se ele não fixou, menor que metade da "
          "avaliação. Confira no edital qual é o preço mínimo.",
          [("No leilão judicial, o CPC não admite lance por preço vil: abaixo do mínimo fixado pelo juiz e constante do "
            "edital ou, na falta dele, abaixo de 50% da avaliação. A arrematação judicial por preço vil pode ser "
            "invalidada, e avaliação defasada aumenta o risco, porque o executado pode alegar que o valor real é "
            "maior.", SO_NO_JUDICIAL),
           ("No leilão extrajudicial, a 3ª Turma do STJ já aplicou o piso de 50% ao segundo leilão da Lei 9.514/1997, "
            "ponto que segue controvertido.", SO_NO_EXTRAJUDICIAL)],
          ["Conferir a data do laudo de avaliação e se houve atualização. Verificar o percentual mínimo fixado no "
           "edital para a segunda praça.",
           ("No leilão judicial, havendo coproprietário ou cônjuge alheio à execução, observar o art. 843, § 2º, do "
            "CPC.", SO_NO_JUDICIAL),
           "Desconto grande é oportunidade, mas pede leitura cuidadosa dos autos."],
          [("cpc-891", {"modalidades": ["judicial", "extrajudicial"]}), "cpc-903-par1", "cpc-843", "cpc-896",
           "lei9514-27-par2", "stj-resp-2096465", "stj-resp-2167979", "clt-888", "stj-sumula-128", "lef-1", "lei8212-98"],
          sinal="preco_vil_risco",
          controversia="O piso de 50% da avaliação não é absoluto no leilão judicial. No segundo leilão "
                       "extrajudicial, a lei passou em 2023 a prever lance de pelo menos metade da avaliação "
                       "quando nenhum lance cobre a dívida (Lei 9.514/1997, art. 27, § 2º); para os leilões "
                       "anteriores, a aplicação do piso vem de precedente de Turma do STJ, criticado em doutrina.",
          notas_ramo={"trabalho": "Na Justiça do Trabalho, a CLT manda vender pelo maior lance e não fixa "
                                  "percentual mínimo (art. 888, § 1º). Se o piso de 50% do CPC vale depende do "
                                  "juízo e do edital: confira o lance mínimo fixado para a segunda praça.",
                      "federal": "Se o processo for execução fiscal (cobrança de dívida ativa), o STJ definiu que "
                                 "há segundo leilão quando no primeiro não houver lance superior à avaliação "
                                 "(Súmula 128). O lance mínimo do segundo leilão é o do edital; o CPC se aplica "
                                 "de forma subsidiária (Lei 6.830/1980, art. 1º). Nas execuções fiscais da União, "
                                 "a lei manda vender, no segundo leilão, por qualquer valor, exceto o vil (Lei "
                                 "8.212/1991, art. 98, II e § 11, a conferir no texto oficial)."}),
    regra("ocupado", "posse", "atencao",
          "Há indicação de imóvel ocupado",
          ["Há indicação de ocupante no imóvel.",
           ("No leilão judicial, a ordem de entrega da posse sai com a carta de arrematação, e a desocupação pode levar "
            "meses.", SO_NO_JUDICIAL),
           ("No leilão extrajudicial e na venda direta, a desocupação fica por conta de quem compra e pode levar meses.",
            FORA_DO_JUDICIAL)],
          ["Parece haver gente no imóvel, e a saída pode levar meses e ter custo: descubra quem ocupa e por quê.",
           ("No leilão judicial, o juiz pode mandar entregar a posse a quem arrematou.", SO_NO_JUDICIAL),
           ("No leilão extrajudicial e na venda direta, a desocupação costuma ficar por conta de quem compra.",
            FORA_DO_JUDICIAL)],
          [("No leilão judicial, a carta de arrematação é expedida com o mandado de imissão na posse; se o ocupante for "
            "terceiro com título próprio (arrendatário, parceiro, comodatário, posseiro antigo), pode haver embargos "
            "de terceiro ou necessidade de ação própria.", SO_NO_JUDICIAL),
           ("No leilão extrajudicial, o adquirente tem direito à reintegração liminar, com desocupação em 60 dias, e à "
            "taxa de ocupação de 1% ao mês.", SO_NO_EXTRAJUDICIAL),
           ("Nas vendas da Caixa, a desocupação é responsabilidade e custo do comprador.", CAIXA)],
          "Descobrir quem ocupa e a que título (executado, caseiro, arrendatário, invasor). Visitar a região e ouvir os "
          "vizinhos. Reservar tempo e verba para a desocupação (custas, diligências, advogado e reparos).",
          ["cpc-901", "cpc-675", "lei9514-30-caput", "lei9514-30-par-unico", "lei9514-37a", "caixa-desocupacao"],
          sinal="ocupado",
          confirmar=["Entendimento do STJ de que a imissão do arrematante na posse de bem em poder do executado se faz "
                     f"por mandado nos próprios autos da execução. {SEM_NUMERO} (notícia: https://irib.org.br/noticias/"
                     "detalhes/stj-juizo-da-execucao-e-competente-para-determinar-imissao-na-posse-de-bem-arrematado)."]),
    regra("arrendamento", "posse", "atencao",
          "Há indicação de arrendamento ou parceria rural em vigor",
          "Há indicação de que o imóvel está arrendado ou em parceria. O contrato pode continuar valendo contra o novo "
          "dono, e o arrendatário pode ter preferência.",
          "O imóvel pode estar alugado para produção rural, e o contrato pode continuar valendo depois da compra. Você "
          "talvez tenha de esperar o fim do contrato para usar a terra: peça o contrato e pesquise mais.",
          ["O Estatuto da Terra dispõe que a alienação do imóvel não interrompe o arrendamento ou a parceria e que o "
           "adquirente fica sub-rogado nos direitos e obrigações do alienante.",
           # a linha de controvérsia da regra trata deste ponto como próprio da arrematação em juízo
           ("Há notícia de precedente recente da 3ª Turma do STJ no sentido de que a perda da propriedade por decisão "
            "judicial extingue o arrendamento, e doutrina em sentido contrário para a arrematação: o ponto é controvertido.",
            SO_NO_JUDICIAL),
           "O arrendatário também tem direito de preferência na alienação, condicionado, segundo o STJ, aos requisitos "
           "do Estatuto (exploração direta e familiar)."],
          "Pedir cópia do contrato (prazo, preço, registro, benfeitorias indenizáveis). Verificar se o arrendatário foi "
          "cientificado da venda. Considerar que a posse direta pode ficar com ele até o fim do prazo e que a retomada "
          "pode exigir notificação e ação de despejo.",
          ["et-92-par5", "et-92-par3-4", "dec59566-26-VIII", "stj-arrendamento-preferencia"], sinal="arrendamento",
          confirmar=["Se a perda da propriedade por decisão judicial extingue o arrendamento rural. Há notícia de precedente "
                     "da 3ª Turma do STJ nesse sentido (REsp 2.187.412/MT, julgado em 10/02/2026). Número, relator e alcance "
                     "não conferidos: confirme no site do tribunal antes de usar (notícia: "
                     "https://www.conjur.com.br/?p=889244).",
                     "Preferência do arrendatário (Estatuto da Terra, art. 92, §§ 3º e 4º) na alienação judicial: seria "
                     "inviável excluir dela a alienação coativa ou judicial, segundo trecho atribuído ao REsp "
                     "1.280.218/MG (3ª Turma do STJ). Número e teor não conferidos: confirme no site do tribunal antes de "
                     "usar (publicação: "
                     "https://www.stj.jus.br/docs_internet/revista/eletronica/stj-revista-eletronica-2016_243_1_capTerceiraTurma.pdf)."],
          controversia="Discute-se se o arrendamento continua valendo contra quem arremata em juízo e se o "
                       "arrendatário tem preferência na alienação judicial."),
    regra("extrajudicial_consolidacao", "extrajudicial", "atencao",
          "Leilão extrajudicial: consolidação e intimações",
          "No leilão de alienação fiduciária, o ponto fraco costuma ser a intimação do devedor para pagar e para o leilão.",
          "Leilão de banco pode ser anulado se o antigo dono não foi avisado direito da dívida e das datas. Peça ao "
          "leiloeiro ou ao banco a prova desses avisos antes de dar lance.",
          "O credor só pode leiloar depois de intimar o devedor para purgar a mora, de consolidar a propriedade na "
          "matrícula e de comunicar as datas dos leilões. O STJ tem anulado leilões por falta de ciência do devedor "
          "sobre as datas, e o devedor tem preferência para readquirir o imóvel pelo valor da dívida até a data do "
          "segundo leilão. O procedimento é constitucional (STF, Tema 982), mas vícios formais ainda derrubam "
          "arrematações.",
          "Ver na matrícula a averbação da consolidação da propriedade. Pedir ao leiloeiro ou ao banco a prova da "
          "intimação para purgar a mora e da comunicação dos leilões. Pesquisar ações do devedor contra o banco e "
          "liminares. Conferir se o lance mínimo do segundo leilão respeita o valor da dívida e, por cautela, metade da "
          "avaliação.",
          ["lei9514-26-par1", "lei9514-26-par3-4", "lei9514-26-par7", "lei9514-27-caput", "lei9514-27-par1",
           "lei9514-27-par2", "lei9514-27-par2a", "lei9514-27-par2b", "lei9514-27-par5", "lei9514-30-caput",
           "stj-leilao-intimacao-pessoal", "stj-tema-1288", "stf-tema-982", "stj-resp-2096465", "stj-resp-2167979"],
          controversia="Discute-se o que basta como prova de que o devedor soube das datas dos leilões e se o piso de "
                       "metade da avaliação vale no segundo leilão.",
          modalidades=["extrajudicial"]),
    regra("venda_direta_banco", "extrajudicial", "info",
          "Venda direta ou licitação de banco",
          "Imóvel que já passou pelos leilões e é vendido pelo banco em venda direta ou licitação. Valem as regras do "
          "edital e do contrato.",
          "Aqui o banco vende um imóvel que não saiu nos leilões, pelas regras dele. O que vale é o edital: leia quem "
          "paga as dívidas e quem cuida da desocupação, e faça a conta do custo total.",
          "Frustrados os dois leilões, o credor fica com a livre disponibilidade do imóvel e o vende pelas próprias "
          "regras. Na Caixa, a venda é feita no estado em que o imóvel se encontra, a desocupação cabe ao comprador, a "
          "responsabilidade por débitos varia conforme o anúncio e o edital, e o FGTS não se aplica a imóvel rural. Os "
          "editais da Caixa também excluem a responsabilidade do banco por passivo ambiental.",
          "Ler as regras da modalidade e o edital do imóvel (forma de pagamento aceita, débitos, prazo de contratação). "
          "Conferir matrícula, ocupação e situação ambiental como em qualquer compra. Simular o custo total com ITBI, "
          "registro e regularizações.",
          [("lei9514-27-par5", {"modalidades": None}), "caixa-desocupacao", "caixa-debitos-venda-online-licitacao",
           "caixa-responsabilidade-ambiental", "caixa-formas-pagamento", "fgts-imovel-rural"],
          modalidades=["venda_direta", "licitacao"]),
    regra("hipoteca_extrajudicial", "extrajudicial", "info",
          "Execução extrajudicial de hipoteca",
          "Desde a Lei 14.711/2023, hipotecas também podem ser executadas perante o Registro de Imóveis, com leilão "
          "extrajudicial.",
          "É um tipo recente de leilão, feito pelo credor sem processo na Justiça, com a cobrança e os avisos "
          "passando pelo cartório de imóveis. Ainda foi pouco testado nos tribunais: pesquise mais e confira se o "
          "devedor foi avisado corretamente.",
          "O rito é recente e foi declarado constitucional pelo STF. Como há pouca jurisprudência, falhas de intimação "
          "e de procedimento tendem a ser discutidas em juízo.",
          "Conferir na matrícula a averbação do início da excussão e as intimações. Ler o título para ver se há "
          "previsão do procedimento extrajudicial.",
          ["lei14711-9-hipoteca", "stf-adi-7600-7601-7608", "dl70-1966-revogacao-parcial", "stf-tema-249"],
          modalidades=["extrajudicial"]),
    regra("leilao_trabalhista", "processo", "info",
          "Leilão da Justiça do Trabalho: regras próprias",
          "A execução trabalhista segue a CLT. A Lei de Execuções Fiscais e o CPC entram de forma subsidiária, no que "
          "a CLT não regula.",
          "Leilão da Justiça do Trabalho tem prazos mais curtos: em regra paga-se um sinal de pelo menos 20% e o "
          "restante logo em seguida (24 horas pela lei; os tribunais detalham o prazo em norma própria), sob pena "
          "de perder o sinal. Confira no edital o lance mínimo, o prazo e se há parcelamento.",
          "A CLT tem regras próprias para a arrematação: o edital é publicado com antecedência de 20 dias, os bens são "
          "vendidos pelo maior lance, o exequente tem preferência para a adjudicação, o arrematante garante o lance "
          "com sinal de 20% e, se não pagar o restante em 24 horas, perde o sinal em favor da execução (CLT, art. 888). "
          "No que a CLT não dispõe, aplicam-se a Lei de Execuções Fiscais e o CPC (CLT, arts. 769 e 889; CPC, art. 15). "
          "O TST, na Instrução Normativa 39/2016, incluiu o art. 895 do CPC (pagamento parcelado) entre os aplicáveis "
          "ao processo do trabalho. Já o piso de preço vil do art. 891, parágrafo único, do CPC (50% da avaliação) não "
          "tem regra equivalente na CLT, que manda vender pelo maior lance: se ele vale, e em que percentual, depende "
          "do juízo e do edital. O recurso próprio da execução é o agravo de petição, em 8 dias (CLT, art. 897, "
          'alínea "a").',
          "Ler no edital o lance mínimo da segunda praça, o percentual do sinal, o prazo para pagar o restante e se há "
          "parcelamento. Consultar o processo no TRT indicado no edital (2ª ou 15ª Região, em São Paulo). Ter o valor "
          "disponível: o prazo de pagamento é curto. Verificar se o exequente pediu a adjudicação.",
          ["clt-888", "clt-889", "clt-769", "cpc-15", "clt-897-a", "tst-in39-3-XX", "cpc-891", "cpc-895-caput"],
          confirmar=["Entendimento atual do TST e dos TRTs da 2ª e da 15ª Região sobre lance vil em leilão trabalhista: há "
                     f"notícia de decisões regionais nos dois sentidos. {SEM_NUMERO}.",
                     "Regras de pagamento dos TRTs da 2ª e da 15ª Região, não conferidas no texto oficial. São o "
                     "Provimento GP/CR 4/2026 do TRT da 2ª Região e o Provimento GP-CR 4/2019 do TRT da 15ª Região, que "
                     "preveriam sinal mínimo de 20%, saldo no primeiro dia útil seguinte "
                     "e parcelamento com entrada de 25%. Confirme a versão vigente no site de cada tribunal.",
                     "Não conferida no texto oficial: versão atual da Instrução Normativa 39/2016 do TST, art. 3º, XX (a "
                     "instrução foi alterada depois de 2016). Confirme no site do TST.",
                     "Prazos e parágrafos do art. 888 da CLT conferidos só em reproduções: confirme no texto oficial."],
          controversia="Discute-se se o piso de preço vil do CPC (art. 891, parágrafo único) vale no leilão "
                       "trabalhista, porque a CLT manda vender pelo maior lance e não fixa percentual mínimo. O "
                       "parcelamento depende das normas do tribunal e do edital, com condições que podem ser "
                       "diferentes das do art. 895 do CPC.",
          modalidades=["judicial"], ramos=["trabalho"]),
    regra("intimacoes_judicial", "processo", "info",
          "Intimações obrigatórias antes do leilão judicial",
          "Executado, coproprietários e credores com garantia ou penhora anterior devem ser cientificados com pelo menos "
          "cinco dias de antecedência.",
          "Se o devedor, os outros donos do imóvel ou outros credores não forem avisados do leilão, a compra pode ser "
          "questionada depois. Vale conferir esses avisos no processo antes do lance.",
          "A falta de intimação é causa frequente de ineficácia ou de anulação da arrematação. O edital também deve ser "
          "publicado com antecedência mínima de cinco dias.",
          "Nos autos, conferir a certidão de intimação de cada pessoa indicada no art. 889 do CPC e a publicação do "
          "edital.",
          ["cpc-889", "cpc-804", "cpc-887", "cpc-886", "clt-888", "clt-769", ("cpc-15", {"ramos": ["trabalho"]}),
           "stj-sumula-121", "lef-22-par1"],
          modalidades=["judicial"],
          notas_ramo={"trabalho": "Na Justiça do Trabalho, a CLT manda anunciar a arrematação por edital com "
                                  "antecedência de 20 dias (art. 888). As intimações do art. 889 do CPC entram de "
                                  "forma subsidiária, no que a CLT não dispõe (CLT, art. 769; CPC, art. 15): "
                                  "confira nos autos quem foi intimado.",
                      "federal": "Se o processo for execução fiscal (cobrança de dívida ativa), entre a "
                                 "publicação do edital e o leilão deve haver no mínimo 10 e no máximo 30 dias "
                                 "(Lei 6.830/1980, art. 22, § 1º), e o STJ exige, em regra, a intimação pessoal "
                                 "do devedor sobre o dia e a hora do leilão (Súmula 121, de 1994, anterior ao CPC "
                                 "atual). Há julgados que dispensam a intimação pessoal quando o devedor não é "
                                 "localizado ou quando o advogado dele tem ciência do leilão. "
                                 f"{SEM_NUMERO}."}),
    regra("pagamento_carta", "processo", "info",
          "Pagamento, auto e carta de arrematação",
          "O pagamento é imediato, salvo decisão em contrário. A carta sai depois do depósito, da comissão e das "
          "despesas.",
          "Em leilão judicial, em regra, paga-se na hora, e o documento para registrar o imóvel só sai depois do "
          "depósito do lance (ou da garantia, no pagamento parcelado), da comissão e das despesas. Tenha o "
          "dinheiro disponível no dia.",
          "Com a assinatura do auto, a arrematação se aperfeiçoa. A carta de arrematação, com o mandado de imissão na "
          "posse, é o título levado ao Registro de Imóveis.",
          "Ter o valor disponível na data do leilão. Depois do auto, acompanhar o prazo de impugnação e pedir a "
          "expedição da carta.",
          ["cpc-892", "cpc-901", "cpc-903-caput", "clt-888", "lef-23", "lef-24-II-b"], modalidades=["judicial"],
          notas_ramo={"trabalho": "Na Justiça do Trabalho, a CLT prevê sinal de 20% do lance e pagamento do "
                                  "restante em 24 horas, sob pena de perder o sinal em favor da execução (art. "
                                  "888, §§ 2º e 4º). Os tribunais detalham o prazo em norma própria: vale o que "
                                  "estiver no edital, que deve ser lido antes do lance.",
                      "federal": "Na Justiça Federal, o leilão comum segue o CPC. Se o processo for execução "
                                 "fiscal (cobrança de dívida ativa), vale também a Lei 6.830/1980: a venda é "
                                 "feita em leilão público, a comissão do leiloeiro e as demais despesas indicadas "
                                 "no edital ficam com o arrematante (art. 23, caput e § 2º), e a Fazenda Pública "
                                 "pode ficar com o bem, com preferência e nas mesmas condições da melhor oferta, "
                                 "nos 30 dias seguintes ao leilão (art. 24, II, alínea \"b\"). Verifique nos autos "
                                 "ou na ata do leilão se a Fazenda pediu a adjudicação ou abriu mão desse prazo "
                                 "antes de contar com o imóvel."}),
    regra("parcelamento_judicial", "custos", "info",
          "Pagamento parcelado no leilão judicial",
          "É possível propor entrada de pelo menos 25% e saldo em até 30 meses, com hipoteca do próprio imóvel.",
          "No leilão judicial comum, dá para propor entrada de 25% e o resto em até 30 meses, mas a proposta à "
          "vista ganha da parcelada e o atraso custa caro. Na Justiça do Trabalho e na execução fiscal as "
          "condições podem ser outras: veja no edital se o parcelamento é aceito e como.",
          "A proposta à vista sempre prevalece sobre a parcelada. O atraso gera multa de 10% sobre a parcela inadimplida "
          "somada às vincendas e pode levar à resolução da arrematação.",
          "Ver se o edital admite parcelamento e qual é o indexador. Apresentar a proposta por escrito no prazo: até o "
          "início do primeiro leilão, por valor não inferior ao da avaliação; até o início do segundo, por valor que "
          "não seja vil.",
          ["cpc-895-caput", "cpc-895-par1", "cpc-895-par4-5", "cpc-895-par7-8", "tst-in39-3-XX", "clt-888", "lei8212-98"],
          confirmar=["Não conferidas no texto oficial: condições do parcelamento da arrematação em execução fiscal da União "
                     "(Lei 8.212/1991, art. 98, e Portaria PGFN/MF 1.026/2024). Há edital da Justiça Federal de São Paulo "
                     "com entrada de 25% e até 60 prestações: confirme as normas vigentes e o edital do leilão.",
                     "Não conferidas no texto oficial: normas dos TRTs da 2ª e da 15ª Região sobre parcelamento do lance. "
                     "Confirme no site de cada tribunal."],
          modalidades=["judicial"], base="CPC, art. 895, §§ 1º e 4º",
          notas_ramo={"trabalho": "Na Justiça do Trabalho, o TST incluiu o art. 895 do CPC entre os aplicáveis ao "
                                  "processo do trabalho (Instrução Normativa 39/2016, art. 3º, XX, no texto de "
                                  "2016), mas a CLT prevê pagamento do restante em 24 horas (art. 888, § 4º): se "
                                  "o parcelamento é aceito, e em quantas parcelas, depende das normas do tribunal "
                                  "e do edital, que podem prever condições diferentes das do CPC.",
                      "federal": "Se o processo for execução fiscal da União (cobrança de dívida ativa pela "
                                 "Fazenda Nacional), o parcelamento da arrematação segue regra própria, e não a "
                                 "do CPC: a lei prevê que o juiz, a requerimento do credor, pode autorizar o "
                                 "parcelamento do valor da arrematação (Lei 8.212/1991, art. 98, §§ 1º e 11, a "
                                 "conferir no texto oficial). Entrada, número de prestações e restrições estão no "
                                 "edital."}),
    regra("comissao_leiloeiro", "custos", "info",
          "Comissão do leiloeiro",
          "Em regra, 5% sobre o valor da arrematação, pagos pelo arrematante além do lance.",
          "Em leilão, além do lance, você paga a comissão do leiloeiro, em regra 5% do valor: some esse valor ao "
          "custo total. Na venda direta ou na licitação, veja no edital se há comissão.",
          ["A comissão não integra o preço.",
           ("No leilão judicial, a carta de arrematação só é expedida depois do pagamento da comissão e das despesas.",
            SO_NO_JUDICIAL),
           "A devolução da comissão em caso de anulação ou desistência é discutida caso a caso."],
          "Conferir o percentual no edital e somar ao custo total.",
          ["cpc-884-pu", "dec21981-24-pu", "cnj-res236-7", "cpc-901"],
          base=rotulos("cpc-884-pu", "dec21981-24-pu", "cnj-res236-7"),
          controversia="Discute-se o percentual devido e a devolução da comissão quando a arrematação é anulada ou há "
                       "desistência."),
    regra("itbi_registro", "custos", "info",
          "ITBI, registro e despesas de regularização",
          "Além do lance e da comissão: ITBI municipal, emolumentos de registro, certidões, eventual georreferenciamento "
          "e regularização de CCIR, ITR e CAR.",
          "Depois do lance ainda vêm o imposto da prefeitura sobre a compra, as taxas do cartório e, em imóvel rural, "
          "possíveis gastos com medição e cadastros. Reserve dinheiro para isso.",
          "O ITBI é devido ao município onde fica o imóvel, com alíquota definida em lei municipal. Os emolumentos "
          "seguem tabela estadual. Em imóvel rural, o georreferenciamento pode ser o maior custo adicional.",
          "Consultar a alíquota do ITBI na lei do município. Estimar emolumentos pela tabela do Registro de Imóveis. "
          "Orçar topografia se o imóvel não for georreferenciado.",
          ["cf-156-ii", "lei-10169-2000", "lei-sp-11331-2002"],
          confirmar=["Se a base de cálculo do ITBI na arrematação é o valor da arrematação. Há notícia de precedentes "
                     "do STJ nesse sentido (AgInt no AREsp 2.050.401, AREsp 1.542.296 e AREsp 1.425.219). "
                     f"{SEM_INTEIRO_TEOR}.",
                     f"Tese do Tema Repetitivo 1.113 do STJ (REsp 1.937.821/SP), sobre a base do ITBI. {SEM_INTEIRO_TEOR}.",
                     "Alíquota e base de cálculo do ITBI na lei do município do imóvel.",
                     "Tabela de emolumentos vigente do Registro de Imóveis em São Paulo."]),
    regra("quem_pode_lancar", "processo", "info",
          "Quem não pode dar lance",
          "O CPC impede o lance de pessoas ligadas ao processo ou ao bem, entre elas os advogados de qualquer das partes.",
          "Algumas pessoas ligadas ao processo são proibidas de dar lance, entre elas os advogados das partes. Se você "
          "tem alguma ligação com o processo, confirme antes que não está impedido.",
          "Lance dado por pessoa impedida contamina a arrematação.",
          "Antes de se habilitar, confirmar que não há atuação no processo nem relação com as partes que se enquadre nas "
          "vedações do art. 890 do CPC.",
          ["cpc-890"], modalidades=["judicial"]),
    regra("eviccao", "titulo", "info",
          "Evicção em hasta pública",
          "O Código Civil mantém a garantia contra a evicção mesmo na aquisição em hasta pública.",
          "Se depois da compra aparecer alguém com direito mais antigo sobre o imóvel, a lei dá uma garantia a quem "
          "comprou, mas não é certo de quem cobrar. O melhor é pesquisar bem a história do imóvel antes do lance.",
          "Se o arrematante perder o imóvel para terceiro com direito anterior, a lei assegura a garantia, mas contra "
          "quem ela pode ser exercida (exequente, executado) e com que extensão são pontos discutidos.",
          "Reduzir o risco na origem: cadeia dominial na matrícula, ações reais e possessórias sobre o imóvel e "
          "intimações do processo.",
          ["cc-447"],
          confirmar=["Posição atual do STJ sobre quem responde pela evicção em arrematação judicial e seus limites."],
          controversia="Discute-se contra quem o arrematante pode exercer a garantia (exequente ou executado) e com "
                       "que limites."),
]

# --- 4. Lista de verificação antes do lance ---------------------------------------------------------
def item(id_, titulo, por_que, onde, url=None, url_confirmada=True, quando=None, precisa=None, ramos=None,
         tribunal=None, regra=None, base=None, base_refs=(), endereco=None):
    """Item da lista. ``ramos`` e ``tribunal`` restringem o item ao leilão judicial daquele ramo ou tribunal;
    ``regra`` aponta a regra com a base legal e ``base`` é o dispositivo curto, tirado de ``base_refs``
    (referências já conferidas dessa regra). ``endereco`` busca o endereço na ficha de endereços."""
    d = {"id": id_, "titulo": titulo, "por_que": por_que, "onde": onde, "modalidades": quando or TODAS}
    if ramos:
        d["ramos"] = list(ramos)
    if tribunal:
        d["tribunal"] = tribunal
    if endereco:
        url, url_confirmada = ENDERECOS[endereco]
    if url:
        d["url"] = url
        d["url_confirmada"] = url_confirmada
    if precisa:
        d["precisa"] = precisa
    if regra:
        d["regra"] = regra
    if base:
        d["base"] = base
        d["_base_refs"] = list(base_refs)
    return d


CHECKLIST = [
    item("edital", "Ler o edital inteiro e as condições de venda",
         "Define o que se vende, o lance mínimo, a forma de pagamento, a comissão e quem paga as dívidas.",
         "Página do lote no site do leiloeiro ou do banco."),
    item("habilitacao", "Cadastro e habilitação no site do leiloeiro",
         "A habilitação costuma exigir cadastro prévio e documentos, com prazo antes do leilão.",
         "Site do leiloeiro."),
    item("tribunal_processo", "Identificar o tribunal e o número do processo no edital",
         "O número do processo diz em qual Justiça o leilão corre (Estadual, do Trabalho ou Federal) e é a chave "
         "para consultar os autos no tribunal certo.",
         "Edital e página do lote. No número do processo, o dígito isolado depois do ano indica a Justiça: 8 é a "
         "Estadual, 5 é a do Trabalho e 4 é a Federal; os dois dígitos seguintes indicam o tribunal.",
         quando=["judicial"], base="Resolução CNJ 65/2008, art. 1º, § 4º (numeração única dos processos)",
         base_refs=["cnj-res65-1"]),
    item("matricula_atualizada", "Certidão de matrícula atualizada, com ônus e ações",
         "Confirma dono, área, descrição, hipotecas, penhoras, usufruto e indisponibilidades.",
         "Registro de Imóveis da comarca do imóvel; pedido eletrônico pelo RI Digital, a plataforma do ONR (operador "
         "nacional do registro eletrônico de imóveis), antes chamada SAEC. Peça a certidão digital: a visualização "
         "da matrícula serve só para consulta e não vale como certidão.",
         endereco="end-matricula-ridigital", precisa="número da matrícula e cartório", regra="sem_matricula"),
    item("autos_processo", "Autos do processo: penhora, avaliação, intimações e decisões",
         "É nos autos que se vê se o leilão está regular e se há impugnações.",
         "Consulta processual do TJSP (e-SAJ) ou do eproc, pelo número do processo.",
         "https://esaj.tjsp.jus.br/cpopg/open.do", quando=["judicial"], precisa="número do processo",
         ramos=["estadual"], tribunal="TJSP"),
    item("autos_eproc", "Processo no eproc do TJSP",
         "O TJSP está migrando processos do SAJ para o eproc: o andamento recente pode estar em um ou em outro.",
         "Consulta unificada do eproc.", "https://eproc1g.tjsp.jus.br/eproc", quando=["judicial"],
         precisa="número do processo", ramos=["estadual"], tribunal="TJSP"),
    item("recursos_2grau", "Recursos no tribunal",
         "Agravo contra a penhora, a avaliação ou o leilão pode suspender ou desfazer a arrematação.",
         "Consulta de processos de 2º grau do TJSP.", "https://esaj.tjsp.jus.br/cposg/open.do?servico=190201",
         quando=["judicial"], precisa="número do processo", ramos=["estadual"], tribunal="TJSP",
         regra="recurso_pendente", base="CPC, art. 903, § 1º", base_refs=["cpc-903-par1"]),
    item("autos_trt2", "Processo no TRT da 2ª Região (São Paulo)",
         "Na Justiça do Trabalho, é no processo do TRT que se vê se o leilão está regular e se há impugnações.",
         "Consulta processual do Tribunal Regional do Trabalho da 2ª Região, pelo número do processo.",
         endereco="end-trt2-consulta", quando=["judicial"], precisa="número do processo", ramos=["trabalho"],
         tribunal="TRT2", regra="leilao_trabalhista"),
    item("autos_trt15", "Processo no TRT da 15ª Região (Campinas)",
         "Na Justiça do Trabalho, é no processo do TRT que se vê se o leilão está regular e se há impugnações.",
         "Consulta processual do Tribunal Regional do Trabalho da 15ª Região, pelo número do processo.",
         endereco="end-trt15-consulta", quando=["judicial"], precisa="número do processo", ramos=["trabalho"],
         tribunal="TRT15", regra="leilao_trabalhista"),
    item("recursos_trt", "Recursos no Tribunal Regional do Trabalho",
         "Na execução trabalhista o recurso próprio é o agravo de petição: se houver um pendente, o resultado do "
         "leilão ainda pode mudar.",
         "Consulta processual do mesmo TRT indicado no edital (2ª ou 15ª Região), procurando o andamento no 2º grau.",
         quando=["judicial"], precisa="número do processo", ramos=["trabalho"], regra="leilao_trabalhista",
         base='CLT, art. 897, alínea "a"', base_refs=["clt-897-a"]),
    item("autos_trf3", "Processo na Justiça Federal (TRF da 3ª Região)",
         "Na Justiça Federal, é no processo que se vê se o leilão está regular, se há recurso e, em execução fiscal, "
         "se a Fazenda pediu para ficar com o bem.",
         "Consulta processual do TRF da 3ª Região, que cobre o 1º e o 2º graus de São Paulo e Mato Grosso do Sul.",
         endereco="end-trf3-consulta", quando=["judicial"], precisa="número do processo", ramos=["federal"],
         tribunal="TRF3", regra="pagamento_carta"),
    item("laudo_avaliacao", "Laudo de avaliação e data da avaliação",
         "Avaliação antiga ou incompleta aumenta o risco de discussão sobre preço vil e esconde benfeitorias ou problemas.",
         "Autos do processo ou anexos do lote.", quando=["judicial"], regra="preco_vil_risco",
         base="CPC, art. 891, parágrafo único", base_refs=["cpc-891"]),
    item("intimacoes", "Intimações do executado, de coproprietários e de credores",
         "A falta de intimação pode tornar a arrematação ineficaz ou anulável.",
         "Certidões nos autos.", quando=["judicial"], regra="intimacoes_judicial", base="CPC, art. 889",
         base_refs=["cpc-889"]),
    item("consolidacao", "Averbação da consolidação e prova das intimações do devedor",
         "No leilão extrajudicial, a intimação para purgar a mora e a comunicação dos leilões são os pontos mais atacados.",
         "Matrícula atualizada e documentos fornecidos pelo banco ou leiloeiro.", quando=["extrajudicial"],
         regra="extrajudicial_consolidacao", base="Lei 9.514/1997, art. 26, § 1º, e art. 27, § 2º-A",
         base_refs=["lei9514-26-par1", "lei9514-27-par2a"]),
    item("regras_banco", "Regras da modalidade e forma de pagamento aceita",
         "Venda direta e licitação seguem regras próprias do banco, que mudam por imóvel.",
         "Edital e página do imóvel no site do banco.", quando=["venda_direta", "licitacao"],
         regra="venda_direta_banco"),
    item("ocupacao", "Quem ocupa o imóvel e a que título",
         "Define prazo e custo para entrar na posse.",
         "Edital, laudo, oficial de justiça e visita ao local.", regra="ocupado"),
    item("visita", "Visita ao imóvel e conversa com vizinhos",
         "Confirma acesso, divisas, água, energia, estado das construções e conflitos de vizinhança.",
         "No local, antes do leilão."),
    item("ccir", "CCIR emitido e sem pendências",
         "Sem CCIR não se pode vender, desmembrar nem hipotecar imóvel rural.",
         "Serviço de emissão do CCIR, do INCRA, no portal gov.br.", endereco="end-ccir-emissao",
         precisa="código do imóvel rural no INCRA", regra="ccir_itr", base="Lei 4.947/1966, art. 22, § 1º",
         base_refs=["lei4947-22-par1-ccir"]),
    item("itr", "Certidão de débitos do imóvel rural (ITR)",
         "Mostra dívidas de ITR e inscrições em dívida ativa vinculadas ao imóvel.",
         "Receita Federal, opção imóvel rural.",
         "https://www.gov.br/receitafederal/pt-br/servicos/certidoes/emitir-certidao", precisa="CIB (antigo NIRF)",
         regra="ccir_itr", base="Lei 9.393/1996, art. 21", base_refs=["lei9393-21-itr-cinco-exercicios"]),
    item("cafir", "Situação cadastral do imóvel na Receita (CAFIR)",
         "Confirma que o imóvel existe no cadastro e está ativo.",
         "Consulta ao cadastro de imóvel rural.",
         "https://www.gov.br/pt-br/servicos/consultar-cadastro-nacional-de-imovel-rural", precisa="CIB (antigo NIRF)"),
    item("car", "CAR: situação, reserva legal e sobreposições",
         "O cadastro é obrigatório para todo imóvel rural e mostra a reserva legal declarada e as sobreposições com "
         "vizinhos ou áreas protegidas. A obrigação de recuperar a área acompanha o imóvel.",
         "Portal do Cadastro Ambiental Rural.", "https://www.car.gov.br/", precisa="número do CAR ou localização",
         regra="passivo_ambiental",
         base="Lei 12.651/2012, art. 29 (criação do CAR) e art. 2º, § 2º (transmissão das obrigações)",
         base_refs=["lei12651-29", "cflorestal-2-par2"]),
    item("sigef", "Parcela georreferenciada e certificada (SIGEF)",
         "Indica se o perímetro já foi certificado pelo INCRA, o que facilita o registro.",
         "Consulta de parcelas do SIGEF.", "https://sigef.incra.gov.br/consultar/parcelas/",
         precisa="código da parcela, código do imóvel ou nome", regra="sem_georreferenciamento"),
    item("fmp", "Fração mínima de parcelamento do município",
         "Área abaixo da FMP pode impedir desmembramento e registro.",
         "Consulta de índices básicos do INCRA.", "https://www.gov.br/pt-br/servicos/consultar-indices-basicos",
         precisa="município", regra="area_abaixo_fmp", base="Lei 5.868/1972, art. 8º",
         base_refs=["lei5868-8-caput-fmp"]),
    item("embargos", "Embargos e autuações ambientais",
         "Área embargada tem uso restrito e gera obrigação de recuperar, que acompanha o imóvel.",
         "Serviço de consulta de autuações ambientais e embargos do Ibama, no portal gov.br; CETESB e Polícia "
         "Ambiental em São Paulo.",
         endereco="end-ibama-embargos", precisa="nome ou CPF/CNPJ do autuado, ou município",
         regra="passivo_ambiental",
         base="Lei 12.651/2012, art. 51 (embargo) e art. 2º, § 2º (transmissão das obrigações)",
         base_refs=["lei12651-51", "cflorestal-2-par2"]),
    item("prefeitura", "Zoneamento e débitos municipais",
         "Pergunte em que zona o imóvel está, o que a prefeitura permite construir ali e se há IPTU ou taxas em aberto.",
         "Prefeitura do município do imóvel: peça a certidão de zoneamento (uso do solo) e a de débitos."),
    item("certidoes_executado", "Outras ações contra o executado",
         "Outras execuções, falência ou recuperação podem atingir o imóvel ou gerar disputa sobre o preço.",
         "Certidões de distribuição do TJSP.", "https://www.tjsp.jus.br/Certidoes/Certidoes/CertidoesPrimeiraInstancia",
         precisa="nome e CPF ou CNPJ do executado", regra="penhoras_multiplas"),
    item("certidao_federal", "Ações e execuções fiscais na Justiça Federal",
         "Execução fiscal federal pode ter penhora ou indisponibilidade sobre o imóvel.",
         "Certidão de distribuição do TRF3.",
         "https://web.trf3.jus.br/certidaoregional/CertidaoCivelEleitoralCriminal/SolicitarDadosCertidao",
         precisa="nome e CPF ou CNPJ do executado", regra="indisponibilidade", base="CTN, art. 185-A",
         base_refs=["ctn-185a"]),
    item("certidao_trabalhista", "Débitos trabalhistas do executado",
         "Execuções trabalhistas costumam gerar penhoras e indisponibilidades.",
         "Certidão Negativa de Débitos Trabalhistas (TST).", "https://www.tst.jus.br/certidao1",
         precisa="CPF ou CNPJ do executado", regra="penhoras_multiplas"),
    item("georreferenciamento", "Exigência de georreferenciamento para o registro",
         "O Registro de Imóveis pode exigir memorial georreferenciado para registrar a transferência.",
         "Registro de Imóveis da comarca do imóvel.", regra="sem_georreferenciamento",
         base="Lei 6.015/1973, art. 176, §§ 3º e 4º",
         base_refs=["lrp-176-par3-memorial-georreferenciado", "lrp-176-par4-transferencia"]),
    item("custo_total", "Custo total e lance máximo",
         "Lance, comissão, ITBI, registro, dívidas assumidas, desocupação e regularização definem o preço real.",
         "Calculadora do app, na página do imóvel.", regra="itbi_registro"),
]

# --- 5. Parâmetros de custo (estimativas editáveis no app) ------------------------------------------
# "base" (opcional) traz os dispositivos, em uma linha, e só cita o que está na base legal da regra do item, mais a lei
# municipal, que muda de cidade para cidade. "nota" é texto simples para a tela; "confirmar" diz o que o usuário precisa conferir (a tela põe o rótulo).
CUSTOS = {
    "aviso": "Estimativa para apoiar a decisão. Os percentuais dependem do edital, da lei municipal e da tabela "
             "de emolumentos: confira cada um antes do lance.",
    "itens": [
        {"id": "comissao", "titulo": "Comissão do leiloeiro", "tipo": "pct_lance", "padrao": 5.0, "regra": "comissao_leiloeiro",
         "nota": "Percentual fixado no edital. O app parte de 5%.",
         "confirmar": "O percentual no edital do leilão.", "modalidades": ["judicial", "extrajudicial"]},
        {"id": "itbi", "titulo": "ITBI", "tipo": "pct_lance", "padrao": 2.0, "regra": "itbi_registro",
         "base": "Constituição Federal, art. 156, II, e lei do município do imóvel",
         "nota": "Imposto da prefeitura sobre a compra. O app parte de 2% apenas como ponto de partida.",
         "confirmar": "A alíquota e a base de cálculo na lei do município do imóvel.", "modalidades": TODAS},
        {"id": "registro", "titulo": "Registro, certidões e carta", "tipo": "valor", "padrao": None, "regra": "itbi_registro",
         "base": "Lei 10.169/2000 (normas gerais de emolumentos) e Lei estadual de São Paulo 11.331/2002",
         "nota": "Taxas do cartório para registrar a compra e emitir certidões. Informe o valor orçado.",
         "confirmar": "O valor pela tabela de emolumentos do Registro de Imóveis.", "modalidades": TODAS},
        {"id": "debitos", "titulo": "Dívidas assumidas pelo comprador", "tipo": "valor", "padrao": None,
         "regra": "debitos_arrematante", "nota": "Só o que o edital e a lei deixam com o comprador.", "modalidades": TODAS},
        {"id": "desocupacao", "titulo": "Desocupação", "tipo": "valor", "padrao": None, "regra": "ocupado",
         "nota": "Custas, diligências, advogado e reparos, quando o imóvel está ocupado.", "modalidades": TODAS},
        {"id": "georreferenciamento", "titulo": "Georreferenciamento e regularização rural", "tipo": "valor", "padrao": None,
         "regra": "sem_georreferenciamento", "nota": "Topografia, certificação, CCIR, ITR e CAR.", "modalidades": TODAS},
        {"id": "outros", "titulo": "Outros (reforma, cercas, acesso)", "tipo": "valor", "padrao": None, "regra": None,
         "nota": "", "modalidades": TODAS},
    ],
    "parcelamento_judicial": {"entrada_min_pct": 25, "parcelas_max": 30, "multa_atraso_pct": 10,
                              "regra": "parcelamento_judicial", "base": "CPC, art. 895, §§ 1º e 4º"},
}


# --- 6. Glossário para leigos -----------------------------------------------------------------------
def termo(id_, nome, curto, texto, regra=None):
    """``curto`` cabe em uma linha (até 90 caracteres); ``texto`` tem de 1 a 3 frases em linguagem comum;
    ``regra`` aponta a regra do catálogo que traz a base legal do que o texto diz."""
    d = {"id": id_, "termo": nome, "curto": curto, "texto": texto}
    if regra:
        d["regra"] = regra
    return d


GLOSSARIO = [
    termo("praca", "Praça (1ª e 2ª praça ou leilão)",
          "Cada rodada do leilão. Na segunda, o lance mínimo costuma ser menor.",
          "Praça é cada rodada de um leilão. Na primeira, o lance mínimo costuma ser o valor da avaliação; se "
          "ninguém arremata, vem a segunda, em geral com lance mínimo menor. O edital traz as datas e os valores de "
          "cada uma."),
    termo("leilao_judicial", "Leilão judicial",
          "Venda feita por ordem de um juiz, dentro de um processo.",
          "É a venda de um bem por ordem de um juiz, dentro de um processo, quase sempre um bem penhorado para "
          "pagar uma dívida; também existe em falência e na divisão de bens entre donos. Quem conduz é um "
          "leiloeiro designado pelo juiz, e as regras estão no edital e na lei.", "pagamento_carta"),
    termo("leilao_extrajudicial", "Leilão extrajudicial",
          "Venda feita pelo credor, sem processo na Justiça.",
          "É o leilão feito pelo banco ou por outro credor quando o devedor deixa de pagar um financiamento que "
          "tem o próprio imóvel como garantia. Não depende de processo na Justiça: segue a lei do financiamento e "
          "o edital, mas o devedor pode questionar o leilão em juízo.",
          "extrajudicial_consolidacao"),
    termo("venda_direta", "Venda direta",
          "O dono, quase sempre um banco, vende sem disputa de lances.",
          "Depois de leilões sem comprador, o banco pode vender o imóvel diretamente, pelas regras dele. Valem o "
          "edital e o contrato.", "venda_direta_banco"),
    termo("licitacao", "Licitação",
          "Venda por propostas, pelas regras do vendedor.",
          "Forma de venda usada por bancos como a Caixa: os interessados apresentam propostas e ganha a melhor, "
          "conforme o edital. Não é leilão judicial.", "venda_direta_banco"),
    termo("comitente", "Comitente",
          "Quem manda vender: o juízo, o banco ou outro dono do bem.",
          "É aquele em nome de quem o leiloeiro vende. No leilão judicial, o leiloeiro é designado pelo juiz do "
          "processo; no extrajudicial, quem manda vender é o banco ou outro credor."),
    termo("avaliacao", "Avaliação",
          "Valor atribuído ao imóvel, que serve de base ao leilão.",
          "No leilão judicial, é o valor do imóvel fixado no processo, que serve de base para o lance mínimo. "
          "Avaliação antiga pode estar longe do valor de hoje.", "preco_vil_risco"),
    termo("lance_minimo", "Lance mínimo",
          "Menor valor aceito em cada praça.",
          "É o piso de cada rodada do leilão, informado no edital. Lance abaixo dele não é aceito."),
    termo("desagio", "Deságio",
          "Desconto do lance mínimo em relação à avaliação.",
          "É quanto o lance mínimo está abaixo do valor de avaliação, em percentual. Desconto grande chama a "
          "atenção, mas a avaliação pode estar defasada e o imóvel pode ter problemas que explicam o preço."),
    termo("nota", "Nota (0 a 100)",
          "Pontuação automática do app para ordenar os imóveis. Não é recomendação.",
          "A nota de 0 a 100 é uma triagem automática feita pelo app com os dados coletados. Serve para ordenar a "
          "lista; não é recomendação de compra nem análise jurídica do imóvel."),
    termo("arrematacao", "Arrematação e arrematante",
          "Compra em leilão; arrematante é quem dá o lance vencedor.",
          "Arrematar é comprar um bem em leilão. Arrematante é quem deu o lance vencedor e fica obrigado a pagar o "
          "preço nas condições do edital.", "pagamento_carta"),
    termo("carta_arrematacao", "Auto e carta de arrematação",
          "Documentos do leilão judicial: o auto formaliza a compra, a carta vai a registro.",
          "O auto de arrematação é lavrado logo depois do leilão judicial e formaliza a compra. A carta de "
          "arrematação sai depois do pagamento, ou da garantia quando o lance é parcelado, e é o documento levado "
          "ao cartório para passar o imóvel ao nome de quem arrematou.", "pagamento_carta"),
    termo("imissao_posse", "Imissão na posse",
          "Ato pelo qual quem comprou recebe a posse do imóvel.",
          "É a entrada de quem arrematou na posse do imóvel. No leilão judicial, o mandado de imissão na posse "
          "acompanha a carta de arrematação; se houver ocupante, a saída pode demorar.", "ocupado"),
    termo("edital", "Edital",
          "Documento com as regras da venda. O anúncio é só um resumo.",
          "O edital descreve o bem, as datas, o lance mínimo, a forma de pagamento, a comissão e as dívidas que "
          "ficam com o comprador. Leia o edital inteiro antes de dar lance."),
    termo("matricula", "Matrícula",
          "Ficha do imóvel no cartório, com dono, área e ônus registrados.",
          "Cada imóvel registrado tem uma matrícula no Registro de Imóveis, com a descrição, o histórico de donos e "
          "os ônus (hipoteca, penhora, usufruto e outros). A certidão atualizada da matrícula é o primeiro documento "
          "a pedir.", "sem_matricula"),
    termo("onus", "Ônus e gravame",
          "Restrições ou dívidas anotadas na matrícula do imóvel.",
          "São anotações na matrícula que limitam o imóvel ou o vinculam a uma dívida: hipoteca, penhora, usufruto, "
          "indisponibilidade, alienação fiduciária e outras. Antes do lance, é preciso saber quais existem e o que "
          "acontece com cada uma depois da compra.", "penhoras_multiplas"),
    termo("penhora", "Penhora",
          "Reserva do bem, por ordem do juiz, para pagar uma dívida.",
          "É o ato do processo que separa um bem do devedor para garantir o pagamento da dívida. O imóvel penhorado "
          "pode ser levado a leilão. Pode haver mais de uma penhora sobre o mesmo imóvel, de processos diferentes.",
          "penhoras_multiplas"),
    termo("hipoteca", "Hipoteca",
          "Garantia de uma dívida registrada sobre o imóvel.",
          "O imóvel fica como garantia de uma dívida, mas continua em nome do dono. No leilão judicial, o credor da "
          "hipoteca precisa ser avisado da venda.", "penhoras_multiplas"),
    termo("indisponibilidade", "Indisponibilidade",
          "Ordem que bloqueia os bens de uma pessoa e é anotada na matrícula.",
          "É uma ordem, em geral de um juiz, que bloqueia os bens de uma pessoa e é anotada na matrícula. Pode "
          "atrasar o registro do imóvel em nome de quem compra, até que a ordem seja cancelada.", "indisponibilidade"),
    termo("usufruto", "Usufruto e nua-propriedade",
          "Um tem o direito de usar (usufruto); o outro é dono sem poder usar.",
          "No usufruto, uma pessoa tem o direito de usar o imóvel e ficar com os frutos, e outra é a dona "
          "(nua-proprietária), sem poder usar enquanto o usufruto durar. Quem compra só a nua-propriedade não pode "
          "ocupar o imóvel até o usufruto acabar.", "nua_propriedade"),
    termo("fracao_ideal", "Fração ideal",
          "Parte do imóvel em percentual, sem área demarcada.",
          "É uma cota do imóvel inteiro (por exemplo, 50%), sem um pedaço certo do terreno. Quem compra uma fração "
          "ideal passa a ser dono junto com outras pessoas.", "fracao_ideal"),
    termo("direitos_possessorios", "Direitos possessórios (posse)",
          "Direito de quem ocupa o imóvel sem ser o dono registrado.",
          "É a posse de quem usa o imóvel sem ter a propriedade no cartório. Quem compra direitos possessórios não "
          "recebe o registro do imóvel em seu nome.", "direitos_possessorios"),
    termo("preco_vil", "Preço vil",
          "Preço baixo demais, que pode levar à anulação da venda judicial.",
          "No leilão judicial comum, não se aceita lance abaixo do mínimo fixado pelo juiz no edital ou, se ele "
          "não fixou, abaixo de metade da avaliação, e a venda por preço vil pode ser anulada. Em leilão de "
          "falência e da Justiça do Trabalho a regra pode ser outra: confira o edital.", "preco_vil_risco"),
    termo("executado", "Executado e exequente",
          "Executado é o devedor do processo; exequente é quem cobra.",
          "No processo de execução, o exequente é o credor que cobra a dívida e o executado é quem está sendo "
          "cobrado, em geral o dono do bem levado a leilão. O bem pode pertencer também a outras pessoas, como um "
          "coproprietário."),
    termo("itbi", "ITBI",
          "Imposto municipal pago por quem compra o imóvel.",
          "É o imposto sobre a transmissão do imóvel, cobrado pela prefeitura da cidade onde ele fica. A alíquota "
          "muda de cidade para cidade e precisa ser conferida na lei do município.", "itbi_registro"),
    termo("emolumentos", "Emolumentos",
          "Taxas do cartório pelo registro e pelas certidões.",
          "São os valores cobrados pelo cartório para registrar a compra e emitir certidões, conforme tabela "
          "estadual.", "itbi_registro"),
    termo("ccir", "CCIR",
          "Certificado de cadastro do imóvel rural no INCRA.",
          "É o documento que comprova o cadastro do imóvel rural no INCRA. Sem ele, o imóvel rural não pode ser "
          "vendido, prometido à venda, arrendado, desmembrado nem hipotecado.", "ccir_itr"),
    termo("itr", "ITR",
          "Imposto federal anual sobre o imóvel rural.",
          "É o imposto sobre a propriedade rural, cobrado pela Receita Federal. Para registrar a compra, a lei pede, "
          "em regra, a prova de pagamento dos cinco últimos anos.", "ccir_itr"),
    termo("car", "CAR",
          "Cadastro ambiental obrigatório do imóvel rural.",
          "O Cadastro Ambiental Rural reúne as informações ambientais do imóvel. É obrigatório para todo imóvel "
          "rural, mas não prova propriedade nem posse.", "passivo_ambiental"),
    termo("cib", "CIB",
          "Número do imóvel no Cadastro Imobiliário Brasileiro, da Receita Federal.",
          "É o código que identifica o imóvel, urbano ou rural, no Cadastro Imobiliário Brasileiro. No imóvel "
          "rural, ocupa o lugar do antigo NIRF e serve para emitir a certidão de débitos do imposto rural.", "ccir_itr"),
    termo("georreferenciamento", "Georreferenciamento",
          "Medição dos limites do terreno com coordenadas oficiais.",
          "É o levantamento dos limites do imóvel rural com coordenadas, feito por profissional habilitado e "
          "certificado pelo INCRA. O cartório pode exigir esse levantamento para registrar a transferência.",
          "sem_georreferenciamento"),
    termo("fmp", "Fração mínima de parcelamento (FMP)",
          "Menor área em que um imóvel rural pode ser dividido no município.",
          "Cada município tem uma área mínima para dividir terra rural. Abaixo dela, o desmembramento não é "
          "permitido, salvo as exceções da lei.", "area_abaixo_fmp"),
    termo("comissao_leiloeiro", "Comissão do leiloeiro",
          "Pagamento ao leiloeiro, além do lance. Em regra, 5%.",
          "É o valor pago ao leiloeiro por quem arremata, além do lance. O percentual vem no edital; em regra é de "
          "5% do valor da compra.", "comissao_leiloeiro"),
    termo("due_diligence", "Due diligence",
          "Pesquisa feita antes da compra para achar riscos e custos.",
          "É a conferência dos documentos e da situação do imóvel antes do lance: matrícula, processo, dívidas, "
          "ocupação e regularidade rural e ambiental. Serve para decidir se vale a pena e até quanto pagar."),
    termo("hectare", "Hectare e alqueire paulista",
          "1 hectare = 10.000 m². 1 alqueire paulista = 2,42 hectares.",
          "O hectare (ha) equivale a 10.000 m². O alqueire paulista equivale a 2,42 hectares, ou 24.200 m². Em "
          "outros estados o alqueire tem outro tamanho."),
    termo("autos", "Autos (do processo)",
          "As petições, os documentos e as decisões de um processo, reunidos.",
          "Autos são o conjunto de petições, documentos e decisões de um processo. No leilão judicial, é neles que se "
          "conferem a penhora, a avaliação, as intimações e se há recurso pendente. A consulta é feita no site do "
          "tribunal, pelo número do processo."),
    termo("laudo_avaliacao", "Laudo de avaliação",
          "Documento do processo que descreve o imóvel e diz quanto ele vale.",
          "No leilão judicial, a avaliação é feita pelo oficial de justiça ou por avaliador nomeado pelo juiz, e o "
          "laudo fica nos autos. Ele descreve o imóvel, as construções e o estado de conservação, e dá o valor que "
          "serve de base ao lance mínimo.", "preco_vil_risco"),
    termo("benfeitorias", "Benfeitorias",
          "Construções e melhorias feitas no imóvel.",
          "Nos anúncios, são as construções e melhorias do imóvel: casa, galpão, curral, cercas, poço, pomar. O "
          "anúncio nem sempre diz o estado delas: confira no laudo de avaliação e na visita."),
    termo("gleba", "Gleba",
          "Porção contínua de terra, em geral ainda não dividida em lotes.",
          "Gleba é uma área contínua de terra, em geral ainda não loteada. Nos anúncios, aparece como sinônimo de "
          "área ou terreno rural."),
    termo("cri", "CRI (Cartório de Registro de Imóveis)",
          "Cartório onde ficam a matrícula e os registros do imóvel.",
          "CRI é a sigla de Cartório de Registro de Imóveis. Cada imóvel é registrado no cartório da região onde "
          "fica: é lá que se pede a certidão da matrícula e se registra a carta de arrematação.", "sem_matricula"),
    termo("cnm", "CNM (Código Nacional de Matrícula)",
          "Número nacional que identifica a matrícula do imóvel.",
          "O CNM é um código numérico de âmbito nacional atribuído a cada matrícula de imóvel. Serve para localizar "
          "a matrícula nos serviços eletrônicos dos cartórios."),
    termo("incra", "INCRA",
          "Órgão federal que cadastra os imóveis rurais.",
          "O INCRA (Instituto Nacional de Colonização e Reforma Agrária) mantém o cadastro dos imóveis rurais, emite "
          "o CCIR e certifica o georreferenciamento. Também publica a fração mínima de parcelamento de cada "
          "município.", "ccir_itr"),
    termo("esaj_eproc", "e-SAJ e eproc",
          "Sistemas de consulta de processos do Tribunal de Justiça de São Paulo.",
          "São os sistemas em que os processos do TJSP tramitam e podem ser consultados. O tribunal vem migrando do "
          "e-SAJ para o eproc: se não achar o processo em um, procure no outro."),
]

# --- 7. Montagem e validação ------------------------------------------------------------------------
SINAIS = ["fracao_ideal", "direitos_possessorios", "nua_propriedade", "maior_area", "ocupado", "arrendamento",
          "area_abaixo_fmp", "sem_matricula", "debitos_arrematante", "passivo_ambiental", "sem_georreferenciamento",
          "indisponibilidade", "penhoras_multiplas", "recurso_pendente", "preco_vil_risco", "condominio_rural"]
GRUPOS = {"titulo", "rural", "onus", "processo", "posse", "extrajudicial", "custos"}
GRAVIDADES = {"critico", "atencao", "info", "favoravel"}
MARCAS_DE_RASCUNHO = ("[", "CONFIRMAR:", "VERIFICAR:")


# expressões de quem pesquisou, que não podem chegar à tela
BASTIDOR = re.compile(r"não tenho|(exibid|vist|indic)\w* (só )?em (resultado de )?busca|buscas? na internet|segund[ao] busca|"
                      r"resultados? de busca|fontes? secundárias?|não (foi|foram) abert|(na|da) pesquisa\b|[Aa] pesquisa ",
                      re.IGNORECASE)


def sem_rascunho(texto: str) -> bool:
    return not any(m in texto for m in MARCAS_DE_RASCUNHO)


def textos(valor):
    """Todos os textos dentro de um valor do catálogo."""
    if isinstance(valor, str):
        yield valor
    elif isinstance(valor, (dict, list)):
        for v in valor.values() if isinstance(valor, dict) else valor:
            yield from textos(v)


def da_venda(r: dict, campo: str, inteiro: str, modalidade: str) -> str:
    """O texto que a tela mostra para a modalidade (mesma conta de ``garimpo.dd.catalogo.texto_da_venda``)."""
    lidas = [p["texto"] for p in r.get(campo, []) if not p["modalidades"] or modalidade in p["modalidades"]]
    return " ".join(lidas) or r[inteiro]


PARTES = (("por_que_partes", "por_que_importa"), ("o_que_fazer_partes", "o_que_fazer"),
          ("em_resumo_partes", "em_resumo"), ("o_que_e_partes", "resumo"))


def frases(texto: str) -> int:
    return len(re.split(r"(?<=[.!?]) (?=[A-ZÁÉÍÓÚÂÊÔ])", texto.strip()))


def expandir(r: dict) -> dict:
    base, jur, conf = [], [], list(r["confirmar"])
    for entrada in r["refs"]:
        rid, troca = entrada if isinstance(entrada, tuple) else (entrada, {})
        ref = REFS[rid]
        alcance = {**alcance_padrao(rid), **troca}
        limites = {}
        if alcance.get("modalidades"):
            comuns = [m for m in r["modalidades"] if m in alcance["modalidades"]]
            assert comuns, f"{r['id']}: {rid} não vale em nenhuma modalidade da regra"
            if comuns != r["modalidades"]:
                limites["modalidades"] = comuns
        if alcance.get("ramos") and alcance["ramos"] != r.get("ramos"):
            assert "judicial" in r["modalidades"] and set(alcance["ramos"]) <= set(RAMOS), (r["id"], rid)
            assert not r.get("ramos") or set(alcance["ramos"]) & set(r["ramos"]), (r["id"], rid)
            if r["modalidades"] != ["judicial"]:
                limites["modalidades"] = ["judicial"]
            limites["ramos"] = list(alcance["ramos"])
        if ref["tipo"] == "sintese":
            conf.append("Sem precedente específico: " + ref["nota"][8:])
            continue
        if ref["tipo"] == "jurisprudencia":
            novo = {"id": rid, "tribunal": ref["tribunal"], "orgao": ref["orgao"], "numero": ref["numero"],
                    "data": ref["data"], "tese": ref["tese"], "url": ref["url"], "confirmado": ref["verificado"],
                    "fonte_oficial": ref["fonte_oficial"]}
            jur.append(novo)
        else:
            novo = {"id": rid, "ref": ref["ref"], "url": ref["url"], "nota": ref["nota"], "verificado": ref["verificado"]}
            base.append(novo)
        if ref.get("conferencia"):
            novo["conferencia"] = ref["conferencia"]
        if ref["controvertido"]:
            novo["controvertido"] = True
            novo["controversia"] = CONTROVERSIA_REF[rid]
        novo.update(limites)
    out = {k: v for k, v in r.items() if k != "refs"}
    out["base_legal"], out["jurisprudencia"], out["confirmar"] = base, jur, conf
    return out


for rid, linha in CONTROVERSIA_REF.items():
    assert REFS[rid]["controvertido"], rid
    REFS[rid]["controversia"] = linha

regras = [expandir(r) for r in REGRAS]
ids = [r["id"] for r in regras]
por_id = {r["id"]: r for r in regras}
assert len(ids) == len(set(ids))
assert {r["sinal"] for r in regras if r["sinal"]} == set(SINAIS), set(SINAIS) ^ {r["sinal"] for r in regras if r["sinal"]}
for r in regras:
    assert r["grupo"] in GRUPOS and r["gravidade"] in GRAVIDADES, r["id"]
    assert set(r["modalidades"]) <= set(TODAS), r["id"]
    assert r["em_resumo"] and len(r["em_resumo"]) <= 330, r["id"]
    for m in r["modalidades"]:
        assert frases(da_venda(r, "em_resumo_partes", "em_resumo", m)) <= 2, (r["id"], m)
        # texto longo demais para um tipo de venda: resuma ou marque as partes
        assert frases(da_venda(r, "por_que_partes", "por_que_importa", m)) <= 5, (r["id"], m)
    assert not re.search(r"\bart\.|§|\bLei \d|CPC|CLT", r["em_resumo"]), f"{r['id']}: em_resumo cita lei"
    assert r["controvertido"] == bool(r["controversia"]), r["id"]
    assert all(c.strip() and sem_rascunho(c) and c.rstrip().endswith(".") for c in r["confirmar"]), r["id"]
    assert set(r.get("ramos", [])) <= set(RAMOS) and (not r.get("ramos") or r["modalidades"] == ["judicial"]), r["id"]
    assert set(r.get("notas_ramo", {})) <= set(RAMOS) and (not r.get("notas_ramo") or "judicial" in r["modalidades"]), r["id"]
    assert ("por_que_partes" in r) == (len(r["modalidades"]) > 1), r["id"]
    for campo, inteiro in PARTES:
        if campo not in r:
            continue
        assert " ".join(p["texto"] for p in r[campo]) == r[inteiro], (r["id"], campo)
        for p in r[campo]:
            marca = p["modalidades"]
            assert p["texto"].strip() == p["texto"] and p["texto"].endswith("."), (r["id"], p["texto"])
            assert marca is None or (marca and set(marca) < set(r["modalidades"])), (r["id"], p["texto"])
            # frase que nomeia um tipo de venda não pode sair como geral
            assert marca or not re.search(r"[Nn]o leilão (extra)?judicial|[Ee]m leilão (extra)?judicial|[Vv]endas da "
                                          r"Caixa", p["texto"]), (r["id"], p["texto"])
        for m in r["modalidades"]:
            tem = any(p["modalidades"] is None or m in p["modalidades"] for p in r[campo])
            assert tem == ((r["id"], m) not in SEM_PARTE_PROPRIA or campo != "por_que_partes"), (r["id"], campo, m)
    if r["sinal"]:
        # redação neutra quanto à fonte: quem diz de onde veio a indicação é a tela ou a análise
        assert r["titulo"].startswith(("Há indicação", "Não há indicação")), r["id"]
        assert r["resumo"].startswith(("Há indicação", "Não há indicação", "Não foi encontrado")), r["id"]
        for texto in (r["titulo"], r["resumo"]):
            assert not re.search(r"matrícula indica|edital (diz|indica|atribui)|anúncio (diz|não informa)", texto,
                                 re.IGNORECASE), r["id"]
for it in CUSTOS["itens"]:
    assert it["regra"] is None or it["regra"] in ids, it
    assert sem_rascunho(it["nota"]) and sem_rascunho(it.get("confirmar", "")), it["id"]
    # as leis do campo "base" têm de estar, já conferidas, na base legal da regra do item
    citadas = re.findall(r"\d+\.\d+/\d{4}|art\. \d+, II", it.get("base", ""))
    assert "base" not in it or citadas, it["id"]
    for lei_citada in citadas:
        assert any(lei_citada in b["ref"] and b["verificado"] for b in por_id[it["regra"]]["base_legal"]), (it["id"], lei_citada)
assert por_id["comissao_leiloeiro"]["base"]
assert CUSTOS["parcelamento_judicial"]["base"] == por_id["parcelamento_judicial"]["base"]

for texto in textos([regras, CHECKLIST, CUSTOS, GLOSSARIO]):
    assert not BASTIDOR.search(texto), texto

refs_da_regra = {r["id"]: {e[0] if isinstance(e, tuple) else e for e in r["refs"]} for r in REGRAS}
ids_da_lista = [i["id"] for i in CHECKLIST]
assert len(ids_da_lista) == len(set(ids_da_lista))
for it in CHECKLIST:
    assert set(it["modalidades"]) <= set(TODAS), it["id"]
    assert not it.get("ramos") or (set(it["ramos"]) <= set(RAMOS) and it["modalidades"] == ["judicial"]), it["id"]
    assert not it.get("tribunal") or it.get("ramos"), it["id"]
    assert it.get("regra") is None or it["regra"] in ids, it["id"]
    if "base" in it:
        # o dispositivo curto só pode sair de referência já conferida da regra apontada
        # (item sem regra, como o da numeração do processo, cita referência conferida do banco)
        conferidas = it.pop("_base_refs")
        assert conferidas, it["id"]
        for rid in conferidas:
            assert REFS[rid]["verificado"], (it["id"], rid)
            assert not it.get("regra") or rid in refs_da_regra[it["regra"]], (it["id"], rid)
    assert "url" not in it or it["url"].startswith("https://"), it["id"]

ids_do_glossario = [t["id"] for t in GLOSSARIO]
assert len(ids_do_glossario) == len(set(ids_do_glossario))
for t in GLOSSARIO:
    assert 0 < len(t["curto"]) <= 90, (t["id"], len(t["curto"]))
    assert 1 <= frases(t["texto"]) <= 3, t["id"]
    assert t.get("regra") is None or t["regra"] in ids, t["id"]

usadas = {rid for conjunto in refs_da_regra.values() for rid in conjunto}
catalogo = {
    "versao": 1,
    "conferido_em": CONFERIDO_EM,
    "aviso": "Resumos para triagem, não transcrições da lei. Cada referência traz o link da fonte. Legislação e "
             "jurisprudência mudam: confira a redação vigente e o inteiro teor antes de usar.",
    "legenda": {
        "verificado": "Teor conferido durante a pesquisa em reprodução do texto ou em fonte oficial; o link aponta para "
                      "a fonte, que deve ser consultada antes de citar.",
        "nao_verificado": "Referência a conferir no texto oficial antes de usar.",
        "conferencia": "Quando vale \"busca\", o teor foi visto em resultado de busca na internet, em reprodução do "
                       "texto, sem abrir a página oficial indicada no link (caso das referências incluídas em "
                       "30/12/2026): releia o dispositivo na fonte antes de citar.",
        "fonte_oficial": "Indica se o link é de site oficial (Planalto, Câmara, tribunais, CNJ, Caixa). Quando não é, "
                         "confira o inteiro teor no site do tribunal.",
        "controversia": "Quando a regra ou a referência é controvertida, uma linha diz qual é o ponto em discussão.",
        "por_que_partes": "O texto de por_que_importa dividido em partes. Cada parte diz a que tipos de venda se "
                          "aplica; sem indicação, vale para todos. O mesmo formato vale em o_que_fazer_partes, em_resumo_partes "
                          "(de em_resumo) e o_que_e_partes (de resumo).",
        "ramos": "Regra, referência ou item que só vale para o leilão judicial daquele ramo da Justiça (estadual, "
                 "trabalho ou federal).",
    },
    "regras": regras,
    "checklist": CHECKLIST,
    "custos": CUSTOS,
    "glossario": GLOSSARIO,
}
referencias = {"versao": 1, "conferido_em": CONFERIDO_EM, "aviso": catalogo["aviso"],
               "referencias": sorted(REFS.values(), key=lambda r: r["id"])}

for nome, obj in (("regras.json", catalogo), ("referencias.json", referencias)):
    texto = json.dumps(obj, ensure_ascii=False, indent=1) + "\n"
    assert "\u2014" not in texto and "\u2013" not in texto, nome
    assert "http://" not in texto, nome
    SAIDA.mkdir(parents=True, exist_ok=True)
    (SAIDA / nome).write_text(texto, encoding="utf-8")
    print(nome, len(texto.encode("utf-8")), "bytes")

print("regras:", len(regras), "| referências no banco:", len(REFS), "| usadas em regras:", len(usadas),
      "| não usadas:", sorted(set(REFS) - usadas))
nv = sorted({b["id"] for r in regras for b in r["base_legal"] if not b["verificado"]})
print("base legal a conferir:", nv)
print("itens de lista:", len(CHECKLIST), "| termos do glossário:", len(GLOSSARIO))
