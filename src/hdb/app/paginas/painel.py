"""Painel: o que o banco tem hoje."""
import streamlit as st

from hdb.app import comum, dados
from hdb.relatorio import data

st.title("Painel")
if comum.resumo()["vazio"]:
    st.info("O banco está vazio; não há o que mostrar. Rode `hdb init`, ou `hdb app --demo`.")
    st.stop()

anuncios = comum.memo("anuncios_campos")
m = comum.memo("metricas")

st.subheader("Andamento")
status = m["paginas_por_status"]
colunas = st.columns(6)
colunas[0].metric("Páginas lidas", dados.numero(status["ok"]))
colunas[1].metric("Na fila", dados.numero(status["pendente"] + status["reservada"]))
colunas[2].metric("Com erro", dados.numero(status["erro"]))
colunas[3].metric("Textos separados", dados.numero(m["textos"]))
colunas[4].metric("Anúncios de pessoas", dados.numero(m["pessoas"]))
colunas[5].metric("Fugas", dados.numero(m["fugas"]))

st.subheader("Anúncios por período e tipo")
st.caption("Anúncios de pessoas (sem o tipo `outro`: casas, notícias, mercadorias).")
por_tipo = dados.anuncios_por_periodo_tipo(anuncios)
if por_tipo.empty:
    st.write("Ainda não há anúncios com campos extraídos.")
else:
    st.bar_chart(por_tipo, stack=True, x_label="Período", y_label="Anúncios")
    st.dataframe(por_tipo, width="stretch")

st.subheader("Páginas lidas por jornal e década")
lidas = comum.memo("paginas_lidas")
cobertura = dados.cobertura_decada(lidas)
if cobertura.empty:
    st.write("Nenhuma página lida ainda.")
else:
    st.dataframe(cobertura.style.background_gradient(cmap="Blues", axis=None), width="stretch")
sem = dados.anos_sem_pagina(lidas)
st.markdown(f"**Anos sem nenhuma página lida ({dados.ANO_INICIO}–{dados.ANO_FIM}): {len(sem)} de "
            f"{dados.ANO_FIM - dados.ANO_INICIO + 1}.**")
st.write(", ".join(str(a) for a in sem) if sem else "Nenhum.")

st.subheader("Versões")
v = comum.memo("versoes")
st.dataframe([{"Camada": camada, "Em uso (config)": usada,
               "No banco": ", ".join(v["no_banco"].get(camada) or []) or "nenhuma"}
              for camada, usada in v["em_uso"].items() if camada != "campos do corpus"], width="stretch",
             hide_index=True)
st.caption(f"Os campos que definem o corpus ficam na versão {v['em_uso']['campos do corpus']} (congelada).")

erros = comum.memo("erros_recentes")
if erros:
    st.subheader("Erros recentes de captura")
    st.dataframe([{"Acervo": e["bib"], "Página": e["pagina_fisica"], "Etapa": e["etapa"], "Erro": e["erro"],
                   "Quando": data(e["quando"])} for e in erros], width="stretch", hide_index=True)
