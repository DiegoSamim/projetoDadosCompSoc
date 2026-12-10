"""Tópicos: palavras, peso por período, anúncios típicos e estabilidade do modelo LDA."""
import altair as alt
import streamlit as st

from hdb import config
from hdb.app import comum, dados

st.title("Tópicos")
st.warning("Os tópicos acompanham o tipo de anúncio; não leia a variação como mudança histórica.")

modelos = comum.memo("modelos_topicos")
if not modelos:
    st.info("O banco ainda não tem modelo de tópicos. Rode `hdb topicos`, ou abra o banco de demonstração "
            "(`hdb app --demo`).")
    st.stop()

versoes = [m["versao"] for m in modelos]
versao = st.selectbox("Versão do modelo", versoes, index=versoes.index(config.VERSAO_TOPICOS)
                      if config.VERSAO_TOPICOS in versoes else 0)
m = next(x for x in modelos if x["versao"] == versao)
st.caption(f"{m['n_topicos']} tópicos sobre o corpus {m['versao_corpus']} ({dados.numero(m['n_docs'])} anúncios).")

st.subheader("Palavras de cada tópico")
tabela = comum.memo("tabela_topicos", versao)
st.caption("As 12 palavras de maior peso. O nome é uma sugestão; o grupo confirma.")
st.dataframe(tabela.rename(columns={"Nome sugerido": "Nome sugerido (sugestão; o grupo confirma)"}), hide_index=True,
             width="stretch")

st.subheader("Peso médio por período")
pesos = comum.memo("peso_por_periodo", versao)
if pesos.empty:
    st.write("Não há anúncios com mistura de tópicos nos períodos legais.")
else:
    n = comum.memo("n_por_periodo", versao)
    st.caption("Parcela média do tópico nos anúncios do período (%). Anúncios por período: "
               + "; ".join(f"{p}: {dados.numero(k)}" for p, k in n.items()) + ".")
    st.dataframe(pesos.style.background_gradient(cmap="Blues", axis=None).format("{:.1f}"), width="stretch")
    longo = pesos.reset_index().melt(id_vars="nome", var_name="período", value_name="peso (%)")
    st.altair_chart(alt.Chart(longo).mark_line(point=True).encode(
        x=alt.X("período:N", sort=list(pesos.columns), title="Período"), y=alt.Y("peso (%):Q"),
        color=alt.Color("nome:N", title="Tópico"), tooltip=["nome", "período", alt.Tooltip("peso (%):Q", format=".1f")]),
        width="stretch")

st.subheader("Anúncios típicos")
nomes = dict(zip(tabela["Tópico"], tabela["Nome sugerido"]))
topico = st.selectbox("Tópico", list(nomes), format_func=lambda t: f"T{t}: {nomes[t]}")
for a in comum.memo("anuncios_tipicos", versao, topico):
    with st.container(border=True):
        st.write(a["texto"])
        st.caption(f"{a['periodo']} · {100 * a['proporcao']:.0f}% do tópico"
                   + (f" · [abrir na Hemeroteca]({a['link']})" if a.get("link") else ""))

st.subheader("Estabilidade entre sementes")
c = dados.consenso()
if c is None:
    st.info("Ainda não há o arquivo `data/consenso_topicos.json`. Para gerá-lo, rode "
            "`python scripts/consenso_topicos.py` (treina o modelo com várias sementes; leva alguns minutos).")
else:
    st.caption(f"{c['n_sementes']} sementes sobre {dados.numero(c['n_anuncios'])} anúncios. Um tema é estável quando "
               f"reaparece em pelo menos {100 * c['min_estavel']:.0f}% das sementes. A numeração dos temas é a do "
               "consenso, não a do modelo acima.")
    st.dataframe(dados.estabilidade(c), hide_index=True, width="stretch")
