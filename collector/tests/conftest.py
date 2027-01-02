"""Configuração dos testes: torna o pacote ``garimpo`` importável e aponta as pastas de apoio.

Os testes medem a leitura viva sozinha: o piso de segurança (``garimpo.piso``) fica desligado, salvo nos testes
marcados ``com_piso`` (os do próprio piso). ``GARIMPO_TESTES_COM_PISO=1`` liga o piso na bateria inteira, para
ver o que ele muda.
"""
import os
import sys
from pathlib import Path

import pytest

RAIZ_COLETOR = Path(__file__).resolve().parents[1]
if str(RAIZ_COLETOR) not in sys.path:
    sys.path.insert(0, str(RAIZ_COLETOR))

AMOSTRAS = Path(__file__).resolve().parent / "amostras"


def pytest_configure(config):
    config.addinivalue_line("markers", "com_piso: roda com o piso de segurança ligado, como em produção")


@pytest.fixture(autouse=True)
def _piso_de_seguranca(request, monkeypatch):
    from garimpo import piso

    ligado = request.node.get_closest_marker("com_piso") is not None or os.environ.get("GARIMPO_TESTES_COM_PISO") == "1"
    monkeypatch.setattr(piso, "ATIVO", ligado)
