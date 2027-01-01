"""Motor da due diligence sobre documentos sintéticos. Sem rede e sem documento real."""
import copy
import io
import json
import re
from datetime import datetime

import pytest
from pypdf import PdfWriter

from garimpo import enriquecer
from garimpo.dd import analisar, carregar_catalogo
from garimpo.dd import motor
from garimpo.dd.catalogo import texto_da_venda
from garimpo.dd.datajud import consultar_processo, nao_consultada
from garimpo.dd.pdf import ler_pdf, ler_texto
from garimpo.modelo import BRT
from garimpo.rede import ClienteFalso
from test_dd_datajud import cnj, fonte, resposta
from test_dd_pdf import pdf_com_texto
from test_dd_recorte import DOIS_ITENS, DOIS_LOTES, LAUDO_CONJUNTO
from test_dd_recorte import PROCESSO as PROCESSO_DOS_LOTES

CATALOGO = carregar_catalogo()
AGORA = datetime(2026, 12, 29, 10, 0, tzinfo=BRT)
PROCESSO = cnj()
EXECUTADO = "Fulano Ficticio Pereira"

# --------------------------------------------------------------------------- #
# Documentos sintéticos
# --------------------------------------------------------------------------- #

CABECA = f"""EDITAL DE LEILÃO JUDICIAL ELETRÔNICO
1ª Vara Cível da Comarca de Atibaia. Processo nº {PROCESSO}. Cumprimento de sentença.
Exequente: Banco Exemplo S.A.. Executado: {EXECUTADO}, CPF 123.456.789-09.
"""
PRACAS = """1º Leilão: início em 02/01/2027 às 14h00 e encerramento em 05/01/2027 às 14h00.
2º Leilão: início em 05/01/2027 às 14h01 e encerramento em 25/01/2027 às 14h00.
No 2º leilão não serão aceitos lances inferiores a 60% do valor da avaliação.
A comissão do leiloeiro é de 5% sobre o valor da arrematação.
"""
EDITAL_LIMPO = CABECA + """LOTE ÚNICO: Sítio Santa Luzia, com área total de 12 hectares, objeto da matrícula nº 12.345 do Registro de Imóveis de Atibaia.
Avaliação: R$ 1.500.000,00 em 10/03/2026.
""" + PRACAS
EDITAL_FRACAO = CABECA + """LOTE ÚNICO: Sítio Santa Luzia, com área total de 12 hectares, objeto da matrícula nº 12.345 do Registro de Imóveis de Atibaia.
O que se leiloa é a parte ideal correspondente a 50% do imóvel.
Avaliação: R$ 1.500.000,00 em 10/03/2026.
""" + PRACAS + f"""O imóvel está ocupado pelo executado {EXECUTADO}.
"""
EDITAL_NEGATIVAS = CABECA + """Imóvel: Sítio Santa Luzia, com área total de 12 hectares, matrícula nº 12.345 do Registro de Imóveis de Atibaia.
Avaliação: R$ 1.500.000,00 em 10/03/2026.
O imóvel encontra-se desocupado e livre de arrendamento, parceria ou comodato.
Não há penhora, hipoteca, usufruto ou indisponibilidade além da que originou este leilão.
Não consta recurso ou ação pendente sobre o imóvel.
Eventuais débitos serão sub-rogados no preço da arrematação, na forma do art. 908 do CPC.
Cabe ao interessado verificar a existência de ônus e de restrições ambientais antes de dar o lance.
""" + PRACAS
MATRICULA_LIMPA = """REGISTRO DE IMÓVEIS DE ATIBAIA
MATRÍCULA Nº 12.345 - LIVRO 2 - REGISTRO GERAL
IMÓVEL: Sítio Santa Luzia, com área de 12 hectares, georreferenciado e certificado pelo INCRA.
PROPRIETÁRIO: Fulano Ficticio Pereira, brasileiro, portador do RG 12.345.678-9.
R.1 - COMPRA E VENDA. Adquirente: Fulano Ficticio Pereira.
"""
EXTRAJUDICIAL = """EDITAL DE LEILÃO EXTRAJUDICIAL - ALIENAÇÃO FIDUCIÁRIA - LEI Nº 9.514/97
Credor fiduciário: Banco Exemplo S.A. comunica a venda em leilão do imóvel abaixo, após a consolidação da propriedade.
Imóvel rural com área total de 5 alqueires, matrícula nº 9.876 do Registro de Imóveis de Itu.
1º Leilão: 10/01/2027 às 10h00, lance mínimo R$ 900.000,00. 2º Leilão: 20/01/2027 às 10h00, lance mínimo R$ 400.000,00.
A comissão do leiloeiro será de 5% sobre o lance vencedor.
"""
MATRICULA_CONSOLIDADA = """REGISTRO DE IMÓVEIS DE ITU
MATRÍCULA Nº 9.876 - LIVRO 2 - REGISTRO GERAL
IMÓVEL: Gleba com área de 121.000 m2.
R.1 - ALIENAÇÃO FIDUCIÁRIA em favor de Banco Exemplo S.A..
Av.2 - CONSOLIDAÇÃO DA PROPRIEDADE em favor do credor fiduciário.
"""
VENDA_DIRETA = """REGRAS DE VENDA DIRETA ONLINE - Edital de venda de imóveis do Banco Exemplo
Imóvel: Chácara com área de 24.200 m2, matrícula nº 555 do Registro de Imóveis de Ibiúna.
Os interessados apresentam proposta de compra pelo site. O pagamento é somente à vista.
"""


def documento(tipo, texto, **extra):
    return {"tipo": tipo, "titulo": tipo, "url": f"https://docs.test/{tipo}.pdf", "lido": ler_texto(texto),
            "obs": "", **extra}


def imovel(**extra):
    base = {
        "id": "f-1", "fonte": "f", "url": "https://leiloes.test/lote/1", "titulo": "Sítio em Atibaia",
        "descricao": "Sítio de 12 hectares em Atibaia, com casa sede, poço e pomar, a poucos minutos do centro da cidade.",
        "modalidade": "judicial", "area_ha": 12.0, "avaliacao": 1500000.0, "matricula": "12345", "ibge": 3504107,
        "sinais": [], "status": "aberto",
        "pracas": [{"n": 1, "data": "2027-01-05T14:00:00-03:00", "lance_min": 1500000.0},
                   {"n": 2, "data": "2027-01-25T14:00:00-03:00", "lance_min": 900000.0}],
    }
    base.update(extra)
    return base


def consulta_boa(movimentos=()):
    cliente = ClienteFalso({r"datajud": resposta(fonte(movimentos=list(movimentos)))})
    return consultar_processo(PROCESSO, cliente, chave="k", agora=AGORA)


def rodar(im=None, docs=None, consulta="boa", **kwargs):
    if docs is None:
        docs = [documento("edital", EDITAL_LIMPO), documento("matricula", MATRICULA_LIMPA)]
    kwargs.setdefault("catalogo", CATALOGO)
    return analisar(im or imovel(), docs, agora=AGORA, consulta=consulta_boa() if consulta == "boa" else consulta,
                    **kwargs)


def por_id(resultado):
    return {a["id"]: a for a in resultado["achados"]}


def semaforo(resultado):
    return resultado["parecer"]["semaforo"]


def textos(valor):
    if isinstance(valor, str):
        yield valor
    elif isinstance(valor, dict):
        for v in valor.values():
            yield from textos(v)
    elif isinstance(valor, list):
        for v in valor:
            yield from textos(v)


def conferir_contrato(r):
    """Forma e regras da seção 4 de docs/due-diligence.md."""
    assert set(r) == {"id", "versao", "nivel", "gerado_em", "parecer", "fatos", "achados", "checklist",
                      "documentos", "consultas", "custos", "limites", "data_corte"}
    assert r["versao"] == 1 and r["nivel"] == "automatica" and r["gerado_em"].endswith("-03:00")
    assert set(r["parecer"]) == {"semaforo", "titulo", "resumo"}
    assert r["parecer"]["semaforo"] in ("vermelho", "amarelo", "verde", "indefinido")
    frases = re.split(r"(?<=[.!?]) (?=[A-ZÁÉÍÓÚ])", r["parecer"]["resumo"])
    assert 2 <= len(frases) <= 5, frases
    assert set(r["fatos"]) <= set(motor._CAMPOS_DE_FATOS)
    assert all(v not in (None, "", []) for v in r["fatos"].values())
    ordem = [("critico", "atencao", "info", "favoravel").index(a["gravidade"]) for a in r["achados"]]
    assert ordem == sorted(ordem)
    for a in r["achados"]:
        assert set(a) == {"id", "gravidade", "titulo", "o_que_vimos", "evidencias", "por_que_importa", "base_legal",
                          "jurisprudencia", "o_que_fazer", "confirmar", "controvertido", "em_resumo", "controversia"}
        assert a["titulo"] and a["o_que_vimos"]
        for ev in a["evidencias"]:
            assert set(ev) <= {"trecho", "fonte", "url"} and 0 < len(ev["trecho"]) <= 240 and ev["fonte"]
        regra = CATALOGO.por_id.get(a["id"])
        if regra:
            for campo in ("confirmar", "controvertido"):
                assert a[campo] == regra[campo], (a["id"], campo)
            # leitura em tese (regra geral citada, história da matrícula) sai no máximo como ponto de atenção
            em_tese = regra["gravidade"] == "critico" and a["gravidade"] == "atencao" and a["titulo"].startswith("A confirmar:")
            assert a["gravidade"] == regra["gravidade"] or em_tese, (a["id"], "gravidade")
            assert a["controversia"] == (regra["controversia"] or None)
            assert bool(a["controversia"]) == a["controvertido"]
            # as referências são as da regra que valem para a venda, na ordem do catálogo, sem alteração
            for campo in ("base_legal", "jurisprudencia"):
                assert all(x in regra[campo] for x in a[campo]), (a["id"], campo)
                assert [x["id"] for x in a[campo]] == [x["id"] for x in regra[campo] if x in a[campo]]
            # o texto é o da regra para alguma das vendas; depois dele só pode vir o parágrafo do ramo da Justiça
            vendas = ("judicial", "extrajudicial", "venda_direta", "licitacao", None)
            assert a["o_que_fazer"] in {texto_da_venda(regra, "o_que_fazer", m) for m in vendas}, a["id"]
            assert a["em_resumo"] in {texto_da_venda(regra, "em_resumo", m) for m in vendas}, a["id"]
            textos_da_regra = sorted({texto_da_venda(regra, "por_que_importa", m) for m in vendas}, key=len)
            assert a["por_que_importa"].startswith(tuple(textos_da_regra)), a["id"]
            inicio = [t for t in textos_da_regra if a["por_que_importa"].startswith(t)][-1]
            resto = a["por_que_importa"][len(inicio):].strip()
            assert resto == "" or resto in regra.get("notas_ramo", {}).values(), a["id"]
            assert not any("[" in c for c in a["confirmar"]), "pendência sem colchetes: quem marca é a tela"
        else:
            assert not (a["base_legal"] or a["jurisprudencia"] or a["por_que_importa"] or a["o_que_fazer"])
            assert a["em_resumo"] == "" and a["controversia"] is None
    for item in r["checklist"]:
        assert {"id", "titulo", "estado", "onde", "por_que", "nota"} <= set(item)
        assert set(item) <= {"id", "titulo", "estado", "onde", "por_que", "nota", "url", "url_confirmada", "regra", "base"}
        assert item["estado"] in ("pendente", "feito", "problema", "nao_aplicavel")
        assert ("url" in item) == ("url_confirmada" in item)
        assert "regra" not in item or item["regra"] in CATALOGO.por_id
        # o dispositivo curto vem com a regra que o explica; a exceção é o item da numeração do processo,
        # que cita direto a resolução do CNJ
        assert "base" not in item or "regra" in item or item["id"] == "tribunal_processo"
    for custo in r["custos"]["itens"]:
        assert {"id", "titulo", "valor", "nota"} <= set(custo) <= {"id", "titulo", "valor", "nota", "confirmar"}
        assert "[" not in custo["nota"] and "[" not in custo.get("confirmar", "")
    for d in r["documentos"]:
        assert set(d) <= {"tipo", "titulo", "url", "lido", "paginas", "obs"} and {"tipo", "lido", "obs"} <= set(d)
    for c in r["consultas"]:
        assert {"base", "feita", "quando", "resultado", "motivo"} <= set(c) <= {"base", "feita", "quando", "resultado", "motivo", "url"}
        assert c["base"] and isinstance(c["feita"], bool) and c.get("url", "https://").startswith("https://")
        assert bool(c["motivo"]) != c["feita"] and (c["quando"] is not None) == c["feita"]
    assert set(r["custos"]) == {"base", "itens", "total"}
    assert r["limites"] and r["data_corte"].startswith("Análise feita em 29/12/2026.")
    tudo = list(textos(r))
    assert not any("\u2014" in t for t in tudo)
    assert not any(re.search(r"\d{3}\.\d{3}\.\d{3}-\d{2}|\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}", t) for t in tudo)
    assert not any(t.startswith("http://") for t in tudo)
    assert len(json.dumps(r, ensure_ascii=False).encode()) <= 200 * 1024
    sem_partes = copy.deepcopy(r)
    sem_partes["fatos"].pop("executado", None)
    assert not any("ficticio pereira" in t.lower() for t in textos(sem_partes)), "nome de parte fora de fatos"


