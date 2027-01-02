"""Piso de segurança: o risco que a leitura anterior acusa não some; o favorável pede o acordo das duas leituras.

Textos sintéticos. A leitura viva é calada ou trocada por ``monkeypatch`` para simular a regressão que o piso
existe para segurar; os exemplos reais de divergência entre as duas leituras ficam em ``test_piso_divergencias.py``.
"""
import hashlib
from pathlib import Path

import pytest

from garimpo import enriquecer, piso, texto
from garimpo.anterior import enriquecer as ant_enr
from garimpo.anterior import extrair as ant_ext
from garimpo.anterior import texto as ant_txt
from garimpo.dd import extrair as ext
from garimpo.dd import motor
from garimpo.dd.extrair import Evidencia, Extracao
from garimpo.dd.pdf import ler_texto
from garimpo.modelo import SINAIS
from test_dd_motor import EDITAL_LIMPO, documento, imovel, por_id, rodar, semaforo

pytestmark = pytest.mark.com_piso

ANTERIOR = Path(ant_txt.__file__).parent
# a cópia congelada não é editada: correção de leitura vai em garimpo/texto.py, enriquecer.py e dd/extrair.py
SOMAS = {
    "texto.py": "ecb3269cfa0222ad16006782e15447fad924a7e80fbabbcf918356c3a49da2d4",
    "enriquecer.py": "ab5994567056a10a84a1e839b379618f423b05daac9297a19e8ec299b0599b97",
    "extrair.py": "346bc08af22742bd2b8f3d384deb54a72872d3e4ad47361b24935521b539197d",
}
EDITAL_DE_RISCO = EDITAL_LIMPO + (
    "Será leiloada a parte ideal de 50% do imóvel pertencente ao executado.\n"
    "O imóvel está ocupado pelo executado.\n"
    "Consta indisponibilidade averbada na Av.7 da matrícula.\n"
)


def ev(trecho):
    return Evidencia(trecho, "Edital, p. 1", "https://docs.test/edital.pdf")


def extracao(sinais=None, fatos=None, onus_ev=()):
    ex = Extracao(tipo="edital", reconhecido=True)
    for sinal, certeza in (sinais or {}).items():
        ex.sinais.add(sinal)
        ex.certeza_sinais[sinal] = certeza
        ex.evidencias_sinais[sinal] = [ev(f"trecho de {sinal}")]
    ex.fatos.update(fatos or {})
    if "ocupacao" in ex.fatos:
        ex.evidencias["ocupacao"] = [ev("trecho da ocupação")]
    if onus_ev:
        ex.evidencias["onus"] = [ev(t) for t in onus_ev]
    return ex


# --------------------------------------------------------------------------- #
# A cópia congelada
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("arquivo", sorted(SOMAS))
def test_a_copia_congelada_nao_foi_editada(arquivo):
    assert hashlib.sha256((ANTERIOR / arquivo).read_bytes()).hexdigest() == SOMAS[arquivo]


def test_a_copia_congelada_nao_passa_pelo_piso():
    for modulo in (ant_txt, ant_enr, ant_ext):
        assert "piso" not in Path(modulo.__file__).read_text(encoding="utf-8").split('"""', 2)[2][:3000]
        assert not hasattr(modulo, "_piso")


def test_a_copia_congelada_le_sozinha():
    assert ant_txt.detectar_ocupacao("O imóvel está ocupado pelo executado.") == "ocupado"
    assert ant_enr.detectar_sinais("Sítio", "Venda da fração ideal de 50% do imóvel.", "sitio") == ["fracao_ideal"]
    ex = ant_ext.extrair(ler_texto(EDITAL_DE_RISCO), "edital")
    assert {"fracao_ideal", "ocupado", "indisponibilidade"} <= ex.sinais


