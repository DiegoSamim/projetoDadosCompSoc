"""Peças comuns das páginas: abrir o banco uma vez, cache dos dados, barra lateral e selos."""
import os

import streamlit as st

from hdb.app import dados

# selo -> (cor do selo do Streamlit, cor de fundo na tabela, o que significa)
SELOS = {
    "sustentada": ("green", "#d4edda", "a mudança resiste a todas as comparações (bruta, só JC e, nos temas, ajustada)"),
    "parcial": ("orange", "#fff3cd", "mesmo sinal em todas as visões, mas o intervalo da diferença contém zero em alguma"),
    "frágil": ("gray", "#e2e3e5", "menos de 30 anúncios na base ou no último período: não dá para concluir"),
    "não sustentada": ("red", "#f8d7da", "o sinal muda ou some, ou o intervalo da diferença contém zero na visão bruta"),
    "descritivo": ("blue", "#d6e4f5", "descreve a amostra (mistura de tipos e temas); não é achado histórico"),
}


def cor_do_selo(selo):
    """(cor do selo, cor de fundo) de um selo; cinza para o que não se conhece."""
    chave = selo.split(" (")[0]
    c = SELOS.get(chave, ("gray", "#e2e3e5", ""))
    return c[0], c[1]


def selo_md(selo):
    """Markdown do selo colorido (o texto diz o selo, a cor só reforça)."""
    return f":{cor_do_selo(selo)[0]}-badge[{selo}]"


@st.cache_resource(show_spinner=False)
def _abrir(modo, caminho):
    from hdb.banco import abrir_banco
    return abrir_banco(modo or None, caminho or None)


def banco():
    """O banco do ambiente (HDB_BANCO / HDB_SQLITE), aberto uma vez por processo; erro claro se não abre."""
    try:
        return _abrir(os.environ.get("HDB_BANCO", ""), os.environ.get("HDB_SQLITE", ""))
    except Exception as e:  # sem credenciais, arquivo ilegível...
        st.error(f"Não foi possível abrir o banco: {e}")
        st.stop()


@st.cache_data(show_spinner=False)
def _memo(nome, chave, args, _banco):
    return getattr(dados, nome)(_banco, *args)


def memo(nome, *args):
    """`dados.<nome>(banco, *args)` com cache; o cache vale enquanto o arquivo do banco não muda."""
    b = banco()
    return _memo(nome, dados.chave_banco(b), args, b)


def resumo():
    """{modo, onde, caminho, paginas, anuncios, vazio} do banco ativo (ver `dados.descrever`)."""
    return memo("descrever", os.environ.get("HDB_BANCO", ""))


def barra_lateral():
    """Banco ativo, nº de páginas e de anúncios, e o aviso de banco vazio. Devolve o resumo."""
    info = resumo()
    with st.sidebar:
        st.markdown("**Banco ativo**")
        st.caption(f"Modo: {info['modo']} ({info['onde']})")
        if info["caminho"]:
            st.caption(f"Arquivo: `{info['caminho']}`")
        col1, col2 = st.columns(2)
        col1.metric("Páginas", dados.numero(info["paginas"]))
        col2.metric("Anúncios", dados.numero(info["anuncios"]))
        if info["vazio"]:
            st.warning("O banco está vazio. Rode `hdb init`, ou `hdb app --demo`.")
    return info
