"""Laboratório: cola um anúncio e mostra o que o código extrai e por quê. Não usa o banco."""
import streamlit as st

from hdb.app import dados

st.title("Laboratório")
st.write("Cole o texto de um anúncio e veja o tipo, os campos e o trecho que justificou cada um. "
         "Não depende do banco.")

if "lab_texto" not in st.session_state:
    st.session_state["lab_texto"] = ""
    st.session_state["lab_ativo"] = False
    st.session_state["lab_nota"] = ""


def usar_exemplo(texto, nota):
    st.session_state.update(lab_texto=texto, lab_ativo=True, lab_nota=nota)


def analisar():
    st.session_state.update(lab_ativo=True, lab_nota="")


st.markdown("**Exemplos (textos reais, com os erros do OCR)**")
colunas = st.columns(len(dados.EXEMPLOS))
for i, (coluna, (rotulo, texto, nota)) in enumerate(zip(colunas, dados.EXEMPLOS)):
    coluna.button(rotulo, key=f"exemplo_{i}", on_click=usar_exemplo, args=(texto, nota), width="stretch")

st.text_area("Texto do anúncio", key="lab_texto", height=220)
st.button("Analisar", type="primary", on_click=analisar)

if not st.session_state["lab_ativo"]:
    st.stop()
a = dados.analisar(st.session_state["lab_texto"])
if a is None:
    st.info("Digite ou cole um texto, ou use um dos exemplos.")
    st.stop()
if st.session_state["lab_nota"]:
    st.warning(st.session_state["lab_nota"])

esq, dir_ = st.columns(2)
with esq:
    st.subheader("Texto com os trechos de evidência")
    st.markdown(dados.destacar(st.session_state["lab_texto"], a["trechos"]), unsafe_allow_html=True)
with dir_:
    st.subheader("Tipo e campos")
    st.metric("Tipo", a["tipo"])
    st.caption("Lado da demanda (quem anuncia quer obter alguém): " + ("sim" if a["procura"] else "não"))
    st.dataframe(dados.linhas_campos(a), hide_index=True, width="stretch")

st.subheader("Marcas no corpo e qualidades")
marcas = a["marcas"]
st.write("**Marcas:** " + (", ".join(marcas["marcas"]) or "nenhuma reconhecida"))
st.write("**Qualidades:** " + (", ".join(marcas["qualidades"]) or "nenhuma")
         + "  \n**Defeitos:** " + (", ".join(marcas["defeitos"]) or "nenhum"))

st.subheader("Texto padronizado (o que o modelo de tópicos lê)")
st.code(a["padronizado"] or "(vazio)", language=None, wrap_lines=True)

st.subheader("Entra no corpus?")
(st.success if a["entra"] else st.warning)(
    f"{a['explicacao']} (tipo achado: {a['tipo']}, confiança do OCR suposta: {dados.CONFIANCA_LAB}.)")
