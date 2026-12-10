"""Conferência: o grupo rotula anúncios às cegas (sem ver o que o código extraiu) e o app compara com o código.

Única página que grava no banco, e só na tabela `conferencias`. Nada aqui exporta arquivos."""
import streamlit as st

from hdb import campos, validacao
from hdb.app import comum, dados

AVISO = ("Estes números comparam o código com os **rótulos do grupo**, feitos à mão por quem confere; não são uma verdade "
         "absoluta. O código só é confiável onde a cobertura e a precisão são altas; onde são baixas, trate o campo como incerto.")

st.title("Conferência")
banco = comum.banco()

if "conferente" in st.session_state and "conf_nome" not in st.session_state:  # o widget some ao trocar de página
    st.session_state["conf_nome"] = st.session_state["conferente"]
with st.sidebar:
    st.markdown("**Quem confere**")
    nome = st.text_input("Seu nome", key="conf_nome", placeholder="ex.: ana").strip()
st.session_state["conferente"] = nome

if not nome:
    st.info("Digite seu nome na barra lateral para começar.")
    st.markdown(
        "**Como funciona**\n"
        "- Você lê o texto original de cada anúncio e responde às perguntas, **sem ver o que o código extraiu** "
        "(conferência às cegas).\n"
        "- Seus rótulos ficam na tabela `conferencias`, com o seu nome, e substituem os rótulos feitos pelo assistente de IA.\n"
        "- Depois de salvar, você pode ver o que o código achou naquele anúncio.\n"
        f"- Com {dados.MIN_ROTULADOS} anúncios rotulados, a aba Resultado mostra a precisão e a cobertura de cada campo.")
    st.stop()

aba_conferir, aba_progresso, aba_resultado = st.tabs(["Conferir", "Progresso", "Resultado"])


def _ultimo_salvo():
    u = st.session_state.get("conf_ultimo")
    if not u:
        return
    with st.expander("Ver o que o código achou no anúncio que você acabou de salvar"):
        linhas = dados.comparar_com_o_codigo(u["texto"], u["tipo"], u["rotulos"])
        st.dataframe([{"campo": l["campo"], "você": l["rotulo"], "código": l["codigo"],
                       "confere": "sim" if l["confere"] else "não"} for l in linhas], hide_index=True, width="stretch")


with aba_conferir:
    c1, c2, c3 = st.columns([2, 2, 3])
    periodo = c1.selectbox("Período", ["(todos)"] + validacao.PERIODOS, key="conf_periodo")
    tipo_filtro = c2.selectbox("Tipo segundo o código", ["(todos)"] + list(campos.TIPOS), key="conf_tipo_filtro")
    so_ineditos = c3.checkbox("Só anúncios que ninguém conferiu ainda", key="conf_ineditos")
    puladas = st.session_state.setdefault("conf_puladas", [])
    fila = [a for a in dados.fila_conferencia(
        banco, nome, None if periodo == "(todos)" else periodo, None if tipo_filtro == "(todos)" else tipo_filtro,
        so_ineditos, limite=30 + len(puladas)) if a["id"] not in puladas]
    _ultimo_salvo()
    if not fila:
        st.success("Não há mais anúncios na fila com esses filtros.")
        if puladas and st.button("Voltar aos que pulei"):
            puladas.clear()
            st.rerun()
    else:
        a = fila[0]
        with st.container(border=True):
            st.text(a["texto"])
            st.caption(f"{a['periodo'] or 'sem período'} · anúncio nº {a['id']}"
                       + (f" · [abrir a página na Hemeroteca]({a['link']})" if a.get("link") else ""))
        indice = campos.TIPOS.index(a["tipo"]) if a["tipo"] in campos.TIPOS else campos.TIPOS.index("outro")
        tipo = st.selectbox("Tipo do anúncio (o código achou este; corrija se estiver errado)", campos.TIPOS,
                            index=indice, key=f"conf_tipo_{a['id']}")
        with st.form(f"conf_form_{a['id']}"):
            k = f"conf_{a['id']}_"
            recompensa = marcas = False
            nacoes = idade = ""
            if tipo == "fuga":
                recompensa = st.checkbox("Oferece recompensa (gratificação, alviçaras)?", key=k + "recompensa")
                nacoes = st.text_input("Nações citadas (separe por vírgula; vazio = nenhuma)", key=k + "nacoes")
                idade = st.text_input("Idade (ex.: 20, ou 20-29; vazio = não diz)", key=k + "idade")
                marcas = st.checkbox("Cita marcas no corpo (cicatrizes, marcas de ferro, sinais)?", key=k + "marcas")
            sexo = st.radio("Sexo da pessoa", list(dados.SEXOS_ROTULO), format_func=dados.SEXOS_ROTULO.get,
                            index=3, horizontal=True, key=k + "sexo")
            b1, b2, b3 = st.columns(3)
            salvar = b1.form_submit_button("Salvar e próximo", type="primary")
            pular = b2.form_submit_button("Pular")
            lixo = b3.form_submit_button("Isto não é anúncio de pessoa")
        if salvar:
            try:
                rotulos = dados.rotulos_do_formulario(tipo, recompensa, nacoes, idade, marcas, sexo)
            except ValueError as e:
                st.error(str(e))
            else:
                dados.gravar_rotulos(banco, a["id"], nome, tipo, rotulos)
                st.session_state["conf_ultimo"] = {"texto": a["texto"], "tipo": tipo, "rotulos": rotulos}
                st.rerun()
        elif pular:
            puladas.append(a["id"])
            st.rerun()
        elif lixo:
            dados.marcar_nao_anuncio(banco, a["id"], nome)
            st.session_state.pop("conf_ultimo", None)
            st.rerun()

