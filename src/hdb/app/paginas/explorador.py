"""Explorador: busca de texto nos anúncios (só no banco local)."""
import streamlit as st

from hdb import config
from hdb.app import comum, dados

POR_PAGINA = 20

st.title("Explorador")
banco = comum.banco()
if not dados.tem_busca(banco):
    st.info("A busca de texto exige o banco local: use --banco local.")
    st.stop()
if comum.resumo()["vazio"]:
    st.info("O banco está vazio; não há o que buscar. Rode `hdb init`, ou `hdb app --demo`.")
    st.stop()

opcoes = comum.memo("opcoes_filtro")
c1, c2, c3, c4 = st.columns([3, 2, 2, 2])
consulta = c1.text_input("Palavra ou frase", key="exp_consulta", placeholder="ex.: gratificação, ama de leite, ferro")
periodo = c2.selectbox("Período", ["(todos)"] + opcoes["periodos"], key="exp_periodo")
tipo = c3.selectbox("Tipo", ["(todos)"] + opcoes["tipos"], key="exp_tipo")
versao = c4.selectbox("Versão da segmentação", ["(todas)"] + opcoes["versoes"], key="exp_versao")

if not consulta.strip():
    st.info("Digite uma palavra ou frase para buscar. A busca ignora acentos e maiúsculas e exige todas as palavras. "
            "Use os filtros para limitar por período, tipo e versão.")
    st.stop()

achados = dados.buscar(banco, consulta, periodo=None if periodo == "(todos)" else periodo,
                       tipo=None if tipo == "(todos)" else tipo, versao=None if versao == "(todas)" else versao)
if not achados:
    st.warning("Nenhum anúncio encontrado.")
    st.stop()

paginas = (len(achados) - 1) // POR_PAGINA + 1
st.write(f"{dados.numero(len(achados))} anúncios encontrados (no máximo 200, do mais ao menos relevante).")
pagina = st.number_input("Página de resultados", min_value=1, max_value=paginas, value=1, step=1) if paginas > 1 else 1
for a in achados[(pagina - 1) * POR_PAGINA: pagina * POR_PAGINA]:
    with st.container(border=True):
        st.markdown(a["trecho_html"], unsafe_allow_html=True)
        st.caption(f"{a['periodo']} · {a.get('c_tipo') or 'sem tipo'} · acervo {a['bib']}, página {a['pagina_fisica']}"
                   + (f" · [abrir na Hemeroteca]({a['link']})" if a.get("link") else ""))
        with st.expander("Texto original, padronizado e campos"):
            d = dados.detalhe_anuncio(banco, a["id"])
            if d is None:
                st.write("Anúncio não encontrado.")
                continue
            e, p = st.columns(2)
            e.markdown("**Original**")
            e.text(d["texto"])
            p.markdown("**Padronizado**" + (f" (corpus {config.VERSAO_CORPUS})" if d["padronizado"] else ""))
            p.text(d["padronizado"] or "Fora do corpus.")
            st.json(d["campos"] or {"campos": "ainda não extraídos"})
