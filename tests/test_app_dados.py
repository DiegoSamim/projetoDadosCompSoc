"""Testes das funções de dados do app (sem Streamlit)."""
import json

import pandas as pd
import pytest

from auxiliares_app import banco_sintetico, banco_vazio, caminho_sintetico  # noqa: F401  (fixtures)
from hdb import config, medidas
from hdb.app import dados

REAIS = {i: t for i, (_, t, _) in enumerate(dados.EXEMPLOS)}


# --- Painel ---

def test_descrever_banco(banco_sintetico, banco_vazio):
    d = dados.descrever(banco_sintetico, modo="local")
    assert d["modo"] == "local" and d["onde"] == "SQLite local" and d["caminho"].endswith("sintetico.sqlite")
    assert d["paginas"] == 19 and d["anuncios"] > 250 and not d["vazio"]
    v = dados.descrever(banco_vazio)
    assert v["paginas"] == 0 and v["anuncios"] == 0 and v["vazio"]


def test_descrever_nao_traz_chaves(banco_sintetico):
    assert set(dados.descrever(banco_sintetico)) == {"modo", "onde", "caminho", "paginas", "anuncios", "vazio"}


def test_paginas_por_status(banco_sintetico, banco_vazio):
    s = dados.paginas_por_status(banco_sintetico)
    assert s["ok"] == 16 and s["pendente"] == 2 and s["erro"] == 1 and s["reservada"] == 0
    assert dados.paginas_por_status(banco_vazio) == {"ok": 0, "pendente": 0, "reservada": 0, "erro": 0}


def test_anuncios_campos_e_metricas(banco_sintetico, banco_vazio):
    df = dados.anuncios_campos(banco_sintetico)
    assert df["id"].is_unique and len(df) > 250
    assert set(df["periodo"].dropna()) == set(dados.PERIODOS)
    m = dados.metricas(banco_sintetico, df)
    assert m["textos"] == len(df) and 0 < m["fugas"] < m["pessoas"] < m["textos"]
    assert m["pessoas"] == int((~df["c_tipo"].isin(["outro"])).sum())
    vazio = dados.anuncios_campos(banco_vazio)
    assert vazio.empty and dados.metricas(banco_vazio)["textos"] == 0 and dados.metricas(banco_vazio)["fugas"] == 0


def test_paginas_lidas_cobertura_e_anos_sem_pagina(banco_sintetico, banco_vazio):
    lidas = dados.paginas_lidas(banco_sintetico)
    assert set(lidas["jornal"]) == {"Jornal do Commercio", "Diário do Rio de Janeiro", "Correio Mercantil"}
    assert set(lidas["ano"]) == {1825, 1828, 1840, 1845, 1860, 1865, 1880, 1885}  # sem as páginas na fila
    cob = dados.cobertura_decada(lidas)
    assert list(cob.columns) == ["1820s", "1840s", "1860s", "1880s"] and int(cob.to_numpy().sum()) == int(lidas["n"].sum())
    sem = dados.anos_sem_pagina(lidas)
    assert 1825 not in sem and 1826 in sem and 1888 in sem and len(sem) == 68 - 8
    assert dados.anos_sem_pagina(dados.paginas_lidas(banco_vazio), 1821, 1823) == [1821, 1822, 1823]
    assert dados.cobertura_decada(dados.paginas_lidas(banco_vazio)).empty


def test_anuncios_por_periodo_tipo(banco_sintetico, banco_vazio):
    df = dados.anuncios_campos(banco_sintetico)
    t = dados.anuncios_por_periodo_tipo(df)
    assert list(t.index) == dados.PERIODOS and "outro" not in t.columns and "fuga" in t.columns
    assert int(t.to_numpy().sum()) == int(df["pessoa"].sum())
    assert "outro" in dados.anuncios_por_periodo_tipo(df, incluir_outro=True).columns
    assert dados.anuncios_por_periodo_tipo(dados.anuncios_campos(banco_vazio)).empty


def test_versoes(banco_sintetico, banco_vazio):
    v = dados.versoes(banco_sintetico)
    assert v["em_uso"]["campos"] == config.VERSAO_CAMPOS and v["em_uso"]["tópicos"] == config.VERSAO_TOPICOS
    assert v["no_banco"]["campos"] == sorted([config.VERSAO_CAMPOS, config.VERSAO_CAMPOS_CORPUS])
    assert v["no_banco"]["corpus"] == [config.VERSAO_CORPUS] and v["no_banco"]["segmentação"] == ["v2", "v2t"]
    assert dados.versoes(banco_vazio)["no_banco"]["tópicos"] == []


def test_erros_recentes(banco_sintetico, banco_vazio):
    [e] = dados.erros_recentes(banco_sintetico)
    assert e["erro"] == "tempo esgotado" and e["etapa"] == "captura"
    assert dados.erros_recentes(banco_vazio) == []