# --------------------------------------------------------------------------- #
# Anúncio: ocupação
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("viva, anterior, esperado", [
    ("ocupado", "ocupado", "ocupado"),
    ("ocupado", None, "ocupado"),
    ("ocupado", "desocupado", "ocupado"),
    (None, "ocupado", "ocupado"),          # a leitura viva calou: o risco fica
    ("desocupado", "ocupado", "ocupado"),  # a leitura viva inverteu: o risco fica
    ("desocupado", "desocupado", "desocupado"),
    ("desocupado", None, None),            # favorável sem acordo não é afirmado
    (None, "desocupado", None),
    (None, None, None),
])
def test_ocupacao_do_anuncio_risco_pela_uniao_e_favoravel_pelo_acordo(monkeypatch, viva, anterior, esperado):
    monkeypatch.setattr(ant_txt, "detectar_ocupacao", lambda t: anterior)
    assert piso.ocupacao_do_anuncio(viva, "qualquer texto") == esperado
    monkeypatch.setattr(texto, "ocupacao_lida", lambda t: viva)
    assert texto.detectar_ocupacao("qualquer texto") == esperado


def test_ocupacao_com_o_piso_desligado_e_a_leitura_viva(monkeypatch):
    monkeypatch.setattr(piso, "ATIVO", False)
    monkeypatch.setattr(ant_txt, "detectar_ocupacao", lambda t: "ocupado")
    assert piso.ocupacao_do_anuncio("desocupado", "texto") == "desocupado"
    assert piso.ocupacao_do_anuncio(None, "texto") is None


def test_ocupacao_se_a_leitura_anterior_falha_vale_a_viva(monkeypatch):
    def quebra(_):
        raise RuntimeError("falha simulada")

    monkeypatch.setattr(ant_txt, "detectar_ocupacao", quebra)
    assert piso.ocupacao_do_anuncio("desocupado", "texto") == "desocupado"
    assert piso.ocupacao_do_anuncio(None, "texto") is None


def test_ocupacao_a_funcao_publica_segura_o_que_a_leitura_viva_cala(monkeypatch):
    frase = "O imóvel está ocupado pelo executado."
    assert texto.ocupacao_lida(frase) == "ocupado"
    monkeypatch.setattr(texto, "ocupacao_lida", lambda t: None)
    assert texto.detectar_ocupacao(frase) == "ocupado"
    monkeypatch.setattr(texto, "ocupacao_lida", lambda t: "desocupado")
    assert texto.detectar_ocupacao(frase) == "ocupado"
    assert texto.detectar_ocupacao("Sítio com casa e pomar.") is None  # "desocupado" só da leitura viva


# --------------------------------------------------------------------------- #
# Anúncio: sinais e trechos
# --------------------------------------------------------------------------- #

def test_sinais_do_anuncio_sao_a_uniao_na_ordem_do_modelo(monkeypatch):
    monkeypatch.setattr(ant_enr, "detectar_sinais", lambda *a: ["fracao_ideal", "indisponibilidade"])
    juntos = piso.sinais_do_anuncio(["recurso_pendente", "arrendamento"], "t", "d", None)
    assert set(juntos) == {"fracao_ideal", "indisponibilidade", "recurso_pendente", "arrendamento"}
    assert juntos == [s for s in SINAIS if s in juntos]
    novos = ["fracao_ideal", "indisponibilidade", "recurso_pendente"]
    assert piso.sinais_do_anuncio(novos, "t", "d", None) is novos  # nada a acrescentar: a lista viva volta intacta


def test_sinais_com_o_piso_desligado_ou_com_falha_sao_os_da_leitura_viva(monkeypatch):
    monkeypatch.setattr(ant_enr, "detectar_sinais", lambda *a: ["fracao_ideal"])
    monkeypatch.setattr(piso, "ATIVO", False)
    assert piso.sinais_do_anuncio([], "t", "d", None) == []
    monkeypatch.setattr(piso, "ATIVO", True)

    def quebra(*_):
        raise RuntimeError("falha simulada")

    monkeypatch.setattr(ant_enr, "detectar_sinais", quebra)
    assert piso.sinais_do_anuncio(["arrendamento"], "t", "d", None) == ["arrendamento"]


