"""Gera o catálogo jurídico da due diligence: collector/garimpo/dd/regras.json e referencias.json.

Entradas: as fichas de verificação em docs/pesquisa/ (cada afirmação com dispositivo, fonte, trecho
conferido e observações), as referências adicionais conferidas em 29/12/2026 e as regras escritas aqui.
Uso: python3 tools/gerar_regras.py [pasta das fichas] [pasta de saída]
Ao mudar uma regra ou referência, edite este arquivo (ou as fichas) e gere de novo.
"""
import json
import pathlib
import re
import sys
import urllib.parse

RAIZ = pathlib.Path(__file__).resolve().parent.parent
NOTAS = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else RAIZ / "docs" / "pesquisa"
SAIDA = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else RAIZ / "collector" / "garimpo" / "dd"
CONFERIDO_EM = "2026-12-29"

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

# Ajustes de redação: tira dos textos exibidos as anotações de bastidor da pesquisa.
REFS["lei5868-8-par3-nulidade"]["ref"] = "Lei 5.868/1972, art. 8º, § 3º"
REFS["lei5868-8-par4-excecoes"]["nota"] = (
    "Resumo: a vedação não se aplica: (I) à alienação destinada comprovadamente à anexação a prédio rústico "
    "confrontante, desde que o imóvel de origem permaneça com área igual ou superior à FMP; (II) a títulos de "
    "regularização fundiária de interesse social em área rural (inciso a conferir no texto oficial); (III) a imóveis "
    "cujos proprietários sejam agricultores familiares nos termos da Lei 11.326/2006; (IV) ao imóvel rural "
    "incorporado à zona urbana do município.")
REFS["lrp-176-par5-certificacao-incra"]["ref"] = "Lei 6.015/1973, art. 176, § 5º; Decreto 4.449/2002, art. 9º"
REFS["lei14711-9-hipoteca"]["ref"] = "Lei 14.711/2023, art. 9º"

# --- 2. Referências adicionais (conferidas em 29/12/2026, salvo indicação) ---------------------
PL = "https://www.planalto.gov.br/ccivil_03/"


def lei(id_, ref, url, nota, verificado, obs="", controvertido=False):
    REFS[id_] = {"id": id_, "tipo": "lei", "tema": "", "ref": ref, "url": url, "nota": "Resumo: " + nota,
                 "verificado": verificado, "controvertido": controvertido, "fonte_oficial": oficial(url), "obs": obs}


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
    "percentual mínimo é de 20% da área do imóvel (inciso II).", False,
    "Percentual do inciso II citado de memória: conferir no texto oficial.")
lei("cflorestal-4", "Lei 12.651/2012, art. 4º", PL + "_ato2011-2014/2012/lei/l12651.htm",
    "define as áreas de preservação permanente (faixas marginais de cursos d'água, entorno de nascentes, encostas "
    "com declividade superior a 45 graus, topos de morro, entre outras), em zonas rurais ou urbanas.", False,
    "Conteúdo citado de memória: conferir larguras e hipóteses no texto oficial.")
lei("cflorestal-29", "Lei 12.651/2012, art. 29, caput e § 2º", PL + "_ato2011-2014/2012/lei/l12651.htm",
    "a inscrição no Cadastro Ambiental Rural (CAR) é obrigatória para todos os imóveis rurais; o cadastro não é "
    "título de reconhecimento de propriedade ou posse (§ 2º).", True)
lei("cc-504", "Código Civil (Lei 10.406/2002), art. 504, caput e parágrafo único", PL + "leis/2002/l10406compilada.htm",
    "o condômino de coisa indivisível não pode vender a sua parte a estranhos se outro consorte a quiser, tanto por "
    "tanto; o condômino preterido pode, depositando o preço, haver para si a parte vendida, se o requerer em 180 dias.",
    True)
lei("cc-1322", "Código Civil, art. 1.322", PL + "leis/2002/l10406compilada.htm",
    "quando a coisa é indivisível e os consortes não querem adjudicá-la a um só, ela é vendida e o apurado é "
    "repartido, com preferência do condômino sobre o estranho em igualdade de oferta.", False,
    "Só o início do artigo foi exibido na conferência: conferir a redação completa no texto oficial.")
lei("cc-1314-1320", "Código Civil, arts. 1.314 e 1.320", PL + "leis/2002/l10406compilada.htm",
    "cada condômino pode usar a coisa conforme a destinação, defender a posse e alienar ou gravar a sua parte ideal "
    "(art. 1.314); a qualquer tempo o condômino pode exigir a divisão da coisa comum (art. 1.320).", False,
    "Citado de memória: conferir no texto oficial.")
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
    "sejam contínuas e pacíficas.", False, "Citado de memória: conferir no texto oficial.")
lei("cc-usufruto", "Código Civil, arts. 1.390, 1.394 e 1.410", PL + "leis/2002/l10406compilada.htm",
    "o usufruto pode recair sobre imóveis (art. 1.390); o usufrutuário tem direito à posse, ao uso, à administração "
    "e à percepção dos frutos (art. 1.394); as causas de extinção estão no art. 1.410 (entre elas, a renúncia e a "
    "morte do usufrutuário).", False, "Citado de memória: conferir no texto oficial.")
lei("et-92-par5", "Lei 4.504/1964 (Estatuto da Terra), art. 92, § 5º", PL + "leis/l4504.htm",
    "a alienação ou a imposição de ônus real ao imóvel não interrompe a vigência dos contratos de arrendamento ou de "
    "parceria, ficando o adquirente sub-rogado nos direitos e obrigações do alienante.", True,
    "A aplicação à arrematação judicial é controvertida.", controvertido=True)
lei("et-92-par3-4", "Lei 4.504/1964, art. 92, §§ 3º e 4º", PL + "leis/l4504.htm",
    "na alienação do imóvel arrendado, o arrendatário tem preferência para adquiri-lo em igualdade de condições, "
    "devendo ser notificado; se não for, pode depositar o preço e haver o imóvel para si no prazo legal.", False,
    "Prazos (30 dias para exercer a preferência; 6 meses para a ação) citados de memória: conferir no texto oficial.")