# --------------------------------------------------------------------------- #
# Semáforo, seção 4
# --------------------------------------------------------------------------- #

def test_verde_so_com_tudo_lido_consultado_e_sem_apontamentos():
    r = rodar()
    conferir_contrato(r)
    assert semaforo(r) == "verde", [(a["id"], a["o_que_vimos"]) for a in r["achados"]]
    assert {a["gravidade"] for a in r["achados"]} == {"info", "favoravel"}
    assert {"favoravel_matricula", "favoravel_georreferenciamento"} <= set(por_id(r))
    assert "não dispensa" in r["parecer"]["resumo"]


def test_vermelho_por_achado_critico():
    r = rodar(docs=[documento("edital", EDITAL_FRACAO), documento("matricula", MATRICULA_LIMPA)])
    conferir_contrato(r)
    a = por_id(r)["fracao_ideal"]
    assert semaforo(r) == "vermelho" and r["achados"][0] is a
    assert a["titulo"] == "O que vai a leilão é uma fração ideal de 50%"
    assert a["evidencias"][0]["fonte"] == "Edital, p. 1" and "50%" in a["evidencias"][0]["trecho"]
    assert a["evidencias"][0]["url"] == "https://docs.test/edital.pdf"
    assert por_id(r)["ocupado"]["titulo"] == "O imóvel consta como ocupado"
    assert "favoravel_desocupado" not in por_id(r)
    assert r["parecer"]["titulo"].startswith("Risco alto: venda de fração ideal")
    assert r["fatos"]["executado"] == EXECUTADO and r["fatos"]["ocupacao"] == "ocupado"
    ocupacao = next(i for i in r["checklist"] if i["id"] == "ocupacao")
    assert ocupacao["estado"] == "problema"


def test_amarelo_por_achado_de_atencao():
    r = rodar(imovel(sinais=["arrendamento"], descricao="Sítio arrendado a terceiro, com casa sede, poço e pomar, a poucos minutos da cidade."))
    conferir_contrato(r)
    a = por_id(r)["arrendamento"]
    assert semaforo(r) == "amarelo" and a["evidencias"][0]["fonte"] == "Anúncio"
    assert a["evidencias"][0]["url"] == "https://leiloes.test/lote/1"
    assert r["parecer"]["titulo"] == "Atenção: arrendamento"


@pytest.mark.parametrize("docs, faltou", [
    ([], "edital e matrícula"),
    ([("edital", EDITAL_LIMPO)], "matrícula"),
    ([("matricula", MATRICULA_LIMPA)], "edital"),
])
def test_amarelo_por_documento_essencial_nao_lido(docs, faltou):
    r = rodar(docs=[documento(t, x) for t, x in docs])
    conferir_contrato(r)
    assert semaforo(r) == "amarelo" and not any(a["gravidade"] in ("critico", "atencao") for a in r["achados"])
    assert r["parecer"]["titulo"] == f"Atenção: faltou ler {faltou}"
    assert {d["tipo"] for d in r["documentos"]} == {"edital", "matricula"}
    assert any("não fornecid" in x for x in r["limites"])


@pytest.mark.parametrize("consulta", [
    None,
    nao_consultada("sem acesso de rede"),
    consultar_processo(PROCESSO, ClienteFalso({r"datajud": resposta()}), chave="k", agora=AGORA),
    consultar_processo(PROCESSO, ClienteFalso({r"datajud": resposta(fonte(nivelSigilo=1))}), chave="k", agora=AGORA),
])
def test_consulta_nao_feita_ou_inconclusiva_impede_o_verde(consulta):
    r = rodar(consulta=consulta)
    conferir_contrato(r)
    assert semaforo(r) == "amarelo"
    assert any("DataJud" in x for x in r["limites"])


def test_qualquer_documento_fornecido_e_nao_lido_impede_o_verde():
    docs = [documento("edital", EDITAL_LIMPO), documento("matricula", MATRICULA_LIMPA),
            {"tipo": "laudo", "titulo": "Laudo", "lido": None, "obs": "o download falhou: sem conexão"}]
    r = rodar(docs=docs)
    assert semaforo(r) == "amarelo"
    assert r["documentos"][2] == {"tipo": "laudo", "titulo": "Laudo", "lido": False, "paginas": 0,
                                  "obs": "O download falhou: sem conexão."}


def test_leitura_parcial_impede_o_verde():
    paginas = [EDITAL_LIMPO.splitlines(), [], ["Condições gerais do leilão com texto suficiente para leitura " * 2]]
    docs = [documento("edital", EDITAL_LIMPO, lido=ler_pdf(pdf_com_texto(paginas))),
            documento("matricula", MATRICULA_LIMPA)]
    r = rodar(docs=docs)
    assert r["documentos"][0]["lido"] and "Leitura parcial" in r["documentos"][0]["obs"]
    assert semaforo(r) == "amarelo"
    assert next(i for i in r["checklist"] if i["id"] == "edital")["estado"] == "pendente"


def test_indefinido_sem_material():
    vazio = {"id": "f-9", "titulo": "Sítio", "descricao": "", "modalidade": "outro", "sinais": []}
    r = rodar(vazio, docs=[], consulta=None)
    conferir_contrato(r)
    assert semaforo(r) == "indefinido"
    assert r["parecer"]["titulo"] == "Sem material suficiente para opinar"
    assert r["custos"] == {"base": 0, "itens": [], "total": 0}


# --------------------------------------------------------------------------- #
# Modalidades e documentos
# --------------------------------------------------------------------------- #

def test_extrajudicial_com_consolidacao_e_area_em_alqueires():
    im = imovel(modalidade="extrajudicial", matricula=None, area_ha=None, avaliacao=None, municipio="Itu",
                pracas=[{"n": 1, "data": "2027-01-10T10:00:00-03:00", "lance_min": 900000.0}])
    r = rodar(im, docs=[documento("edital", EXTRAJUDICIAL), documento("matricula", MATRICULA_CONSOLIDADA)],
              consulta=nao_consultada("sem número de processo para consultar"))
    conferir_contrato(r)
    a = por_id(r)["extrajudicial_consolidacao"]
    assert "consolidada no credor pela Av.2" in a["o_que_vimos"]
    assert "intimacoes_judicial" not in por_id(r) and "preco_vil_risco" not in por_id(r)
    assert r["fatos"]["area_ha"] == pytest.approx(12.1) and r["fatos"]["area_origem"] == "matricula"
    assert r["fatos"]["matricula"] == "9876" and r["fatos"]["comissao_pct"] == 5
    assert semaforo(r) == "amarelo" and r["custos"]["base"] == 900000
    assert not any(i["id"] == "autos_processo" for i in r["checklist"])
    assert any(i["id"] == "consolidacao" and "consolidação" in i["nota"] for i in r["checklist"])


def test_venda_direta_e_area_em_metros_quadrados():
    im = imovel(modalidade="venda_direta", matricula="555", area_ha=2.42, avaliacao=None,
                pracas=[{"n": 0, "data": "2027-02-01T18:00:00-03:00", "lance_min": 200000.0}])
    r = rodar(im, docs=[documento("edital", VENDA_DIRETA)], consulta=None)
    conferir_contrato(r)
    assert "venda_direta_banco" in por_id(r) and "divergencia_area" not in por_id(r)
    assert r["fatos"]["area_ha"] == pytest.approx(2.42) and r["fatos"]["area_origem"] == "edital"
    assert r["fatos"]["parcelamento"].startswith("Não admitido")
    assert "parcelamento_judicial" not in por_id(r)
    assert "comissao" not in {i["id"] for i in r["custos"]["itens"]}
    assert r["custos"]["total"] == 204000


def test_clausulas_negativas_e_de_praxe_nao_geram_risco():
    r = rodar(docs=[documento("edital", EDITAL_NEGATIVAS), documento("matricula", MATRICULA_LIMPA)])
    conferir_contrato(r)
    assert semaforo(r) == "verde", [(a["id"], a["o_que_vimos"]) for a in r["achados"] if a["gravidade"] != "info"]
    assert "favoravel_desocupado" in por_id(r) and "onus" not in r["fatos"]


def pdf_em_branco():
    escritor = PdfWriter()
    for _ in range(3):
        escritor.add_blank_page(width=595, height=842)
    buffer = io.BytesIO()
    escritor.write(buffer)
    return buffer.getvalue()


@pytest.mark.parametrize("conteudo, motivo", [
    (pdf_em_branco(), "Sem texto suficiente"),
    (b"%PDF-1.4\nlixo", "PDF corrompido"),
    (b"", "Arquivo vazio"),
])
def test_pdf_que_nao_se_le_aparece_como_nao_lido(conteudo, motivo):
    docs = [documento("edital", EDITAL_LIMPO), documento("matricula", "x", lido=ler_pdf(conteudo))]
    r = rodar(docs=docs)
    conferir_contrato(r)
    d = r["documentos"][1]
    assert not d["lido"] and d["obs"].startswith(motivo), d
    assert semaforo(r) == "amarelo"
    assert any('ler o documento "Matrícula"' in x for x in r["limites"])


def test_pdf_com_texto_e_lido_com_pagina_na_fonte():
    paginas = [["REGRAS GERAIS do leilão judicial eletrônico, com lances pela internet e condições gerais."] * 3,
               EDITAL_FRACAO.splitlines()]
    r = rodar(docs=[documento("edital", "x", lido=ler_pdf(pdf_com_texto(paginas)))])
    assert por_id(r)["fracao_ideal"]["evidencias"][0]["fonte"] == "Edital, p. 2"


def test_documento_de_outro_tipo_nao_conta_como_lido_mas_o_alerta_fica():
    texto = ("Anotações soltas sobre uma conversa com o corretor, sem data e sem assinatura de ninguém. "
             "O sítio é vendido como fração ideal de 25% do imóvel, segundo foi dito por telefone.")
    r = rodar(docs=[documento("matricula", texto)])
    conferir_contrato(r)
    assert not r["documentos"][0]["lido"] and "não parece" in r["documentos"][0]["obs"].lower()
    a = por_id(r)["fracao_ideal"]
    assert a["titulo"].startswith("A confirmar:") and "pode indicar" in a["o_que_vimos"]
    assert r["parecer"]["titulo"] == "Risco alto: venda de fração ideal (a confirmar)"
    assert "matricula" in r["fatos"] and r["fatos"].get("onus") is None
    assert a["o_que_vimos"].startswith("Outro documento tem trecho")