def test_chave_banco_muda_com_o_arquivo(banco_sintetico, banco_vazio):
    assert dados.chave_banco(banco_sintetico)[0].endswith("sintetico.sqlite")
    banco_vazio.garantir_pagina({"bib": "x", "acervo": "X", "pagina_fisica": "1", "ano": "1850"})
    antes = dados.chave_banco(banco_vazio)
    banco_vazio.garantir_pagina({"bib": "x", "acervo": "X", "pagina_fisica": "2", "ano": "1850"})
    assert dados.chave_banco(banco_vazio) != antes


# --- Laboratório ---

def test_exemplos_sao_cinco_e_o_primeiro_tem_a_recompensa_mal_lida():
    assert len(dados.EXEMPLOS) == 5
    assert "se dará 205 a quem levar" in dados.EXEMPLOS[0][1] and dados.EXEMPLOS[0][2]


def test_analisar_exemplo_a_nao_reconhece_a_recompensa():
    a = dados.analisar(dados.EXEMPLOS[0][1])
    assert a["tipo"] == "fuga" and a["campos"]["recompensa"] is False
    assert a["campos"]["idade_min"] == 40 and a["campos"]["nomes"] == ["Luiz"] and a["marcas"]["marcas"] == ["ferida"]
    linhas = {l["Campo"]: l for l in dados.linhas_campos(a)}
    assert linhas["Recompensa"]["Valor"] == "não reconhecido" and linhas["Idade"]["Valor"] == "40 anos"
    assert linhas["Idade"]["Trecho que justificou"] == "40 annos"
    assert a["entra"] and a["motivo"] is None and a["padronizado"].startswith("preto fugido")


@pytest.mark.parametrize("i,tipo,sexo", [(1, "aluguel", "feminino"), (2, "ama_de_leite", None), (3, "fuga", "masculino"),
                                         (4, "fuga", "feminino")])
def test_analisar_outros_exemplos(i, tipo, sexo):
    a = dados.analisar(dados.EXEMPLOS[i][1])
    assert a["tipo"] == tipo
    if sexo:
        assert {l["Campo"]: l["Valor"] for l in dados.linhas_campos(a)}["Sexo"] == sexo


def test_exemplo_com_recompensa_e_nacao_reconhecidas():
    linhas = {l["Campo"]: l for l in dados.linhas_campos(dados.analisar(dados.EXEMPLOS[4][1]))}
    assert linhas["Recompensa"]["Valor"] == "sim" and linhas["Nações"]["Valor"] == "Benguela"
    assert linhas["Nações"]["Trecho que justificou"] == "Benguella"


def test_analisar_motivo_de_ficar_fora():
    a = dados.analisar("ALUGA-SE uma casa com quintal na rua do Ouvidor n. 5, para família pequena e sossegada.")
    assert a["tipo"] == "outro" and not a["entra"] and a["motivo"] == "tipo" and "não é de pessoas" in a["explicacao"]
    curto = dados.analisar("Fugio um preto.")
    assert not curto["entra"] and curto["motivo"] == "curto"


def test_analisar_vazio():
    assert dados.analisar("") is None and dados.analisar("   \n") is None and dados.analisar(None) is None


def test_destacar_marca_sem_distinguir_acento_nem_caixa_e_escapa():
    h = dados.destacar("Fugio o PRETO <b>Luiz</b>, de nação Cabinda", ["preto", "Nacao Cabinda"])
    assert h == "Fugio o <mark>PRETO</mark> &lt;b&gt;Luiz&lt;/b&gt;, de <mark>nação Cabinda</mark>"
    assert dados.destacar("a\nb", []) == "a<br>b"
    assert dados.destacar("preto preto", ["preto", "preto"]).count("<mark>") == 2


def test_destacar_junta_trechos_que_se_sobrepoem():
    assert dados.destacar("um preto crioulo", ["preto crioulo", "crioulo"]) == "um <mark>preto crioulo</mark>"


def test_trechos_de_evidencia():
    assert dados.trechos_de_evidencia({"cores": "PRETO, preto, Crioulo", "nacoes": ["Mina"], "x": None}) == [
        "PRETO, preto, Crioulo", "PRETO", "preto", "Crioulo", "Mina"]
    assert dados.trechos_de_evidencia(None) == []


# --- Explorador ---