lei("dec59566-26-VIII", "Decreto 59.566/1966, art. 26, VIII", PL + "decreto/antigos/d59566.htm",
    "o arrendamento se extingue pela perda do imóvel rural.", False,
    "Inciso citado em notícias sobre precedente do STJ: conferir no texto oficial.")
lei("lei6766-3-53", "Lei 6.766/1979, arts. 3º e 53", PL + "leis/l6766.htm",
    "o parcelamento do solo para fins urbanos só é admitido em zonas urbanas, de expansão urbana ou de urbanização "
    "específica definidas pelo município (art. 3º); a alteração de uso do solo rural para fins urbanos depende de "
    "prévia audiência do INCRA e de aprovação do município (art. 53).", False,
    "Citado de memória: conferir no texto oficial.")
lei("incra-ie-5-2022", "Instrução Especial INCRA 5, de 29/07/2022",
    "https://www.gov.br/pt-br/servicos/consultar-indices-basicos",
    "fixa, por município, o módulo fiscal e a fração mínima de parcelamento (FMP); os valores são consultados na "
    "consulta de índices básicos do INCRA.", True,
    "Texto da instrução reproduzido em https://www.lex.com.br/instrucao-especial-incra-no-5-de-29-de-julho-de-2022/")
lei("lrp-195", "Lei 6.015/1973, art. 195", PL + "leis/l6015compilada.htm",
    "se o imóvel não estiver matriculado ou registrado em nome do outorgante, o oficial exige a prévia matrícula e o "
    "registro do título anterior, para manter a continuidade do registro.", False,
    "Citado de memória: conferir no texto oficial.")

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
TODAS = ["judicial", "extrajudicial", "venda_direta", "licitacao"]


def regra(id_, grupo, gravidade, titulo, resumo, por_que, o_que_fazer, refs, sinal=None, confirmar=(),
          controvertido=False, modalidades=None):
    return {"id": id_, "grupo": grupo, "sinal": sinal, "gravidade": gravidade, "titulo": titulo, "resumo": resumo,
            "por_que_importa": por_que, "o_que_fazer": o_que_fazer, "refs": list(refs), "confirmar": list(confirmar),
            "controvertido": controvertido, "modalidades": modalidades or TODAS}