def test_numero_de_processo_com_digito_errado_nao_vira_fato():
    errado = PROCESSO[:8] + ("00" if PROCESSO[8:10] != "00" else "01") + PROCESSO[10:]
    r = rodar(imovel(processo=errado), docs=[documento("edital", EDITAL_LIMPO.replace(PROCESSO, errado))],
              consulta=None)
    assert "processo" not in r["fatos"]
    assert any("dígitos verificadores" in x for x in r["limites"])
    assert motor.numero_do_processo(imovel(processo=errado), []) is None
    assert motor.numero_do_processo(imovel(), [documento("edital", EDITAL_LIMPO)]) == PROCESSO


# --------------------------------------------------------------------------- #
# Junção das fontes
# --------------------------------------------------------------------------- #

def test_divergencias_entre_as_fontes():
    edital = EDITAL_LIMPO.replace("12 hectares", "10,5 hectares")
    im = imovel(avaliacao=1400000.0,
                pracas=[{"n": 2, "data": "2027-02-10T14:00:00-03:00", "lance_min": 900000.0}])
    r = rodar(im, docs=[documento("edital", edital), documento("matricula", MATRICULA_LIMPA)])
    conferir_contrato(r)
    a = por_id(r)
    assert a["divergencia_area"]["gravidade"] == "info"
    assert "o edital informa 10,5 ha" in a["divergencia_area"]["o_que_vimos"]
    assert "o anúncio informa 12 ha" in a["divergencia_area"]["o_que_vimos"].lower()
    assert "R$ 1.400.000,00" in a["divergencia_avaliacao"]["o_que_vimos"]
    assert "2º leilão: o anúncio informa 10/02/2027 e o edital, 25/01/2027." == a["divergencia_praca"]["o_que_vimos"]
    assert r["fatos"]["area_ha"] == 12 and r["fatos"]["area_origem"] == "matricula"
    assert r["fatos"]["avaliacao"] == 1500000
    assert "64,29%" in a["divergencia_lance"]["o_que_vimos"] and "60%" in a["divergencia_lance"]["o_que_vimos"]
    assert r["fatos"]["lance_minimo_pct"] == 60


def test_matricula_de_outro_imovel_e_apontada():
    r = rodar(imovel(matricula="777"), docs=[documento("edital", EDITAL_LIMPO),
                                             documento("matricula", MATRICULA_LIMPA)])
    a = por_id(r)["divergencia_matricula"]
    assert a["gravidade"] == "atencao" and "777" in a["o_que_vimos"] and "12345" in a["o_que_vimos"]
    assert semaforo(r) == "amarelo" and "favoravel_matricula" not in por_id(r)
    assert next(i for i in r["checklist"] if i["id"] == "matricula_atualizada")["estado"] == "problema"


def test_processo_diferente_do_anuncio_e_apontado():
    r = rodar(imovel(processo=cnj("2000456")))
    assert por_id(r)["divergencia_processo"]["gravidade"] == "atencao"
    assert r["fatos"]["processo"] == PROCESSO


def test_onus_da_matricula_prevalecem_e_o_resto_vira_aviso():
    matricula = MATRICULA_LIMPA + "R.2 - HIPOTECA em favor de Banco Exemplo S.A..\n"
    edital = EDITAL_LIMPO + "Sobre o imóvel pesa usufruto vitalício em favor de terceiro, registrado na matrícula.\n"
    r = rodar(docs=[documento("edital", edital), documento("matricula", matricula)])
    conferir_contrato(r)
    assert r["fatos"]["onus"] == ["Hipoteca (R.2, em favor do exequente)"]  # o credor tem o nome do exequente do edital
    assert "Usufruto" in por_id(r)["divergencia_onus"]["o_que_vimos"]
    nua = por_id(r)["nua_propriedade"]
    assert nua["titulo"].startswith("A confirmar:") and "não mostra usufruto" in nua["o_que_vimos"]
    assert semaforo(r) == "vermelho"


def test_georreferenciamento_averbado_na_matricula_prevalece():
    r = rodar(imovel(sinais=["sem_georreferenciamento"]))
    assert "sem_georreferenciamento" not in por_id(r)
    assert "divergencia_georreferenciamento" in por_id(r)


def test_sem_matricula_so_quando_nenhuma_fonte_tem():
    r = rodar(imovel(matricula=None, sinais=["sem_matricula"]))
    assert "sem_matricula" not in por_id(r)
    r = rodar(imovel(matricula=None), docs=[], consulta=None)
    assert por_id(r)["sem_matricula"]["o_que_vimos"].startswith("Nenhum número de matrícula")


@pytest.mark.parametrize("modalidade, lance, esperado", [
    ("judicial", 700000.0, True), ("judicial", 750000.0, False), ("extrajudicial", 700000.0, False),
])
def test_preco_vil_so_em_leilao_judicial_e_abaixo_da_metade(modalidade, lance, esperado):
    im = imovel(modalidade=modalidade, pracas=[{"n": 2, "data": "2027-01-25T14:00:00-03:00", "lance_min": lance}])
    r = rodar(im, docs=[], consulta=None)
    assert ("preco_vil_risco" in por_id(r)) is esperado
    if esperado:
        assert por_id(r)["preco_vil_risco"]["titulo"] == "Lance mínimo em 46,67% da avaliação"


def test_area_abaixo_da_fracao_minima_quando_ha_tabela(monkeypatch):
    monkeypatch.setattr(enriquecer, "carregar_fmp", lambda *_: {3504107: 2.0})
    r = rodar(imovel(area_ha=0.5), docs=[], consulta=None)
    assert "0,5 ha" in por_id(r)["area_abaixo_fmp"]["o_que_vimos"]
    assert next(i for i in r["checklist"] if i["id"] == "fmp")["estado"] == "problema"


def test_movimentos_do_processo_viram_achado_factual():
    r = rodar(consulta=consulta_boa([{"nome": "Suspensão do Processo", "dataHora": "20261201100000"}]))
    conferir_contrato(r)
    a = por_id(r)["datajud_movimentos"]
    assert a["gravidade"] == "atencao" and "01/12/2026" in a["o_que_vimos"]
    assert a["evidencias"][0]["fonte"] == "DataJud (CNJ)" and semaforo(r) == "amarelo"
    r = rodar(consulta=consulta_boa([{"nome": "Penhora", "dataHora": "20261201100000"}]))
    assert "datajud_movimentos" not in por_id(r) and semaforo(r) == "verde"


def test_custos_usam_a_praca_vigente_e_a_comissao_do_edital():
    r = rodar(docs=[documento("edital", EDITAL_LIMPO.replace("é de 5% sobre", "é de 4% sobre"))])
    assert r["custos"]["base"] == 1500000
    assert next(i for i in r["custos"]["itens"] if i["id"] == "comissao")["valor"] == 60000
    depois = analisar(imovel(), [], catalogo=CATALOGO, agora=datetime(2027, 3, 1, tzinfo=BRT))
    assert any("já passaram" in x for x in depois["limites"]) and depois["custos"]["base"] == 900000


def test_pedido_entra_so_como_limite():
    pedido = {"id": "f-1", "nivel": "aprofundada", "obs": "conversei com Beltrano CPF 987.654.321-00",
              "anexos": [{"id": "a", "nome": "car.pdf", "tipo": "car"}]}
    r = rodar(pedido=pedido)
    conferir_contrato(r)
    assert "Beltrano" not in json.dumps(r, ensure_ascii=False)
    assert any("aprofundada" in x for x in r["limites"]) and any("anexo" in x for x in r["limites"])


# --------------------------------------------------------------------------- #
# Número do processo informado por quem pediu a análise (números inventados)
# --------------------------------------------------------------------------- #

DO_TRT15 = cnj(sequencial="0010456", ano="2023", jtr="515", origem="0140")
OUTRO_NUMERO = cnj(sequencial="7000001", ano="2022", jtr="826", origem="0048")
SEM_NUMERO_NO_EDITAL = EDITAL_LIMPO.replace(f" Processo nº {PROCESSO}.", "")


def com_numero(numero):
    return {"id": "f-1", "nivel": "automatica", "processo_informado": numero}


def test_processo_informado_deduz_ramo_e_tribunal_e_declara_a_origem():
    r = rodar(docs=[], consulta=None, pedido=com_numero(DO_TRT15))
    conferir_contrato(r)
    assert r["fatos"]["processo"] == DO_TRT15
    assert r["fatos"]["processo_origem"] == "número do processo informado por quem pediu a análise; não consta do anúncio"
    assert any(DO_TRT15 in x and "informado por quem pediu a análise; não consta do anúncio" in x for x in r["limites"])
    assert "leilao_trabalhista" in por_id(r)
    lista = {i["id"]: i for i in r["checklist"]}
    assert {"autos_trt15", "recursos_trt"} <= set(lista) and not {"autos_trt2", "autos_processo", "autos_trf3"} & set(lista)
    assert lista["tribunal_processo"]["estado"] == "pendente", "o número ainda não foi visto no edital"
    assert "confirme no edital" in lista["tribunal_processo"]["nota"]
    assert f"Processo informado: {DO_TRT15}." in lista["autos_trt15"]["nota"]
    so_anuncio = next(x for x in r["limites"] if x.startswith("Dados tirados só do anúncio"))
    assert "processo" not in so_anuncio
    assert not any("três ramos" in x for x in r["limites"])


def test_processo_informado_vai_para_a_consulta_so_quando_falta_o_do_anuncio_e_o_dos_documentos():
    pedido = com_numero(DO_TRT15)
    assert motor.numero_do_processo(imovel(), [], pedido) == DO_TRT15
    assert motor.numero_do_processo(imovel(), [], com_numero(re.sub(r"\D", "", DO_TRT15))) == DO_TRT15
    assert motor.numero_do_processo(imovel(), [documento("edital", SEM_NUMERO_NO_EDITAL)], pedido) == DO_TRT15
    assert motor.numero_do_processo(imovel(processo=PROCESSO), [], pedido) == PROCESSO
    assert motor.numero_do_processo(imovel(), [documento("edital", EDITAL_LIMPO)], pedido) == PROCESSO
    assert motor.numero_do_processo(imovel(), []) is None and motor.numero_do_processo(imovel(), [], {}) is None


@pytest.mark.parametrize("extra, docs, fonte_do_numero", [
    ({"processo": PROCESSO}, [], "o anúncio"),
    ({}, [("edital", EDITAL_LIMPO)], "o edital"),
])
def test_processo_do_anuncio_ou_do_edital_prevalece_sobre_o_informado(extra, docs, fonte_do_numero):
    documentos = [documento(*d) for d in docs]
    r = rodar(imovel(**extra), docs=documentos, consulta=None, pedido=com_numero(OUTRO_NUMERO))
    assert r["fatos"]["processo"] == PROCESSO and "processo_origem" not in r["fatos"]
    aviso = next(x for x in r["limites"] if "foi ignorado" in x)
    assert OUTRO_NUMERO in aviso and f"{fonte_do_numero} traz outro ({PROCESSO})" in aviso
    # informado igual ao que já se tem: nada a dizer
    igual = rodar(imovel(**extra), docs=documentos, consulta=None, pedido=com_numero(PROCESSO))
    assert igual == rodar(imovel(**extra), docs=documentos, consulta=None)


def test_processo_do_anuncio_com_digito_errado_tambem_prevalece():
    errado = "1000123-00.2024.8.26.0100"
    r = rodar(imovel(processo=errado), docs=[], consulta=None, pedido=com_numero(DO_TRT15))
    assert "processo" not in r["fatos"] and "leilao_trabalhista" not in por_id(r)
    assert any("foi ignorado" in x and errado in x for x in r["limites"])


@pytest.mark.parametrize("numero", ["1234", "processo da vara de Atibaia", DO_TRT15.replace("-", "-0", 1),
                                    "0010456-00.2023.5.15.0140", "123.456.789-09"])
