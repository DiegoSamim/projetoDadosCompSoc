"""Entrada do app: `hdb app` (ou `streamlit run src/hdb/app/principal.py`). Interface de leitura; só a Conferência grava (tabela `conferencias`) e só a Captura inicia processos."""
import sys
from pathlib import Path

try:
    import hdb  # noqa: F401
except ImportError:  # rodando direto da pasta do projeto, sem `pip install -e .`
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st

from hdb.app import comum

PASTA = Path(__file__).resolve().parent / "paginas"
# (arquivo, título, ícone Material).
PAGINAS = (
    ("inicio.py", "Início", ":material/home:"),
    ("painel.py", "Painel", ":material/dashboard:"),
    ("laboratorio.py", "Laboratório", ":material/science:"),
    ("explorador.py", "Explorador", ":material/search:"),
    ("topicos.py", "Tópicos", ":material/hub:"),
    ("achados.py", "Achados", ":material/fact_check:"),
    ("conferencia.py", "Conferência", ":material/rule:"),
    ("captura.py", "Captura", ":material/photo_camera:"),
)


def montar_paginas():
    """As `st.Page` na ordem do menu (a primeira é a página inicial)."""
    return [st.Page(PASTA / arquivo, title=titulo, icon=icone, default=i == 0, url_path=Path(arquivo).stem)
            for i, (arquivo, titulo, icone) in enumerate(PAGINAS)]


st.set_page_config(page_title="Anúncios da Hemeroteca", layout="wide")
comum.barra_lateral()
st.navigation(montar_paginas()).run()