def test_sinais_a_funcao_publica_segura_o_que_a_leitura_viva_cala(monkeypatch):
    descricao = "Venda da fração ideal de 50% do imóvel."
    assert enriquecer.sinais_lidos("Sítio", descricao, "sitio") == ["fracao_ideal"]
    monkeypatch.setattr(enriquecer, "sinais_lidos", lambda *a: [])
    assert enriquecer.detectar_sinais("Sítio", descricao, "sitio") == ["fracao_ideal"]
    monkeypatch.setattr(enriquecer, "sinais_lidos", lambda *a: ["arrendamento"])
    assert enriquecer.detectar_sinais("Sítio", descricao, "sitio") == ["fracao_ideal", "arrendamento"]


def test_trecho_do_sinal_que_so_a_leitura_anterior_acende(monkeypatch):
    descricao = "Sítio com casa e pomar. Venda da fração ideal de 50% do imóvel."
    do_texto = enriquecer.trechos_dos_sinais(["fracao_ideal"], "Sítio", descricao, "sitio")
    assert "fração ideal" in do_texto["fracao_ideal"]
    monkeypatch.setattr(enriquecer, "_trecho_do_texto", lambda *a: None)  # a leitura viva não explica o sinal
    assert enriquecer.trechos_dos_sinais(["fracao_ideal"], "Sítio", descricao, "sitio") == do_texto
    monkeypatch.setattr(piso, "ATIVO", False)
    assert enriquecer.trechos_dos_sinais(["fracao_ideal"], "Sítio", descricao, "sitio") == {}


def test_trechos_o_da_leitura_viva_prevalece_e_a_ordem_e_a_dos_sinais(monkeypatch):
    monkeypatch.setattr(ant_enr, "trechos_dos_sinais", lambda faltam, *a: {s: f"antigo {s}" for s in faltam})
    juntos = piso.trechos_do_anuncio({"arrendamento": "vivo"}, ["fracao_ideal", "arrendamento"], "t", "d", None)
    assert juntos == {"fracao_ideal": "antigo fracao_ideal", "arrendamento": "vivo"}
    assert list(juntos) == ["fracao_ideal", "arrendamento"]


# --------------------------------------------------------------------------- #
# Documento: a união das extrações
# --------------------------------------------------------------------------- #

def test_unir_o_sinal_que_so_a_anterior_afirma_entra_a_confirmar():
    nova, antiga = extracao(), extracao({"fracao_ideal": "alta", "indisponibilidade": "baixa"})
    assert piso.unir(nova, antiga) == ["fracao_ideal", "indisponibilidade"]
    assert nova.sinais == {"fracao_ideal", "indisponibilidade"}
    assert nova.certeza_sinais == {"fracao_ideal": "baixa", "indisponibilidade": "baixa"}
    assert [e.trecho for e in nova.evidencias_sinais["fracao_ideal"]] == ["trecho de fracao_ideal"]
    assert nova.evidencias_sinais["fracao_ideal"][0] is not antiga.evidencias_sinais["fracao_ideal"][0]


def test_unir_o_que_a_anterior_dava_em_tese_continua_em_tese_e_nao_conta_como_mudanca():
    nova, antiga = extracao(), extracao({"nua_propriedade": "tese"})
    assert piso.unir(nova, antiga) == []
    assert nova.certeza_sinais == {"nua_propriedade": "tese"}


def test_unir_a_tese_da_leitura_viva_nao_rebaixa_o_que_a_anterior_afirmava():
    nova, antiga = extracao({"fracao_ideal": "tese"}), extracao({"fracao_ideal": "alta"})
    assert piso.unir(nova, antiga) == ["fracao_ideal"]
    assert nova.certeza_sinais["fracao_ideal"] == "baixa"
    assert [e.trecho for e in nova.evidencias_sinais["fracao_ideal"]] == ["trecho de fracao_ideal"]


@pytest.mark.parametrize("viva, anterior", [("alta", "alta"), ("alta", "baixa"), ("baixa", "alta"), ("alta", "tese"),
                                            ("tese", "tese"), ("baixa", "tese")])
def test_unir_nao_mexe_no_sinal_que_a_leitura_viva_ja_sustenta(viva, anterior):
    nova, antiga = extracao({"ocupado": viva}), extracao({"ocupado": anterior})
    assert piso.unir(nova, antiga) == []
    assert nova.certeza_sinais == {"ocupado": viva}


