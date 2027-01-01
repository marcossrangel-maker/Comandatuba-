"""Leitura de PDF e de texto. Os PDFs são montados aqui mesmo, sem baixar nada."""
import io

from pypdf import PdfReader, PdfWriter

from garimpo.dd.pdf import ler_pdf, ler_texto

CARIMBO = (
    "Este documento é cópia do original, assinado digitalmente por Fulano Ficticio e Tribunal de Justiça, "
    "protocolado em 01/02/2024. Para conferir o original, acesse o site do tribunal e informe o código AbC123."
)


def pdf_com_texto(paginas: list[list[str]]) -> bytes:
    """PDF mínimo com uma lista de linhas por página (Helvetica, WinAnsi)."""
    total = len(paginas)
    objetos = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        ("<< /Type /Pages /Count %d /Kids [%s] >>" % (total, " ".join(f"{4 + 2 * i} 0 R" for i in range(total)))).encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    for i, linhas in enumerate(paginas):
        comandos = [b"BT /F1 9 Tf 20 800 Td 12 TL"]
        for linha in linhas:
            escapada = linha.encode("cp1252").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
            comandos.append(b"(" + escapada + b") Tj T*")
        comandos.append(b"ET")
        fluxo = b"\n".join(comandos)
        objetos.append((
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> "
            f"/Contents {5 + 2 * i} 0 R >>"
        ).encode())
        objetos.append(b"<< /Length %d >>\nstream\n" % len(fluxo) + fluxo + b"\nendstream")
    saida = io.BytesIO()
    saida.write(b"%PDF-1.4\n")
    posicoes = []
    for numero, corpo in enumerate(objetos, 1):
        posicoes.append(saida.tell())
        saida.write(b"%d 0 obj\n" % numero + corpo + b"\nendobj\n")
    xref = saida.tell()
    saida.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objetos) + 1))
    for p in posicoes:
        saida.write(b"%010d 00000 n \n" % p)
    saida.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objetos) + 1, xref))
    return saida.getvalue()


TEXTO = [
    "EDITAL DE LEILÃO JUDICIAL ELETRÔNICO",
    "Imóvel rural com área total de 12,50 hectares, matrícula nº 4.321 do Registro de Imóveis.",
    "O arrematante pagará a comissão de 5% ao leiloeiro. Lances pela internet.",
]


def test_le_pdf_com_texto_e_acentos(tmp_path):
    dados = pdf_com_texto([TEXTO, ["Segunda página " + "com conteúdo suficiente para a leitura " * 3]])
    doc = ler_pdf(dados)
    assert doc.erro is None and not doc.digitalizado and not doc.parcial and doc.legivel
    assert doc.total_paginas == 2 and len(doc.paginas) == 2
    assert "LEILÃO JUDICIAL ELETRÔNICO" in doc.paginas[0]
    assert "matrícula nº 4.321" in doc.paginas[0]
    arquivo = tmp_path / "edital.pdf"
    arquivo.write_bytes(dados)
    assert ler_pdf(arquivo).paginas == doc.paginas
    assert ler_pdf(str(arquivo)).paginas == doc.paginas


def test_pdf_digitalizado_sem_texto():
    escritor = PdfWriter()
    for _ in range(3):
        escritor.add_blank_page(width=595, height=842)
    buffer = io.BytesIO()
    escritor.write(buffer)
    doc = ler_pdf(buffer.getvalue())
    assert doc.erro is None and doc.digitalizado and not doc.legivel
    assert doc.total_paginas == 3 and doc.paginas_sem_texto == [1, 2, 3]


def test_carimbo_de_assinatura_nao_faz_pagina_escaneada_parecer_lida():
    partes = [CARIMBO[i:i + 100] for i in range(0, len(CARIMBO), 100)]
    assert ler_pdf(pdf_com_texto([[CARIMBO]] * 4)).digitalizado
    # carimbo quebrado em várias linhas: a repetição entre páginas também o desconta
    assert ler_pdf(pdf_com_texto([partes] * 4)).digitalizado


def test_pdf_parcial_lista_as_paginas_sem_texto():
    cheia = [["Cláusula número %d do edital, com texto bastante para contar como página lida." % i] * 3 for i in range(3)]
    doc = ler_pdf(pdf_com_texto([cheia[0], cheia[1], [], cheia[2]]))
    assert not doc.digitalizado and doc.parcial and doc.paginas_sem_texto == [3]
    assert any("sem texto" in a for a in doc.avisos)


def test_capa_digitada_com_resto_escaneado_conta_como_digitalizado():
    capa = ["Matrícula do imóvel, certidão emitida para fins de leilão judicial. " * 8]
    doc = ler_pdf(pdf_com_texto([capa, [], [], []]))
    assert doc.digitalizado