def test_processo_informado_invalido_e_ignorado_com_aviso(numero):
    r = rodar(docs=[], consulta=None, pedido=com_numero(numero))
    conferir_contrato(r)
    assert "processo" not in r["fatos"] and "processo_origem" not in r["fatos"]
    aviso = next(x for x in r["limites"] if "informado por quem pediu a análise foi ignorado" in x)
    assert "NNNNNNN-DD.AAAA.J.TR.OOOO" in aviso and numero not in aviso
    assert motor.numero_do_processo(imovel(), [], com_numero(numero)) is None


@pytest.mark.parametrize("valor", [None, "", "   ", 12345, ["x"]])
def test_pedido_sem_numero_informado_nao_muda_o_resultado(valor):
    assert rodar(docs=[], consulta=None, pedido=com_numero(valor)) == rodar(
        docs=[], consulta=None, pedido={"id": "f-1", "nivel": "automatica"})


def test_processo_informado_de_outra_justica_nao_troca_o_ramo_do_anuncio():
    r = rodar(imovel(ramo="trabalho", tribunal="TRT2"), docs=[], consulta=None, pedido=com_numero(OUTRO_NUMERO))
    assert "leilao_trabalhista" in por_id(r) and "autos_trt2" in {i["id"] for i in r["checklist"]}
    assert any("não é da Justiça do Trabalho" in x for x in r["limites"])


def test_movimentos_do_processo_informado_dizem_de_onde_veio_o_numero():
    movimento = {"codigo": 25, "nome": "Suspensão ou sobrestamento", "dataHora": "2026-11-01T10:00:00.000Z"}
    r = rodar(imovel(), docs=[], consulta=consulta_boa([movimento]), pedido=com_numero(PROCESSO))
    achado = por_id(r)["datajud_movimentos"]
    assert f"no processo {PROCESSO} (número informado por quem pediu a análise)" in achado["o_que_vimos"]


# --------------------------------------------------------------------------- #
# Garantias gerais
# --------------------------------------------------------------------------- #

def test_todo_achado_de_sinal_copia_o_catalogo_sem_alterar():
    r = rodar(imovel(sinais=[s for s in enriquecer.SINAIS], avaliacao=1500000.0, matricula=None), docs=[])
    conferir_contrato(r)
    ids = set(por_id(r))
    assert set(CATALOGO.por_sinal) - {"sem_matricula", "preco_vil_risco"} <= ids
    r["achados"][0]["base_legal"].clear()
    assert CATALOGO.regras[0]["base_legal"]


def test_resultado_estavel_e_entradas_intactas():
    im = imovel(sinais=["ocupado", "arrendamento"])
    docs = [documento("edital", EDITAL_FRACAO), documento("matricula", MATRICULA_LIMPA)]
    antes = copy.deepcopy(im)
    um = rodar(im, docs=docs)
    dois = rodar(im, docs=docs, catalogo=carregar_catalogo())
    assert json.dumps(um, ensure_ascii=False) == json.dumps(dois, ensure_ascii=False) and im == antes


def test_dados_pessoais_e_travessao_nao_saem():
    sujo = imovel(titulo="Sítio \u2014 Atibaia", sinais=["ocupado"],
                  descricao=f"Ocupado por {EXECUTADO}, CPF 123.456.789-09 \u2014 CNPJ 12.345.678/0001-90, com pomar.")
    edital = EDITAL_FRACAO + f"O arrendatário é {EXECUTADO} \u2014 imóvel arrendado.\n"
    r = rodar(sujo, docs=[documento("edital", edital, obs="", url="http://inseguro.test/e.pdf")])
    conferir_contrato(r)


def test_documento_estranho_nao_derruba_a_analise(monkeypatch):
    def explodir(*args, **kwargs):
        raise RuntimeError(EXECUTADO)

    original = motor.extrair
    monkeypatch.setattr(motor, "extrair", lambda doc, tipo, **kw: explodir() if tipo == "edital"
                        else original(doc, tipo, **kw))
    r = rodar()
    assert not r["documentos"][0]["lido"] and "RuntimeError" in r["documentos"][0]["obs"]
    assert "Ficticio" not in r["documentos"][0]["obs"]


def test_limite_de_tamanho_corta_na_ordem_e_registra():
    grande = copy.deepcopy(CATALOGO)
    for regra in grande.regras:
        if regra["gravidade"] == "info":
            regra["por_que_importa"] = "x" * 45_000
            regra.pop("por_que_partes", None)
    edital = EDITAL_FRACAO
    r = rodar(docs=[documento("edital", edital)], catalogo=grande)
    assert len(json.dumps(r, ensure_ascii=False).encode()) <= motor.MAX_BYTES_RESULTADO
    assert any("limite de tamanho" in x for x in r["limites"])
    assert "fracao_ideal" in por_id(r) and semaforo(r) == "vermelho"
    assert all(len(e["trecho"]) <= 120 for a in r["achados"] for e in a["evidencias"])


def test_limite_de_tamanho_vale_mesmo_no_pior_caso():
    grande = copy.deepcopy(CATALOGO)
    for regra in grande.regras:
        regra["por_que_importa"] = "x" * 90_000
        regra.pop("por_que_partes", None)
    r = rodar(imovel(sinais=["ocupado", "fracao_ideal", "arrendamento"]), catalogo=grande)
    assert len(json.dumps(r, ensure_ascii=False).encode()) <= motor.MAX_BYTES_RESULTADO
    assert any("críticos foram retirados" in x or "de atenção foram retirados" in x for x in r["limites"])
    assert semaforo(r) == "vermelho"


# --------------------------------------------------------------------------- #
# Ramo da Justiça: lista de verificação, regras e referências
# --------------------------------------------------------------------------- #

DO_TJSP = {"autos_processo", "autos_eproc", "recursos_2grau"}
DO_TRABALHO = {"autos_trt2", "autos_trt15", "recursos_trt"}
DA_FEDERAL = {"autos_trf3"}


def ids_da_lista(resultado):
    return {i["id"] for i in resultado["checklist"]}


def test_lista_de_verificacao_segue_o_ramo_da_justica():
    estadual = rodar()  # o edital traz número de processo da Justiça Estadual de São Paulo
    conferir_contrato(estadual)
    assert DO_TJSP <= ids_da_lista(estadual) and not (DO_TRABALHO | DA_FEDERAL) & ids_da_lista(estadual)
    tribunal = next(i for i in estadual["checklist"] if i["id"] == "tribunal_processo")
    assert tribunal["estado"] == "feito" and "Justiça Estadual (TJSP)" in tribunal["nota"] and PROCESSO in tribunal["nota"]
    assert not any("Estadual, do Trabalho ou Federal" in x for x in estadual["limites"])

    trabalho = rodar(imovel(ramo="trabalho"), docs=[], consulta=None)  # pelo campo do anúncio, sem número
    conferir_contrato(trabalho)
    assert DO_TRABALHO <= ids_da_lista(trabalho) and not (DO_TJSP | DA_FEDERAL) & ids_da_lista(trabalho)
    assert not any("tjsp" in i.get("url", "").lower() and i["id"].startswith(("autos", "recursos"))
                   for i in trabalho["checklist"])
    recurso = next(i for i in trabalho["checklist"] if i["id"] == "recursos_trt")
    assert recurso["regra"] == "leilao_trabalhista" and recurso["base"] == 'CLT, art. 897, alínea "a"'

    da_15 = rodar(imovel(processo=cnj(jtr="515")), docs=[], consulta=None)  # pelo número CNJ
    assert {"autos_trt15", "recursos_trt"} <= ids_da_lista(da_15) and "autos_trt2" not in ids_da_lista(da_15)
    onde = {i["id"]: i["onde"] for i in da_15["checklist"]}["recursos_trt"]
    assert "(15ª Região)" in onde and "2ª ou" not in onde and "(2ª ou 15ª Região)" in recurso["onde"]
    da_2 = rodar(imovel(ramo="trabalho", tribunal="TRT2"), docs=[], consulta=None)
    assert "(2ª Região)" in {i["id"]: i["onde"] for i in da_2["checklist"]}["recursos_trt"]
    assert "autos_trt2" in ids_da_lista(da_2) and "autos_trt15" not in ids_da_lista(da_2)

    federal = rodar(imovel(processo=cnj(jtr="403")), docs=[], consulta=None)
    conferir_contrato(federal)
    assert DA_FEDERAL <= ids_da_lista(federal) and not (DO_TJSP | DO_TRABALHO) & ids_da_lista(federal)

    sem_ramo = rodar(imovel(), docs=[], consulta=None)
    conferir_contrato(sem_ramo)
    assert DO_TJSP | DO_TRABALHO | DA_FEDERAL | {"tribunal_processo"} <= ids_da_lista(sem_ramo)
    assert any("Estadual, do Trabalho ou Federal" in x for x in sem_ramo["limites"])

    extrajudicial = rodar(imovel(modalidade="extrajudicial", ramo="trabalho"), docs=[], consulta=None)
    assert not (DO_TJSP | DO_TRABALHO | DA_FEDERAL | {"tribunal_processo"}) & ids_da_lista(extrajudicial)


def test_itens_da_lista_apontam_a_regra_e_o_dispositivo():
    lista = {i["id"]: i for i in rodar()["checklist"]}
    assert lista["ccir"]["regra"] == "ccir_itr" and lista["ccir"]["base"] == "Lei 4.947/1966, art. 22, § 1º"
    assert lista["fmp"]["regra"] == "area_abaixo_fmp" and lista["recursos_2grau"]["regra"] == "recurso_pendente"
    assert "regra" not in lista["visita"] and "base" not in lista["ocupacao"]
    assert lista["ccir"]["url_confirmada"] is True and lista["matricula_atualizada"]["url_confirmada"] is True
    # o item da numeração do processo cita direto a resolução do CNJ, sem regra do catálogo
    assert "regra" not in lista["tribunal_processo"] and "Resolução CNJ 65/2008" in lista["tribunal_processo"]["base"]
    assert "art. 51" in lista["embargos"]["base"] and lista["embargos"]["regra"] == "passivo_ambiental"


def test_leilao_trabalhista_so_aparece_na_justica_do_trabalho():
    trabalho = rodar(imovel(ramo="trabalho", sinais=["recurso_pendente", "ocupado"]), docs=[], consulta=None)
    conferir_contrato(trabalho)
    achados = por_id(trabalho)
    regra = CATALOGO.por_id["leilao_trabalhista"]
    assert achados["leilao_trabalhista"]["gravidade"] == "info"
    assert achados["leilao_trabalhista"]["controversia"] == regra["controversia"]
    recurso = achados["recurso_pendente"]
    ids = {b["id"] for b in recurso["base_legal"]}
    assert {"clt-897-a", "cpc-903-par1"} <= ids and "lef-1" not in ids
    assert recurso["por_que_importa"].endswith(CATALOGO.por_id["recurso_pendente"]["notas_ramo"]["trabalho"])
    assert "agravo de petição" in recurso["por_que_importa"]
    ocupado = {b["id"] for b in achados["ocupado"]["base_legal"]}
    assert "cpc-901" in ocupado and not any(i.startswith(("lei9514", "caixa")) for i in ocupado)

    estadual = por_id(rodar(imovel(sinais=["recurso_pendente"])))
    assert "leilao_trabalhista" not in estadual
    # na Justiça Estadual corre a execução fiscal de Estado e Município: a nota e a Lei 6.830/1980 aparecem
    do_catalogo = CATALOGO.por_id["recurso_pendente"]
    assert estadual["recurso_pendente"]["por_que_importa"] == (
        f"{do_catalogo['por_que_importa']} {do_catalogo['notas_ramo']['estadual']}")
    ids = {b["id"] for b in estadual["recurso_pendente"]["base_legal"]}
    assert "lef-1" in ids and "clt-897-a" not in ids
    assert all("estadual" in b["ramos"] for b in estadual["recurso_pendente"]["base_legal"] if b.get("ramos"))

    federal = por_id(rodar(imovel(ramo="federal", sinais=["recurso_pendente"]), docs=[], consulta=None))
    assert "leilao_trabalhista" not in federal
    ids = {b["id"] for b in federal["recurso_pendente"]["base_legal"]}
    assert "lef-1" in ids and "clt-897-a" not in ids
    assert "Lei 6.830/1980" in federal["recurso_pendente"]["por_que_importa"]
    assert {j["id"] for j in federal["intimacoes_judicial"]["jurisprudencia"]} == {"stj-sumula-121"}
    assert "Fazenda Pública" in federal["pagamento_carta"]["por_que_importa"]

    # sem ramo conhecido: todas as referências do leilão judicial, nenhum parágrafo de ramo
    sem_ramo = por_id(rodar(imovel(sinais=["recurso_pendente"]), docs=[], consulta=None))
    assert "leilao_trabalhista" not in sem_ramo
    assert sem_ramo["recurso_pendente"]["base_legal"] == CATALOGO.por_id["recurso_pendente"]["base_legal"]
    assert sem_ramo["recurso_pendente"]["por_que_importa"] == CATALOGO.por_id["recurso_pendente"]["por_que_importa"]