def test_unir_nunca_apaga_o_que_so_a_leitura_viva_acusa():
    nova = extracao({"debitos_arrematante": "alta"}, {"ocupacao": "ocupado", "onus": ["Penhora (Av.5)"]})
    assert piso.unir(nova, extracao()) == []
    assert nova.sinais == {"debitos_arrematante"} and nova.fatos == {"ocupacao": "ocupado", "onus": ["Penhora (Av.5)"]}


def test_unir_desocupado_contra_ocupado_da_anterior_fica_o_risco():
    nova = extracao(fatos={"ocupacao": "desocupado"})
    antiga = extracao({"ocupado": "alta"}, {"ocupacao": "ocupado"})
    assert piso.unir(nova, antiga) == ["ocupado"]
    assert "ocupacao" not in nova.fatos and "ocupacao" not in nova.evidencias
    assert nova.certeza_sinais == {"ocupado": "baixa"}


@pytest.mark.parametrize("fato_anterior", [None, "ocupado"])
def test_unir_desocupado_so_da_leitura_viva_nao_e_afirmado(fato_anterior):
    nova = extracao(fatos={"ocupacao": "desocupado", "area_ha": 12.0})
    antiga = extracao(fatos={"ocupacao": fato_anterior} if fato_anterior else {})
    assert piso.unir(nova, antiga) == ["desocupado"]
    assert nova.fatos == {"area_ha": 12.0}


def test_unir_desocupado_com_acordo_das_duas_fica():
    nova, antiga = extracao(fatos={"ocupacao": "desocupado"}), extracao(fatos={"ocupacao": "desocupado"})
    assert piso.unir(nova, antiga) == []
    assert nova.fatos == {"ocupacao": "desocupado"}


def test_unir_o_onus_que_so_a_anterior_lista_volta_marcado():
    nova = extracao(fatos={"onus": ["Hipoteca (R.3)"]}, onus_ev=["R.3 - hipoteca"])
    antiga = extracao(fatos={"onus": ["Hipoteca (R.3)", "Penhora (Av.5, em favor de outro credor)", "Usufruto"]},
                      onus_ev=["R.3 - hipoteca", "Av.5 - penhora"])
    assert piso.unir(nova, antiga) == ["onus"]
    assert nova.fatos["onus"] == ["Hipoteca (R.3)", "Penhora (Av.5, em favor de outro credor, a confirmar)",
                                  "Usufruto (a confirmar)"]
    assert [e.trecho for e in nova.evidencias["onus"]] == ["R.3 - hipoteca", "Av.5 - penhora"]


def test_unir_o_mesmo_ato_ou_a_mencao_sem_ato_ja_coberta_nao_se_repete():
    nova = extracao(fatos={"onus": ["Penhora (Av.5, em favor do exequente)", "Hipoteca (R.3)"]})
    antiga = extracao(fatos={"onus": ["Penhora (Av.5)", "Hipoteca", "Penhora (Av.9)"]})
    assert piso.unir(nova, antiga) == ["onus"]
    assert nova.fatos["onus"] == ["Penhora (Av.5, em favor do exequente)", "Hipoteca (R.3)", "Penhora (Av.9, a confirmar)"]


def test_unir_lista_igual_nao_muda_nada():
    nova, antiga = extracao(fatos={"onus": ["Penhora (Av.5)"]}), extracao(fatos={"onus": ["Penhora (Av.5)"]})
    assert piso.unir(nova, antiga) == []
    assert nova.fatos["onus"] == ["Penhora (Av.5)"]


# --------------------------------------------------------------------------- #
# Documento: o gancho em extrair() e o efeito na análise
# --------------------------------------------------------------------------- #

def calar(monkeypatch):
    """A leitura viva do documento passa a não ver risco nenhum e a dar o imóvel como desocupado."""
    def viva(doc, tipo, **kwargs):
        ex = Extracao(tipo=tipo, reconhecido=True)
        ex.fatos["ocupacao"] = "desocupado"
        ex.evidencias["ocupacao"] = [ev("imóvel desocupado")]
        return ex

    monkeypatch.setattr(ext, "extrair_sem_piso", viva)