REGRAS = [
    regra("fracao_ideal", "titulo", "critico",
          "Fração ideal: compra-se uma parte, não o imóvel inteiro",
          "Vai a leilão uma cota (por exemplo, 50%) de um imóvel em condomínio com outras pessoas, sem área demarcada.",
          "Quem arremata fração ideal torna-se condômino de terceiros: não recebe área certa, não tem matrícula "
          "própria e depende de acordo, de ação de divisão ou de extinção de condomínio para usar ou vender. Em imóvel "
          "rural, a divisão só é possível se cada parte respeitar a fração mínima de parcelamento do município. Quando "
          "o bem é indivisível e a penhora alcança só a cota do executado, o CPC manda alienar o todo e reservar ao "
          "coproprietário a parte dele no preço: o edital diz qual é o caso.",
          "Confirmar no edital e na matrícula qual percentual é alienado e quem são os demais condôminos. Verificar se "
          "o imóvel comporta divisão acima da fração mínima de parcelamento. Lembrar que os condôminos têm preferência "
          "na arrematação em igualdade de condições. Para casa de campo, só avançar com plano claro de saída (compra "
          "das demais cotas ou divisão).",
          ["cpc-843", "cpc-889", "cpc-894", "cc-504", "cc-1322", "cc-1314-1320", "lei5868-8-caput-fmp",
           "et-65-indivisibilidade"], sinal="fracao_ideal"),
    regra("direitos_possessorios", "titulo", "critico",
          "Direitos possessórios: não há transferência da propriedade",
          "O leilão é da posse ou de direitos sobre o imóvel, não do domínio registrado. Não haverá registro de "
          "propriedade em nome do arrematante.",
          "Quem arremata direitos possessórios recebe a posse que o executado tinha, com os mesmos vícios, e fica "
          "exposto a reivindicação do proprietário registral e a disputas com outros ocupantes. A carta não ingressa na "
          "matrícula como título de propriedade, o imóvel não serve de garantia para financiamento e a regularização "
          "depende, em regra, de usucapião, na qual a posse anterior pode ser somada se contínua e pacífica.",
          "Identificar se existe matrícula ou transcrição e quem é o titular. Levantar origem, tempo e natureza da "
          "posse (contratos, ITR, CCIR, CAR, contas, testemunhas) e ações possessórias ou reivindicatórias em curso. "
          "Visitar o imóvel e ouvir os vizinhos. Estimar custo e prazo da usucapião, que em imóvel rural exige memorial "
          "georreferenciado.",
          ["cc-1207", "cc-1243", "lrp-195", "stj-resp-1123850-usucapiao-geo"], sinal="direitos_possessorios",
          confirmar=["[VERIFICAR: se há matrícula ou transcrição da área e quem é o titular registral]"]),
    regra("nua_propriedade", "titulo", "critico",
          "Nua-propriedade: há usufruto de terceiro",
          "Vende-se a propriedade sem o direito de usar: o usufrutuário continua com a posse, o uso e os frutos enquanto "
          "durar o usufruto.",
          "O usufruto registrado não desaparece com a arrematação da nua-propriedade. O arrematante só poderá ocupar o "
          "imóvel quando o usufruto terminar, o que pode levar muitos anos quando é vitalício.",
          "Ler na matrícula o registro do usufruto (quem é o usufrutuário, se é vitalício, se há mais de um). Conferir "
          "se o usufrutuário foi intimado do leilão. Não serve para uso imediato.",
          ["cc-usufruto", "cpc-804", "cpc-889"], sinal="nua_propriedade"),
    regra("sem_matricula", "titulo", "atencao",
          "Anúncio sem matrícula identificada",
          "O anúncio não informa o número da matrícula nem o cartório. Sem isso não é possível conferir dono, área e ônus.",
          "A matrícula define o que se compra: titular, descrição, área e gravames. O edital de leilão judicial de "
          "imóvel deve trazer a remissão à matrícula e aos registros. A falta do dado no anúncio pode ser simples "
          "omissão do site, mas também pode indicar imóvel sem registro (posse) ou transcrição antiga.",
          "Localizar a matrícula no edital ou no laudo de avaliação. Pedir certidão atualizada de inteiro teor, com "
          "ônus e ações, ao Registro de Imóveis da comarca. Enquanto a matrícula não for identificada, tratar o caso "
          "como direitos possessórios.",
          ["cpc-886", "lrp-176-par1-II-3a", "lrp-195"], sinal="sem_matricula"),
    regra("condominio_rural", "titulo", "atencao",
          "Chácara em condomínio ou loteamento em zona rural",
          "Lotes de chácaras em área rural costumam ser frações ideais de uma gleba maior, sem matrícula própria, ou "
          "parcelamento não aprovado.",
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
          confirmar=["[VERIFICAR: zoneamento municipal da área e aprovação do loteamento na prefeitura e no Registro "
                     "de Imóveis]"]),
    regra("area_abaixo_fmp", "rural", "atencao",
          "Área abaixo da fração mínima de parcelamento",
          "A área informada é menor que a fração mínima de parcelamento usual em São Paulo (em geral 2 hectares; a do "
          "município precisa ser confirmada).",
          "Imóvel rural não pode ser desmembrado em área inferior à fração mínima de parcelamento (FMP) do município. "
          "Se a área leiloada já tem matrícula própria aberta regularmente, o tamanho não impede a compra, mas pode "
          "indicar parcelamento antigo, imóvel já inserido em perímetro urbano ou venda de parte de uma gleba maior. "
          "Se o que se vende é parte ainda não desmembrada, a carta de arrematação pode não ser registrada.",
          "Conferir a FMP do município na consulta de índices básicos do INCRA. Ver se há matrícula própria com a área "
          "anunciada. Confirmar se o imóvel é rural (ITR e CCIR) ou urbano (IPTU). Se for parte de área maior, tratar "
          "como fração ideal.",
          ["lei5868-8-caput-fmp", "et-65-indivisibilidade", "lei5868-8-par3-nulidade", "lei5868-8-par4-excecoes",
           "incra-ie-5-2022"], sinal="area_abaixo_fmp",
          confirmar=["[VERIFICAR: fração mínima de parcelamento do município na consulta de índices básicos do INCRA]"]),
    regra("sem_georreferenciamento", "rural", "atencao",
          "Georreferenciamento e registro da carta",
          "Não há indicação de que o imóvel esteja georreferenciado e certificado no INCRA, o que pode ser exigido para "
          "registrar a arrematação.",
          "A Lei de Registros Públicos exige a descrição georreferenciada do imóvel rural em qualquer transferência, nos "
          "prazos fixados por decreto. O Decreto 12.689/2025 adiou a exigência para 21/10/2029, mas a leitura é "
          "controvertida: há liminar da Justiça Federal que suspendeu parte do decreto, e o Conselho Superior da "
          "Magistratura de São Paulo manteve a exigência para títulos prenotados antes dele. Na prática, o registrador "
          "pode exigir o memorial georreferenciado, e o custo e o prazo do levantamento ficam com o arrematante.",
          "Ver na matrícula se há averbação de georreferenciamento e certificação. Consultar a parcela no SIGEF. "
          "Perguntar ao Registro de Imóveis competente qual é a exigência atual para carta de arrematação. Orçar o "
          "levantamento topográfico e incluir no custo total.",
          ["lrp-176-par4-transferencia", "lrp-176-par3-memorial-georreferenciado", "lrp-176-par5-certificacao-incra",
           "dec12689-2025-prazo-unico-2029", "dec4449-10-calendario-anterior", "lrp-225-par3-autos-judiciais",
           "lrp-176-par13-confrontantes", "cnj-prov-195-2025", "jfma-acao-popular-liminar-2026",
           "csm-sp-geo-tempus-regit-actum", "stj-resp-1646179-possessoria-geo"], sinal="sem_georreferenciamento",
          confirmar=["[CONFIRMAR: não foi localizado precedente específico do CNJ, da CGJ-SP ou do STJ sobre a exigência "
                     "de georreferenciamento para registrar carta de arrematação; confirmar a exigência com o Registro "
                     "de Imóveis da comarca]",
                     "[VERIFICAR: situação atual da liminar na Ação Popular 1086967-47.2025.4.01.3700 (SJMA) e de "
                     "eventual recurso no TRF-1]"], controvertido=True),
    regra("ccir_itr", "rural", "atencao",
          "CCIR e ITR em dia",
          "Sem CCIR e sem prova de quitação do ITR dos últimos cinco exercícios, o imóvel rural não pode ser vendido, "
          "desmembrado ou hipotecado, e o registro de atos fica travado.",
          "A lei condiciona a transmissão e o registro de imóvel rural à apresentação do CCIR e à comprovação do ITR dos "
          "cinco últimos exercícios. O adquirente responde pelo ITR como sucessor, mas, na arrematação em hasta "
          "pública, a sub-rogação dos impostos sobre a propriedade ocorre sobre o preço. Para registrar a carta e, "
          "depois, vender ou dar em garantia, o cadastro precisa estar regular.",
          "Com o código do imóvel no INCRA, emitir o CCIR e ver se há taxas em aberto. Com o CIB (antigo NIRF), emitir "
          "a certidão de débitos de imóvel rural na Receita Federal. Se o anúncio não traz os códigos, buscá-los na "
          "matrícula, no laudo ou no edital.",
          ["lei4947-22-par1-ccir", "lei4947-22-par3-itr", "lei9393-21-itr-cinco-exercicios", "lei9393-5-sucessor",
           "lei9393-4-contribuinte", "ctn-130", "lrp-176-par1-II-3a"]),
    regra("passivo_ambiental", "rural", "atencao",
          "Passivo ambiental acompanha o imóvel",
          "Há menção a embargo, autuação, área degradada ou pendência ambiental. A obrigação de recuperar passa para "
          "quem compra.",
          "As obrigações ambientais têm natureza real e acompanham o imóvel: o novo proprietário pode ser cobrado pela "
          "recomposição de reserva legal e de áreas de preservação permanente e pela reparação de dano causado por "
          "donos anteriores. Embargo ambiental restringe o uso da área embargada. Reserva legal e áreas de preservação "
          "permanente (margens de rios, nascentes, encostas íngremes) também limitam onde se pode construir.",
          "Consultar o CAR do imóvel (situação, reserva legal declarada, sobreposições). Pesquisar embargos do Ibama e "
          "autuações da CETESB e da Polícia Ambiental. Verificar termos de compromisso e ações civis públicas sobre a "
          "área. Na visita, observar cursos d'água, nascentes, declividade e vegetação nativa antes de planejar a casa.",
          ["cflorestal-2-par2", "stj-sumula-623", "stj-tema-1204", "cflorestal-12", "cflorestal-4", "cflorestal-29",
           "caixa-responsabilidade-ambiental"], sinal="passivo_ambiental",
          confirmar=["[VERIFICAR: percentual de reserva legal e faixas de APP aplicáveis ao imóvel, conforme a redação "
                     "vigente dos arts. 4º e 12 da Lei 12.651/2012]"]),
    regra("debitos_arrematante", "onus", "atencao",
          "Edital atribui dívidas ao arrematante",
          "O anúncio diz que débitos do imóvel (impostos, taxas, condomínio ou outros) ficam por conta de quem arrematar.",
          "No leilão judicial, os impostos sobre a propriedade (ITR ou IPTU) anteriores à arrematação se sub-rogam no "
          "preço, e o STJ fixou, no Tema Repetitivo 1.134, que é inválida a cláusula de edital que transfere esses "
          "débitos tributários ao arrematante. Para dívidas não tributárias (condomínio, associação), a discussão é "
          "outra e a previsão do edital pesa. No leilão extrajudicial e nas vendas diretas de bancos não há hasta "
          "pública: vale o que o edital e o contrato estabelecem, e é comum o comprador assumir os débitos.",
          "Ler a cláusula de débitos do edital e pedir ao leiloeiro o valor atualizado das dívidas. Em leilão judicial, "
          "conferir nos autos se a Fazenda habilitou crédito. Emitir a certidão de débitos do imóvel rural (ITR) e "
          "consultar a prefeitura. Somar ao custo total o que for de responsabilidade do comprador.",
          ["ctn-130", "stj-tema-1134", "cpc-908-par1", "lei9393-5-sucessor", "caixa-debitos-leilao",
           "caixa-debitos-venda-online-licitacao"], sinal="debitos_arrematante",
          confirmar=["[CONFIRMAR: modulação dos efeitos do Tema Repetitivo 1.134 do STJ, isto é, a partir de quais "
                     "editais a tese se aplica]",
                     "[CONFIRMAR: tratamento de débitos condominiais e de associação quando o edital os atribui ao "
                     "arrematante]"], controvertido=True),
    regra("penhoras_multiplas", "onus", "atencao",
          "Outras penhoras, hipotecas ou indisponibilidades",
          "A matrícula ou o edital indicam outros credores com garantia ou penhora sobre o mesmo imóvel.",
          "Na alienação judicial, os créditos que recaem sobre o bem se sub-rogam no preço, mas a alienação é ineficaz em "
          "relação ao credor com garantia real ou com penhora anterior averbada que não tenha sido intimado. A hipoteca "
          "registrada não se extingue pela arrematação se o credor hipotecário não foi notificado. Na prática, o "
          "cancelamento de cada gravame depende de ordem judicial e pode exigir pedidos a outros juízos, o que atrasa o "
          "registro e a revenda.",
          "Listar pela matrícula atualizada todos os registros e averbações de ônus. Conferir nos autos a intimação de "
          "cada credor. Verificar indisponibilidades e penhoras de execuções fiscais e trabalhistas. Pedir ao juízo, com "
          "a carta, a ordem de cancelamento dos gravames.",
          ["cpc-889", "cpc-804", "cpc-908-par1", "cc-1499-1501", "cpc-903-par1"], sinal="penhoras_multiplas"),
    regra("recurso_pendente", "processo", "atencao",
          "Recurso ou ação pendente sobre o leilão ou o imóvel",
          "Há recurso, embargos ou outra ação que pode afetar a arrematação.",
          "Assinado o auto, a arrematação é perfeita, acabada e irretratável, ainda que os embargos do executado venham a "
          "ser julgados procedentes. Mesmo assim, ela pode ser invalidada por preço vil ou outro vício, declarada "
          "ineficaz por falta de intimação de credor com garantia, ou resolvida por falta de pagamento. O executado pode "
          "remir a execução até a assinatura do auto, e terceiros podem opor embargos até cinco dias depois da "
          "arrematação, antes da assinatura da carta. Litígio pendente significa prazo maior até a posse e o registro.",
          "Ler no edital a menção a recurso ou processo pendente. Consultar os autos e o segundo grau (agravos contra a "
          "penhora, a avaliação ou o leilão) e verificar se há efeito suspensivo. Lembrar que o arrematante pode "
          "desistir, com devolução do depósito, nas hipóteses do art. 903, § 5º, do CPC.",
          ["cpc-886", "cpc-903-caput", "cpc-903-par1", "cpc-903-par2-3", "cpc-903-par4", "cpc-903-par5", "cpc-675",
           "cpc-826", "cpc-902", "stj-remicao-ate-auto"], sinal="recurso_pendente", modalidades=["judicial"]),
    regra("preco_vil_risco", "processo", "atencao",
          "Lance mínimo muito abaixo da avaliação",
          "O lance mínimo é igual ou inferior à metade da avaliação, ou a avaliação é antiga. Há risco de discussão "
          "sobre preço vil.",
          "O CPC não admite lance por preço vil: abaixo do mínimo fixado pelo juiz e constante do edital ou, na falta "
          "dele, abaixo de 50% da avaliação. Arrematação por preço vil pode ser invalidada. Avaliação defasada aumenta "
          "o risco, porque o executado pode alegar que o valor real é maior. No leilão extrajudicial, a 3ª Turma do STJ "
          "já aplicou o piso de 50% ao segundo leilão da Lei 9.514/1997, ponto que segue controvertido.",
          "Conferir a data do laudo de avaliação e se houve atualização. Verificar o percentual mínimo fixado no edital "
          "para a segunda praça. Havendo coproprietário ou cônjuge alheio à execução, observar o art. 843, § 2º, do "
          "CPC. Desconto grande é oportunidade, mas pede leitura cuidadosa dos autos.",
          ["cpc-891", "cpc-903-par1", "cpc-843", "cpc-896", "lei9514-27-par2", "stj-resp-2096465", "stj-resp-2167979"],
          sinal="preco_vil_risco", controvertido=True),
    regra("ocupado", "posse", "atencao",
          "Imóvel ocupado",
          "Há ocupante no imóvel. A desocupação fica por conta de quem arremata e pode levar meses.",
          "No leilão judicial, a carta de arrematação é expedida com o mandado de imissão na posse. Se o ocupante for "
          "terceiro com título próprio (arrendatário, parceiro, comodatário, posseiro antigo), pode haver embargos de "
          "terceiro ou necessidade de ação própria. No leilão extrajudicial, o adquirente tem direito à reintegração "
          "liminar, com desocupação em 60 dias, e à taxa de ocupação de 1% ao mês. Nas vendas da Caixa, a desocupação é "
          "responsabilidade e custo do comprador.",
          "Descobrir quem ocupa e a que título (executado, caseiro, arrendatário, invasor). Visitar a região e ouvir os "
          "vizinhos. Reservar tempo e verba para a desocupação (custas, diligências, advogado e reparos).",
          ["cpc-901", "cpc-675", "lei9514-30-caput", "lei9514-30-par-unico", "lei9514-37a", "caixa-desocupacao"],
          sinal="ocupado",
          confirmar=["[CONFIRMAR: entendimento do STJ de que a imissão do arrematante na posse de bem em poder do "
                     "executado se faz por mandado nos próprios autos da execução; não tenho o número do julgado, "
                     "confirme no site do tribunal antes de usar (notícia: https://irib.org.br/noticias/detalhes/"
                     "stj-juizo-da-execucao-e-competente-para-determinar-imissao-na-posse-de-bem-arrematado)]"]),
    regra("arrendamento", "posse", "atencao",
          "Arrendamento ou parceria rural em vigor",
          "O imóvel está arrendado ou em parceria. O contrato pode continuar valendo contra o novo dono, e o "
          "arrendatário pode ter preferência.",
          "O Estatuto da Terra dispõe que a alienação do imóvel não interrompe o arrendamento ou a parceria e que o "
          "adquirente fica sub-rogado nos direitos e obrigações do alienante. Há precedente recente da 3ª Turma do STJ "
          "no sentido de que a perda da propriedade por decisão judicial extingue o arrendamento, e doutrina em sentido "
          "contrário para a arrematação: o ponto é controvertido. O arrendatário também tem direito de preferência na "
          "alienação, condicionado, segundo o STJ, aos requisitos do Estatuto (exploração direta e familiar).",
          "Pedir cópia do contrato (prazo, preço, registro, benfeitorias indenizáveis). Verificar se o arrendatário foi "
          "cientificado do leilão. Considerar que a posse direta pode ficar com ele até o fim do prazo e que a retomada "
          "pode exigir notificação e ação de despejo.",
          ["et-92-par5", "et-92-par3-4", "dec59566-26-VIII", "stj-arrendamento-preferencia"], sinal="arrendamento",
          confirmar=["[CONFIRMAR: precedente da 3ª Turma do STJ (Rel. Min. Nancy Andrighi, noticiado em 2026) segundo o "
                     "qual a perda da propriedade por decisão judicial extingue o arrendamento rural; não tenho o número "
                     "do julgado, confirme no site do tribunal antes de usar (notícia: https://www.conjur.com.br/?p=889244)]",
                     "[CONFIRMAR: aplicação do direito de preferência do arrendatário (Estatuto da Terra, art. 92, "
                     "§§ 3º e 4º) à alienação judicial]"], controvertido=True),
    regra("extrajudicial_consolidacao", "extrajudicial", "atencao",
          "Leilão extrajudicial: consolidação e intimações",
          "No leilão de alienação fiduciária, o ponto fraco costuma ser a intimação do devedor para pagar e para o leilão.",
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
          controvertido=True, modalidades=["extrajudicial"]),
    regra("venda_direta_banco", "extrajudicial", "info",
          "Venda direta ou licitação de banco",
          "Imóvel que já passou pelos leilões e é vendido pelo banco em venda direta ou licitação. Valem as regras do "
          "edital e do contrato.",
          "Frustrados os dois leilões, o credor fica com a livre disponibilidade do imóvel e o vende pelas próprias "
          "regras. Na Caixa, a venda é feita no estado em que o imóvel se encontra, a desocupação cabe ao comprador, a "
          "responsabilidade por débitos varia conforme o anúncio e o edital, e o FGTS não se aplica a imóvel rural. Os "
          "editais da Caixa também excluem a responsabilidade do banco por passivo ambiental.",
          "Ler as regras da modalidade e o edital do imóvel (forma de pagamento aceita, débitos, prazo de contratação). "
          "Conferir matrícula, ocupação e situação ambiental como em qualquer compra. Simular o custo total com ITBI, "
          "registro e regularizações.",
          ["lei9514-27-par5", "caixa-desocupacao", "caixa-debitos-leilao", "caixa-debitos-venda-online-licitacao",
           "caixa-responsabilidade-ambiental", "caixa-formas-pagamento", "fgts-imovel-rural"],
          modalidades=["venda_direta", "licitacao"]),
    regra("hipoteca_extrajudicial", "extrajudicial", "info",
          "Execução extrajudicial de hipoteca",
          "Desde a Lei 14.711/2023, hipotecas também podem ser executadas perante o Registro de Imóveis, com leilão "
          "extrajudicial.",
          "O rito é recente e foi declarado constitucional pelo STF. Como há pouca jurisprudência, falhas de intimação "
          "e de procedimento tendem a ser discutidas em juízo.",
          "Conferir na matrícula a averbação do início da excussão e as intimações. Ler o título para ver se há "
          "previsão do procedimento extrajudicial.",
          ["lei14711-9-hipoteca", "stf-adi-7600-7601-7608", "dl70-1966-revogacao-parcial", "stf-tema-249"],
          modalidades=["extrajudicial"]),
    regra("intimacoes_judicial", "processo", "info",
          "Intimações obrigatórias antes do leilão judicial",
          "Executado, coproprietários e credores com garantia ou penhora anterior devem ser cientificados com pelo menos "
          "cinco dias de antecedência.",
          "A falta de intimação é causa frequente de ineficácia ou de anulação da arrematação. O edital também deve ser "
          "publicado com antecedência mínima de cinco dias.",
          "Nos autos, conferir a certidão de intimação de cada pessoa indicada no art. 889 do CPC e a publicação do "
          "edital.",
          ["cpc-889", "cpc-804", "cpc-887", "cpc-886"], modalidades=["judicial"]),
    regra("pagamento_carta", "processo", "info",
          "Pagamento, auto e carta de arrematação",
          "O pagamento é imediato, salvo decisão em contrário. A carta sai depois do depósito, da comissão e das "
          "despesas.",
          "Com a assinatura do auto, a arrematação se aperfeiçoa. A carta de arrematação, com o mandado de imissão na "
          "posse, é o título levado ao Registro de Imóveis.",
          "Ter o valor disponível na data do leilão. Depois do auto, acompanhar o prazo de impugnação e pedir a "
          "expedição da carta.",
          ["cpc-892", "cpc-901", "cpc-903-caput"], modalidades=["judicial"]),
    regra("parcelamento_judicial", "custos", "info",
          "Pagamento parcelado no leilão judicial",
          "É possível propor entrada de pelo menos 25% e saldo em até 30 meses, com hipoteca do próprio imóvel.",
          "A proposta à vista sempre prevalece sobre a parcelada. O atraso gera multa de 10% sobre a parcela inadimplida "
          "somada às vincendas e pode levar à resolução da arrematação.",
          "Ver se o edital admite parcelamento e qual é o indexador. Apresentar a proposta por escrito no prazo: até o "
          "início do primeiro leilão, por valor não inferior ao da avaliação; até o início do segundo, por valor que "
          "não seja vil.",
          ["cpc-895-caput", "cpc-895-par1", "cpc-895-par4-5", "cpc-895-par7-8"], modalidades=["judicial"]),
    regra("comissao_leiloeiro", "custos", "info",
          "Comissão do leiloeiro",
          "Em regra, 5% sobre o valor da arrematação, pagos pelo arrematante além do lance.",
          "A comissão não integra o preço. A carta de arrematação só é expedida depois do pagamento da comissão e das "
          "despesas. A devolução da comissão em caso de anulação ou desistência é discutida caso a caso.",
          "Conferir o percentual no edital e somar ao custo total.",
          ["cpc-884-pu", "dec21981-24-pu", "cnj-res236-7", "cpc-901"], controvertido=True),
    regra("itbi_registro", "custos", "info",
          "ITBI, registro e despesas de regularização",
          "Além do lance e da comissão: ITBI municipal, emolumentos de registro, certidões, eventual georreferenciamento "
          "e regularização de CCIR, ITR e CAR.",
          "O ITBI é devido ao município onde fica o imóvel, com alíquota definida em lei municipal. Os emolumentos "
          "seguem tabela estadual. Em imóvel rural, o georreferenciamento pode ser o maior custo adicional.",
          "Consultar a alíquota do ITBI na lei do município. Estimar emolumentos pela tabela do Registro de Imóveis. "
          "Orçar topografia se o imóvel não for georreferenciado.",
          [],
          confirmar=["[CONFIRMAR: precedentes do STJ segundo os quais a base de cálculo do ITBI na arrematação é o valor "
                     "da arrematação (citados em fontes secundárias: AgInt no AREsp 2.050.401, AREsp 1.542.296 e AREsp "
                     "1.425.219) e a tese do Tema Repetitivo 1.113 (REsp 1.937.821/SP); confirme no site do tribunal "
                     "antes de usar]",
                     "[VERIFICAR: alíquota e base de cálculo do ITBI na lei do município do imóvel]",
                     "[VERIFICAR: tabela de emolumentos vigente do Registro de Imóveis em São Paulo]"]),
    regra("quem_pode_lancar", "processo", "info",
          "Quem não pode dar lance",
          "O CPC impede o lance de pessoas ligadas ao processo ou ao bem, entre elas os advogados de qualquer das partes.",
          "Lance dado por pessoa impedida contamina a arrematação.",
          "Antes de se habilitar, confirmar que não há atuação no processo nem relação com as partes que se enquadre nas "
          "vedações do art. 890 do CPC.",
          ["cpc-890"], modalidades=["judicial"]),
    regra("eviccao", "titulo", "info",
          "Evicção em hasta pública",
          "O Código Civil mantém a garantia contra a evicção mesmo na aquisição em hasta pública.",
          "Se o arrematante perder o imóvel para terceiro com direito anterior, a lei assegura a garantia, mas contra "
          "quem ela pode ser exercida (exequente, executado) e com que extensão são pontos discutidos.",
          "Reduzir o risco na origem: cadeia dominial na matrícula, ações reais e possessórias sobre o imóvel e "
          "intimações do processo.",
          ["cc-447"],
          confirmar=["[CONFIRMAR: posição atual do STJ sobre quem responde pela evicção em arrematação judicial e seus "
                     "limites]"], controvertido=True),
]

