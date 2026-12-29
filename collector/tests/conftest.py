"""Configuração dos testes: torna o pacote ``garimpo`` importável e aponta as pastas de apoio."""
import sys
from pathlib import Path

RAIZ_COLETOR = Path(__file__).resolve().parents[1]
if str(RAIZ_COLETOR) not in sys.path:
    sys.path.insert(0, str(RAIZ_COLETOR))

AMOSTRAS = Path(__file__).resolve().parent / "amostras"