def test_extrair_sem_divergencia_o_piso_nao_muda_nada():
    doc = ler_texto(EDITAL_DE_RISCO)
    com, sem = ext.extrair(doc, "edital"), ext.extrair_sem_piso(doc, "edital")
    assert (com.sinais, com.certeza_sinais, com.fatos, com.avisos) == (sem.sinais, sem.certeza_sinais, sem.fatos, sem.avisos)


def test_extrair_segura_o_risco_que_a_leitura_viva_calou(monkeypatch):
    calar(monkeypatch)
    ex = ext.extrair(ler_texto(EDITAL_DE_RISCO), "edital")
    assert {"fracao_ideal", "ocupado", "indisponibilidade"} <= ex.sinais
    assert {ex.certeza_sinais[s] for s in ("fracao_ideal", "ocupado", "indisponibilidade")} == {"baixa"}
    assert "ocupacao" not in ex.fatos
    assert ex.fatos["onus"] == ["Indisponibilidade (Av.7, a confirmar)"]
    aviso = [a for a in ex.avisos if a.startswith("Piso de segurança")]
    assert len(aviso) == 1 and "venda de fração ideal" in aviso[0] and "imóvel ocupado" in aviso[0]
    assert "\u2014" not in aviso[0]


def test_extrair_com_o_piso_desligado_devolve_a_leitura_viva(monkeypatch):
    calar(monkeypatch)
    monkeypatch.setattr(piso, "ATIVO", False)
    ex = ext.extrair(ler_texto(EDITAL_DE_RISCO), "edital")
    assert not ex.sinais and ex.fatos == {"ocupacao": "desocupado"} and not ex.avisos


def test_extrair_se_a_leitura_anterior_falha_vale_a_viva(monkeypatch):
    calar(monkeypatch)

    def quebra(*a, **k):
        raise RuntimeError("falha simulada")

    monkeypatch.setattr(ant_ext, "extrair", quebra)
    ex = ext.extrair(ler_texto(EDITAL_DE_RISCO), "edital")
    assert not ex.sinais and ex.fatos == {"ocupacao": "desocupado"} and not ex.avisos


def test_extrair_documento_ilegivel_nao_chama_a_leitura_anterior(monkeypatch):
    chamadas = []
    monkeypatch.setattr(ant_ext, "extrair", lambda *a, **k: chamadas.append(1))
    ex = ext.extrair(None, "edital")
    assert ex.avisos == ["O documento não pôde ser lido."] and not chamadas


def test_o_contexto_do_leilao_chega_a_leitura_anterior(monkeypatch):
    vistos = []
    original = ant_ext.extrair

    def espia(doc, tipo, **kwargs):
        vistos.append(kwargs["leilao"])
        return original(doc, tipo, **kwargs)

    monkeypatch.setattr(ant_ext, "extrair", espia)
    leilao = ext.Leilao(processos=frozenset({"1000123-35.2024.8.26.0100"}), exequente="Banco Exemplo S.A.")
    ext.extrair(ler_texto(EDITAL_DE_RISCO), "edital", leilao=leilao)
    assert isinstance(vistos[0], ant_ext.Leilao) and not isinstance(vistos[0], ext.Leilao)
    assert vistos[0].processos == leilao.processos and vistos[0].exequente == "Banco Exemplo S.A."


def test_analise_o_vermelho_nao_some_quando_a_leitura_viva_cala(monkeypatch):
    antes = rodar(imovel(), docs=[documento("edital", EDITAL_DE_RISCO)])
    assert semaforo(antes) == "vermelho" and por_id(antes)["fracao_ideal"]["titulo"].startswith("O que vai a leilão")
    calar(monkeypatch)
    depois = rodar(imovel(), docs=[documento("edital", EDITAL_DE_RISCO)])
    assert semaforo(depois) == "vermelho"
    achados = por_id(depois)
    for sinal in ("fracao_ideal", "ocupado", "indisponibilidade"):
        assert achados[sinal]["titulo"].startswith("A confirmar:"), sinal
        assert achados[sinal]["evidencias"], sinal
    assert achados["fracao_ideal"]["gravidade"] == "critico"
    assert "favoravel_desocupado" not in achados
    assert any("Piso de segurança" in limite for limite in depois["limites"])