# --- 4. Lista de verificação antes do lance ---------------------------------------------------------
def item(id_, titulo, por_que, onde, url=None, url_confirmada=True, quando=None, precisa=None):
    d = {"id": id_, "titulo": titulo, "por_que": por_que, "onde": onde, "modalidades": quando or TODAS}
    if url:
        d["url"] = url
        d["url_confirmada"] = url_confirmada
    if precisa:
        d["precisa"] = precisa
    return d


CHECKLIST = [
    item("edital", "Ler o edital inteiro e as condições de venda",
         "Define o que se vende, o lance mínimo, a forma de pagamento, a comissão e quem paga as dívidas.",
         "Página do lote no site do leiloeiro ou do banco."),
    item("habilitacao", "Cadastro e habilitação no site do leiloeiro",
         "A habilitação costuma exigir cadastro prévio e documentos, com prazo antes do leilão.",
         "Site do leiloeiro."),
    item("matricula_atualizada", "Certidão de matrícula atualizada, com ônus e ações",
         "Confirma dono, área, descrição, hipotecas, penhoras, usufruto e indisponibilidades.",
         "Registro de Imóveis da comarca do imóvel; pedido eletrônico pela central dos registradores.",
         "https://registradores.onr.org.br/", url_confirmada=False, precisa="número da matrícula e cartório"),
    item("autos_processo", "Autos do processo: penhora, avaliação, intimações e decisões",
         "É nos autos que se vê se o leilão está regular e se há impugnações.",
         "Consulta processual do TJSP (e-SAJ) ou do eproc, pelo número do processo.",
         "https://esaj.tjsp.jus.br/cpopg/open.do", quando=["judicial"], precisa="número do processo"),
    item("autos_eproc", "Processo no eproc do TJSP",
         "O TJSP está migrando processos do SAJ para o eproc: o andamento recente pode estar em um ou em outro.",
         "Consulta unificada do eproc.", "https://eproc1g.tjsp.jus.br/eproc", quando=["judicial"],
         precisa="número do processo"),
    item("recursos_2grau", "Recursos no tribunal",
         "Agravo contra a penhora, a avaliação ou o leilão pode suspender ou desfazer a arrematação.",
         "Consulta de processos de 2º grau do TJSP.", "https://esaj.tjsp.jus.br/cposg/open.do?servico=190201",
         quando=["judicial"], precisa="número do processo"),
    item("laudo_avaliacao", "Laudo de avaliação e data da avaliação",
         "Avaliação antiga ou incompleta aumenta o risco de discussão sobre preço vil e esconde benfeitorias ou problemas.",
         "Autos do processo ou anexos do lote.", quando=["judicial"]),
    item("intimacoes", "Intimações do executado, de coproprietários e de credores",
         "A falta de intimação pode tornar a arrematação ineficaz ou anulável.",
         "Certidões nos autos (CPC, art. 889).", quando=["judicial"]),
    item("consolidacao", "Averbação da consolidação e prova das intimações do devedor",
         "No leilão extrajudicial, a intimação para purgar a mora e a comunicação dos leilões são os pontos mais atacados.",
         "Matrícula atualizada e documentos fornecidos pelo banco ou leiloeiro.", quando=["extrajudicial"]),
    item("regras_banco", "Regras da modalidade e forma de pagamento aceita",
         "Venda direta e licitação seguem regras próprias do banco, que mudam por imóvel.",
         "Edital e página do imóvel no site do banco.", quando=["venda_direta", "licitacao"]),
    item("ocupacao", "Quem ocupa o imóvel e a que título",
         "Define prazo e custo para entrar na posse.",
         "Edital, laudo, oficial de justiça e visita ao local."),
    item("visita", "Visita ao imóvel e conversa com vizinhos",
         "Confirma acesso, divisas, água, energia, estado das construções e conflitos de vizinhança.",
         "No local, antes do leilão."),
    item("ccir", "CCIR emitido e sem pendências",
         "Sem CCIR não se registra transmissão de imóvel rural.",
         "Emissão do CCIR no sistema do INCRA.", "https://sncr.serpro.gov.br/ccir/emissao", url_confirmada=False,
         precisa="código do imóvel rural no INCRA"),
    item("itr", "Certidão de débitos do imóvel rural (ITR)",
         "Mostra dívidas de ITR e inscrições em dívida ativa vinculadas ao imóvel.",
         "Receita Federal, opção imóvel rural.",
         "https://www.gov.br/receitafederal/pt-br/servicos/certidoes/emitir-certidao", precisa="CIB (antigo NIRF)"),
    item("cafir", "Situação cadastral do imóvel na Receita (CAFIR)",
         "Confirma que o imóvel existe no cadastro e está ativo.",
         "Consulta ao cadastro de imóvel rural.",
         "https://www.gov.br/pt-br/servicos/consultar-cadastro-nacional-de-imovel-rural", precisa="CIB (antigo NIRF)"),
    item("car", "CAR: situação, reserva legal e sobreposições",
         "Pendências ambientais e sobreposição com vizinhos ou áreas protegidas acompanham o imóvel.",
         "Portal do Cadastro Ambiental Rural.", "https://www.car.gov.br/", precisa="número do CAR ou localização"),
    item("sigef", "Parcela georreferenciada e certificada (SIGEF)",
         "Indica se o perímetro já foi certificado pelo INCRA, o que facilita o registro.",
         "Consulta de parcelas do SIGEF.", "https://sigef.incra.gov.br/consultar/parcelas/",
         precisa="código da parcela, código do imóvel ou nome"),
    item("fmp", "Fração mínima de parcelamento do município",
         "Área abaixo da FMP pode impedir desmembramento e registro.",
         "Consulta de índices básicos do INCRA.", "https://www.gov.br/pt-br/servicos/consultar-indices-basicos",
         precisa="município"),
    item("embargos", "Embargos e autuações ambientais",
         "Área embargada tem uso restrito e gera obrigação de recuperar.",
         "Consulta pública de áreas embargadas do Ibama; CETESB e Polícia Ambiental em São Paulo.",
         "https://servicos.ibama.gov.br/ctf/publico/areasembargadas/ConsultaPublicaAreasEmbargadas.php",
         url_confirmada=False, precisa="nome ou CPF/CNPJ do autuado, ou município"),
    item("prefeitura", "Zoneamento e débitos municipais",
         "Define se o imóvel é rural ou urbano, o que se pode construir e se há IPTU ou taxas em aberto.",
         "Prefeitura do município do imóvel."),
    item("certidoes_executado", "Outras ações contra o executado",
         "Outras execuções, falência ou recuperação podem atingir o imóvel ou gerar disputa sobre o preço.",
         "Certidões de distribuição do TJSP.", "https://www.tjsp.jus.br/Certidoes/Certidoes/CertidoesPrimeiraInstancia",
         precisa="nome e CPF ou CNPJ do executado"),
    item("certidao_federal", "Ações e execuções fiscais na Justiça Federal",
         "Execução fiscal federal pode ter penhora sobre o imóvel.",
         "Certidão de distribuição do TRF3.",
         "https://web.trf3.jus.br/certidaoregional/CertidaoCivelEleitoralCriminal/SolicitarDadosCertidao",
         precisa="nome e CPF ou CNPJ do executado"),
    item("certidao_trabalhista", "Débitos trabalhistas do executado",
         "Execuções trabalhistas costumam gerar penhoras e indisponibilidades.",
         "Certidão Negativa de Débitos Trabalhistas (TST).", "https://www.tst.jus.br/certidao1",
         precisa="CPF ou CNPJ do executado"),
    item("georreferenciamento", "Exigência de georreferenciamento para o registro",
         "O Registro de Imóveis pode exigir memorial georreferenciado para registrar a transferência.",
         "Registro de Imóveis da comarca do imóvel."),
    item("custo_total", "Custo total e lance máximo",
         "Lance, comissão, ITBI, registro, dívidas assumidas, desocupação e regularização definem o preço real.",
         "Calculadora do app, na página do imóvel."),
]