def test_referencias_seguem_a_modalidade_da_venda():
    extrajudicial = por_id(rodar(imovel(modalidade="extrajudicial", sinais=["ocupado", "debitos_arrematante"]),
                                 docs=[], consulta=None))
    ocupado = {b["id"] for b in extrajudicial["ocupado"]["base_legal"]}
    assert {"lei9514-30-caput", "caixa-desocupacao"} <= ocupado and not any(i.startswith("cpc-") for i in ocupado)
    assert "stj-tema-1134" not in {j["id"] for j in extrajudicial["debitos_arrematante"]["jurisprudencia"]}
    venda = por_id(rodar(imovel(modalidade="venda_direta", sinais=["ocupado"]), docs=[], consulta=None))
    assert {b["id"] for b in venda["ocupado"]["base_legal"]} == {"caixa-desocupacao"}
    judicial = por_id(rodar(imovel(sinais=["ocupado", "debitos_arrematante"])))
    assert {b["id"] for b in judicial["ocupado"]["base_legal"]} == {"cpc-901", "cpc-675"}
    assert "stj-tema-1134" in {j["id"] for j in judicial["debitos_arrematante"]["jurisprudencia"]}
    # modalidade desconhecida: nada é escondido
    outro = por_id(rodar(imovel(modalidade="outro", sinais=["ocupado"]), docs=[], consulta=None))
    assert outro["ocupado"]["base_legal"] == CATALOGO.por_sinal["ocupado"]["base_legal"]


def test_texto_do_achado_traz_so_o_que_vale_para_a_modalidade_da_venda():
    sinais = ["ocupado", "debitos_arrematante", "indisponibilidade"]
    vendas = {m: por_id(rodar(imovel(modalidade=m, sinais=sinais), docs=[]))
              for m in ("judicial", "extrajudicial", "venda_direta", "licitacao")}
    ocupado = {m: a["ocupado"]["por_que_importa"] for m, a in vendas.items()}
    assert "imissão na posse" in ocupado["judicial"]
    assert "extrajudicial" not in ocupado["judicial"] and "Caixa" not in ocupado["judicial"]
    assert "60 dias" in ocupado["extrajudicial"] and "leilão judicial" not in ocupado["extrajudicial"]
    assert ocupado["venda_direta"] == ocupado["licitacao"]
    assert "Caixa" in ocupado["licitacao"] and "60 dias" not in ocupado["licitacao"]
    assert "Tema Repetitivo 1.134" in vendas["judicial"]["debitos_arrematante"]["por_que_importa"]
    assert "Tema Repetitivo 1.134" not in vendas["venda_direta"]["debitos_arrematante"]["por_que_importa"]
    assert "perguntar ao vendedor" not in vendas["judicial"]["indisponibilidade"]["o_que_fazer"]
    assert "juízo da execução" not in vendas["extrajudicial"]["indisponibilidade"]["o_que_fazer"]
    outro = por_id(rodar(imovel(modalidade="outro", sinais=sinais), docs=[]))
    assert outro["ocupado"]["por_que_importa"] == CATALOGO.por_sinal["ocupado"]["por_que_importa"]


def test_resumo_do_achado_ocupado_segue_a_modalidade():
    resumos = {m: por_id(rodar(imovel(modalidade=m, sinais=["ocupado"]), docs=[]))["ocupado"]["em_resumo"]
               for m in ("judicial", "extrajudicial", "venda_direta", "outro")}
    assert "o juiz pode mandar" in resumos["judicial"] and "por conta de quem compra" not in resumos["judicial"]
    assert "por conta de quem compra" in resumos["venda_direta"] and "juiz" not in resumos["venda_direta"]
    assert resumos["extrajudicial"] == resumos["venda_direta"]
    assert resumos["outro"] == CATALOGO.por_sinal["ocupado"]["em_resumo"]


def test_nota_do_ramo_continua_depois_do_texto_da_modalidade():
    pracas = [{"n": 2, "data": "2027-01-25T14:00:00-03:00", "lance_min": 600000.0}]
    vil = por_id(rodar(imovel(ramo="trabalho", pracas=pracas), docs=[]))["preco_vil_risco"]["por_que_importa"]
    regra = CATALOGO.por_sinal["preco_vil_risco"]
    assert vil == f"{regra['por_que_partes'][0]['texto']} {regra['notas_ramo']['trabalho']}"


def test_catalogo_sem_partes_continua_funcionando():
    antigo = copy.deepcopy(CATALOGO)
    for regra in antigo.regras:
        for campo in ("por_que_partes", "o_que_fazer_partes", "em_resumo_partes", "o_que_e_partes"):
            regra.pop(campo, None)
    ocupado = por_id(rodar(imovel(sinais=["ocupado"]), docs=[], catalogo=antigo))["ocupado"]
    assert ocupado["por_que_importa"] == CATALOGO.por_sinal["ocupado"]["por_que_importa"]
    assert ocupado["em_resumo"] == CATALOGO.por_sinal["ocupado"]["em_resumo"]


def test_indisponibilidade_e_lote_em_area_maior_viram_achados_proprios():
    edital = EDITAL_LIMPO + ("Consta indisponibilidade de bens averbada na matrícula do imóvel.\n"
                             "O lote corresponde a uma área a ser desmembrada da matrícula.\n")
    r = rodar(docs=[documento("edital", edital)])
    conferir_contrato(r)
    achados = por_id(r)
    assert achados["indisponibilidade"]["titulo"] == CATALOGO.por_sinal["indisponibilidade"]["titulo"]
    assert achados["indisponibilidade"]["o_que_vimos"].startswith("O edital menciona indisponibilidade de bens.")
    assert "indisponibilidade" in achados["indisponibilidade"]["evidencias"][0]["trecho"].lower()
    assert achados["maior_area"]["o_que_vimos"].startswith("O edital menciona lote que é parte de uma área maior")
    assert achados["maior_area"]["em_resumo"] == CATALOGO.por_sinal["maior_area"]["em_resumo"]
    assert "penhoras_multiplas" not in achados and semaforo(r) == "amarelo"
    assert "indisponibilidade de bens" in r["parecer"]["titulo"] or "área maior" in r["parecer"]["titulo"]

    # na dúvida o título avisa que é para confirmar, sem afirmar de onde veio
    matricula = MATRICULA_LIMPA + "Av.2 - O imóvel tem parte de 2 hectares pendente de desmembramento.\n"
    duvida = por_id(rodar(docs=[documento("edital", EDITAL_LIMPO), documento("matricula", matricula)]))
    assert duvida["maior_area"]["titulo"] == "A confirmar: há indicação de que o lote é parte de uma área maior"


def test_custos_trazem_o_que_falta_confirmar_sem_colchetes():
    itens = {i["id"]: i for i in rodar()["custos"]["itens"]}
    # os textos vêm do catálogo, sem reescrita: aqui só se confere que chegam inteiros ao resultado
    do_catalogo = {i["id"]: i for i in CATALOGO.custos["itens"]}
    assert itens["itbi"]["confirmar"] == do_catalogo["itbi"]["confirmar"] and "valor venal" in itens["itbi"]["confirmar"]
    assert itens["comissao"]["nota"] == do_catalogo["comissao"]["nota"] and itens["comissao"]["nota"].endswith("O app parte de 5%.")
    assert "confirmar" not in itens["outros"]
    sem_lance = rodar(imovel(pracas=[], lance_min=None), docs=[], consulta=None)["custos"]["itens"]
    assert any(i.get("confirmar") for i in sem_lance) and all("[" not in i["nota"] for i in sem_lance)


# --------------------------------------------------------------------------- #
# Documento de vários imóveis, cláusulas de praxe e leitura em tese
# --------------------------------------------------------------------------- #

def do_lote_2(**extra):
    base = dict(matricula="22.222", area_ha=4.84, avaliacao=420000.0, lance_min=357000.0,
                descricao="Sítio Outono, gleba de terras com 4,84 ha em Atibaia.",
                pracas=[{"n": 1, "data": "2027-03-04T14:00:00-03:00", "lance_min": 420000.0},
                        {"n": 2, "data": "2027-03-25T14:00:00-03:00", "lance_min": 357000.0}])
    base.update(extra)
    return imovel(**base)


def test_edital_de_varios_lotes_e_lido_pelo_lote_do_anuncio():
    r = rodar(do_lote_2(), docs=[documento("edital", DOIS_LOTES)], consulta=None)
    conferir_contrato(r)
    f = r["fatos"]
    assert f["matricula"] == "22222" and f["area_ha"] == 4.84 and f["avaliacao"] == 420000.0
    assert f["processo"] == PROCESSO_DOS_LOTES and f["onus"] == ["Penhora (Av.3, a deste processo)"]
    assert f["ocupacao"] == "desocupado"
    achados = por_id(r)
    assert not {"ocupado", "arrendamento", "penhoras_multiplas", "divergencia_area", "divergencia_matricula",
                "divergencia_avaliacao"} & set(achados)
    doc = r["documentos"][0]
    assert doc["lido"] and "Reúne 2 itens: foi lido o trecho do Lote 2" in doc["obs"]
    assert semaforo(r) == "amarelo" and "matrícula" in r["parecer"]["resumo"]  # só falta a matrícula
    assert not any("vários lotes" in limite for limite in r["limites"])
    # o mesmo edital, para o outro lote, mostra os riscos que são dele
    outro = rodar(do_lote_2(matricula="11.111", area_ha=12.1, avaliacao=950000.0, lance_min=807500.0, pracas=[]),
                  docs=[documento("edital", DOIS_LOTES)], consulta=None)
    assert {"ocupado", "arrendamento", "penhoras_multiplas"} <= set(por_id(outro))
    assert outro["fatos"]["matricula"] == "11111"


def test_sem_identificar_o_lote_o_edital_de_varios_lotes_continua_conservador():
    r = rodar(do_lote_2(matricula="99.999", area_ha=55.0, avaliacao=None, lance_min=None, pracas=[]),
              docs=[documento("edital", DOIS_LOTES)], consulta=None)
    conferir_contrato(r)
    assert "Traz vários lotes" in r["documentos"][0]["obs"]
    assert r["fatos"].get("matricula") == "99.999" and "onus" not in r["fatos"]  # nada próprio veio do edital
    assert all(a["titulo"].startswith("A confirmar:") for a in r["achados"]
               if a["id"] in ("ocupado", "arrendamento", "penhoras_multiplas"))
    assert semaforo(r) != "verde"