with aba_progresso:
    p = dados.progresso(banco, nome)
    m1, m2 = st.columns(2)
    m1.metric("Anúncios rotulados por você", dados.numero(p["total"]))
    m2.metric("Marcados como não-anúncio", dados.numero(p["lixo"]))
    e, d = st.columns(2)
    e.markdown("**Por período**")
    e.dataframe([{"período": k, "anúncios": v} for k, v in sorted(p["por_periodo"].items())], hide_index=True)
    d.markdown("**Por tipo**")
    d.dataframe([{"tipo": k, "anúncios": v} for k, v in sorted(p["por_tipo"].items())], hide_index=True)

with aba_resultado:
    todas = banco.conferencias()
    info = dados.info_anuncios(banco, {c["anuncio_id"] for c in todas})
    meus = dados.montar_gold(info, todas, quem=nome)
    if len(meus) < dados.MIN_ROTULADOS:
        st.info(f"O resultado aparece com {dados.MIN_ROTULADOS} anúncios rotulados por você; "
                f"você tem {len(meus)}. Faltam {dados.MIN_ROTULADOS - len(meus)}.")
    else:
        escopo = st.radio("Rótulos comparados com o código", ["Do grupo todo", "Só os meus"], horizontal=True,
                          key="conf_escopo")
        gold = dados.montar_gold(info, todas, quem=nome if escopo == "Só os meus" else None)
        st.warning(AVISO)
        st.caption(f"{dados.numero(len(gold))} anúncios rotulados; intervalos de Wilson de 95%.")
        tabela = dados.tabela_metricas(gold)
        linhas = [{"campo": dados.NOMES_CAMPOS[r.campo], "período": r.periodo, "anúncios": r.n,
                   "precisão": dados.formatar_intervalo(r.precisao, r.prec_baixo, r.prec_alto),
                   "cobertura": dados.formatar_intervalo(r.cobertura, r.cob_baixo, r.cob_alto)}
                  for r in tabela.itertuples()]
        st.markdown("**No total**")
        st.dataframe([l for l in linhas if l["período"] == validacao.TOTAL], hide_index=True, width="stretch")
        st.markdown("**Por período**")
        st.dataframe([l for l in linhas if l["período"] != validacao.TOTAL], hide_index=True, width="stretch")
    acordo = dados.concordancia(todas)
    if acordo:
        st.markdown("**Concordância entre conferentes** (nos anúncios rotulados por mais de uma pessoa)")
        st.dataframe([{"campo": dados.NOMES_CAMPOS.get(l["campo"], l["campo"]), "pares": l["pares"],
                       "concordam": l["concordam"], "concordância": f"{l['pct']:.0%}"} for l in acordo],
                     hide_index=True, width="stretch")