# --- 5. Parâmetros de custo (estimativas editáveis no app) ------------------------------------------
CUSTOS = {
    "aviso": "Estimativa para apoiar a decisão. Os percentuais dependem do edital, da lei municipal e da tabela "
             "de emolumentos: confira cada um antes do lance.",
    "itens": [
        {"id": "comissao", "titulo": "Comissão do leiloeiro", "tipo": "pct_lance", "padrao": 5.0, "regra": "comissao_leiloeiro",
         "nota": "Percentual fixado no edital; em regra 5%.", "modalidades": ["judicial", "extrajudicial"]},
        {"id": "itbi", "titulo": "ITBI", "tipo": "pct_lance", "padrao": 2.0, "regra": "itbi_registro",
         "nota": "[VERIFICAR: alíquota na lei do município; o valor de 2% é apenas ponto de partida]", "modalidades": TODAS},
        {"id": "registro", "titulo": "Registro, certidões e carta", "tipo": "valor", "padrao": None, "regra": "itbi_registro",
         "nota": "[VERIFICAR: tabela de emolumentos do Registro de Imóveis; informe o valor orçado]", "modalidades": TODAS},
        {"id": "debitos", "titulo": "Dívidas assumidas pelo comprador", "tipo": "valor", "padrao": None,
         "regra": "debitos_arrematante", "nota": "Só o que o edital e a lei deixam com o comprador.", "modalidades": TODAS},
        {"id": "desocupacao", "titulo": "Desocupação", "tipo": "valor", "padrao": None, "regra": "ocupado",
         "nota": "Custas, diligências, advogado e reparos, quando o imóvel está ocupado.", "modalidades": TODAS},
        {"id": "georreferenciamento", "titulo": "Georreferenciamento e regularização rural", "tipo": "valor", "padrao": None,
         "regra": "sem_georreferenciamento", "nota": "Topografia, certificação, CCIR, ITR e CAR.", "modalidades": TODAS},
        {"id": "outros", "titulo": "Outros (reforma, cercas, acesso)", "tipo": "valor", "padrao": None, "regra": None,
         "nota": "", "modalidades": TODAS},
    ],
    "parcelamento_judicial": {"entrada_min_pct": 25, "parcelas_max": 30, "multa_atraso_pct": 10, "regra": "parcelamento_judicial"},
}

