"""Gera o catálogo jurídico da due diligence: collector/garimpo/dd/regras.json e referencias.json.

Entradas: as fichas de verificação em docs/pesquisa/ (cada afirmação com dispositivo, fonte, trecho
conferido e observações), as referências adicionais conferidas em 29/12/2026 e as regras escritas aqui.
As fichas verificacao-ramos.json (Justiça do Trabalho, execução fiscal e indisponibilidade) e
verificacao-enderecos.json (endereços da lista de verificação) foram conferidas em 30/12/2026. As referências
sobre supressão de vegetação nativa (Lei 11.428/2006 e arts. 3º, VI, e 26 da Lei 12.651/2012) são de 01/01/2027.
Também em 01/01/2027 as páginas do Planalto citadas foram abertas por inteiro e cada dispositivo foi relido na
redação vigente: o registro está em docs/pesquisa/conferencia-oficial.json, que traz ainda o rótulo e a nota
corrigidos das referências vindas das fichas (ver a seção 2-A deste arquivo).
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
CONFERIDO_EM = "2027-01-01"  # data da última conferência (ver o texto acima)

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
DAS_FICHAS = frozenset(REFS)  # o texto destas se corrige em conferencia-oficial.json; o das demais, neste arquivo

# Endereços da lista de verificação conferidos na pesquisa: id -> (endereço, confirmado).
ENDERECOS = {x["id"]: (x["fonte_url"], x["status"] == "confirmado")
             for x in json.loads((NOTAS / "verificacao-enderecos.json").read_text(encoding="utf-8"))}

# Ajustes de redação: tira dos textos exibidos as anotações de bastidor da pesquisa.
REFS["lei5868-8-par3-nulidade"]["ref"] = "Lei 5.868/1972, art. 8º, § 3º (redação da Lei 10.267/2001)"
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
    "os créditos tributários relativos a impostos cujo fato gerador seja a propriedade, o domínio útil ou a posse de "
    "imóvel, a taxas pela prestação de serviços referentes ao imóvel e a contribuições de melhoria sub-rogam-se na "
    "pessoa do adquirente, salvo quando constar do título a prova da quitação; na arrematação em hasta pública, a "
    "sub-rogação ocorre sobre o preço (parágrafo único).", True,
    "Vale para ITR e IPTU. Não alcança, por si, dívidas não tributárias (condomínio, associação).")
lei("cflorestal-2-par2", "Lei 12.651/2012 (Código Florestal), art. 2º, § 2º", PL + "_ato2011-2014/2012/lei/l12651.htm",
    "as obrigações previstas na lei têm natureza real e são transmitidas ao sucessor, de qualquer natureza, no caso "
    "de transferência de domínio ou posse do imóvel rural.", True)
lei("cflorestal-12", "Lei 12.651/2012, art. 12, caput e incisos I e II", PL + "_ato2011-2014/2012/lei/l12651.htm",
    "todo imóvel rural deve manter área com cobertura de vegetação nativa, a título de reserva legal, sem prejuízo "
    "das normas sobre áreas de preservação permanente; fora da Amazônia Legal o percentual mínimo é de 20% da área "
    "do imóvel (inciso II). O caput excetua os casos do art. 68 da própria lei.", True,
    BUSCA + "o inciso II (\"localizado nas demais regiões do País: 20% (vinte por cento)\") apareceu no texto "
    "atualizado da Câmara dos Deputados; do caput só apareceu o trecho da ressalva (\"excetuados os casos previstos "
    "no art.\"), cortado antes do número do artigo.", conferencia="busca")
lei("cflorestal-4", "Lei 12.651/2012, art. 4º", PL + "_ato2011-2014/2012/lei/l12651.htm",
    "define as áreas de preservação permanente, em zonas rurais ou urbanas: entre outras, as faixas marginais de "
    "cursos d'água naturais perenes e intermitentes, excluídos os efêmeros (largura mínima de 30 a 500 metros, "
    "conforme a largura do curso; 30 metros para cursos com menos de 10 metros de largura), o entorno de nascentes e olhos d'água perenes (raio mínimo de 50 metros), as encostas com declividade "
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
# Supressão de vegetação nativa (01/01/2027). A Lei 11.428/2006 foi lida na página do Planalto com ferramenta de
# leitura de páginas: a conferência foi do conteúdo de cada dispositivo, não de cada palavra. Da Lei 12.651/2012, a
# página veio cortada depois do art. 7º.
LIDA_EM_2027 = ("Conteúdo conferido em 01/01/2027 na página do Planalto, aberta com ferramenta de leitura de páginas "
                "(conferência do conteúdo do dispositivo, não de cada palavra).")
MATA = PL + "_ato2004-2006/2006/lei/l11428.htm"
lei("cflorestal-3-vi", "Lei 12.651/2012, art. 3º, inciso VI", PL + "_ato2011-2014/2012/lei/l12651.htm",
    "define uso alternativo do solo como a substituição de vegetação nativa e formações sucessoras por outras "
    "coberturas do solo, como atividades agropecuárias, industriais, de geração e transmissão de energia, de "
    "mineração e de transporte, assentamentos urbanos ou outras formas de ocupação humana.", True, LIDA_EM_2027)
lei("cflorestal-26", "Lei 12.651/2012, art. 26, caput", PL + "_ato2011-2014/2012/lei/l12651.htm",
    "a supressão de vegetação nativa para uso alternativo do solo depende do cadastramento do imóvel no CAR e de "
    "autorização prévia do órgão estadual competente do Sisnama.", True,
    "Conferido em 01/01/2027 por busca na internet, sem abrir a página oficial: o caput apareceu em reprodução da "
    "lei em site jurídico (fonte secundária). A tentativa de leitura da página do Planalto devolveu o texto cortado "
    "antes do art. 26; o resumo automático do restante da página coincide com o caput e indica os §§ 1º e 2º como "
    "vetados. Os parágrafos não são citados.", conferencia="busca")
lei("mata-atlantica-11", "Lei 11.428/2006 (Lei da Mata Atlântica), art. 11", MATA,
    "veda o corte e a supressão de vegetação primária ou nos estágios avançado e médio de regeneração quando a "
    "vegetação abrigar espécies ameaçadas de extinção cuja sobrevivência fique em risco, proteger mananciais ou "
    "prevenir e controlar erosão, formar corredores entre remanescentes de vegetação primária ou secundária em "
    "estágio avançado, proteger o entorno de unidades de conservação ou tiver excepcional valor paisagístico "
    "reconhecido pelos órgãos executivos competentes do Sisnama (inciso I), ou quando o proprietário ou posseiro não "
    "cumprir a legislação ambiental (inciso II).", True, LIDA_EM_2027)
lei("mata-atlantica-14", "Lei 11.428/2006, art. 14, caput", MATA,
    "a supressão de vegetação primária e de vegetação secundária em estágio avançado de regeneração só pode ser "
    "autorizada em caso de utilidade pública; a de vegetação secundária em estágio médio, em caso de utilidade "
    "pública ou de interesse social; em todos os casos, com motivação em procedimento administrativo próprio e "
    "quando não houver alternativa técnica e locacional ao empreendimento. O caput ressalva hipóteses dos arts. 30 e "
    "31 da própria lei.", True,
    LIDA_EM_2027 + " Os §§ 1º e 2º do artigo constam na página como revogados pela Lei 15.190/2025 e não são citados.")
lei("mata-atlantica-17", "Lei 11.428/2006, art. 17, caput e § 2º", MATA,
    "o corte ou a supressão de vegetação primária ou secundária nos estágios médio ou avançado de regeneração, quando "
    "autorizados, ficam condicionados a compensação ambiental, com a destinação de área equivalente à desmatada, com "
    "as mesmas características ecológicas, na mesma bacia hidrográfica e, sempre que possível, na mesma microbacia; "
    "nos casos dos arts. 30 e 31, a área deve ficar no mesmo Município ou região metropolitana. A compensação não se "
    "aplica aos casos do inciso III do art. 23 nem ao corte ou à supressão ilegais (§ 2º).", True, LIDA_EM_2027)
lei("mata-atlantica-23", "Lei 11.428/2006, art. 23", MATA,
    "o corte, a supressão e a exploração de vegetação secundária em estágio médio de regeneração só são autorizados "
    "em caráter excepcional, para obras, atividades ou projetos de utilidade pública ou de interesse social, pesquisa "
    "científica e práticas preservacionistas (inciso I); para atividades do pequeno produtor rural e de populações "
    "tradicionais imprescindíveis à subsistência (inciso III); e em hipóteses do art. 31 da lei (inciso IV). O inciso "
    "II foi vetado.", True, LIDA_EM_2027)
lei("mata-atlantica-25", "Lei 11.428/2006, art. 25, caput e parágrafo único", MATA,
    "o corte, a supressão e a exploração de vegetação secundária em estágio inicial de regeneração são autorizados "
    "pelo órgão estadual competente; nos Estados em que a vegetação remanescente do bioma for inferior a 5% da área "
    "original, aplica-se a esse estágio o regime do estágio médio, ressalvadas as áreas urbanas e regiões "
    "metropolitanas.", True, LIDA_EM_2027)
lei("cnj-res65-1", "Resolução CNJ 65/2008, art. 1º, caput e § 4º", "https://atos.cnj.jus.br/atos/detalhar/119",
    "institui a numeração única dos processos, no formato NNNNNNN-DD.AAAA.J.TR.OOOO; o campo J, de um dígito, "
    "identifica o órgão ou segmento do Poder Judiciário: 4 para a Justiça Federal, 5 para a Justiça do Trabalho e 8 "
    "para a Justiça dos Estados e do Distrito Federal e Territórios.", True,
    BUSCA + "a estrutura do número (art. 1º) apareceu em resultado do texto compilado no portal de atos do CNJ; os "
    "códigos 5 e 8 do campo J apareceram em tabela de implantação do TJSP e o código 4 em página do TRF3.",
    conferencia="busca")
lei("cc-504", "Código Civil (Lei 10.406/2002), art. 504, caput e parágrafo único", PL + "leis/2002/l10406compilada.htm",
    "o condômino de coisa indivisível não pode vender a sua parte a estranhos se outro consorte a quiser, tanto por "
    "tanto; o condômino a quem não se der conhecimento da venda pode, depositando o preço, haver para si a parte "
    "vendida a estranhos, se o requerer em 180 dias, sob pena de decadência (caput); sendo muitos os condôminos, "
    "prefere o que tiver benfeitorias de maior valor e, na falta de benfeitorias, o de quinhão maior (parágrafo "
    "único).", True)
lei("cc-1322", "Código Civil, art. 1.322, caput e parágrafo único", PL + "leis/2002/l10406compilada.htm",
    "quando a coisa é indivisível e os consortes não querem adjudicá-la a um só, indenizando os outros, ela é vendida "
    "e o apurado é repartido; na venda, em condições iguais de oferta, prefere-se o condômino ao estranho e, entre os "
    "condôminos, o que tiver na coisa benfeitorias mais valiosas e, não as havendo, o de quinhão maior (caput); se "
    "nenhum condômino tem benfeitorias e todos participam em partes iguais, faz-se licitação entre estranhos e, antes "
    "de adjudicada a coisa, licitação entre os condôminos, preferindo, em condições iguais, o condômino ao estranho "
    "(parágrafo único).", True,
    "Em 30/12/2026 a busca na internet exibiu literalmente só o início do artigo (\"Quando a coisa for indivisível, "
    "e os consortes não quiserem adjudicá-la a um só\"), em publicação da Câmara dos Deputados; a venda, a repartição "
    "do apurado e a preferência do condômino vieram em resumo da ferramenta de busca, no mesmo sentido da nota. "
    "Conferir a redação completa no texto oficial.")
lei("cc-1314-1320", "Código Civil, arts. 1.314 e 1.320, caput e §§ 1º a 3º", PL + "leis/2002/l10406compilada.htm",
    "cada condômino pode usar a coisa conforme a destinação, defender a posse e alienar ou gravar a sua parte ideal "
    "(art. 1.314); nenhum condômino pode alterar a destinação da coisa comum nem dar posse, uso ou gozo dela a "
    "estranhos sem o consenso dos outros (art. 1.314, parágrafo único); a todo tempo o condômino pode exigir a "
    "divisão da coisa comum (art. 1.320), mas os condôminos podem acordar a indivisão por até 5 anos, prorrogáveis "
    "(§ 1º), e o doador ou o testador pode estabelecê-la por até 5 anos (§ 2º); havendo graves razões, o juiz pode "
    "determinar a divisão antes do prazo (§ 3º).", True,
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

# Referências criadas em 01/01/2027 a partir da leitura das páginas oficiais (ver a seção 2-A).
lei("ctn-123", "CTN, art. 123", PL + "leis/l5172compilado.htm",
    "salvo disposição de lei em contrário, as convenções particulares sobre a responsabilidade pelo pagamento de "
    "tributos não podem ser opostas à Fazenda Pública para modificar a definição legal do sujeito passivo da "
    "obrigação tributária.", True)
lei("ctn-38", "CTN, art. 38, caput e §§ 1º a 3º (parágrafos incluídos pela Lei Complementar 227/2026)",
    PL + "leis/l5172compilado.htm",
    "a base de cálculo do imposto sobre a transmissão é o valor venal dos bens ou direitos transmitidos (caput); "
    "considera-se valor venal o valor pelo qual o bem ou direito seria negociado à vista, em condições normais de "
    "mercado (§ 1º), estimado por critérios técnicos, como a análise de preços praticados no mercado imobiliário "
    "(§ 2º); o município deve divulgar os critérios usados para estimar o valor venal, que o contribuinte pode "
    "contestar com avaliação contraditória, em procedimento específico, nos termos da legislação municipal (§ 3º).",
    True)
lei("ctn-42", "CTN, art. 42", PL + "leis/l5172compilado.htm",
    "contribuinte do imposto sobre a transmissão é qualquer das partes na operação tributada, como dispuser a lei.",
    True)
lei("cpc-995", "CPC, art. 995, caput e parágrafo único", PL + "_ato2015-2018/2015/lei/l13105.htm",
    "os recursos não impedem a eficácia da decisão, salvo disposição legal ou decisão judicial em sentido diverso "
    "(caput); o relator pode suspender a eficácia da decisão recorrida se da imediata produção de seus efeitos houver "
    "risco de dano grave, de difícil ou impossível reparação, e ficar demonstrada a probabilidade de provimento do "
    "recurso (parágrafo único).", True)
lei("cpc-1019-i", "CPC, art. 1.019, caput e inciso I", PL + "_ato2015-2018/2015/lei/l13105.htm",
    "recebido o agravo de instrumento no tribunal, o relator pode, em 5 dias, atribuir efeito suspensivo ao recurso "
    "ou deferir, em antecipação de tutela, total ou parcialmente, a pretensão recursal, comunicando a decisão ao "
    "juiz.", True)
lei("lrp-250-251", "Lei 6.015/1973, arts. 250, I a III, e 251", PL + "leis/l6015compilada.htm",
    "o cancelamento é feito em cumprimento de decisão judicial transitada em julgado, a requerimento unânime das "
    "partes que participaram do ato registrado, se capazes, com firmas reconhecidas, ou a requerimento do "
    "interessado, instruído com documento hábil (art. 250, I a III); o cancelamento de hipoteca só pode ser feito à "
    "vista de autorização expressa ou quitação outorgada pelo credor ou seu sucessor, em razão de procedimento "
    "administrativo ou contencioso no qual o credor tenha sido intimado, ou na conformidade da legislação das "
    "cédulas hipotecárias (art. 251, I a III).", True)
lei("cflorestal-7-17", "Lei 12.651/2012, arts. 7º, caput e §§ 1º e 2º, 8º, caput, e 17, caput",
    PL + "_ato2011-2014/2012/lei/l12651.htm",
    "a vegetação situada em área de preservação permanente deve ser mantida pelo proprietário, possuidor ou ocupante "
    "a qualquer título (art. 7º, caput); se foi suprimida, há obrigação de recompor, ressalvados os usos autorizados "
    "na lei (§ 1º), obrigação de natureza real, transmitida ao sucessor na transferência de domínio ou posse (§ 2º); "
    "a intervenção ou a supressão de vegetação nativa em área de preservação permanente só ocorre nas hipóteses de "
    "utilidade pública, de interesse social ou de baixo impacto ambiental previstas na lei (art. 8º, caput); a "
    "reserva legal deve ser conservada com cobertura de vegetação nativa (art. 17, caput).", True)
lei("dec59566-22-32", "Decreto 59.566/1966, arts. 22, caput e §§ 1º a 3º, e 32", PL + "decreto/antigos/d59566.htm",
    "em igualdade de condições com terceiros, o arrendatário tem preferência à renovação do arrendamento, e o "
    "arrendador deve notificá-lo das propostas recebidas até seis meses antes do vencimento do contrato (art. 22, "
    "caput); sem a notificação, o contrato considera-se automaticamente renovado, salvo se o arrendatário, nos 30 dias "
    "seguintes ao fim do prazo para a notificação, manifestar desistência ou formular nova proposta (§ 1º; o Estatuto "
    "da Terra, art. 95, IV, em redação posterior, ressalva a desistência ou a nova proposta do arrendador); esses "
    "direitos não prevalecem se, até seis meses antes do vencimento do contrato, o arrendador declarar, por "
    "notificação, a intenção de retomar o imóvel para explorá-lo diretamente ou por descendente seu (§ 2º); as "
    "notificações são feitas por carta, através do Registro de Títulos e Documentos da comarca da situação do imóvel, "
    "ou por requerimento judicial (§ 3º); o despejo só é concedido nos casos do art. 32, entre eles o término do "
    "prazo contratual ou de sua renovação (I), a falta de pagamento (III) e o pedido de retomada, comprovada em juízo "
    "a sinceridade do pedido (VIII).", True)

# Referências criadas na mesma data, depois da conferência independente dos textos das regras.
lei("cc-448-457", "Código Civil, arts. 448, 449 e 457", PL + "leis/2002/l10406compilada.htm",
    "as partes podem, por cláusula expressa, reforçar, diminuir ou excluir a responsabilidade pela evicção (art. "
    "448); mesmo com a cláusula que exclui a garantia, se a evicção ocorrer, o evicto tem direito a receber o preço "
    "que pagou pela coisa, se não soube do risco da evicção ou, dele informado, não o assumiu (art. 449); o "
    "adquirente não pode demandar pela evicção se sabia que a coisa era alheia ou litigiosa (art. 457).", True)
lei("cc-1345", "Código Civil, arts. 1.345 e 1.358-A, § 2º, I (inciso incluído pela Lei 14.382/2022)",
    PL + "leis/2002/l10406compilada.htm",
    "o adquirente de unidade responde pelos débitos do alienante em relação ao condomínio, inclusive multas e juros "
    "moratórios (art. 1.345); ao condomínio de lotes aplica-se, no que couber, o disposto sobre condomínio edilício, "
    "respeitada a legislação urbanística (art. 1.358-A, § 2º, I).", True)
lei("cpc-1012", "CPC, art. 1.012, caput e §§ 1º, III e V, 3º e 4º", PL + "_ato2015-2018/2015/lei/l13105.htm",
    "a apelação tem efeito suspensivo (caput); começa a produzir efeitos imediatamente depois de publicada, entre "
    "outras, a sentença que extingue sem resolução do mérito ou julga improcedentes os embargos do executado (§ 1º, "
    "III) e a que confirma, concede ou revoga tutela provisória (§ 1º, V); nesses casos, o efeito suspensivo pode ser "
    "pedido ao tribunal ou ao relator (§ 3º), e o relator pode suspender a eficácia da sentença se o apelante "
    "demonstrar a probabilidade de provimento do recurso ou se, sendo relevante a fundamentação, houver risco de dano "
    "grave ou de difícil reparação (§ 4º).", True)
lei("lei9514-27-par7-8", "Lei 9.514/1997, art. 27, §§ 7º e 8º (incluídos pela Lei 10.931/2004)", PL + "leis/l9514.htm",
    "se o imóvel estiver locado, a locação pode ser denunciada com prazo de 30 dias para desocupação, salvo se tiver "
    "havido aquiescência por escrito do fiduciário; a denúncia deve ser feita em 90 dias, contados da consolidação da "
    "propriedade no fiduciário, e essa condição deve constar expressamente de cláusula contratual específica, "
    "destacada das demais por sua apresentação gráfica (§ 7º); o fiduciante responde pelos impostos, taxas, "
    "contribuições condominiais e outros encargos que recaiam sobre o imóvel até a data em que o fiduciário for "
    "imitido na posse (§ 8º).", True)
lei("lei9514-27-par11-12", "Lei 9.514/1997, art. 27, §§ 11 e 12 (incluídos pela Lei 14.711/2023)", PL + "leis/l9514.htm",
    "os direitos reais de garantia e as constrições, inclusive penhoras, arrestos, bloqueios e indisponibilidades de "
    "qualquer natureza, que incidem sobre o direito real de aquisição do fiduciante não impedem a consolidação da "
    "propriedade no patrimônio do credor fiduciário nem a venda do imóvel para realização da garantia (§ 11); nesse "
    "caso, os titulares desses direitos ou constrições sub-rogam-se no direito do fiduciante ao saldo que "
    "eventualmente restar do produto da venda (§ 12).", True)
lei("lei9514-37b", "Lei 9.514/1997, art. 37-B (incluído pela Lei 10.931/2004)", PL + "leis/l9514.htm",
    "é considerada ineficaz, e sem qualquer efeito perante o fiduciário ou seus sucessores, a contratação ou a "
    "prorrogação de locação de imóvel alienado fiduciariamente por prazo superior a um ano sem concordância por "
    "escrito do fiduciário.", True)
lei("et-95", "Lei 4.504/1964 (Estatuto da Terra), art. 95, I, IV, V e VIII (incisos IV, V e VIII na redação da Lei "
    "11.443/2007)", PL + "leis/l4504.htm",
    "os prazos de arrendamento terminam sempre depois de ultimada a colheita (I); em igualdade de condições com "
    "estranhos, o arrendatário tem preferência à renovação, e o proprietário deve notificá-lo extrajudicialmente das "
    "propostas existentes até seis meses antes do vencimento do contrato; sem a notificação, o contrato considera-se "
    "automaticamente renovado, desde que o arrendador, nos 30 dias seguintes, não manifeste desistência ou formule "
    "nova proposta, mediante registro das declarações no Registro de Títulos e Documentos (IV); esses direitos não "
    "prevalecem se, no prazo de seis meses antes do vencimento, o proprietário declarar, por notificação "
    "extrajudicial, a intenção de retomar o imóvel para explorá-lo diretamente ou por descendente seu (V); ao termo "
    "do contrato, o arrendatário tem direito à indenização das benfeitorias necessárias e úteis e, enquanto não for "
    "indenizado, pode permanecer no imóvel (VIII).", True)
lei("cflorestal-61a", "Lei 12.651/2012, art. 61-A, caput e §§ 1º a 8º, 11 e 12 (incluído pela Lei 12.727/2012)",
    PL + "_ato2011-2014/2012/lei/l12651.htm",
    "nas áreas de preservação permanente é autorizada, exclusivamente, a continuidade das atividades "
    "agrossilvipastoris, de ecoturismo e de turismo rural em áreas rurais consolidadas até 22 de julho de 2008 "
    "(caput); ao longo de cursos d'água naturais, é obrigatório recompor faixas marginais de 5 metros nos imóveis de "
    "até 1 módulo fiscal, de 8 metros nos de mais de 1 até 2 módulos e de 15 metros nos de mais de 2 até 4 módulos, "
    "qualquer que seja a largura do curso d'água (§§ 1º a 3º), e, nos imóveis maiores, conforme o Programa de "
    "Regularização Ambiental, entre 20 e 100 metros (§ 4º); no entorno de nascentes e olhos d'água perenes, o raio "
    "mínimo a recompor é de 15 metros (§ 5º); há medidas próprias para lagos e lagoas naturais e para veredas (§§ 6º e "
    "7º); considera-se a área que o imóvel tinha em 22 de julho de 2008 (§ 8º); as atividades devem observar os "
    "critérios técnicos de conservação do solo e da água indicados no Programa de Regularização Ambiental, e é vedada "
    "a conversão de novas áreas para uso alternativo do solo nesses locais (§ 11); admite-se manter residências e a "
    "infraestrutura associada a essas atividades, inclusive o acesso a elas, desde que não estejam em área que "
    "ofereça risco à vida ou à integridade física das pessoas (§ 12).", True)
lei("cflorestal-67-68", "Lei 12.651/2012, arts. 67 e 68, caput e § 1º", PL + "_ato2011-2014/2012/lei/l12651.htm",
    "nos imóveis rurais que tinham, em 22 de julho de 2008, até 4 módulos fiscais e vegetação nativa em percentual "
    "inferior ao do art. 12, a reserva legal é constituída pela área ocupada com a vegetação nativa existente naquela "
    "data, vedadas novas conversões para uso alternativo do solo (art. 67); quem suprimiu vegetação nativa "
    "respeitando os percentuais de reserva legal da legislação em vigor à época da supressão é dispensado de promover "
    "recomposição, compensação ou regeneração para os percentuais da lei atual (art. 68, caput), situação que pode "
    "ser provada por documentos e pelos demais meios de prova admitidos em direito (§ 1º).", True)
lei("mata-atlantica-20-21", "Lei 11.428/2006, arts. 20 e 21", MATA,
    "o corte e a supressão da vegetação primária do bioma Mata Atlântica só são autorizados em caráter excepcional, "
    "quando necessários a obras, projetos ou atividades de utilidade pública, pesquisas científicas e práticas "
    "preservacionistas (art. 20, caput), e, no caso de utilidade pública, com estudo prévio de impacto ambiental "
    "(parágrafo único); o corte, a supressão e a exploração da vegetação secundária em estágio avançado de "
    "regeneração só são autorizados em caráter excepcional, para obras, atividades ou projetos de utilidade pública, "
    "pesquisa científica e práticas preservacionistas (art. 21, I), e nos casos do inciso I do art. 30 (art. 21, "
    "III).", True)
lei("mata-atlantica-30-31", "Lei 11.428/2006, arts. 30 e 31", MATA,
    "nas regiões metropolitanas e áreas urbanas assim consideradas em lei, é vedada a supressão de vegetação primária "
    "para fins de loteamento ou edificação (art. 30, caput); a de vegetação secundária em estágio avançado de "
    "regeneração depende de prévia autorização do órgão estadual e só é admitida, para loteamento ou edificação, em "
    "perímetro urbano aprovado até o início de vigência da lei, em empreendimento que garanta a preservação de no "
    "mínimo 50% da área coberta por essa vegetação (art. 30, I), sendo vedada nos perímetros urbanos aprovados depois "
    "(art. 30, II); o loteamento ou a edificação em área de vegetação secundária em estágio médio de regeneração "
    "dependem de prévia autorização do órgão estadual e devem obedecer ao plano diretor e às demais normas aplicáveis "
    "(art. 31, caput), com preservação de no mínimo 30% da área coberta por essa vegetação nos perímetros urbanos "
    "aprovados até o início de vigência da lei (§ 1º) e de no mínimo 50% nos delimitados depois (§ 2º). A lei entrou "
    "em vigor na data da publicação, 26/12/2006 (art. 51).", True)
lei("dec4449-8", "Decreto 4.449/2002, art. 8º, caput e parágrafo único (redação do Decreto 9.311/2018)",
    PL + "decreto/2002/d4449.htm",
    "os custos financeiros de que tratam o § 3º do art. 176 e o § 3º do art. 225 da Lei 6.015/1973 compreendem os "
    "valores cobrados pelo INCRA para a certificação dos trabalhos técnicos (caput); a isenção não dispensa o "
    "interessado de promover, a suas expensas, a medição de sua propriedade, com os requisitos técnicos do art. 9º "
    "(parágrafo único).", True)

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

# --- 2-A. Leitura das páginas oficiais (01/01/2027) --------------------------------------------
# As páginas do Planalto citadas pelo catálogo foram abertas por inteiro e cada dispositivo foi relido na redação
# vigente (registro em docs/pesquisa/conferencia-oficial.json). Para as referências listadas lá, a leitura oficial
# prevalece sobre o estado anterior, esteja ele nas fichas ou nas chamadas de lei() acima: o link passa a ser o da
# página lida, a referência fica verificada, perde o selo de "busca" e ganha a data da leitura ("oficial_em"); a
# observação guarda o que mudou e a anotação anterior. O arquivo também traz o rótulo e a nota corrigidos das
# referências vindas das fichas, que ficam como registro da pesquisa; as referências escritas neste arquivo se
# corrigem aqui mesmo.
OFICIAL = json.loads((NOTAS / "conferencia-oficial.json").read_text(encoding="utf-8"))
LIDA_EM = "{2}/{1}/{0}".format(*OFICIAL["data"].split("-"))
PAGINAS_LIDAS = {p["url"] for p in OFICIAL["paginas"]}
LIDAS_NA_FONTE: set[str] = set()


def _mesma_pagina(a: str, b: str) -> bool:
    """Compara endereços sem olhar maiúsculas nem a falta do "www" (grafias antigas do mesmo endereço)."""
    def limpa(u: str) -> str:
        return u.lower().replace("://planalto.gov.br", "://www.planalto.gov.br")
    return limpa(a) == limpa(b)


for x in OFICIAL["referencias"]:
    rid = x["id"]
    assert rid in REFS and rid not in LIDAS_NA_FONTE, rid
    r = REFS[rid]
    assert r["tipo"] != "jurisprudencia", rid
    assert x["resultado"] in ("confere", "corrigida", "nova"), rid
    assert x["pagina"] in PAGINAS_LIDAS and x["pagina"].startswith(PL), rid
    assert ("o_que_mudou" in x) == (x["resultado"] == "corrigida"), rid
    assert (x["resultado"] == "nova") <= (rid not in DAS_FICHAS), rid
    # o texto de referência escrita no gerador se corrige no gerador, para não haver duas fontes
    assert not ({"ref", "nota"} & set(x)) or rid in DAS_FICHAS, rid
    for campo in ("ref", "nota"):
        if campo in x:
            r[campo] = x[campo]
    assert r["nota"].startswith("Resumo: "), rid
    obs = [f"Teor conferido em {LIDA_EM} no texto oficial: página do Planalto aberta por inteiro no navegador do "
           "ambiente, dispositivo relido na redação vigente."]
    if x["resultado"] == "corrigida":
        obs.append("Corrigido na leitura: " + x["o_que_mudou"])
    if x.get("observacao"):
        obs.append(x["observacao"])
    if not _mesma_pagina(r["url"], x["pagina"]):
        obs.append("Link anterior: " + r["url"])
    if r["obs"]:
        obs.append("Anotação da pesquisa anterior: " + r["obs"])
    r.update(url=x["pagina"], verificado=True, fonte_oficial=True, oficial_em=OFICIAL["data"], obs=" ".join(obs))
    r.pop("conferencia", None)
    LIDAS_NA_FONTE.add(rid)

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
SO_NA_VENDA_DO_BANCO = ["venda_direta", "licitacao"]
# Regra e modalidade em que nenhuma frase de por_que se aplica: a tela e o motor mostram o texto inteiro.
SEM_PARTE_PROPRIA = {("preco_vil_risco", "venda_direta"), ("preco_vil_risco", "licitacao")}

# Alcance de cada referência: a modalidade de venda e, no leilão judicial, o ramo da Justiça em que
# ela vale. Uma regra pode trocar o alcance de uma referência escrevendo (id, {"modalidades": [...]}).
SO_JUDICIAL = {"stj-tema-1134", "stj-remicao-ate-auto", "cnj-res236-7", "lrp-225-par3-autos-judiciais"}
SO_EXTRAJUDICIAL = {"stj-leilao-intimacao-pessoal", "stj-tema-1288", "stf-tema-982", "stj-resp-2096465",
                    "stj-resp-2167979", "caixa-debitos-leilao"}
SO_TRABALHO = {"tst-in39-3-XX"}
# A Lei 6.830/1980 rege a cobrança da dívida ativa da União, dos Estados, do Distrito Federal e dos Municípios (art.
# 1º): a execução fiscal corre na Justiça Federal ou na Estadual. Só o art. 98 da Lei 8.212/1991 é próprio da dívida
# ativa do INSS e da União.
SO_EXECUCAO_FISCAL = {"stj-sumula-121", "stj-sumula-128"}
SO_DIVIDA_ATIVA_DA_UNIAO = {"lei8212-98"}


def alcance_padrao(rid: str) -> dict:
    if rid.startswith("clt-") or rid in SO_TRABALHO:
        return {"modalidades": ["judicial"], "ramos": ["trabalho"]}
    if rid.startswith("lef-") or rid in SO_EXECUCAO_FISCAL:
        return {"modalidades": ["judicial"], "ramos": ["estadual", "federal"]}
    if rid in SO_DIVIDA_ATIVA_DA_UNIAO:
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
    "lrp-225-par3-autos-judiciais": "Discute-se, na prática, se a falta do memorial georreferenciado impede a "
                                    "penhora, o leilão e o registro da carta: muitas execuções vendem o imóvel com "
                                    "a descrição da matrícula, embora o Decreto 5.570/2005, art. 2º, exija a "
                                    "identificação georreferenciada de imediato nas ações ajuizadas a partir de "
                                    "sua publicação.",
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
          ["Quem arremata fração ideal torna-se condômino de terceiros: não recebe área certa nem matrícula própria. "
           "Pode usar o imóvel conforme a sua destinação e vender a sua parte (em coisa indivisível, com preferência "
           "dos demais condôminos), mas depende do consenso deles para mudar a destinação ou dar a posse a estranhos "
           "(Código Civil, arts. 504 e 1.314). Para ter área exclusiva, precisa de divisão amigável ou judicial ou da "
           "extinção do condomínio. Em imóvel rural, a divisão, em regra, só é possível se cada parte respeitar o "
           "módulo do imóvel ou a fração mínima de parcelamento do município, o que for menor, salvo as exceções da "
           "lei (Lei 5.868/1972, art. 8º).",
           ("No leilão judicial, quando o bem é indivisível e a penhora alcança só a cota do executado, o CPC manda "
            "alienar o todo e reservar ao coproprietário a parte dele no preço: confira no edital qual é o caso.",
            SO_NO_JUDICIAL)],
          ["Confirmar no edital e na matrícula qual percentual é alienado e quem são os demais condôminos. Verificar se "
           "o imóvel comporta divisão acima da fração mínima de parcelamento. Conferir se os demais condôminos foram "
           "avisados da venda, porque têm preferência em igualdade de condições.",
           ("Na venda fora do processo judicial, em imóvel indivisível, o condômino a quem não se deu conhecimento da "
            "venda pode depositar o preço e ficar com a parte vendida, se o pedir em 180 dias (Código Civil, art. 504).",
            FORA_DO_JUDICIAL),
           ("No leilão judicial, conferir no processo se o coproprietário foi cientificado com pelo menos 5 dias de "
            "antecedência (CPC, arts. 843, § 1º, e 889, II).", SO_NO_JUDICIAL),
           "Para casa de campo, só avançar com plano claro de saída (compra das demais cotas ou divisão)."],
          ["cpc-843", "cpc-889", "cpc-894", "cc-504", "cc-1322", "cc-1314-1320", "lei5868-8-caput-fmp",
           "lei5868-8-par4-excecoes", "et-65-indivisibilidade"], sinal="fracao_ideal"),
    regra("direitos_possessorios", "titulo", "critico",
          "Há indicação de venda de direitos possessórios (posse, sem propriedade registrada)",
          "Há indicação de que a venda é da posse ou de direitos sobre o imóvel, não da propriedade registrada. Nesse "
          "caso não há registro de propriedade em nome de quem compra.",
          "Se a venda for só da posse, você não compra a propriedade: o imóvel não passa para o seu nome no "
          "cartório e o dono registrado pode reclamar a área. Só vale a pena pesquisando muito e contando com um "
          "processo longo de regularização.",
          # redação sem termos próprios do leilão judicial: a regra vale para todo tipo de venda
          "Quem adquire direitos possessórios não adquire a propriedade: fica exposto a reivindicação do proprietário "
          "registral e a disputas com outros ocupantes. O título da aquisição (carta de arrematação ou contrato) não "
          "ingressa na matrícula como título de propriedade, e o imóvel não serve de garantia para financiamento. A "
          "regularização depende, em regra, de usucapião. Para contar o tempo, o adquirente pode somar à sua a posse "
          "do antecessor, desde que ambas sejam contínuas e pacíficas e, na usucapião que exige justo título e "
          "boa-fé, que também a posse anterior tenha esses requisitos (Código Civil, arts. 1.207 e 1.243).",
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
           "matrícula própria para esse pedaço. Para fins de transmissão, o imóvel rural não pode ser desmembrado em "
           "área inferior ao módulo do imóvel ou à fração mínima de parcelamento do município, o que for menor, salvo "
           "as exceções da lei (Lei 5.868/1972, art. 8º). O desmembramento também pede a descrição georreferenciada "
           "da parcela (Lei 6.015/1973, art. 176, §§ 3º e 4º), exigência cujo prazo foi adiado por decreto de 2025 e "
           "cuja aplicação está em discussão: pergunte ao cartório o que vale hoje. Se o desmembramento não for "
           "possível, o comprador pode acabar como dono de uma fração ideal da matrícula inteira, em condomínio com "
           "os demais, ou só com a posse da área.",
           ("No leilão judicial, o CPC prevê a venda de parte do imóvel que admite cômoda divisão (art. 894): confira "
            "no edital e nos autos se foi esse o caso e quem arca com o desmembramento.", SO_NO_JUDICIAL)],
          "Ler na matrícula e no edital a descrição da área vendida e da área total. Perguntar ao Registro de Imóveis "
          "se o desmembramento é possível e o que será exigido. Conferir a fração mínima de parcelamento do município "
          "na consulta de índices básicos do INCRA. Orçar o levantamento topográfico. Se o desmembramento não for "
          "viável, tratar o caso como fração ideal.",
          ["lei5868-8-caput-fmp", "lei5868-8-par3-nulidade", "lei5868-8-par4-excecoes", "lrp-176-par3-memorial-georreferenciado",
           "lrp-176-par4-transferencia", "lrp-176-par1-II-3a", "lrp-225-par3-autos-judiciais", "cpc-894", "cpc-886",
           "incra-ie-5-2022", "dec12689-2025-prazo-unico-2029", "jfma-acao-popular-liminar-2026"], sinal="maior_area",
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
          "O parcelamento do solo para fins urbanos só é admitido em zona urbana, de expansão urbana ou de urbanização "
          "específica, definidas pelo plano diretor ou aprovadas por lei municipal (Lei 6.766/1979, art. 3º), e o "
          "imóvel rural não pode, para fins de transmissão, ser dividido abaixo do módulo do imóvel ou da fração "
          "mínima de parcelamento, o que for menor, salvo as exceções da lei (Lei 5.868/1972, art. 8º). Empreendimentos de chácaras em zona rural são frequentemente vendidos como "
          "fração ideal de uma única matrícula: o comprador não obtém matrícula individual, pode haver autuação e a "
          "regularização é incerta. Também é comum haver taxa de associação.",
          "Ver na matrícula se o lote tem matrícula própria ou se é fração de gleba. Consultar a prefeitura sobre o "
          "zoneamento e a aprovação do loteamento. Verificar se o imóvel paga ITR ou IPTU. Pesquisar ação civil pública "
          "ou inquérito sobre o empreendimento. Levantar taxas e débitos da associação.",
          ["lei6766-3-53", "lei5868-8-caput-fmp", "lei5868-8-par3-nulidade", "lei5868-8-par4-excecoes",
           "et-65-indivisibilidade", "incra-ie-5-2022"], sinal="condominio_rural",
          confirmar=["Zoneamento municipal da área e aprovação do loteamento na prefeitura e no Registro de Imóveis."]),
    regra("area_abaixo_fmp", "rural", "atencao",
          "Há indicação de área abaixo da fração mínima de parcelamento",
          "Há indicação de área menor que a fração mínima de parcelamento usual em São Paulo (em geral 2 hectares; a "
          "do município precisa ser confirmada).",
          "O terreno parece menor que o mínimo permitido para dividir terra rural. Se ele já tem matrícula própria, é "
          "só um ponto de atenção; se é pedaço de área maior, o registro em seu nome pode ser recusado, então pesquise "
          "antes.",
          "Para fins de transmissão, o imóvel rural não pode ser desmembrado ou dividido em área inferior ao módulo "
          "calculado para o imóvel ou à fração mínima de parcelamento (FMP) do município, prevalecendo a de menor "
          "área, salvo as exceções da lei (Lei 5.868/1972, art. 8º, caput e § 4º). "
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
          ["A Lei de Registros Públicos exige a descrição georreferenciada do imóvel rural em qualquer transferência, nos "
           "prazos fixados por decreto. O Decreto 12.689/2025 adiou a exigência para 21/10/2029, mas a leitura é "
           "controvertida: há liminar da Justiça Federal que suspendeu parte do decreto, e o Conselho Superior da "
           "Magistratura de São Paulo manteve a exigência para títulos prenotados antes dele.",
           ("No leilão judicial, há ainda regra própria para o imóvel rural que é objeto de ação judicial, que o decreto "
            "de 2025 não revogou: nas ações ajuizadas desde 01/11/2005, a identificação georreferenciada é exigida de "
            "imediato, qualquer que seja a área (Lei 6.015/1973, art. 225, § 3º; Decreto 5.570/2005, art. 2º, I).",
            SO_NO_JUDICIAL),
           "Na prática, o registrador pode exigir o memorial georreferenciado, e o custo e o prazo do levantamento "
           "ficam com o comprador."],
          "Ver na matrícula se há averbação de georreferenciamento e certificação. Consultar a parcela no SIGEF. "
          "Perguntar ao Registro de Imóveis competente qual é a exigência atual para o título (carta de arrematação ou "
          "escritura). Orçar o levantamento topográfico e incluir no custo total.",
          ["lrp-176-par4-transferencia", "lrp-176-par3-memorial-georreferenciado", "lrp-176-par5-certificacao-incra",
           "dec12689-2025-prazo-unico-2029", "dec4449-10-calendario-anterior", "lrp-225-par3-autos-judiciais",
           "dec4449-8", "lrp-176-par13-confrontantes", "cnj-prov-195-2025", "jfma-acao-popular-liminar-2026",
           "csm-sp-geo-tempus-regit-actum", "stj-resp-1646179-possessoria-geo"], sinal="sem_georreferenciamento",
          confirmar=["Se a carta de arrematação pode ser registrada sem o georreferenciamento. O Conselho Superior da "
                     "Magistratura de São Paulo admitiu o registro da arrematação de fração ideal sem ele, exigível "
                     "quando houver alienação voluntária ou desmembramento da área (Apelação Cível 1001285-94.2019.8.26.0438, comarca "
                     "de Penápolis, julgada em 25/08/2022). Conferido só em reproduções: confirme no site do TJSP e com o "
                     "Registro de Imóveis da comarca.",
                     "Há notícia de decisões do mesmo Conselho que mantiveram a exigência para carta de adjudicação e "
                     "formal de partilha. Inteiro teor não conferido: confirme no site do TJSP antes de usar.",
                     "Situação atual da liminar na Ação Popular 1086967-47.2025.4.01.3700 (SJMA) e de eventual recurso "
                     "no TRF-1.",
                     "Se o Registro de Imóveis aplica à carta de arrematação a regra do imóvel rural objeto de ação "
                     "judicial (Lei 6.015/1973, art. 225, § 3º; Decreto 5.570/2005, art. 2º, I) ou o prazo de 2029: o "
                     "texto não diz se ela alcança a execução em que o imóvel foi apenas penhorado. Confirme com o "
                     "Registro de Imóveis da comarca."],
          controversia="Discute-se se o Decreto 12.689/2025 adiou para 2029 toda a exigência de georreferenciamento ou "
                       "só a certificação no INCRA; há liminar que suspende parte do decreto, e as decisões "
                       "noticiadas sobre a exigência de georreferenciamento para registrar títulos judiciais (carta de "
                       "arrematação, carta de adjudicação, formal de partilha) não são uniformes."),
    regra("ccir_itr", "rural", "atencao",
          "CCIR e ITR em dia",
          "Sem CCIR e sem prova de quitação do ITR dos últimos cinco exercícios, o imóvel rural não pode, em regra, "
          "ser vendido, desmembrado, arrendado ou hipotecado, e o registro de atos fica travado. A lei ressalva o ITR "
          "com exigibilidade suspensa ou em cobrança executiva com penhora.",
          "Imóvel rural precisa de cadastro no INCRA e imposto rural em dia para ser registrado e, depois, vendido. "
          "Confira os dois documentos e reserve dinheiro para regularizar o que faltar.",
          ["A lei condiciona a transmissão e o registro de imóvel rural à apresentação do CCIR e à comprovação do ITR "
           "dos cinco últimos exercícios, ressalvado o imposto com exigibilidade suspensa ou em cobrança executiva com "
           "penhora efetivada (Lei 4.947/1966, art. 22, §§ 1º e 3º; Lei 9.393/1996, arts. 20 e 21). O adquirente "
           "responde pelo ITR como sucessor, salvo quando a prova de quitação consta do título (Lei 9.393/1996, art. "
           "5º; CTN, art. 130, caput).",
           ("No leilão judicial (hasta pública), porém, a sub-rogação dos impostos sobre a propriedade ocorre sobre o "
            "preço.", SO_NO_JUDICIAL),
           "Para registrar o título e, depois, vender ou dar em garantia, o cadastro precisa estar regular."],
          ["Com o código do imóvel no INCRA, emitir o CCIR e ver se há taxas em aberto. Com o CIB (antigo NIRF), emitir "
           "a certidão de débitos de imóvel rural na Receita Federal. Se o anúncio não traz os códigos, buscá-los na "
           "matrícula, no laudo ou no edital.",
           ("No leilão extrajudicial e na venda direta, pedir que a prova de quitação do ITR conste da escritura ou do "
            "contrato.", FORA_DO_JUDICIAL)],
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
          "permanente (margens de rios, nascentes, encostas íngremes) também limitam onde se pode construir. A lei "
          "atenua a obrigação em situações antigas: no imóvel que tinha até 4 módulos fiscais em 22/07/2008, a reserva "
          "legal é a vegetação nativa que existia naquela data, vedadas novas conversões, e quem suprimiu vegetação "
          "respeitando o percentual de reserva legal da lei da época fica dispensado de recompor, se o provar (Lei "
          "12.651/2012, arts. 67 e 68). Nas áreas de preservação permanente ocupadas até 22/07/2008 com atividade agrossilvipastoril, de "
          "ecoturismo ou de turismo rural, a atividade pode continuar, com recomposição de faixas menores conforme o "
          "tamanho do imóvel, admitida a manutenção de residências e da infraestrutura associada a essas atividades "
          "fora de área de risco e vedada a conversão de novas áreas (art. 61-A).",
          "Consultar o CAR do imóvel (situação, reserva legal declarada, sobreposições). Pesquisar embargos do Ibama e "
          "autuações da CETESB e da Polícia Ambiental. Verificar termos de compromisso e ações civis públicas sobre a "
          "área. Na visita, observar cursos d'água, nascentes, declividade e vegetação nativa antes de planejar a casa. "
          "Conferir no CAR e com técnico habilitado se o imóvel se enquadra nas regras de área consolidada até "
          "22/07/2008 (tamanho do imóvel naquela data e uso anterior).",
          ["cflorestal-2-par2", "stj-sumula-623", "stj-tema-1204", "cflorestal-7-17", "cflorestal-12", "cflorestal-4",
           "cflorestal-61a", "cflorestal-67-68", "lei12651-29", "lei12651-51", "caixa-responsabilidade-ambiental"],
          sinal="passivo_ambiental",
          confirmar=["Percentual de reserva legal e faixas de área de preservação permanente aplicáveis a este imóvel "
                     "(Lei 12.651/2012, arts. 4º e 12): dependem da largura dos cursos d'água, das nascentes, do "
                     "relevo e do bioma, e pedem levantamento no local ou laudo técnico.",
                     "O inciso IV do art. 4º da Lei 12.651/2012 (entorno de nascentes e olhos d'água) traz, na página "
                     "oficial, remissão à ADI 4.903 do STF. Teor da decisão não conferido: confirme no site do "
                     "tribunal antes de usar.",
                     "Os arts. 61-A, 67 e 68 da Lei 12.651/2012 (áreas consolidadas até 22/07/2008) trazem, na página "
                     "oficial, remissão à ADC 42 e às ADIs 4.901, 4.902 e 4.937 do STF. Teor das decisões não "
                     "conferido: confirme no site do tribunal antes de usar.",
                     "Se a multa ambiental depende de conduta de quem foi autuado. Segundo notícia do STJ, sim: a "
                     "responsabilidade administrativa é subjetiva, ao contrário da obrigação de reparar o dano (1ª Seção, EREsp "
                     "1.318.051/RJ, Rel. Min. Mauro Campbell Marques, julgado em 08/05/2019). "
                     f"{SEM_INTEIRO_TEOR} (notícia: "
                     "https://www.stj.jus.br/sites/portalp/Paginas/Comunicacao/Noticias/2019/Primeira-Secao-consolida-entendimento-de-que-responsabilidade-administrativa-ambiental-e-subjetiva.aspx).",
                     "Multa ambiental: segundo notícia do STJ, ela não se transmite com o imóvel, em caso de herdeiro (1ª "
                     f"Turma, REsp 1.823.083/AL, julgado em 11/06/2024). {SEM_INTEIRO_TEOR}, inclusive se o "
                     "entendimento alcança quem compra."]),
    regra("vegetacao_nativa", "rural", "atencao",
          "Vegetação nativa em grande parte da área",
          "Os documentos ou o anúncio informam que metade ou mais da área do imóvel é coberta por vegetação nativa. "
          "Cortar essa vegetação para construir depende de autorização do órgão ambiental, que pode ser negada.",
          "Se não houver área já aberta onde caiba a casa, será preciso cortar vegetação nativa, o que depende de "
          "autorização do órgão ambiental e, na Mata Atlântica, só é admitido em poucos casos quando a mata é "
          "primária ou já está em regeneração média ou avançada. Antes do lance, confira no local e no CAR onde é "
          "possível construir.",
          "A supressão de vegetação nativa para dar outro uso ao solo, o que inclui abrir espaço para uma casa, depende "
          "do cadastro do imóvel no CAR e de autorização prévia do órgão ambiental estadual. No bioma Mata Atlântica, a "
          "supressão de vegetação primária ou de vegetação secundária em estágio avançado de regeneração só pode ser "
          "autorizada, em regra, em caso de utilidade pública; a de vegetação em estágio médio, em caso de utilidade "
          "pública ou de interesse social e em poucas outras hipóteses da lei, como pesquisa científica, práticas "
          "preservacionistas e atividades de subsistência do pequeno produtor rural; em regra há compensação "
          "ambiental, e a lei veda a supressão em certas situações. A de vegetação em estágio inicial depende "
          "de autorização do órgão estadual. Reserva legal e áreas de preservação permanente reduzem ainda mais a área "
          "disponível. Sem área já aberta, o imóvel pode não comportar a casa pretendida.",
          "Consultar o CAR e imagens de satélite recentes para localizar áreas já abertas, a reserva legal e as áreas "
          "de preservação permanente. Na visita, verificar se há clareira, acesso e local para a casa sem corte de "
          "vegetação. Se for preciso suprimir vegetação, consultar antes do lance a agência ambiental da CETESB sobre "
          "a viabilidade do pedido, com a caracterização do bioma e do estágio da vegetação por profissional "
          "habilitado. Considerar no preço o custo do licenciamento e da compensação ambiental.",
          ["cflorestal-26", "cflorestal-3-vi", "mata-atlantica-14", "mata-atlantica-20-21", "mata-atlantica-23",
           "mata-atlantica-25", "mata-atlantica-30-31", "mata-atlantica-11", "mata-atlantica-17", "cflorestal-7-17",
           "cflorestal-12", "cflorestal-4", "lei12651-29"],
          confirmar=["Bioma em que o imóvel está (Mata Atlântica ou Cerrado) e estágio de regeneração da vegetação: "
                     "dependem de laudo técnico e definem o que pode ser autorizado.",
                     "Se existe área já aberta, fora de reserva legal e de área de preservação permanente, suficiente "
                     "para a casa e o acesso.",
                     "Se o uso pretendido se enquadra em alguma das hipóteses em que a lei admite a supressão para o "
                     "estágio da vegetação do imóvel.",
                     "Se o imóvel fica em região metropolitana ou em área urbana assim considerada em lei. Nesses "
                     "locais, para loteamento ou edificação, a lei veda a supressão de vegetação primária e só admite "
                     "a de vegetação em estágio avançado ou médio de regeneração com autorização do órgão estadual e "
                     "preservação de parte da área coberta por ela (de 30% a 50%, conforme o estágio e a data de "
                     "aprovação do perímetro urbano), vedada a de estágio avançado nos perímetros urbanos aprovados "
                     "depois de 26/12/2006 (Lei 11.428/2006, arts. 30 e 31).",
                     "Em área de Cerrado, a lei paulista do bioma (Lei estadual 13.550/2009): número e teor não "
                     "conferidos, confirme no site da Assembleia Legislativa de São Paulo antes de usar.",
                     "Órgão que analisa o pedido em São Paulo: segundo a Secretaria de Meio Ambiente, Infraestrutura e "
                     "Logística do Estado, a autorização de supressão é emitida pela CETESB (no mesmo sentido, para a "
                     "Mata Atlântica em área rural, a Deliberação Normativa CONSEMA 1/2024, art. 17, § 3º). Teor não "
                     "conferido na fonte: confirme na agência ambiental da região (página: "
                     "https://semil.sp.gov.br/?p=116661)."]),
    regra("debitos_arrematante", "onus", "atencao",
          "Há indicação de dívidas por conta de quem compra",
          "Há indicação de que débitos do imóvel (impostos, taxas, condomínio ou outros) ficam por conta de quem "
          "arrematar ou comprar.",
          "Além do lance, você pode ter de pagar dívidas antigas do imóvel. Peça o valor atualizado e some ao custo; "
          "em leilão judicial, a cobrança de impostos antigos de quem arremata pode ser contestada.",
          [("No leilão judicial, os impostos sobre a propriedade (ITR ou IPTU) anteriores à arrematação se sub-rogam no "
            "preço, e o STJ fixou, no Tema Repetitivo 1.134, que é inválida a cláusula de edital que transfere esses "
            "débitos tributários ao arrematante. Ainda no leilão judicial, o CPC manda que os créditos que recaem "
            "sobre o bem, inclusive os que acompanham o imóvel, se sub-roguem no preço (art. 908, § 1º), mas para "
            "condomínio e associação a previsão do edital pesa e o ponto é discutido.", SO_NO_JUDICIAL),
           ("No leilão extrajudicial e nas vendas diretas de bancos não há hasta pública: entre as partes vale o que o "
            "edital e o contrato estabelecem, e é comum o comprador assumir os débitos. Perante o Fisco, os impostos "
            "sobre a propriedade, as taxas de serviços referentes ao imóvel e as contribuições de melhoria acompanham "
            "o imóvel e podem ser cobrados de quem o adquire, salvo prova de quitação no título, e o que edital e "
            "contrato dispõem sobre quem paga não pode ser oposto à Fazenda (CTN, arts. 123 e 130). Em unidade de "
            "condomínio edilício e, no que couber, em lote de condomínio de lotes, quem compra responde perante o "
            "condomínio pelos débitos do vendedor, inclusive multas e juros: o edital define quem paga entre vendedor "
            "e comprador, mas o condomínio pode cobrar de quem comprou (Código Civil, arts. 1.345 e 1.358-A, § 2º, I).",
            FORA_DO_JUDICIAL)],
          ["Ler a cláusula de débitos do edital e pedir ao leiloeiro o valor atualizado das dívidas.",
           ("Em leilão judicial, conferir nos autos se a Fazenda habilitou crédito.", SO_NO_JUDICIAL),
           "Emitir a certidão de débitos do imóvel rural (ITR) e consultar a prefeitura. Somar ao custo total o que "
           "for de responsabilidade do comprador."],
          ["ctn-130", "ctn-123", "stj-tema-1134", "cpc-908-par1", "cc-1345", "lei9393-5-sucessor",
           "caixa-debitos-leilao", "caixa-debitos-venda-online-licitacao"], sinal="debitos_arrematante",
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
           ("No leilão extrajudicial de alienação fiduciária, a indisponibilidade que recai sobre o direito do devedor "
            "ao imóvel não impede a consolidação nem a venda, e quem a obteve passa a ter direito ao saldo que restar "
            "do preço (Lei 9.514/1997, art. 27, §§ 11 e 12).", SO_NO_EXTRAJUDICIAL),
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
          ["lrp-247", "ctn-185a", "cnj-cnn-320g-indisponibilidade", "cpc-886", "cpc-903-par5", "lei9514-27-par11-12"],
          sinal="indisponibilidade",
          confirmar=["Não conferido no texto oficial: Código Nacional de Normas do CNJ, art. 320-G (Provimento 188/2024), "
                     "sobre a ordem judicial expressa que cancela, na arrematação, as constrições vindas de outros "
                     "processos, com emolumentos por conta do interessado. Confirme a numeração e a redação vigentes.",
                     "Mudanças posteriores nos arts. 320-A a 320-N do mesmo Código, inclusive pelo Provimento CNJ "
                     "217/2026: confirme a versão compilada no site do CNJ.",
                     "A indisponibilidade não impediria a adjudicação do bem em outra execução (STJ, 3ª Turma, REsp "
                     "1.493.067/RJ, Rel. Min. Nancy Andrighi, julgado em 21/03/2017, DJe 24/03/2017). "
                     f"{SEM_INTEIRO_TEOR}, inclusive se o entendimento alcança a arrematação.",
                     "Exigência atual do Registro de Imóveis da comarca para registrar carta de arrematação ou "
                     "escritura de imóvel com indisponibilidade averbada.",
                     "No leilão de alienação fiduciária, se a averbação da indisponibilidade é cancelada com a venda: "
                     "a Lei 9.514/1997 (art. 27, §§ 11 e 12) diz que ela não impede a consolidação nem a venda, mas "
                     "não trata do cancelamento da averbação nem de ordem dada contra o próprio credor. Confirme com o "
                     "Registro de Imóveis da comarca."]),
    regra("penhoras_multiplas", "onus", "atencao",
          "Há indicação de outras penhoras, hipoteca ou outros credores",
          "Há indicação de outros credores com garantia ou penhora sobre o mesmo imóvel, além do que move a venda.",
          "Parece haver outros credores com direitos sobre o mesmo imóvel. Em leilão judicial isso em geral se "
          "resolve com o dinheiro do lance, mas limpar a matrícula pode exigir pedidos a outros juízes e atrasar "
          "o registro: pesquise a matrícula e reserve tempo.",
          [("No leilão judicial, os créditos que recaem sobre o bem se sub-rogam no preço (CPC, art. 908, § 1º), mas a "
            "alienação é ineficaz em relação ao credor com penhor, hipoteca ou anticrese e aos demais titulares de "
            "direitos listados no art. 804 do CPC que não tenham sido intimados. O credor com penhora anterior "
            "averbada também deve ser cientificado do leilão (CPC, art. 889, V).", SO_NO_JUDICIAL),
           # Código Civil, art. 1.501: trata da arrematação ou adjudicação em execução, por isso só no judicial.
           ("A hipoteca registrada não se extingue pela arrematação se o credor hipotecário que não é parte na "
            "execução não foi notificado judicialmente (Código Civil, art. 1.501).", SO_NO_JUDICIAL),
           ("Na prática, ainda no leilão judicial, o cancelamento de cada gravame costuma ser feito por ordem "
            "judicial, embora a lei admita outras vias (Lei 6.015/1973, arts. 250 e 251), e pode exigir pedidos a "
            "outros juízos, o que atrasa o registro e a revenda.", SO_NO_JUDICIAL),
           ("No leilão extrajudicial de alienação fiduciária, as garantias e as constrições que recaem sobre o direito "
            "do devedor ao imóvel, como penhoras, arrestos e bloqueios, não impedem a consolidação da propriedade nem "
            "a venda, e os respectivos titulares passam a ter direito ao saldo que eventualmente restar do produto da "
            "venda (Lei 9.514/1997, art. 27, §§ 11 e 12). A lei não diz que os registros e as averbações são "
            "cancelados por isso: o cancelamento de cada um segue as vias da Lei 6.015/1973 (arts. 250 e 251).",
            SO_NO_EXTRAJUDICIAL),
           ("Na venda direta e na licitação, o imóvel já está em nome do banco: o que importa é o que ainda consta da "
            "matrícula e quem, pelo edital, fica responsável por cancelar cada registro, pelas vias da Lei 6.015/1973 "
            "(arts. 250 e 251).", SO_NA_VENDA_DO_BANCO)],
          ["Listar pela matrícula atualizada todos os registros e averbações de ônus.",
           ("Em leilão judicial, conferir nos autos a intimação de cada credor e pedir ao juízo, com a carta, a ordem "
            "de cancelamento dos gravames.", SO_NO_JUDICIAL),
           "Verificar penhoras de execuções fiscais e trabalhistas."],
          ["cpc-889", "cpc-804", "cpc-908-par1", "cc-1499-1501", "cpc-903-par1", "lrp-250-251", "lei9514-27-par11-12"],
          sinal="penhoras_multiplas"),
    regra("recurso_pendente", "processo", "atencao",
          "Há indicação de recurso ou ação pendente",
          "Há indicação de recurso, embargos ou outra ação que pode afetar a arrematação.",
          "Parece haver recurso ou ação em andamento sobre o leilão ou o imóvel. A compra pode demorar a se "
          "firmar e, em alguns casos, ser desfeita: leia o processo antes de dar lance.",
          "Assinado o auto, a arrematação é perfeita, acabada e irretratável, ainda que os embargos do executado venham a "
          "ser julgados procedentes. Mesmo assim, ela pode ser invalidada por preço vil ou outro vício, declarada "
          "ineficaz por falta de intimação de credor com garantia, ou resolvida por falta de pagamento. O executado pode "
          "remir a execução até a assinatura do auto, e terceiros podem opor embargos até cinco dias depois da "
          "arrematação, antes da assinatura da carta. O recurso, em regra, não suspende a decisão recorrida, salvo "
          "quando a lei prevê a suspensão ou o relator a determina (CPC, arts. 995 e 1.019, I); a apelação, em regra, "
          "suspende os efeitos da sentença, mas não quando esta extingue sem julgar o mérito ou julga improcedentes os "
          "embargos do executado, caso em que a suspensão depende de decisão do relator (art. 1.012, caput, § 1º, III, "
          "e §§ 3º e 4º). Litígio pendente significa prazo maior até a posse e o registro.",
          "Ler no edital a menção a recurso ou processo pendente. Consultar os autos e o tribunal (recursos contra a "
          "penhora, a avaliação ou o leilão) e verificar se há efeito suspensivo. Lembrar que o arrematante pode "
          "desistir, com devolução do depósito, nas hipóteses do art. 903, § 5º, do CPC.",
          ["cpc-886", "cpc-903-caput", "cpc-903-par1", "cpc-903-par2-3", "cpc-903-par4", "cpc-903-par5", "cpc-675",
           "cpc-826", "cpc-902", "cpc-995", "cpc-1019-i", "cpc-1012", "stj-remicao-ate-auto", "clt-897-a", "clt-769",
           "clt-889",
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
              "estadual": "Se o processo for execução fiscal do Estado ou do Município (cobrança de dívida ativa), "
                          "vale a Lei 6.830/1980 e, de forma subsidiária, o CPC (art. 1º da lei).",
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
           "lei9514-27-par2", "lei9514-26a-par3-5", "stj-resp-2096465", "stj-resp-2167979", "clt-888", "stj-sumula-128",
           "lef-1", "lei8212-98"],
          sinal="preco_vil_risco",
          controversia="O piso de 50% da avaliação não é absoluto no leilão judicial. No segundo leilão da "
                       "alienação fiduciária, a lei passou em 2023 a permitir que o credor aceite, a seu exclusivo "
                       "critério, lance de pelo menos metade da avaliação quando nenhum lance cobre a dívida (Lei "
                       "9.514/1997, art. 27, § 2º), o que não vale no financiamento para compra ou construção de "
                       "imóvel residencial do devedor, fora o consórcio, em que o lance precisa cobrir a dívida, as "
                       "despesas e os encargos (art. 26-A, § 3º); para os leilões anteriores, a aplicação do piso "
                       "vem de precedente de Turma do STJ, criticado em doutrina.",
          notas_ramo={"trabalho": "Na Justiça do Trabalho, a CLT manda vender pelo maior lance e não fixa "
                                  "percentual mínimo (art. 888, § 1º). Se o piso de 50% do CPC vale depende do "
                                  "juízo e do edital: confira o lance mínimo fixado para a segunda praça.",
                      "federal": "Se o processo for execução fiscal (cobrança de dívida ativa), o STJ definiu que "
                                 "há segundo leilão quando no primeiro não houver lance superior à avaliação "
                                 "(Súmula 128). O lance mínimo do segundo leilão é o do edital; o CPC se aplica "
                                 "de forma subsidiária (Lei 6.830/1980, art. 1º). Nas execuções fiscais da União, "
                                 "a lei manda vender, no segundo leilão, por qualquer valor, exceto o vil (Lei "
                                 "8.212/1991, art. 98, II e § 11).",
                      "estadual": "Se o processo for execução fiscal do Estado ou do Município (cobrança de dívida "
                                  "ativa), o STJ definiu que há segundo leilão quando no primeiro não houver lance "
                                  "superior à avaliação (Súmula 128). O lance mínimo do segundo leilão é o do "
                                  "edital; o CPC se aplica de forma subsidiária (Lei 6.830/1980, art. 1º)."}),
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
           ("No leilão extrajudicial, o adquirente tem direito à reintegração liminar na posse, para desocupação em 60 "
            "dias, desde que comprovada a consolidação da propriedade (Lei 9.514/1997, art. 30), e a lei prevê taxa de "
            "ocupação de 1% ao mês ou fração, devida por quem deu o imóvel em garantia (o próprio devedor ou um "
            "terceiro) ao credor ou ao seu sucessor, sobre o valor do imóvel para fins de leilão, até a imissão na "
            "posse (art. 37-A). As mesmas regras valem na execução extrajudicial de hipoteca, em que a data da ata "
            "notarial de arrematação ou do registro da apropriação do imóvel pelo credor faz as vezes da data da "
            "consolidação (Lei 14.711/2023, art. 9º, § 12). Se o imóvel estiver locado, a locação pode ser denunciada, "
            "com prazo de 30 dias para desocupação, desde que a denúncia seja feita em até 90 dias da consolidação, o "
            "credor não tenha concordado por escrito com a locação e essa condição conste de cláusula contratual "
            "específica e destacada (Lei 9.514/1997, art. 27, § 7º); a locação por mais de um ano, contratada ou "
            "prorrogada sem concordância escrita do credor, é ineficaz perante ele e seus sucessores (art. 37-B). "
            "Essas regras falam em locação: para o arrendamento e a parceria rural, o Estatuto da Terra tem regra "
            "própria (art. 92, § 5º).", SO_NO_EXTRAJUDICIAL),
           ("Nas vendas da Caixa, a desocupação é responsabilidade e custo do comprador.", CAIXA)],
          ["Descobrir quem ocupa e a que título (executado, caseiro, arrendatário, invasor). Visitar a região e ouvir os "
           "vizinhos. Reservar tempo e verba para a desocupação (custas, diligências, advogado e reparos).",
           ("No leilão extrajudicial, se houver locação, pedir o contrato e perguntar ao credor se ela foi denunciada "
            "no prazo.", SO_NO_EXTRAJUDICIAL)],
          ["cpc-901", "cpc-675", "lei9514-30-caput", "lei9514-30-par-unico", "lei9514-37a", "lei9514-27-par7-8",
           "lei9514-37b", ("lei14711-9-hipoteca", {"modalidades": ["extrajudicial"]}),
           ("et-92-par5", {"modalidades": ["extrajudicial"]}), "caixa-desocupacao"],
          sinal="ocupado",
          confirmar=["Entendimento do STJ de que a imissão do arrematante na posse de bem em poder do executado se faz "
                     f"por mandado nos próprios autos da execução. {SEM_NUMERO} (notícia: https://irib.org.br/noticias/"
                     "detalhes/stj-juizo-da-execucao-e-competente-para-determinar-imissao-na-posse-de-bem-arrematado).",
                     "Se as regras da Lei 9.514/1997 sobre a locação do imóvel (arts. 27, § 7º, e 37-B) alcançam o "
                     "arrendamento e a parceria rural, que têm regra própria no Estatuto da Terra (art. 92, § 5º): "
                     "sem precedente conferido, confirme antes de usar."]),
    regra("arrendamento", "posse", "atencao",
          "Há indicação de arrendamento ou parceria rural em vigor",
          "Há indicação de que o imóvel está arrendado ou em parceria. O contrato pode continuar valendo contra o novo "
          "dono, e o arrendatário pode ter preferência.",
          "O imóvel pode estar alugado para produção rural, e o contrato pode continuar valendo depois da compra. Você "
          "talvez tenha de esperar o fim do contrato, que pode ser renovado, para usar a terra: peça o contrato e "
          "pesquise mais.",
          ["O Estatuto da Terra dispõe que a alienação do imóvel não interrompe o arrendamento ou a parceria e que o "
           "adquirente fica sub-rogado nos direitos e obrigações do alienante.",
           # a linha de controvérsia da regra trata deste ponto como próprio da arrematação em juízo
           ("Há notícia de precedente recente da 3ª Turma do STJ no sentido de que a perda da propriedade por decisão "
            "judicial extingue o arrendamento, e doutrina em sentido contrário para a arrematação: o ponto é controvertido.",
            SO_NO_JUDICIAL),
           "O arrendatário também tem direito de preferência na alienação, condicionado, segundo o STJ, aos requisitos "
           "do Estatuto (exploração direta e familiar).",
           "Se tiver esse direito e não for avisado da venda, pode depositar o preço e ficar com o imóvel, desde que o "
           "peça em seis meses, contados do registro da venda no Registro de Imóveis (Estatuto da Terra, art. 92, §§ "
           "3º e 4º).",
           ("No leilão judicial, a aplicação dessa regra é discutida.", SO_NO_JUDICIAL)],
          "Pedir cópia do contrato (prazo, preço, registro, benfeitorias indenizáveis). Verificar se o arrendatário foi "
          "cientificado da venda. Considerar que a posse direta pode ficar com ele além do prazo do contrato: sem "
          "notificação das propostas até seis meses antes do vencimento, o contrato se renova, salvo desistência ou "
          "nova proposta do arrendador nos 30 dias seguintes; a retomada exige notificar, no mesmo prazo, a intenção "
          "de explorar o imóvel diretamente ou por descendente; o prazo só termina depois da colheita; e o "
          "arrendatário pode permanecer no imóvel enquanto não for indenizado das benfeitorias necessárias e úteis "
          "(Estatuto da Terra, art. 95, I, IV, V e VIII). A retomada pode exigir ação de despejo.",
          ["et-92-par5", "et-92-par3-4", "et-95", "dec59566-26-VIII", "dec59566-22-32", "stj-arrendamento-preferencia"],
          sinal="arrendamento",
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
          "No leilão de alienação fiduciária, o ponto fraco costuma ser a intimação do devedor, e do terceiro que tenha "
          "dado o imóvel em garantia, para pagar e para o leilão.",
          "Leilão de banco pode ser anulado se o antigo dono não foi avisado direito da dívida e das datas. Peça ao "
          "leiloeiro ou ao banco a prova desses avisos antes de dar lance.",
          "O credor só pode leiloar depois de intimar para purgar a mora o devedor e, se o imóvel foi dado em garantia "
          "por outra pessoa, também esse terceiro, de consolidar a propriedade na matrícula e de comunicar a ambos as "
          "datas dos leilões. O STJ tem anulado leilões por falta de ciência do devedor sobre as datas. Da averbação "
          "da consolidação até a data do segundo leilão, quem deu o imóvel em garantia tem preferência para "
          "readquiri-lo pelo valor da dívida somado a despesas, seguros, encargos, condomínio e tributos (Lei "
          "9.514/1997, art. 27, § 2º-B). Se o financiamento era para compra ou construção de imóvel residencial do "
          "devedor, fora o consórcio, vale o regime do art. 26-A, que fixa como piso do segundo leilão a dívida com "
          "seus acréscimos, sem prever a aceitação de lance de metade da avaliação, e considera a dívida extinta se "
          "nenhum lance o alcançar. O procedimento é constitucional (STF, Tema 982) e, arrematado o imóvel, as ações "
          "sobre cláusulas do contrato ou sobre o rito da cobrança e do leilão se resolvem em perdas e danos e não "
          "impedem a reintegração de posse, salvo a que discute a falta de notificação do devedor ou do terceiro que "
          "deu a garantia (art. 30, parágrafo único): por isso a prova desses avisos é o ponto central.",
          "Ver na matrícula a averbação da consolidação da propriedade. Pedir ao leiloeiro ou ao banco a prova da "
          "intimação para purgar a mora e da comunicação dos leilões ao devedor e, se houver, ao terceiro que deu o "
          "imóvel em garantia. Pesquisar ações do devedor contra o banco e liminares. Conferir o lance mínimo do "
          "segundo leilão. Em regra, é a dívida com seus acréscimos. Se ninguém alcançar esse valor, o credor pode, se "
          "quiser, aceitar lance de pelo menos metade da avaliação (Lei 9.514/1997, art. 27, § 2º). No financiamento "
          "para compra ou construção de imóvel residencial do devedor, fora o consórcio, a lei não prevê essa segunda "
          "opção (art. 26-A, § 3º). Por cautela, evitar lance abaixo de metade da avaliação, mesmo que cubra a dívida.",
          ["lei9514-26-par1", "lei9514-26-par3-4", "lei9514-26-par7", "lei9514-26a-par1", "lei9514-26a-par2",
           "lei9514-26a-par3-5", "lei9514-27-caput", "lei9514-27-par1",
           "lei9514-27-par2", "lei9514-27-par2a", "lei9514-27-par2b", "lei9514-27-par5", "lei9514-30-caput",
           "lei9514-30-par-unico", "stj-leilao-intimacao-pessoal", "stj-tema-1288", "stf-tema-982", "stj-resp-2096465",
           "stj-resp-2167979"],
          controversia="Discute-se o que basta como prova de que o devedor soube das datas dos leilões e se o piso de "
                       "metade da avaliação vale no segundo leilão.",
          modalidades=["extrajudicial"]),
    regra("venda_direta_banco", "extrajudicial", "info",
          "Venda direta ou licitação de banco",
          "Imóvel que já passou pelos leilões e é vendido pelo banco em venda direta ou licitação. Valem as regras do "
          "edital e do contrato.",
          "Aqui o banco vende um imóvel que não saiu nos leilões, pelas regras dele. O que vale é o edital: leia quem "
          "paga as dívidas e quem cuida da desocupação, e faça a conta do custo total.",
          "Na alienação fiduciária, frustrados os dois leilões, o credor fica com a livre disponibilidade do imóvel "
          "(Lei 9.514/1997, art. 27, § 5º). Na execução extrajudicial de hipoteca, se o segundo leilão não tiver lance "
          "suficiente, o credor pode ficar com o imóvel em pagamento da dívida ou vendê-lo diretamente, em até 180 "
          "dias do último leilão, por valor não inferior ao mínimo do segundo leilão (Lei 14.711/2023, art. 9º, §§ 6º "
          "e 9º). Na Caixa, a venda é feita no estado em que o imóvel se encontra, a desocupação cabe ao comprador, a "
          "responsabilidade por débitos varia conforme o anúncio e o edital, e o FGTS não se aplica a imóvel rural. Os "
          "editais da Caixa também excluem a responsabilidade do banco por passivo ambiental.",
          "Ler as regras da modalidade e o edital do imóvel (forma de pagamento aceita, débitos, prazo de contratação). "
          "Conferir matrícula, ocupação e situação ambiental como em qualquer compra. Simular o custo total com ITBI, "
          "registro e regularizações.",
          [("lei9514-27-par5", {"modalidades": None}), "lei14711-9-hipoteca", "caixa-desocupacao",
           "caixa-debitos-venda-online-licitacao",
           "caixa-responsabilidade-ambiental", "caixa-formas-pagamento", "fgts-imovel-rural"],
          modalidades=["venda_direta", "licitacao"]),
    regra("hipoteca_extrajudicial", "extrajudicial", "info",
          "Execução extrajudicial de hipoteca",
          "Desde a Lei 14.711/2023, hipotecas também podem ser executadas perante o Registro de Imóveis, com leilão "
          "extrajudicial, desde que o título da hipoteca preveja expressamente o procedimento. A lei exclui as "
          "operações de financiamento da atividade agropecuária.",
          "É um tipo recente de leilão, feito pelo credor sem processo na Justiça, com a cobrança e os avisos "
          "passando pelo cartório de imóveis. Ainda foi pouco testado nos tribunais: pesquise mais e confira se o "
          "devedor foi avisado corretamente.",
          "O rito é recente e foi declarado constitucional pelo STF. Como há pouca jurisprudência, falhas de intimação "
          "e de procedimento tendem a ser discutidas em juízo.",
          "Conferir na matrícula a averbação do início da excussão e as intimações. Ler o título para ver se há "
          "previsão expressa do procedimento extrajudicial, com menção ao teor dos §§ 1º a 10 do art. 9º da Lei "
          "14.711/2023, que a lei exige como requisito de validade (art. 9º, § 15). Verificar se a dívida é de "
          "financiamento da atividade agropecuária, caso em que a lei afasta esse procedimento (Lei 14.711/2023, art. "
          "9º, § 13).",
          ["lei14711-9-hipoteca", "stf-adi-7600-7601-7608", "dl70-1966-revogacao-parcial", "stf-tema-249"],
          modalidades=["extrajudicial"]),
    regra("leilao_trabalhista", "processo", "info",
          "Leilão da Justiça do Trabalho: regras próprias",
          "A execução trabalhista segue a CLT. A Lei de Execuções Fiscais e o CPC entram de forma subsidiária, no que "
          "a CLT não regula.",
          "Leilão da Justiça do Trabalho tem regras próprias de pagamento: pela lei trabalhista, paga-se um sinal de "
          "20% do lance e o restante em 24 horas, sob pena de perder o sinal. Confira no edital o lance mínimo, o "
          "prazo de pagamento adotado pelo tribunal e se há parcelamento.",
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
                     "instrução foi alterada depois de 2016). Confirme no site do TST."],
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
          "publicado com antecedência mínima de cinco dias no leilão regido pelo CPC (art. 887, § 1º); na Justiça do "
          "Trabalho a antecedência é de 20 dias (CLT, art. 888) e, na execução fiscal, de 10 a 30 dias (Lei "
          "6.830/1980, art. 22, § 1º).",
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
                                 f"{SEM_NUMERO}.",
                      "estadual": "Se o processo for execução fiscal do Estado ou do Município (cobrança de dívida "
                                  "ativa), entre a publicação do edital e o leilão deve haver no mínimo 10 e no "
                                  "máximo 30 dias (Lei 6.830/1980, art. 22, § 1º), e o STJ exige, em regra, a "
                                  "intimação pessoal do devedor sobre o dia e a hora do leilão (Súmula 121, de "
                                  "1994, anterior ao CPC atual). Há julgados que dispensam a intimação pessoal "
                                  "quando o devedor não é localizado ou quando o advogado dele tem ciência do "
                                  f"leilão. {SEM_NUMERO}."}),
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
          "expedição da carta. A carta também precisa trazer a prova de pagamento do imposto de transmissão (ITBI): "
          "reservar esse valor e ver com a prefeitura como pagar (CPC, art. 901, § 2º).",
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
                                 "antes de contar com o imóvel.",
                      "estadual": "Se o processo for execução fiscal do Estado ou do Município (cobrança de dívida "
                                  "ativa), vale também a Lei 6.830/1980: a comissão do leiloeiro e as demais "
                                  "despesas indicadas no edital ficam com o arrematante (art. 23, § 2º), e a "
                                  "Fazenda Pública pode ficar com o bem, com preferência e nas mesmas condições da "
                                  "melhor oferta, nos 30 dias seguintes ao leilão (art. 24, II, alínea \"b\"). "
                                  "Verifique nos autos ou na ata do leilão se a Fazenda pediu a adjudicação ou "
                                  "abriu mão desse prazo antes de contar com o imóvel."}),
    regra("parcelamento_judicial", "custos", "info",
          "Pagamento parcelado no leilão judicial",
          "É possível propor entrada de pelo menos 25% e saldo em até 30 meses, com hipoteca do próprio imóvel.",
          "No leilão judicial comum, dá para propor entrada de 25% e o resto em até 30 meses, mas a proposta à "
          "vista ganha da parcelada e o atraso custa caro. Na Justiça do Trabalho e na execução fiscal as "
          "condições podem ser outras: veja no edital se o parcelamento é aceito e como.",
          "A proposta à vista sempre prevalece sobre a parcelada. No leilão regido pelo CPC, o atraso de qualquer "
          "prestação gera multa de 10% sobre a soma da parcela inadimplida com as vincendas e autoriza o exequente a "
          "pedir a resolução da arrematação ou a executar o valor devido (art. 895, §§ 4º e 5º). Na execução fiscal da "
          "dívida ativa do INSS e da União, a regra é outra: a falta de pagamento de qualquer parcela antecipa o "
          "vencimento do saldo, acrescido de multa de 50% (Lei 8.212/1991, art. 98, §§ 6º e 11).",
          "Ver se o edital admite parcelamento e qual é o indexador. Apresentar a proposta por escrito no prazo: até o "
          "início do primeiro leilão, por valor não inferior ao da avaliação; até o início do segundo, por valor que "
          "não seja vil.",
          ["cpc-895-caput", "cpc-895-par1", "cpc-895-par4-5", "cpc-895-par7-8", "tst-in39-3-XX", "clt-888", "lei8212-98"],
          confirmar=["Não conferida no texto oficial: Portaria PGFN/MF 1.026/2024, sobre o parcelamento da arrematação em "
                     "execução fiscal da União. Há edital da Justiça Federal de São Paulo com entrada de 25% e até 60 "
                     "prestações: confirme as normas vigentes e o edital do leilão.",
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
                                 "parcelamento do valor da arrematação, com a primeira parcela depositada no ato "
                                 "e, em caso de atraso, vencimento antecipado do saldo com multa de 50% (Lei "
                                 "8.212/1991, art. 98, §§ 1º, 4º, 6º e 11). Entrada, número de prestações e "
                                 "restrições estão no edital."}),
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
          "O ITBI é devido ao município onde fica o imóvel, com alíquota definida em lei municipal. A base de cálculo é "
          "o valor venal do bem, que o CTN, depois da Lei Complementar 227/2026, define como o valor pelo qual o bem "
          "seria negociado à vista, em condições normais de mercado, estimado pelo município por critérios técnicos e "
          "contestável pelo contribuinte com avaliação contraditória (art. 38, §§ 1º a 3º). Os emolumentos seguem "
          "tabela estadual. Em imóvel rural, o georreferenciamento pode ser o maior custo adicional.",
          "Consultar na lei do município a alíquota do ITBI e como a prefeitura estima o valor venal, que é a base de "
          "cálculo. Estimar emolumentos pela tabela do Registro de Imóveis. Orçar topografia se o imóvel não for "
          "georreferenciado.",
          ["cf-156-ii", "ctn-38", "ctn-42", "lei-10169-2000", "lei-sp-11331-2002"],
          confirmar=["Se a base de cálculo do ITBI na arrematação é o valor da arrematação. Há notícia de precedentes "
                     "do STJ nesse sentido (AgInt no AREsp 2.050.401, AREsp 1.542.296 e AREsp 1.425.219). "
                     f"{SEM_INTEIRO_TEOR}.",
                     f"Tese do Tema Repetitivo 1.113 do STJ (REsp 1.937.821/SP), sobre a base do ITBI. {SEM_INTEIRO_TEOR}.",
                     "Como os tribunais aplicam à arrematação os §§ 1º a 4º que a Lei Complementar 227/2026 incluiu no "
                     "art. 38 do CTN (valor venal como preço à vista em condições normais de mercado), e se os "
                     "precedentes acima já os consideram: ponto em evolução, confirme a jurisprudência atual.",
                     "Redação vigente dos arts. 35, 38 e 41 do CTN depois da Lei Complementar 227/2026 e como a lei do "
                     "município do imóvel a aplica.",
                     "Alíquota e base de cálculo do ITBI na lei do município do imóvel.",
                     "Tabela de emolumentos vigente do Registro de Imóveis em São Paulo."]),
    regra("quem_pode_lancar", "processo", "info",
          "Quem não pode dar lance",
          "O CPC impede o lance de pessoas ligadas ao processo ou ao bem, entre elas os advogados de qualquer das partes.",
          "Algumas pessoas ligadas ao processo são proibidas de dar lance, entre elas os advogados das partes. Se você "
          "tem alguma ligação com o processo, confirme antes que não está impedido.",
          "Lance dado por pessoa impedida pode levar à invalidação da arrematação por vício (CPC, art. 903, § 1º, I).",
          "Antes de se habilitar, confirmar que não há atuação no processo nem relação com as partes que se enquadre nas "
          "vedações do art. 890 do CPC.",
          ["cpc-890", "cpc-903-par1"], modalidades=["judicial"]),
    regra("eviccao", "titulo", "info",
          "Evicção: perda do imóvel para quem tem direito anterior",
          [("O Código Civil mantém a garantia contra a evicção mesmo na aquisição em hasta pública.", SO_NO_JUDICIAL),
           ("Quem vende responde pela evicção, mas o edital ou o contrato pode reduzir ou excluir essa garantia.",
            FORA_DO_JUDICIAL)],
          ["Se depois da compra aparecer alguém com direito mais antigo sobre o imóvel, a lei dá uma garantia a quem "
           "comprou.",
           ("No leilão judicial, não é certo de quem cobrar: pesquise bem a história do imóvel antes do lance.",
            SO_NO_JUDICIAL),
           ("No leilão extrajudicial e na venda direta, o edital pode limitar essa garantia: leia a cláusula antes de "
            "comprar.", FORA_DO_JUDICIAL)],
          [("No leilão judicial, se o arrematante perder o imóvel para terceiro com direito anterior, a lei assegura a "
            "garantia, mas contra quem ela pode ser exercida (exequente, executado) e com que extensão são pontos "
            "discutidos.", SO_NO_JUDICIAL),
           ("No leilão extrajudicial e na venda direta, quem vende responde pela evicção, mas as partes podem, por "
            "cláusula expressa, reforçar, diminuir ou excluir essa garantia (Código Civil, arts. 447 e 448). Mesmo com "
            "a cláusula de exclusão, quem perde o imóvel tem direito a receber o preço que pagou, se não sabia do "
            "risco da evicção ou, informado dele, não o assumiu (art. 449).", FORA_DO_JUDICIAL),
           "Quem sabia que a coisa era alheia ou litigiosa não pode demandar pela evicção (Código Civil, art. 457): por "
           "isso importa o que o edital informa sobre ações pendentes que envolvam o imóvel."],
          ["Reduzir o risco na origem: cadeia dominial na matrícula e ações reais e possessórias sobre o imóvel.",
           ("No leilão judicial, conferir também as intimações do processo.", SO_NO_JUDICIAL),
           ("No leilão extrajudicial e na venda direta, ler no edital e no contrato a cláusula sobre evicção e o que "
            "se declara sobre ações pendentes.", FORA_DO_JUDICIAL)],
          ["cc-447", "cc-448-457"],
          confirmar=["Posição atual do STJ sobre quem responde pela evicção em arrematação judicial e seus limites."],
          controversia="No leilão judicial, discute-se contra quem o arrematante pode exercer a garantia (exequente "
                       "ou executado) e com que limites."),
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
         "Diz o que se vende, o lance mínimo, a forma de pagamento, a comissão e o que está previsto sobre as dívidas. "
         "No leilão judicial, a lei também define o destino das dívidas do imóvel, e não só o edital.",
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
         "Agravo contra a penhora, a avaliação ou o leilão pode suspender a decisão, se o relator der efeito "
         "suspensivo, e, em alguns casos, levar à invalidação da arrematação.",
         "Consulta de processos de 2º grau do TJSP.", "https://esaj.tjsp.jus.br/cposg/open.do?servico=190201",
         quando=["judicial"], precisa="número do processo", ramos=["estadual"], tribunal="TJSP",
         regra="recurso_pendente", base="CPC, arts. 903, § 1º, 995, parágrafo único, e 1.019, I",
         base_refs=["cpc-903-par1", "cpc-995", "cpc-1019-i"]),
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
    item("consolidacao", "Averbação da consolidação e prova das intimações",
         "No leilão extrajudicial, a intimação para purgar a mora e a comunicação dos leilões, ao devedor e, se houver, "
         "ao terceiro que deu o imóvel em garantia, são os pontos mais atacados.",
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
         "Área abaixo do módulo do imóvel ou da FMP, o que for menor, pode impedir o desmembramento e o registro, "
         "salvo as exceções da lei.",
         "Consulta de índices básicos do INCRA.", "https://www.gov.br/pt-br/servicos/consultar-indices-basicos",
         precisa="município", regra="area_abaixo_fmp", base="Lei 5.868/1972, art. 8º",
         base_refs=["lei5868-8-caput-fmp"]),
    item("embargos", "Embargos e autuações ambientais",
         "O embargo restringe o uso do local onde houve desmatamento ilegal e serve para viabilizar a recuperação da "
         "área. As obrigações de recuperar previstas na lei acompanham o imóvel e passam para quem compra, com ou sem "
         "embargo.",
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
             "de emolumentos: confira cada um antes do lance ou da proposta.",
    "itens": [
        {"id": "comissao", "titulo": "Comissão do leiloeiro", "tipo": "pct_lance", "padrao": 5.0, "regra": "comissao_leiloeiro",
         "nota": "Percentual informado no edital. A regra é de 5% sobre o lance, pagos por quem arremata; no leilão "
                 "judicial, a comissão pode ser arbitrada pelo juiz. O app parte de 5%.",
         "confirmar": "O percentual no edital do leilão.", "modalidades": ["judicial", "extrajudicial"]},
        {"id": "itbi", "titulo": "ITBI", "tipo": "pct_lance", "padrao": 2.0, "regra": "itbi_registro",
         "base": "Constituição Federal, art. 156, II, e lei do município do imóvel",
         "nota": "Imposto da prefeitura sobre a compra. O app parte de 2% apenas como ponto de partida.",
         "confirmar": "A alíquota na lei do município do imóvel e os critérios que a prefeitura usa para estimar o "
                      "valor venal, que é a base de cálculo (CTN, art. 38: preço à vista em condições normais de "
                      "mercado). Essa estimativa pode ser contestada na forma da legislação do município.",
         "modalidades": TODAS},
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
          "É o leilão feito pelo banco ou por outro credor quando não é paga uma dívida garantida pelo imóvel, por "
          "alienação fiduciária ou por hipoteca, como a de um financiamento. Não depende de processo na Justiça: "
          "segue a lei que trata dessa garantia e o edital, mas o devedor pode questionar o leilão em juízo.",
          "extrajudicial_consolidacao"),
    termo("venda_direta", "Venda direta",
          "O dono, quase sempre um banco, vende sem disputa de lances.",
          "Depois de leilões sem comprador, o banco pode vender o imóvel diretamente, nas condições que a lei "
          "permite para cada tipo de garantia. Valem o edital e o contrato.", "venda_direta_banco"),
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
          "arrematação sai depois do pagamento do lance (ou da garantia, quando ele é parcelado), da comissão do "
          "leiloeiro e das demais despesas da execução, e depois de passado o prazo de 10 dias sem alegação de "
          "problema na arrematação. É o documento levado ao cartório para passar o imóvel ao nome de quem "
          "arrematou, e precisa trazer a prova de pagamento do imposto de transmissão (ITBI).", "pagamento_carta"),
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
          "Imposto municipal sobre a compra do imóvel. A lei da cidade define qual das partes paga.",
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
          "É o imposto federal sobre a propriedade rural, cobrado pela Receita Federal ou pelo município que tenha "
          "optado, na forma da lei, por fiscalizar e cobrar o imposto. Para registrar a compra, a lei pede, em regra, "
          "a prova de pagamento dos cinco últimos anos.", "ccir_itr"),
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
          "Cada município tem uma área mínima para dividir terra rural. Abaixo dela, ou do módulo do próprio imóvel "
          "quando este for menor, o desmembramento não é permitido, salvo as exceções da lei.", "area_abaixo_fmp"),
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
        "verificado": "Teor conferido em fonte oficial ou em reprodução do texto; o link aponta para a fonte, que "
                      "deve ser consultada antes de citar. As referências de lei relidas na página oficial do "
                      "Planalto trazem, no banco de referências, a data dessa leitura (campo oficial_em).",
        "nao_verificado": "Referência a conferir no texto oficial antes de usar.",
        "conferencia": "Quando vale \"busca\", o teor foi visto em resultado de busca na internet, em reprodução do "
                       "texto, sem abrir a página oficial indicada no link: releia o dispositivo na fonte antes de "
                       "citar. Em 01/01/2027 as referências de lei com página no Planalto foram relidas no texto "
                       "oficial e perderam essa marca; ela permanece em normas de outros sites, que não foram "
                       "abertos (CNJ, TST, súmulas do STJ, Assembleia Legislativa de São Paulo e Caixa).",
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