def test_clausulas_de_praxe_do_edital_nao_acendem_o_vermelho():
    im = imovel(matricula="44.444", area_ha=7.26, avaliacao=620000.0, lance_min=434000.0, pracas=[],
                descricao="Terreno rural com 7,26 ha, denominado Sítio B.")
    r = rodar(im, docs=[documento("edital", DOIS_ITENS)], consulta=None)
    conferir_contrato(r)
    achados = por_id(r)
    assert not {"fracao_ideal", "ocupado", "direitos_possessorios", "penhoras_multiplas", "nua_propriedade",
                "divergencia_matricula", "divergencia_avaliacao"} & set(achados)
    assert not [a for a in r["achados"] if a["gravidade"] == "critico"] and semaforo(r) == "amarelo"
    assert achados["debitos_arrematante"]["titulo"].startswith("A confirmar:")
    f = r["fatos"]
    assert f["matricula"] == "44444" and f["avaliacao"] == 620000.0 and "onus" not in f
    assert "avaliacao_original" not in f and "vegetacao_nativa_pct" not in f  # uso interno do motor


def test_laudo_de_dois_imoveis_sem_itens_fica_marcado():
    r = rodar(do_lote_2(), docs=[documento("edital", DOIS_LOTES), documento("laudo", LAUDO_CONJUNTO)], consulta=None)
    conferir_contrato(r)
    laudo = r["documentos"][1]
    assert laudo["lido"] and "Trata de 2 imóveis" in laudo["obs"] and "matrícula 22.222" in laudo["obs"]
    achados = por_id(r)
    assert not {"ocupado", "arrendamento", "divergencia_area", "divergencia_avaliacao"} & set(achados)
    # "toda a área é coberta por vegetação nativa" vira ponto de atenção pela regra própria
    vegetacao = achados["vegetacao_nativa"]
    assert vegetacao["gravidade"] == "atencao" and vegetacao["titulo"] == CATALOGO.por_id["vegetacao_nativa"]["titulo"]
    assert vegetacao["o_que_vimos"] == "O laudo informa vegetação nativa em toda a área do imóvel."
    assert vegetacao["evidencias"] and "vegetação nativa" in vegetacao["evidencias"][0]["trecho"]
    assert "passivo_ambiental" not in achados


def test_vegetacao_nativa_so_vira_achado_quando_cobre_boa_parte_da_area():
    base = EDITAL_LIMPO + "Conforme o laudo, o imóvel tem aproximadamente {} de área de vegetação nativa.\n"
    muito = rodar(docs=[documento("edital", base.format("99,54%")), documento("matricula", MATRICULA_LIMPA)])
    conferir_contrato(muito)
    achado = por_id(muito)["vegetacao_nativa"]
    assert achado["o_que_vimos"] == "O edital informa vegetação nativa em cerca de 99,54% da área do imóvel."
    assert achado["por_que_importa"] == CATALOGO.por_id["vegetacao_nativa"]["por_que_importa"]
    assert "99,54%" in achado["evidencias"][0]["trecho"] and "passivo_ambiental" not in por_id(muito)
    assert semaforo(muito) == "amarelo"
    assert muito["parecer"]["titulo"] == "Atenção: vegetação nativa em grande parte da área"
    pouco = rodar(docs=[documento("edital", base.format("30%")), documento("matricula", MATRICULA_LIMPA)])
    assert not {"passivo_ambiental", "vegetacao_nativa"} & set(por_id(pouco)) and semaforo(pouco) == "verde"


def test_gravames_do_proprio_processo_nao_viram_outros_credores():
    onus = ("Ônus e Gravames: R.1 - HIPOTECA em favor de Banco Exemplo S.A. (exequente da presente Ação); "
            "AV.2 - PENHORA referente aos autos da presente Ação.\n")
    im = imovel(sinais=["penhoras_multiplas"], descricao="Sítio de 12 hectares em Atibaia. " + onus)
    r = rodar(im, docs=[documento("edital", EDITAL_LIMPO + onus)], consulta=None)
    conferir_contrato(r)
    assert "penhoras_multiplas" not in por_id(r)
    assert r["fatos"]["onus"] == ["Hipoteca (R.1, em favor do exequente)", "Penhora (Av.2, a deste processo)"]
    # havendo outro credor no texto, o sinal do anúncio continua valendo (o edital não cita ônus nenhum)
    outro = onus + "AV.3 - PENHORA em favor de Outro Credor Ltda.\n"
    r = rodar(imovel(sinais=["penhoras_multiplas"], descricao="Sítio de 12 hectares em Atibaia. " + outro))
    conferir_contrato(r)
    achado = por_id(r)["penhoras_multiplas"]
    assert achado["titulo"].startswith("Há indicação") and achado["o_que_vimos"].startswith("O anúncio menciona")
    assert {e["fonte"] for e in achado["evidencias"]} == {"Anúncio"} and semaforo(r) == "amarelo"


def test_valor_original_que_o_edital_atualizou_nao_diverge_do_laudo():
    edital = EDITAL_LIMPO.replace("Avaliação: R$ 1.500.000,00 em 10/03/2026.",
                                  "Imóvel avaliado em R$ 1.400.000,00, em 10/03/2026. Atualizado para R$ 1.500.000,00, em 05/11/2026.")
    laudo = "LAUDO DE AVALIAÇÃO\nImóvel: Sítio Santa Luzia, matrícula nº 12.345, com 12 hectares.\nValor total de avaliação: R$ 1.400.000,00.\n"
    r = rodar(docs=[documento("edital", edital), documento("laudo", laudo), documento("matricula", MATRICULA_LIMPA)])
    conferir_contrato(r)
    assert r["fatos"]["avaliacao"] == 1500000.0 and r["fatos"]["avaliacao_data"] == "2026-03-10"
    assert "divergencia_avaliacao" not in por_id(r)
    # valor diferente do original e do atualizado continua sendo divergência
    r = rodar(docs=[documento("edital", edital), documento("laudo", laudo.replace("1.400.000,00", "1.100.000,00")),
                    documento("matricula", MATRICULA_LIMPA)])
    assert "divergencia_avaliacao" in por_id(r)


def test_historia_da_matricula_pede_conferencia_sem_acender_o_vermelho():
    matricula = MATRICULA_LIMPA + "R.2 - VENDA da fração ideal de 50% do imóvel a Beltrano Ficticio, em 1998.\n"
    r = rodar(docs=[documento("edital", EDITAL_LIMPO), documento("matricula", matricula)])
    conferir_contrato(r)
    fracao = por_id(r)["fracao_ideal"]
    assert fracao["titulo"].startswith("A confirmar:") and fracao["gravidade"] == "atencao"
    assert semaforo(r) == "amarelo" and not [a for a in r["achados"] if a["gravidade"] == "critico"]
    # o edital que afirma a venda de fração ideal continua crítico
    assert por_id(rodar(docs=[documento("edital", EDITAL_FRACAO)]))["fracao_ideal"]["gravidade"] == "critico"


ONUS_DO_PROCESSO = ("Ônus: R.1 - HIPOTECA em favor do Banco Exemplo S.A. (exequente da presente Ação); "
                    "AV.2 - PENHORA referente aos autos da presente Ação")


def com_sinal_de_credores(descricao):
    return imovel(sinais=["penhoras_multiplas"], descricao=descricao)


@pytest.mark.parametrize("resto", [
    "; AV.3 - ARRESTO em favor de Outro Credor Ltda.",
    "; AV.3/12.345 - SEQUESTRO do imóvel.",
    ". O imóvel foi arrestado em outro feito.",
    ". Não houve baixa do arresto do Banco Inventado S.A.",
    ", havendo diversos credores com crédito habilitado.",
    ". Há concurso singular de credores.",
    ". Crédito trabalhista habilitado nos autos.",
    ". Constam outros ônus na matrícula.",
    "; e penhora em favor de Outro Credor Ltda.",
    "; AV.3 - PROTESTO CONTRA ALIENAÇÃO DE BENS.",
    "; AV-3/12.345 - caução locatícia.",
    ". Averbação nº 4: caução locatícia.",
    ". AV.4, AV.5 e 7 - ações averbadas.",
])
def test_sinal_de_outros_credores_do_anuncio_fica_quando_o_texto_cita_mais_que_o_processo(resto):
    descricao = "Sítio de 12 hectares em Atibaia. " + ONUS_DO_PROCESSO + resto
    r = rodar(com_sinal_de_credores(descricao))
    conferir_contrato(r)
    achado = por_id(r)["penhoras_multiplas"]
    assert semaforo(r) == "amarelo" and achado["o_que_vimos"].startswith("O anúncio ")
    assert achado["evidencias"] and {e["fonte"] for e in achado["evidencias"]} == {"Anúncio"}


@pytest.mark.parametrize("onus", [
    "PENHORA destes autos, AV.3 - PROTESTO CONTRA ALIENAÇÃO.",
    "PENHORA destes autos e Av.3 protesto contra alienação.",
])
def test_ato_de_outro_assunto_ao_lado_da_penhora_do_processo_nao_e_tomado_por_ela(onus):
    r = rodar(com_sinal_de_credores("Sítio de 12 hectares em Atibaia. " + onus))
    assert "Av.3" in por_id(r)["penhoras_multiplas"]["o_que_vimos"] and semaforo(r) == "amarelo"


@pytest.mark.parametrize("descricao", [
    f"Sítio em Atibaia. {ONUS_DO_PROCESSO}; AV.3 - P",
    f"Sítio em Atibaia. {ONUS_DO_PROCESSO}; AV",
    f"Sítio em Atibaia. {ONUS_DO_PROCESSO}...",
    f"Sítio em Atibaia. {ONUS_DO_PROCESSO}\u2026",
    f"Sítio em Atibaia. {ONUS_DO_PROCESSO};",
    f"Sítio em Atibaia. {ONUS_DO_PROCESSO} e",
    f"Sítio em Atibaia. {ONUS_DO_PROCESSO}. Imóvel com (casa sede",
    (f"Sítio em Atibaia. {ONUS_DO_PROCESSO}. " + "Casa sede, poço e pomar perto do centro. " * 60)[:enriquecer.DESCRICAO_MAX],
])
def test_texto_cortado_do_anuncio_nao_prova_que_so_ha_gravames_do_processo(descricao):
    r = rodar(com_sinal_de_credores(descricao))
    conferir_contrato(r)
    achado = por_id(r)["penhoras_multiplas"]
    assert semaforo(r) == "amarelo" and achado["titulo"].startswith("A confirmar:")
    assert "cortado" in achado["o_que_vimos"] or "Av.3" in achado["o_que_vimos"]
    assert achado["evidencias"]


def test_texto_cortado_do_anuncio_nao_pesa_quando_o_edital_inteiro_so_tem_gravames_do_processo():
    cortado = com_sinal_de_credores(f"Sítio em Atibaia. {ONUS_DO_PROCESSO}...")
    edital = EDITAL_LIMPO + ONUS_DO_PROCESSO + ".\n"
    # o edital lido por inteiro traz o que o anúncio cortou: só a hipoteca e a penhora do próprio processo
    r = rodar(cortado, docs=[documento("edital", edital), documento("matricula", MATRICULA_LIMPA)])
    conferir_contrato(r)
    assert "penhoras_multiplas" not in por_id(r)
    # o edital que mostra outro credor continua a gerar o alerta, agora afirmado
    outro = edital + "AV.3 - PENHORA em favor de Outro Credor Ltda., processo nº 0001234-56.2020.8.26.0048.\n"
    r = rodar(cortado, docs=[documento("edital", outro), documento("matricula", MATRICULA_LIMPA)])
    assert not por_id(r)["penhoras_multiplas"]["titulo"].startswith("A confirmar:")
    # edital com página sem texto não foi lido por inteiro: a dúvida do anúncio cortado continua
    falho = edital + "\f \f" + "Condições gerais de venda: o pagamento é à vista.\n"
    r = rodar(cortado, docs=[documento("edital", falho), documento("matricula", MATRICULA_LIMPA)])
    achado = por_id(r)["penhoras_multiplas"]
    assert achado["titulo"].startswith("A confirmar:") and "cortado" in achado["o_que_vimos"]
    # sem edital que liste os gravames, o anúncio cortado também mantém a dúvida
    r = rodar(cortado)
    assert "cortado" in por_id(r)["penhoras_multiplas"]["o_que_vimos"]