# --- 6. Montagem e validação ------------------------------------------------------------------------
SINAIS = ["fracao_ideal", "direitos_possessorios", "nua_propriedade", "ocupado", "arrendamento", "area_abaixo_fmp",
          "sem_matricula", "debitos_arrematante", "passivo_ambiental", "sem_georreferenciamento", "penhoras_multiplas",
          "recurso_pendente", "preco_vil_risco", "condominio_rural"]
GRUPOS = {"titulo", "rural", "onus", "processo", "posse", "extrajudicial", "custos"}
GRAVIDADES = {"critico", "atencao", "info", "favoravel"}


def expandir(r: dict) -> dict:
    base, jur, conf = [], [], list(r["confirmar"])
    for rid in r["refs"]:
        ref = REFS[rid]
        if ref["tipo"] == "jurisprudencia":
            j = {"id": rid, "tribunal": ref["tribunal"], "orgao": ref["orgao"], "numero": ref["numero"],
                 "data": ref["data"], "tese": ref["tese"], "url": ref["url"], "confirmado": ref["verificado"],
                 "fonte_oficial": ref["fonte_oficial"]}
            if ref["controvertido"]:
                j["controvertido"] = True
            jur.append(j)
        elif ref["tipo"] == "sintese":
            conf.append(f"[CONFIRMAR: {ref['nota'][8:]}]")
        else:
            b = {"id": rid, "ref": ref["ref"], "url": ref["url"], "nota": ref["nota"], "verificado": ref["verificado"]}
            if ref["controvertido"]:
                b["controvertido"] = True
            base.append(b)
    out = {k: v for k, v in r.items() if k != "refs"}
    out["base_legal"], out["jurisprudencia"], out["confirmar"] = base, jur, conf
    return out


