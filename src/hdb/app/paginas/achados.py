"""Achados: o quadro das nove afirmações com selos, intervalos e gráficos."""
import altair as alt
import streamlit as st

from hdb.app import comum, dados
from hdb.app.dados import PERIODOS


@st.cache_data(show_spinner=False)
def calcular(chave, com_pontos, _banco):
    """Carrega o corpus e calcula as medidas (cache por conteúdo do banco)."""
    df = dados.carregar_corpus(_banco)
    problema = dados.checar_dados(df)
    if problema:
        return {"problema": problema}
    return {"problema": None, "n": len(df), **dados.calcular_achados(df, com_pontos=com_pontos)}


def pintar(selo):
    return f"background-color: {comum.cor_do_selo(selo)[1]}; font-weight: bold"


st.title("Achados")
st.write("Nove afirmações fixadas antes de olhar os resultados. Cada uma compara o último período (1871–1888) com a "
         "base (o primeiro período com 30 anúncios ou mais), na visão bruta, só no Jornal do Commercio e, nos temas, "
         "com a mistura de tipos igualada.")
with st.expander("Como ler os selos"):
    st.markdown(
        "- **Frágil**: menos de 30 anúncios na base ou no último período, em alguma visão. Não dá para concluir.\n"
        "- **Não sustentada**: o sinal da diferença muda ou some entre as visões, ou o intervalo de confiança da "
        "diferença contém zero na visão bruta, ou a mudança vai no sentido contrário ao da frase.\n"
        "- **Parcial**: mesmo sinal em todas as visões, mas o intervalo contém zero em alguma delas.\n"
        "- **Sustentada**: todas as comparações resistem (mesmo sinal, intervalos sem zero e teste de tendência "
        "aprovado).\n"
        "- **Descritivo**: afirmações 6 a 9 que passam no critério; elas descrevem a amostra, não a história.\n\n"
        "**Mistura de tipos**: se a parcela de anúncios de fuga, aluguel ou venda muda de um período para outro, "
        "os temas mudam junto, só porque o tipo mudou. A visão ajustada iguala essa mistura; se a tendência some, ela "
        "era mistura, não mudança de conteúdo.\n\n"
        "O intervalo (IC 95%) mede o erro de amostragem dos anúncios; não mede o viés de a amostra vir de buscas.")

if comum.resumo()["vazio"]:
    st.info("O banco está vazio; não há o que calcular. Rode `hdb init`, ou `hdb app --demo`.")
    st.stop()

com_pontos = st.checkbox("Calcular também o ano da mudança (mais lento)", key="ach_pontos")
st.button("Calcular", type="primary", key="ach_calcular", on_click=lambda: st.session_state.update(ach_ativo=True))
if not st.session_state.get("ach_ativo"):
    st.caption("O cálculo faz bootstrap e leva dezenas de segundos; o resultado fica guardado enquanto o banco não mudar.")
    st.stop()

banco = comum.banco()
with st.spinner("Calculando as nove medidas (bootstrap)..."):
    r = calcular(dados.chave_banco(banco), bool(com_pontos), banco)
if r["problema"]:
    st.warning(r["problema"])
    st.stop()

st.success(f"Calculado sobre {dados.numero(r['n'])} anúncios do corpus.")
tabela = dados.quadro_tabela(r["quadro"])
if not com_pontos:
    tabela = tabela.drop(columns="Ano da mudança")
st.subheader("Quadro das afirmações")
st.dataframe(tabela.style.map(pintar, subset=["Selo"]), hide_index=True, width="stretch",
             column_config={"#": st.column_config.TextColumn(width="small"),
                            "Afirmação": st.column_config.TextColumn(width="large"),
                            "Selo": st.column_config.TextColumn(width="medium")})

st.subheader("Valor por período, com intervalo de confiança")
st.caption("Afirmações 1 a 5. Linhas: visão bruta e só Jornal do Commercio; as barras são o IC 95%.")
for linha in r["quadro"][:5]:
    serie = dados.serie_afirmacao(r["resultados"], linha["id"])
    st.markdown(f"**{linha['id']}. {linha['texto']}** {comum.selo_md(dados.selo(linha))}")
    if serie.empty:
        st.write("Sem dados.")
        continue
    base = alt.Chart(serie).encode(x=alt.X("periodo:N", sort=PERIODOS, title="Período"),
                                   color=alt.Color("visao:N", title="Visão"))
    unidade = "anos" if linha["unidade"].strip() == "anos" else "%"
    st.altair_chart(
        base.mark_errorbar(ticks=True).encode(y=alt.Y("baixo:Q", title=unidade), y2="alto:Q")
        + base.mark_line(point=True).encode(y="valor:Q", tooltip=["periodo", "visao", "n", alt.Tooltip("valor:Q", format=".1f")]),
        width="stretch")