def test_analise_sem_o_piso_a_mesma_leitura_calada_daria_verde_ou_amarelo(monkeypatch):
    calar(monkeypatch)
    monkeypatch.setattr(piso, "ATIVO", False)
    resultado = rodar(imovel(), docs=[documento("edital", EDITAL_DE_RISCO)])
    assert semaforo(resultado) != "vermelho" and "fracao_ideal" not in por_id(resultado)


# --------------------------------------------------------------------------- #
# Análise do anúncio: o sinal que o coletor guardou
# --------------------------------------------------------------------------- #

DESCRICAO_DE_FRACAO = "Sítio de 12 hectares em Atibaia. Venda da fração ideal de 50% do imóvel."


def test_sinal_guardado_que_as_duas_leituras_sustentam_e_afirmado():
    resultado = rodar(imovel(descricao=DESCRICAO_DE_FRACAO, sinais=["fracao_ideal"]), docs=[])
    assert not por_id(resultado)["fracao_ideal"]["titulo"].startswith("A confirmar")


def test_sinal_guardado_que_so_a_leitura_anterior_sustenta_sai_a_confirmar(monkeypatch):
    monkeypatch.setattr(enriquecer, "sinais_lidos", lambda *a: [])
    assert piso.so_da_leitura_anterior(["fracao_ideal"], "Sítio em Atibaia", DESCRICAO_DE_FRACAO, "sitio") == {"fracao_ideal"}
    resultado = rodar(imovel(descricao=DESCRICAO_DE_FRACAO, sinais=["fracao_ideal"]), docs=[])
    achado = por_id(resultado)["fracao_ideal"]
    assert achado["titulo"].startswith("A confirmar:") and achado["gravidade"] == "critico"
    assert semaforo(resultado) == "vermelho"


def test_sinal_guardado_que_nenhuma_leitura_ve_no_texto_continua_afirmado(monkeypatch):
    # veio da fonte, ou do texto antes do corte: não é o piso que o sustenta
    assert piso.so_da_leitura_anterior(["fracao_ideal"], "Sítio em Atibaia", "Sítio com casa e pomar.", "sitio") == set()
    resultado = rodar(imovel(sinais=["fracao_ideal"]), docs=[])
    assert not por_id(resultado)["fracao_ideal"]["titulo"].startswith("A confirmar")


def test_ocupado_guardado_que_so_a_leitura_anterior_sustenta_sai_a_confirmar(monkeypatch):
    descricao = "Sítio de 12 hectares em Atibaia. O imóvel está ocupado pelo executado."
    im = imovel(descricao=descricao, sinais=["ocupado"], ocupacao="ocupado")
    assert por_id(rodar(im, docs=[]))["ocupado"]["titulo"] == "O imóvel consta como ocupado"
    monkeypatch.setattr(texto, "ocupacao_lida", lambda t: None)
    assert piso.so_da_leitura_anterior(["ocupado"], im["titulo"], descricao, None) == {"ocupado"}


def test_so_da_leitura_anterior_tolera_campos_estranhos_e_piso_desligado(monkeypatch):
    assert piso.so_da_leitura_anterior([], "t", "d") == set()
    assert piso.so_da_leitura_anterior(["fracao_ideal", 7, None], None, 12, ["x"]) == set()
    monkeypatch.setattr(enriquecer, "sinais_lidos", lambda *a: [])
    monkeypatch.setattr(piso, "ATIVO", False)
    assert piso.so_da_leitura_anterior(["fracao_ideal"], "Sítio", DESCRICAO_DE_FRACAO, "sitio") == set()


def test_o_motor_usa_o_piso_so_pelas_funcoes_publicas():
    fonte = Path(motor.__file__).read_text(encoding="utf-8")
    assert fonte.count("_piso.") == 1 and "_piso.so_da_leitura_anterior(" in fonte