def test_buscar(banco_sintetico):
    achados = dados.buscar(banco_sintetico, "gratificado")
    assert achados and all("gratificado" in a["texto"].lower() for a in achados)
    assert "<mark>" in achados[0]["trecho_html"] and "«" not in achados[0]["trecho_html"]
    assert achados[0]["periodo"] in dados.PERIODOS
    so_fuga = dados.buscar(banco_sintetico, "gratificado", tipo="fuga")
    assert so_fuga and {a["c_tipo"] for a in so_fuga} == {"fuga"}
    antigos = dados.buscar(banco_sintetico, "ama de leite", periodo="antes de 1831")
    assert antigos and {a["periodo"] for a in antigos} == {"antes de 1831"}
    assert {a["id"] for a in dados.buscar(banco_sintetico, "ama de leite", versao="v2t")} <= {
        a["id"] for a in dados.buscar(banco_sintetico, "ama de leite")}
    assert len(dados.buscar(banco_sintetico, "preto", limite=5)) == 5


def test_buscar_vazio_ou_sem_resultado(banco_sintetico, banco_vazio):
    assert dados.buscar(banco_sintetico, "") == [] and dados.buscar(banco_sintetico, "   ") == []
    assert dados.buscar(banco_sintetico, "palavrainexistente") == []
    assert dados.buscar(banco_vazio, "preto") == []


def test_buscar_so_existe_no_sqlite():
    class Outro:
        pass

    assert not dados.tem_busca(Outro()) and dados.buscar(Outro(), "preto") == []


def test_marcar_trecho_escapa_html():
    assert dados.marcar_trecho("<i>a «b» c</i>") == "&lt;i&gt;a <mark>b</mark> c&lt;/i&gt;"
    assert dados.marcar_trecho(None) == ""


def test_opcoes_de_filtro(banco_sintetico, banco_vazio):
    o = dados.opcoes_filtro(banco_sintetico)
    assert o["periodos"] == dados.PERIODOS and "fuga" in o["tipos"] and o["versoes"] == ["v2", "v2t"]
    v = dados.opcoes_filtro(banco_vazio)
    assert v["tipos"] == [] and v["versoes"] == list(config.VERSOES_ANUNCIOS)


def test_detalhe_do_anuncio(banco_sintetico):
    achado = dados.buscar(banco_sintetico, "gratificado", tipo="fuga")[0]
    d = dados.detalhe_anuncio(banco_sintetico, achado["id"])
    assert d["texto"] == achado["texto"] and d["versao_campos"] == config.VERSAO_CAMPOS
    assert d["campos"]["tipo"] == "fuga" and d["campos"]["recompensa"] is True and d["padronizado"]
    assert dados.detalhe_anuncio(banco_sintetico, 10**9) is None


# --- Tópicos ---

def test_modelos_e_palavras(banco_sintetico, banco_vazio):
    [m] = dados.modelos_topicos(banco_sintetico)
    assert m["versao"] == config.VERSAO_TOPICOS and m["n_topicos"] == 6
    assert dados.modelos_topicos(banco_vazio) == []
    p = dados.palavras_dos_topicos(banco_sintetico, config.VERSAO_TOPICOS)
    assert sorted(p) == list(range(6)) and all(len(v) == 12 for v in p.values()) and p[2][:2] == ["leite", "ama"]
    assert len(dados.palavras_dos_topicos(banco_sintetico, config.VERSAO_TOPICOS, n=3)[0]) == 3
    assert dados.palavras_dos_topicos(banco_sintetico, "nenhuma") == {}


def test_tabela_de_topicos_com_nomes_sugeridos(banco_sintetico):
    t = dados.tabela_topicos(banco_sintetico, config.VERSAO_TOPICOS)
    assert list(t.columns) == ["Tópico", "Nome sugerido", "Palavras"] and len(t) == 6
    nomes = dict(zip(t["Tópico"], t["Nome sugerido"]))
    assert nomes[2] == "Ama de leite" and nomes[0].startswith("Fuga")
    assert len(t.loc[0, "Palavras"].split(", ")) == 12
    assert dados.tabela_topicos(banco_sintetico, "nenhuma").empty


def test_peso_por_periodo(banco_sintetico):
    t = dados.peso_por_periodo(banco_sintetico, config.VERSAO_TOPICOS)
    assert list(t.columns) == dados.PERIODOS and len(t) == 6 and t.index[0].startswith("T0: ")
    assert t.sum().between(99.9, 100.1).all()  # em cada período, as parcelas médias somam 100%
    n = dados.n_por_periodo(banco_sintetico, config.VERSAO_TOPICOS)
    assert list(n) == dados.PERIODOS and all(v > 30 for v in n.values())
    assert dados.peso_por_periodo(banco_sintetico, "nenhuma").empty and dados.n_por_periodo(banco_sintetico, "x") == {}


def test_anuncios_tipicos(banco_sintetico):
    tip = dados.anuncios_tipicos(banco_sintetico, config.VERSAO_TOPICOS, 2)
    assert len(tip) == config.TOPICOS_TIPICOS
    assert [a["proporcao"] for a in tip] == sorted((a["proporcao"] for a in tip), reverse=True)
    assert all("ama de leite" in a["texto"].lower() for a in tip)  # o tópico 2 é a ama de leite
    assert dados.anuncios_tipicos(banco_sintetico, config.VERSAO_TOPICOS, 99) == []
    assert len(dados.anuncios_tipicos(banco_sintetico, config.VERSAO_TOPICOS, 0, n=2)) == 2