def test_texto_cortado_pelo_proprio_coletor_mantem_o_sinal():
    inteiro = (f"{ONUS_DO_PROCESSO}. " + "Casa sede, poço e pomar perto do centro. " * 40
               + "AV.3 - PENHORA em favor de Outro Credor Ltda.")
    guardado = enriquecer.limpar(inteiro, enriquecer.DESCRICAO_MAX)
    assert "AV.3" not in guardado
    assert "penhoras_multiplas" in por_id(rodar(com_sinal_de_credores(guardado)))
    # a página relida por inteiro passa do tamanho guardado na base e vale como texto completo
    completo = inteiro.replace("AV.3 - PENHORA em favor de Outro Credor Ltda.", "Visitas com agendamento.")
    assert len(completo) > enriquecer.DESCRICAO_MAX
    assert "penhoras_multiplas" not in por_id(rodar(com_sinal_de_credores(completo)))


@pytest.mark.parametrize("texto", [
    ONUS_DO_PROCESSO,
    ONUS_DO_PROCESSO + ". Imóvel desocupado, na Av. 9 de Julho, 100.",
    ONUS_DO_PROCESSO + ". Eventuais outros ônus devem ser verificados pelo interessado.",
    ONUS_DO_PROCESSO + ". Não há outros credores nem arresto.",
    "R.01/12.345 - HIPOTECA em favor do exequente; AV.02/12.345 - PENHORA destes autos.",
    "AV.2/12.345, de 10 de março de 2021 - PENHORA dos presentes autos.",
    "Penhora dos presentes autos (Av.3).",
    "Consta penhora exequenda averbada na Av.5 da matrícula.",
])
def test_so_gravames_do_processo_dispensam_o_sinal_do_anuncio(texto):
    r = rodar(com_sinal_de_credores("Sítio de 12 hectares em Atibaia. " + texto))
    assert "penhoras_multiplas" not in por_id(r) and semaforo(r) == "verde"


OUTRO_PROCESSO = cnj("7654321")


@pytest.mark.parametrize("resto", [
    # gravame sem número de ato e sem "em favor de"
    ". Há ainda penhora trabalhista sobre o imóvel.",
    ". Consta penhora da Fazenda do Estado de São Paulo.",
    ". Há mais duas penhoras na matrícula.",
    ". Consta mais de uma penhora.",
    ". Há penhora e gravames sobre o imóvel.",
    f". Penhoras no processo nº {PROCESSO} e da Fazenda Nacional.",
    ". Penhora da 2ª Vara do Trabalho de Atibaia.",
    ". Penhora: Justiça do Trabalho.",
    ". PENHORA - Exequente: Fazenda Nacional.",
    ". PENHORA (Exequente: Fazenda Nacional).",
    f". Penhora, processo nº {OUTRO_PROCESSO}.",
    ". Penhora na execução fiscal nº 1234/2015.",
    ". Há hipoteca em segundo grau.",
    ". Hipoteca cedular ao Banco Inventado S.A.",
    ". Há execução fiscal averbada na matrícula.",
    ". Imóvel penhorado pelo Município de Atibaia.",
    ". O imóvel também foi penhorado em ação de cobrança.",
    ". Constrição determinada pela 2ª Vara do Trabalho.",
    f". Imóvel penhorado no processo nº {OUTRO_PROCESSO}.",
    ". Imóvel penhorado nos autos nº 1234/2015.",
    # credor de nome neutro
    "; e penhora em favor de Banco Inventado S.A.",
    "; e penhora em favor da Fazenda Nacional.",
    ". Ônus em favor da Fazenda Nacional.",
    # a fórmula do processo está na frase, mas qualifica outra coisa
    ". Penhora em favor de Banco Inventado S.A., intimado nestes autos.",
    ". Hipoteca em favor do Banco Inventado S.A., com ciência nestes autos.",
    ". Penhora com preferência à destes autos.",
    ". Penhoras destes autos e da 2ª Vara do Trabalho.",
    # praxe ou hipótese ao lado não desfaz o que a frase afirma
    ". O arrematante requererá a baixa da penhora da Fazenda Nacional.",
    ". Não houve baixa da penhora.",
    ". Baixa da penhora pendente.",
    ". Eventuais débitos correm por conta do arrematante, há penhora da Fazenda Nacional.",
    ". Parcelamento em 30 vezes, penhora na matrícula.",
    ". Pagamento à vista, penhora na matrícula.",
    ". PENHORA destes autos, havendo também penhora da Fazenda Nacional.",
    # constrição de outro tipo, sem número de ato
    ". Arresto.",
    ". O arresto averbado será baixado.",
    ". Bloqueio judicial na matrícula.",
    ". Cédula de crédito rural em favor do Banco Inventado S.A.",
    ". Consta protesto contra alienação de bens.",
    ". Há outros credores, que serão intimados.",
])
def test_gravame_sem_prova_de_ser_do_processo_mantem_o_sinal(resto):
    r = rodar(com_sinal_de_credores("Sítio de 12 hectares em Atibaia. " + ONUS_DO_PROCESSO + resto))
    conferir_contrato(r)
    achado = por_id(r)["penhoras_multiplas"]
    assert semaforo(r) == "amarelo" and achado["gravidade"] == "atencao"
    assert achado["evidencias"] and {e["fonte"] for e in achado["evidencias"]} == {"Anúncio"}


def test_numero_do_processo_do_leilao_decide_de_quem_e_a_penhora():
    # o único número do texto é o de outro processo: a leitura solta do anúncio o tomaria pelo do leilão
    def do_anuncio(numero):
        return por_id(rodar(com_sinal_de_credores(f"Sítio de 12 hectares em Atibaia. AV.2 - PENHORA, processo nº {numero}.")))
    assert "penhoras_multiplas" in do_anuncio(OUTRO_PROCESSO)
    assert "penhoras_multiplas" not in do_anuncio(PROCESSO)


@pytest.mark.parametrize("resto, ato", [
    (". Averbação nº 4: caução locatícia.", "Av.4"),
    ("; Registro 3 - caução.", "R.3"),
    ("; Averbação 3 - protesto contra alienação.", "Av.3"),
    (". Averbações nºs 5 e 6: bloqueios.", "Av.5"),
    (". Averbações 5 e 6 - bloqueios.", "Av.5"),
    (". Averbação 05: bloqueio judicial.", "Av.5"),
    (". Averbação de nº 7: restrição.", "Av.7"),
    (". Averbação número 7 - restrição.", "Av.7"),
    (". Registros n. 3 e 4: cauções.", "R.3"),
])
def test_ato_escrito_por_extenso_conta_como_ato_citado(resto, ato):
    r = rodar(com_sinal_de_credores("Sítio de 12 hectares em Atibaia. " + ONUS_DO_PROCESSO + resto))
    assert f"cita o ato {ato}," in por_id(r)["penhoras_multiplas"]["o_que_vimos"] and semaforo(r) == "amarelo"


@pytest.mark.parametrize("fim", [
    "\u2026",
    "\u2026 Alertas da fonte: Venda de direitos sobre o imóvel.",
    "; AV\u2026 Alertas da fonte: Descrição cita algo.",
    ". Consta também pen\u2026 Alertas da fonte: Descrição cita algo.",
    ". Consta também pen... Alertas da fonte: Descrição cita algo.",
    ", Alertas da fonte: Descrição cita algo.",
    ". Casa sede (com Alertas da fonte: Descrição cita algo (confira).",
    " [...] Visitas com agendamento.",
])
def test_texto_cortado_antes_da_emenda_da_fonte_mantem_o_sinal(fim):
    r = rodar(com_sinal_de_credores("Sítio de 12 hectares em Atibaia. " + ONUS_DO_PROCESSO + fim))
    conferir_contrato(r)
    assert semaforo(r) == "amarelo" and "cortado" in por_id(r)["penhoras_multiplas"]["o_que_vimos"]


@pytest.mark.parametrize("resto", [
    # praxe sobre credores e pagamento
    ". Os demais credores serão intimados na forma do art. 889 do CPC.",
    ". Ficam intimados os demais credores.",
    ". Intimação do executado, dos credores hipotecários e dos credores com penhora averbada.",
    ". Os créditos habilitados serão pagos conforme a ordem de preferência.",
    ". O pagamento dos credores habilitados seguirá a ordem de preferência.",
    ". Havendo pluralidade de credores, o dinheiro será distribuído conforme o art. 908 do CPC.",
    # praxe sobre a baixa
    ". Caberá ao arrematante requerer o cancelamento das penhoras e demais gravames.",
    ". As penhoras e hipotecas serão canceladas após a arrematação.",
    ". Serão baixadas as penhoras após a expedição da carta.",
    ". Demais ônus por conta do arrematante.",
    ". Saldo garantido por hipoteca judicial do próprio imóvel.",
    ". Cabe ao interessado verificar a existência de penhoras, arrestos e outros ônus.",
    # hipótese e negação
    ". Eventual arresto será baixado pelo juízo.",
    ". Caso existam outras penhoras, serão baixadas.",
    ". Penhoras, se houver, serão sub-rogadas no preço.",
    ". Não há outras penhoras na matrícula.",
    ". Não constam, na matrícula, outros ônus.",
    ". Outros ônus: nada consta.",
    # a penhora do próprio processo, citada de novo
    ". Auto de penhora e avaliação às fls. 120.",
    ". O imóvel penhorado será vendido no estado em que se encontra.",
    f". Penhora referente ao processo nº {PROCESSO}.",
    # o que não é constrição nem ato de matrícula
    ". Bloqueio do cadastro em caso de inadimplência.",
    ". Averbação 10/03/2021. Registro 12.345 do 2º Ofício. Alertas da fonte: Venda judicial.",
])
def test_praxe_hipotese_e_negacao_nao_afirmam_outros_credores(resto):
    r = rodar(com_sinal_de_credores("Sítio de 12 hectares em Atibaia. " + ONUS_DO_PROCESSO + resto))
    assert "penhoras_multiplas" not in por_id(r) and semaforo(r) == "verde"


@pytest.mark.parametrize("texto", [
    "Penhoras: AV.2 - PENHORA destes autos.",
    "AVERBAÇÃO 02 - PENHORA destes autos.",
    "Penhora dos presentes autos (averbação 2).",
    "Penhora dos presentes autos, averbada na averbação nº 2.",
    "Consta hipoteca objeto da presente execução (R.1).",
    "AV.2 - PENHORA em favor de Banco Inventado S.A., extraída dos presentes autos.",
])
def test_outras_redacoes_do_gravame_do_processo_dispensam_o_sinal(texto):
    r = rodar(com_sinal_de_credores("Sítio de 12 hectares em Atibaia. " + texto))
    assert "penhoras_multiplas" not in por_id(r) and semaforo(r) == "verde"


# --------------------------------------------------------------------------- #
# Vegetação nativa e pendência ambiental: um achado para cada coisa
# --------------------------------------------------------------------------- #

LAUDO_DO_SITIO = ("LAUDO DE AVALIAÇÃO\nImóvel: Sítio Santa Luzia, matrícula nº 12.345, com 12 hectares.\n"
                  "Valor total de avaliação: R$ 1.500.000,00.\n")
EM_VEGETACAO = "O imóvel tem aproximadamente {} de área de vegetação nativa.\n"


def com_vegetacao(edital="", laudo="", anuncio="", mais=""):
    def frase(pct):
        return EM_VEGETACAO.format(pct) if pct else ""
    im = imovel(descricao=imovel()["descricao"] + " " + frase(anuncio))
    return rodar(im, docs=[documento("edital", EDITAL_LIMPO + frase(edital) + mais),
                           documento("laudo", LAUDO_DO_SITIO + frase(laudo)),
                           documento("matricula", MATRICULA_LIMPA)])