def test_pdf_corrompido_vazio_ou_de_outro_formato_nao_lanca():
    for dados in (b"", b"isto nao e um pdf", b"%PDF-1.7\n\x00\x01 lixo sem objetos", b"<html>erro 404</html>"):
        doc = ler_pdf(dados)
        assert doc.erro, dados
        assert doc.paginas == [] and not doc.legivel


def test_pdf_protegido_por_senha():
    escritor = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf_com_texto([TEXTO]))))
    escritor.encrypt("segredo", algorithm="RC4-128")
    buffer = io.BytesIO()
    escritor.write(buffer)
    doc = ler_pdf(buffer.getvalue())
    assert doc.erro and "protegido" in doc.erro


def test_arquivo_inexistente_nao_revela_o_caminho(tmp_path):
    doc = ler_pdf(tmp_path / "Matricula de Joao da Silva.pdf")
    assert doc.erro and "Joao" not in doc.erro and str(tmp_path) not in doc.erro


def test_ler_texto_divide_por_quebra_de_pagina():
    doc = ler_texto("Primeira página do edital. " * 6 + "\f" + "Segunda página do edital. " * 6 + "\f")
    assert doc.total_paginas == 2 and len(doc.paginas) == 2 and not doc.digitalizado
    assert ler_texto("").erro and ler_texto("  \f \f ").erro
    assert ler_texto("curto demais").digitalizado


def test_ligaduras_de_fonte_sao_desfeitas_quando_o_texto_as_marca():
    # PDFs de tribunal trazem "ti", "tt", "ft" e "fí" como um só caractere de outra escrita
    lido = ler_texto("Fica feita a in\u019fmação, a \u01a1tulo de o\u0130cios; área na\u019fva. Edital n.\u02da 5, so\u014cware, a\u01a9ach \ufb03.")
    assert lido.paginas == ["Fica feita a intimação, a título de ofícios; área nativa. Edital n.º 5, software, attach ffi."]
    # sem a marca, o caractere é letra de verdade e fica como está
    assert ler_texto("Sr. \u0130smail, edital n.\u02da 5.").paginas == ["Sr. \u0130smail, edital n.º 5."]


def test_linha_de_carimbo():
    from garimpo.dd.pdf import e_carimbo
    assert e_carimbo("Este documento é cópia do original, assinado digitalmente por FULANO FICTICIO.")
    assert e_carimbo("Solicitado por: Cartório Fictício - 01/02/2026")
    assert not e_carimbo("MATRÍCULA Nº 12.345 - LIVRO 2 - REGISTRO GERAL")


def test_carimbo_do_tribunal_sai_do_texto_lido():
    carimbo = ("Para conferir o original, acesse o site https://tribunal.test/pastadigital/abrirConferenciaDocumento.do, "
               "informe o processo 0001234-56.2020.8.26.0048 e código AbCdEf12.\n"
               "Este documento é cópia do original, assinado digitalmente por FULANO FICTICIO e Tribunal de Justica do "
               "Estado de Sao Paulo, protocolado em 01/02/2026 às 10:20 , sob o número WABC26700000001     .\n")
    lido = ler_texto("EDITAL DE LEILÃO\nR.1 - HIPOTECA em favor do Banco Exemplo S.A.\n" + carimbo + "fls. 10\n\f"
                     "Segunda página do edital.\n" + carimbo + "Solicitado por: Cartório Fictício - 01/02/2026\n")
    texto = "\n".join(lido.paginas)
    assert "conferir o original" not in texto and "cópia do original" not in texto and "Solicitado por" not in texto
    assert "0001234-56.2020.8.26.0048" not in texto  # o processo do carimbo não é dado do documento
    assert "R.1 - HIPOTECA" in lido.paginas[0] and "fls. 10" in lido.paginas[0] and "Segunda página" in lido.paginas[1]
    # carimbo colado no fim de uma linha de texto: sai só o carimbo
    colado = ler_texto("AV.2 - PENHORA referente aos autos da presente Ação. Para conferir o original, acesse o site "
                       "https://tribunal.test/x, informe o processo 0001234-56.2020.8.26.0048 e código Ab12.")
    assert colado.paginas == ["AV.2 - PENHORA referente aos autos da presente Ação."]
    # a linha de ato que fala em protocolo ou em assinatura não tem a forma do carimbo e fica
    for ato in ("Av.5 - PENHORA. Conforme certidão protocolado em 12/03/2024 sob nº 123.456, procede-se à averbação.",
                "R.6 - A escritura foi assinado digitalmente por Fulano Ficticio, tabelião, e levada a registro."):
        assert ler_texto(ato).paginas == [ato]