regras = [expandir(r) for r in REGRAS]
ids = [r["id"] for r in regras]
assert len(ids) == len(set(ids))
assert {r["sinal"] for r in regras if r["sinal"]} == set(SINAIS), set(SINAIS) ^ {r["sinal"] for r in regras if r["sinal"]}
for r in regras:
    assert r["grupo"] in GRUPOS and r["gravidade"] in GRAVIDADES, r["id"]
    assert set(r["modalidades"]) <= set(TODAS), r["id"]
for it in CUSTOS["itens"]:
    assert it["regra"] is None or it["regra"] in ids, it

usadas = {rid for r in REGRAS for rid in r["refs"]}
catalogo = {
    "versao": 1,
    "conferido_em": CONFERIDO_EM,
    "aviso": "Resumos para triagem, não transcrições da lei. Cada referência traz o link da fonte. Legislação e "
             "jurisprudência mudam: confira a redação vigente e o inteiro teor antes de usar.",
    "legenda": {
        "verificado": "Teor conferido durante a pesquisa em reprodução do texto ou em fonte oficial; o link aponta para "
                      "a fonte, que deve ser consultada antes de citar.",
        "nao_verificado": "Referência a conferir: citada de memória ou vista só em parte.",
        "fonte_oficial": "Indica se o link é de site oficial (Planalto, Câmara, tribunais, CNJ, Caixa). Quando não é, "
                         "confira o inteiro teor no site do tribunal.",
    },
    "regras": regras,
    "checklist": CHECKLIST,
    "custos": CUSTOS,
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
print("itens de lista:", len(CHECKLIST))