def test_consenso(tmp_path):
    assert dados.consenso(tmp_path / "nao_existe.json") is None
    ruim = tmp_path / "ruim.json"
    ruim.write_text("{não é json", encoding="utf-8")
    assert dados.consenso(ruim) is None
    ok = tmp_path / "ok.json"
    c = {"min_estavel": 0.7, "n_sementes": 30, "n_anuncios": 100, "temas": [
        {"nome": "Ama de leite", "palavras": ["leite", "ama"], "estabilidade": 0.9, "instavel": False},
        {"nome": "Tópico 1 (sem nome)", "palavras": ["x"], "estabilidade": 0.2, "instavel": True}]}
    ok.write_text(json.dumps(c), encoding="utf-8")
    e = dados.estabilidade(dados.consenso(ok))
    assert list(e["Situação"]) == ["estável", "instável"] and list(e["Estabilidade (%)"]) == [90.0, 20.0]
    assert dados.estabilidade(None).empty


def test_consenso_do_projeto_tem_a_estrutura_esperada():
    c = dados.consenso()
    if c is None:
        pytest.skip("data/consenso_topicos.json não existe")
    e = dados.estabilidade(c)
    assert len(e) == len(c["temas"]) and e["Estabilidade (%)"].between(0, 100).all()


# --- Achados ---

@pytest.fixture(scope="module")
def corpus_df(caminho_sintetico):
    from hdb.banco_sqlite import BancoSQLite
    b = BancoSQLite(caminho_sintetico)
    try:
        return dados.carregar_corpus(b)
    finally:
        b.fechar()


def test_checar_dados(corpus_df):
    assert dados.checar_dados(corpus_df) is None
    assert "hdb campos" in dados.checar_dados(pd.DataFrame()) and dados.checar_dados(None)
    um = corpus_df[corpus_df["periodo"] == "1850–1871"]
    assert "um período" in dados.checar_dados(um)


def test_carregar_corpus_de_banco_vazio(banco_vazio):
    df = dados.carregar_corpus(banco_vazio)
    assert df.empty and "hdb corpus" in dados.checar_dados(df)


def test_calcular_achados_e_quadro(corpus_df, monkeypatch):
    monkeypatch.setattr(medidas, "REPETICOES", 60)
    r = dados.calcular_achados(corpus_df)
    assert r["pontos"] is None and set(r["resultados"]) == set(range(1, 10)) and len(r["quadro"]) == 9
    tabela = dados.quadro_tabela(r["quadro"])
    assert list(tabela["#"]) == list(range(1, 10)) and "Selo" in tabela
    assert set(tabela["Selo"]) <= {"sustentada", "parcial", "frágil", "não sustentada", "descritivo"}
    assert tabela.loc[0, "Selo"] == "frágil" and tabela["Motivo"].str.len().min() > 0
    assert "[" in tabela.loc[5, "Diferença [IC 95%] (bruta | só JC | ajustada)"]


def test_selo_descritivo_so_nas_afirmacoes_de_amostra():
    base = {"natureza": "dentro do tipo"}
    assert dados.selo({**base, "veredito": "sustentada"}) == "sustentada"
    assert dados.selo({**base, "natureza": "mistura da amostra", "veredito": "sustentada (ver natureza)"}) == "descritivo"
    assert dados.selo({**base, "natureza": "tema (acompanha o tipo)", "veredito": "parcial"}) == "parcial"
    assert dados.selo({**base, "veredito": "não sustentada"}) == "não sustentada"


def test_serie_afirmacao(corpus_df, monkeypatch):
    monkeypatch.setattr(medidas, "REPETICOES", 60)
    r = medidas.calcular(corpus_df)
    s = dados.serie_afirmacao(r, 6)
    assert set(s["visao"]) == {"bruta", "jc"} and set(s["periodo"]) == set(dados.PERIODOS)
    assert (s["baixo"] <= s["valor"]).all() and (s["valor"] <= s["alto"]).all()
    assert set(dados.serie_afirmacao(r, 7)["visao"]) == {"bruta", "jc", "ajustada"}
    assert dados.serie_afirmacao(r, 99).empty and dados.serie_afirmacao({}, 1).empty


def test_calcular_achados_com_pontos(corpus_df, monkeypatch):
    monkeypatch.setattr(medidas, "REPETICOES", 40)
    r = dados.calcular_achados(corpus_df, com_pontos=True, rep_pontos=30)
    assert set(r["pontos"]) == {1, 2, 3, 5, 6}
    assert dados.quadro_tabela(r["quadro"])["Ano da mudança"].iloc[0] != "–"
