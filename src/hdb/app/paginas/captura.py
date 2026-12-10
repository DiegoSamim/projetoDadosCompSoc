"""Captura guiada: busca as páginas de um acervo, captura e faz o OCR, com o CAPTCHA digitado por uma pessoa aqui.

O app só inicia o processo `hdb capturar --modo app` e conversa com ele por arquivos em data/captura/ (ver
`hdb.captura`). Nada aqui lê, preenche ou tenta resolver o CAPTCHA: a página mostra a imagem e grava o que a pessoa digita."""
import os
from pathlib import Path

import streamlit as st

from hdb import config
from hdb.app import comum, dados

st.title("Captura")
st.write("Traz páginas da Hemeroteca para o banco: **buscar** registra quais páginas têm o termo e **capturar** baixa as "
         "imagens, faz o OCR e separa os anúncios. A captura pede um CAPTCHA de vez em quando; quem resolve é você.")
comum.banco()
modo = os.environ.get("HDB_BANCO") or "local"
st.caption(f"Banco ativo: {modo}. Os dois comandos gravam nele.")

faltas, avisos = dados.requisitos_captura()
for item in avisos:
    st.warning(f"{item.nome}: {item.detalhe}" + (f". Para instalar: `{item.dica}`" if item.dica else ""))

st.subheader("Buscar páginas")
st.warning("A busca faz pedidos à Biblioteca Nacional (sem CAPTCHA), com pausas fixas entre eles; pode demorar.")
with st.form("captura_busca"):
    b1, b2, b3 = st.columns([2, 3, 1])
    bib_busca = b1.text_input("Acervo (bib)", placeholder="ex.: 364568_04")
    termo_busca = b2.text_input("Termo", placeholder="ex.: fugido")
    limite_busca = b3.number_input("Limite (0 = todas)", min_value=0, value=0, step=10)
    buscar = st.form_submit_button("Buscar páginas")
if buscar:
    erro = dados.validar_acervo(bib_busca, termo_busca, obrigatorio=True)
    if erro:
        st.error(erro)
    else:
        with st.spinner("Buscando..."):
            codigo, saida = dados.executar_busca(dados.comando_buscar(bib_busca, termo_busca, limite_busca or None, modo))
        (st.success if codigo == 0 else st.error)("Busca concluída." if codigo == 0 else f"A busca terminou com erro (código {codigo}).")
        st.code(saida.strip() or "(sem saída)", language=None, wrap_lines=True)

st.subheader("Capturar")
if faltas:
    st.error("Faltam programas ou pacotes para capturar, então o botão não está disponível:")
    for item in faltas:
        st.markdown(f"- **{item.nome}**: {item.detalhe}" + (f". Para instalar: `{item.dica}`" if item.dica else ""))
    st.stop()


def _rodando():
    p = st.session_state.get("captura_proc")
    return p is not None and p.poll() is None


with st.form("captura_inicio"):
    c1, c2, c3 = st.columns([2, 2, 3])
    quem = c1.text_input("Quem captura", value=st.session_state.get("conferente", ""), help="nome da reserva das páginas")
    bib = c2.text_input("Acervo (bib; vazio = todos)")
    termo = c3.text_input("Termo (opcional)")
    d1, d2 = st.columns([1, 3])
    max_paginas = d1.number_input("Máximo de páginas", min_value=1, value=config.MAX_PAGINAS, step=5)
    aleatorio = d2.checkbox("Sortear as páginas em vez de seguir a ordem do acervo")
    iniciar = st.form_submit_button("Iniciar captura", type="primary", disabled=_rodando())
if iniciar:
    if not quem.strip():
        st.error("Informe quem captura.")
    elif bib.strip() and dados.validar_acervo(bib):
        st.error(dados.validar_acervo(bib))
    else:
        st.session_state["captura_proc"] = dados.iniciar_captura(
            dados.comando_capturar(quem, bib, termo, max_paginas, aleatorio, modo))
        st.session_state.pop("captura_msg", None)


def _enviar_codigo():
    try:
        dados.escrever_codigo(st.session_state.get("captura_codigo", ""))
    except ValueError as e:
        st.session_state["captura_msg"] = str(e)
    else:
        st.session_state["captura_codigo"] = ""
        st.session_state["captura_msg"] = "Código enviado; a captura confere e segue."


def _trocar_imagem():
    dados.pedir_outra_imagem()
    st.session_state["captura_msg"] = "Pedi outra imagem; ela aparece em instantes."


def _parar():
    if dados.parar_captura(st.session_state.get("captura_proc")):
        st.session_state["captura_msg"] = "Pedi para parar; as páginas reservadas voltam para a fila."


@st.fragment(run_every=2)
def acompanhar():
    """Andamento da captura, relido a cada 2 s do estado.json; mostra o CAPTCHA quando o processo o pede."""
    proc = st.session_state.get("captura_proc")
    estado = dados.ler_estado()
    if proc is not None:
        rodando = proc.poll() is None
    else:
        rodando = bool(estado and estado["rodando"] and not dados.sem_sinal(estado))
    if estado is None and proc is None:
        st.info("Nenhuma captura em andamento. Preencha o formulário e clique em Iniciar captura.")
        return
    estado = estado or dict(dados.ESTADO_PADRAO)
    st.markdown("**Andamento**  " + (":green-badge[rodando]" if rodando else ":gray-badge[parada]"))
    m1, m2, m3 = st.columns(3)
    m1.metric("Capturadas", dados.numero(estado["capturadas"]))
    m2.metric("Erros", dados.numero(estado["erros"]))
    m3.metric("Página atual", estado["pagina"] or "–")
    if proc is not None and not rodando:
        st.caption(f"O processo terminou (código de saída {proc.returncode}).")
    elif not rodando and estado["rodando"]:
        st.warning("O estado diz que a captura roda, mas ele não é atualizado há mais de 3 minutos; o processo pode ter parado.")
    if rodando and estado["aguardando_codigo"]:
        st.warning("A Hemeroteca pediu um CAPTCHA. Digite o código que você vê na imagem.")
        try:
            st.image(Path(estado["imagem"]).read_bytes(), caption="CAPTCHA (digite o que você lê)")
        except (OSError, TypeError):
            st.caption("A imagem do CAPTCHA ainda não está disponível.")
        st.text_input("Código", key="captura_codigo")
        b1, b2 = st.columns(2)
        b1.button("Enviar código", on_click=_enviar_codigo, type="primary")
        b2.button("Trocar imagem", on_click=_trocar_imagem)
    if st.session_state.get("captura_msg"):
        st.caption(st.session_state["captura_msg"])
    if rodando and proc is not None:
        st.button("Parar", on_click=_parar, help="Equivale ao Ctrl+C no terminal: as páginas reservadas voltam para a fila")
    log = dados.ultimas_linhas()
    if log:
        st.markdown("**Últimas linhas do log**")
        st.code(log, language=None, wrap_lines=True)


acompanhar()