@pytest.mark.parametrize("fontes, esperado", [
    ({"edital": "99%"}, "O edital informa vegetação nativa em cerca de 99% da área do imóvel."),
    ({"edital": "99%", "laudo": "30%"},
     "O edital informa vegetação nativa em cerca de 99% da área do imóvel; o laudo, em cerca de 30%."),
    ({"edital": "30%", "laudo": "99%"},
     "O laudo informa vegetação nativa em cerca de 99% da área do imóvel; o edital, em cerca de 30%."),
    ({"edital": "20%", "laudo": "30%", "anuncio": "80%"},
     "O anúncio informa vegetação nativa em cerca de 80% da área do imóvel; o laudo, em cerca de 30%; "
     "o edital, em cerca de 20%."),
    ({"edital": "70%", "laudo": "70%", "anuncio": "60%"},
     "O edital e o laudo informam vegetação nativa em cerca de 70% da área do imóvel; o anúncio, em cerca de 60%."),
    ({"laudo": "50%"}, "O laudo informa vegetação nativa em cerca de 50% da área do imóvel."),
    ({"anuncio": "100%"}, "O anúncio informa vegetação nativa em toda a área do imóvel."),
])
def test_vegetacao_nativa_usa_o_maior_percentual_e_cita_as_outras_fontes(fontes, esperado):
    r = com_vegetacao(**fontes)
    conferir_contrato(r)
    achado = por_id(r)["vegetacao_nativa"]
    assert achado["o_que_vimos"] == esperado and semaforo(r) == "amarelo"
    maior = max(fontes, key=lambda f: int(fontes[f][:-1]))
    assert fontes[maior] in achado["evidencias"][0]["trecho"] and len(achado["evidencias"]) == len(fontes)
    # vegetação não é pendência ambiental: nem achado, nem problema na lista
    assert "passivo_ambiental" not in por_id(r)
    embargos = next(i for i in r["checklist"] if i["id"] == "embargos")
    assert embargos["estado"] == "pendente" and "Há menção" not in embargos["nota"]


def test_dois_laudos_com_percentuais_diferentes_sao_citados_em_separado():
    docs = [documento("edital", EDITAL_LIMPO), documento("matricula", MATRICULA_LIMPA),
            documento("laudo", LAUDO_DO_SITIO + EM_VEGETACAO.format("30%")),
            documento("laudo", LAUDO_DO_SITIO + EM_VEGETACAO.format("80%"))]
    assert por_id(rodar(docs=docs))["vegetacao_nativa"]["o_que_vimos"] == (
        "O laudo informa vegetação nativa em cerca de 80% da área do imóvel; outro laudo, em cerca de 30%.")


def test_vegetacao_abaixo_da_metade_em_todas_as_fontes_nao_vira_achado():
    r = com_vegetacao(edital="49%", laudo="30%", anuncio="20%")
    assert "vegetacao_nativa" not in por_id(r) and semaforo(r) == "verde"


@pytest.mark.parametrize("modalidade", ["judicial", "extrajudicial", "venda_direta", "licitacao", "outro"])
def test_vegetacao_nativa_aparece_em_qualquer_modalidade(modalidade):
    im = imovel(modalidade=modalidade, descricao="Sítio de 12 hectares. " + EM_VEGETACAO.format("90%"))
    r = rodar(im, docs=[], consulta=None)
    conferir_contrato(r)
    assert "vegetacao_nativa" in por_id(r)


def test_embargo_e_vegetacao_nativa_saem_em_achados_separados():
    r = com_vegetacao(laudo="90%", mais="O imóvel está embargado pelo IBAMA, com auto de infração por desmatamento.\n")
    conferir_contrato(r)
    embargo, vegetacao = por_id(r)["passivo_ambiental"], por_id(r)["vegetacao_nativa"]
    assert embargo["titulo"] == CATALOGO.por_id["passivo_ambiental"]["titulo"]
    assert embargo["o_que_vimos"] == "O edital menciona embargo, autuação ou outra pendência ambiental."
    assert {e["fonte"] for e in embargo["evidencias"]} == {"Edital, p. 1"}
    assert vegetacao["o_que_vimos"].startswith("O laudo informa") and "IBAMA" not in str(vegetacao["evidencias"])
    assert r["parecer"]["titulo"] == "Atenção: passivo ambiental e vegetação nativa em grande parte da área"
    assert next(i for i in r["checklist"] if i["id"] == "embargos")["estado"] == "problema"


def test_clausula_ambiental_incerta_continua_incerta_ao_lado_da_vegetacao():
    r = com_vegetacao(laudo="90%", mais="O arrematante assume o passivo ambiental do imóvel.\n")
    pendencia = por_id(r)["passivo_ambiental"]
    assert pendencia["titulo"].startswith("A confirmar:")
    assert pendencia["o_que_vimos"].startswith("O edital tem trecho que pode indicar")
    assert next(i for i in r["checklist"] if i["id"] == "embargos")["estado"] == "pendente"


# --------------------------------------------------------------------------- #
# Certeza somada entre as fontes e documento conjunto
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("com_matricula", [False, True])
def test_regra_geral_sobre_usufruto_nao_se_agrava_com_a_matricula_limpa(com_matricula):
    edital = EDITAL_LIMPO + ("Nos imóveis gravados com usufruto, o usufrutuário poderá permanecer no imóvel, nos termos "
                             "do art. 1.394 do Código Civil.\n")
    docs = [documento("edital", edital)] + ([documento("matricula", MATRICULA_LIMPA)] if com_matricula else [])
    r = rodar(docs=docs)
    conferir_contrato(r)
    assert semaforo(r) == "amarelo" and por_id(r)["nua_propriedade"]["gravidade"] == "atencao"


@pytest.mark.parametrize("certezas, gravidade", [
    (("tese",), "atencao"), (("tese", "tese"), "atencao"), (("tese", "baixa"), "critico"), (("baixa",), "critico"),
    (("tese", "alta"), "critico"),
])
def test_so_a_leitura_toda_em_tese_limita_a_gravidade(certezas, gravidade):
    anotacoes = [motor._Sinal(origem, certeza, []) for origem, certeza in zip(("edital", "matricula"), certezas)]
    achado = motor._achado_de_sinal(CATALOGO, "fracao_ideal", anotacoes, motor._Juncao(), imovel(), "judicial", {})
    assert achado.dados["gravidade"] == gravidade
    assert achado.dados["titulo"].startswith("A confirmar:") == ("alta" not in certezas)


def test_tese_de_um_documento_com_duvida_de_outro_continua_critico():
    matricula = MATRICULA_LIMPA + "R.2 - VENDA da fração ideal de 50% do imóvel a Beltrano Ficticio, em 1998.\n"
    solto = ("Anotações soltas sobre uma conversa com o corretor, sem data e sem assinatura de ninguém. "
             "O sítio é vendido como fração ideal de 25% do imóvel, segundo foi dito por telefone.")
    r = rodar(docs=[documento("edital", EDITAL_LIMPO), documento("matricula", matricula), documento("edital", solto)])
    assert por_id(r)["fracao_ideal"]["titulo"].startswith("A confirmar:")
    assert por_id(r)["fracao_ideal"]["gravidade"] == "critico" and semaforo(r) == "vermelho"


def test_laudo_conjunto_impede_o_verde_mesmo_sem_outro_apontamento():
    edital = EDITAL_LIMPO.replace("12.345", "22.222").replace("12 hectares", "4,84 hectares").replace(
        "R$ 1.500.000,00", "R$ 400.000,00")
    matricula = MATRICULA_LIMPA.replace("12.345 -", "22.222 -").replace("12 hectares", "4,84 hectares")
    laudo = LAUDO_CONJUNTO.replace("Toda a área é coberta por vegetação nativa.\n", "")
    im = do_lote_2(avaliacao=400000.0, lance_min=None, pracas=[])
    docs = [documento("edital", edital), documento("matricula", matricula)]
    assert semaforo(rodar(im, docs=docs)) == "verde"
    r = rodar(im, docs=docs + [documento("laudo", laudo)])
    conferir_contrato(r)
    assert not [a for a in r["achados"] if a["gravidade"] in ("critico", "atencao")]
    assert "Trata de 2 imóveis" in r["documentos"][2]["obs"] and semaforo(r) == "amarelo"


def test_numero_do_processo_e_o_do_lote_do_anuncio():
    um, dois = cnj("1000111"), cnj("1000222")
    edital = DOIS_LOTES.replace(f"Processo nº {PROCESSO_DOS_LOTES}\n", "").replace(
        "Lote 1 - Imóvel", f"Lote 1 - Processo nº {um}. Imóvel").replace(
        "Lote 2 - Imóvel", f"Lote 2 - Processo nº {dois}. Imóvel")
    docs = [documento("edital", edital)]
    assert motor.numero_do_processo(do_lote_2(), docs) == dois
    outro = do_lote_2(matricula="11.111", area_ha=12.1, avaliacao=950000.0, lance_min=807500.0, pracas=[])
    assert motor.numero_do_processo(outro, docs) == um


# --------------------------------------------------------------------------- #
# Avaliação atualizada
# --------------------------------------------------------------------------- #

def com_avaliacao_atualizada(original, laudo, **extra):
    edital = EDITAL_LIMPO.replace("Avaliação: R$ 1.500.000,00 em 10/03/2026.",
                                  f"Imóvel avaliado em R$ {original}, em 10/03/2026. Atualizado para R$ 1.500.000,00, "
                                  "em 05/11/2026.")
    return rodar(imovel(**extra), docs=[documento("edital", edital),
                                        documento("laudo", LAUDO_DO_SITIO.replace("1.500.000,00", laudo)),
                                        documento("matricula", MATRICULA_LIMPA)])


@pytest.mark.parametrize("original", ["1.400.000,00", "1.490.000,00", "1.499.000,00"])
def test_divergencia_com_o_laudo_aparece_mesmo_com_correcao_pequena(original):
    r = com_avaliacao_atualizada(original, "900.000,00")
    conferir_contrato(r)
    frase = por_id(r)["divergencia_avaliacao"]["o_que_vimos"].lower()
    assert r["fatos"]["avaliacao"] == 1500000.0
    assert "o edital informa r$ 1.500.000,00" in frase and "o laudo informa r$ 900.000,00" in frase
    assert por_id(com_avaliacao_atualizada(original, "900.000,00", avaliacao=None))["divergencia_avaliacao"]


@pytest.mark.parametrize("original", ["1.400.000,00", "1.490.000,00"])
def test_laudo_ou_anuncio_com_o_valor_original_nao_diverge(original):
    valor = float(original.replace(".", "").replace(",", "."))
    assert "divergencia_avaliacao" not in por_id(com_avaliacao_atualizada(original, original, avaliacao=valor))


def test_valor_escolhido_continua_citado_quando_a_correcao_foi_pequena():
    # o anúncio repete o valor atualizado, que está a menos de 1% do original
    frase = por_id(com_avaliacao_atualizada("1.490.000,00", "900.000,00", avaliacao=1500000.0))["divergencia_avaliacao"]["o_que_vimos"]
    assert "o anúncio informa R$ 1.500.000,00" in frase


def test_fonte_que_declara_o_original_nao_perde_o_proprio_valor_atualizado():
    # quem atualizou foi o laudo, e o valor escolhido é o do edital
    edital = EDITAL_LIMPO.replace("R$ 1.500.000,00", "R$ 900.000,00")
    laudo = LAUDO_DO_SITIO.replace("Valor total de avaliação: R$ 1.500.000,00.",
                                   "Imóvel avaliado em R$ 1.490.000,00, em 10/03/2026. Atualizado para R$ 1.500.000,00, em 05/11/2026.")
    r = rodar(imovel(avaliacao=900000.0), docs=[documento("edital", edital), documento("laudo", laudo),
                                                documento("matricula", MATRICULA_LIMPA)])
    assert r["fatos"]["avaliacao"] == 900000.0
    assert "o laudo informa R$ 1.500.000,00" in por_id(r)["divergencia_avaliacao"]["o_que_vimos"]
