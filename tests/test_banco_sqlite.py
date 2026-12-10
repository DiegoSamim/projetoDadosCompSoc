import sqlite3
import threading
from datetime import datetime

import pytest

from hdb import banco as modulo_banco
from hdb import cli, config, medidas
from hdb.banco import BancoMemoria, periodo_legal_do_ano
from hdb.banco_sqlite import BancoSQLite
from test_banco import OCR, Relogio, anuncio, linha


@pytest.fixture
def relogio():
    return Relogio()


@pytest.fixture
def banco(relogio):
    b = BancoSQLite(":memory:", agora=relogio)
    yield b
    b.fechar()


def pagina_do_ano(b, ano, pagfis, bib="a"):
    """Registra uma página do `ano` e devolve o id."""
    return b.garantir_pagina({**linha(bib, pagfis), "ano": str(ano)})["id"]


def tabela(b, nome):
    return b.cliente.table(nome)


# --- fachada do cliente ---

@pytest.fixture
def com_paginas(banco):
    for i, (bib, pagfis, ano) in enumerate([("a", 1, 1850), ("a", 2, 1860), ("a", 3, None), ("b", 1, 1870), ("b", 2, 1880)]):
        banco.garantir_pagina({**linha(bib, pagfis), "ano": str(ano) if ano else None})
    return banco


def ids(consulta):
    return [l["id"] for l in consulta.execute().data]


def test_cada_operador_de_comparacao(com_paginas):
    t = lambda: tabela(com_paginas, "paginas").select("id").order("id")
    assert ids(t().eq("bib", "b")) == [4, 5]
    assert ids(t().neq("bib", "b")) == [1, 2, 3]
    assert ids(t().in_("id", [2, 4, 99])) == [2, 4]
    assert ids(t().lt("ano", 1860)) == [1]
    assert ids(t().gt("ano", 1860)) == [4, 5]
    assert ids(t().gte("ano", 1860)) == [2, 4, 5]
    assert ids(t().lte("ano", 1860)) == [1, 2]
    assert ids(t().eq("bib", "a").gt("ano", 1850)) == [2]  # filtros encadeados valem juntos
    assert ids(t().in_("id", [])) == []
    assert ids(t().eq("ano", None)) == [3] and ids(t().neq("ano", None)) == [1, 2, 4, 5]


def test_order_desc_nulos_como_no_postgres_e_varias_chaves(com_paginas):
    t = lambda: tabela(com_paginas, "paginas").select("id")
    assert ids(t().order("ano")) == [1, 2, 4, 5, 3]  # crescente: nulo por último
    assert ids(t().order("ano", desc=True)) == [3, 5, 4, 2, 1]  # decrescente: nulo primeiro
    assert ids(t().order("bib").order("pagina_fisica", desc=True)) == [3, 2, 1, 5, 4]


def test_range_e_inclusivo_nos_dois_extremos_e_limit(com_paginas):
    t = lambda: tabela(com_paginas, "paginas").select("id").order("id")
    assert ids(t().range(1, 2)) == [2, 3]
    assert ids(t().range(0, 0)) == [1]
    assert ids(t().range(3, 999)) == [4, 5]
    assert ids(t().range(5, 9)) == []
    assert ids(t().limit(2)) == [1, 2]
    assert ids(t().limit(1)) == [1] and ids(t().limit(0)) == []


def test_select_colunas_e_estrela(com_paginas):
    um = tabela(com_paginas, "paginas").select("id, bib").eq("id", 1).execute()
    assert um.data == [{"id": 1, "bib": "a"}] and um.count == 1
    todas = tabela(com_paginas, "paginas").select("*").eq("id", 1).execute().data[0]
    assert {"id", "bib", "pagina_fisica", "status", "reservada_em", "atualizado_em"} <= set(todas)
    assert tabela(com_paginas, "paginas").select(count="exact", head=True).limit(1).execute().data  # opções do supabase-py


def test_nomes_invalidos_sao_recusados_e_valores_nunca_sao_interpolados(com_paginas):
    for ruim in ("nao_existe", "paginas; drop table paginas", 'paginas"', "anuncios_fts", "sqlite_master"):
        with pytest.raises(ValueError):
            com_paginas.cliente.table(ruim)
    t = tabela(com_paginas, "paginas")
    with pytest.raises(ValueError):
        t.select("id, nao_existe")
    with pytest.raises(ValueError):
        tabela(com_paginas, "paginas").eq("id; drop table paginas", 1)
    with pytest.raises(ValueError):
        tabela(com_paginas, "paginas").order("1; select")
    assert tabela(com_paginas, "paginas").select("id").eq("bib", "x' or '1'='1").execute().data == []
    assert tabela(com_paginas, "paginas").select("id").in_("bib", ["a') or ('1'='1"]).execute().data == []
    assert len(tabela(com_paginas, "paginas").select("id").execute().data) == 5  # nada foi apagado


def campos(**extra):
    return {"tipo": "fuga", "sexo": "m", "idade_min": 20, "idade_max": 25, "nacoes": ["Mina", "Benguela"],
            "cores": ["preta"], "condicao": "escravizado", "nomes": ["Pedro"], "oficios": [],
            "recompensa": True, "procura": False, "evidencias": {"sexo": "escravo", "nacoes": ["Mina"]}, **extra}


def test_decodifica_json_e_booleanos_na_tabela_e_na_view(banco):
    banco.registrar_ocorrencia({**linha("a", 1), "ano": "1850"})
    banco.registrar_anuncios(1, "v2", [{**anuncio(1), "largo": True}, {**anuncio(2), "largo": None}])
    banco.registrar_campos("c7", [{"anuncio_id": 1, **campos()}, {"anuncio_id": 2, "tipo": "venda", "recompensa": False}])
    c = tabela(banco, "anuncio_campos").select("*").eq("anuncio_id", 1).execute().data[0]
    assert c["nacoes"] == ["Mina", "Benguela"] and c["oficios"] == [] and c["evidencias"] == {"sexo": "escravo", "nacoes": ["Mina"]}
    assert c["recompensa"] is True and c["procura"] is False and c["idade_min"] == 20
    v = {l["id"]: l for l in tabela(banco, "anuncios_completos").select("*").order("id").execute().data}
    assert v[1]["c_nacoes"] == ["Mina", "Benguela"] and v[1]["c_evidencias"] == {"sexo": "escravo", "nacoes": ["Mina"]}
    assert v[1]["c_recompensa"] is True and v[2]["c_recompensa"] is False and v[1]["largo"] is True and v[2]["largo"] is None
    assert v[2]["c_nacoes"] == [] and v[2]["c_nomes"] == [] and v[2]["c_evidencias"] is None  # lista ausente vira [] e jsonb ausente, null
    assert tabela(banco, "anuncios").select("largo").eq("id", 1).execute().data == [{"largo": True}]


def test_anuncio_sem_campos_aparece_com_c_nulos(banco):
    banco.registrar_ocorrencia({**linha("a", 1), "ano": "1850"})
    banco.registrar_anuncios(1, "v2", [anuncio(1)])
    [v] = tabela(banco, "anuncios_completos").select("*").execute().data
    assert v["c_versao"] is None and v["c_tipo"] is None and v["c_nacoes"] is None and v["c_recompensa"] is None
    assert v["acervo"] == "Acervo a" and v["bib"] == "a"


# --- views ---

def test_periodo_legal_nas_fronteiras(banco):
    esperado = {1830: "antes de 1831", 1831: "1831–1850 (Feijó → Eusébio)", 1849: "1831–1850 (Feijó → Eusébio)",
                1850: "1850–1871 (Eusébio → Ventre Livre)", 1870: "1850–1871 (Eusébio → Ventre Livre)",
                1871: "1871–1888 (Ventre Livre → Áurea)", 1888: "1871–1888 (Ventre Livre → Áurea)", 1889: "depois de 1888"}
    for i, ano in enumerate(esperado, start=1):
        banco.registrar_anuncios(pagina_do_ano(banco, ano, i), "v2", [anuncio(1)])
    pagina_sem_ano = banco.garantir_pagina({**linha("a", 99), "ano": None})["id"]
    banco.registrar_anuncios(pagina_sem_ano, "v2", [anuncio(1)])
    achados = {l["ano"]: l["periodo_legal"] for l in tabela(banco, "anuncios_completos").select("ano,periodo_legal").execute().data}
    assert achados == {**esperado, None: None}
    assert all(periodo_legal_do_ano(a) == p for a, p in esperado.items())  # a mesma regra do BancoMemoria


def test_textos_atuais_pega_a_leitura_mais_recente(banco, relogio):
    a, b = pagina_do_ano(banco, 1850, 1), pagina_do_ano(banco, 1850, 2)
    banco.registrar_sucesso(a, "ana", 1, 1, 1, OCR, 1.0, 0)
    relogio.avancar(5)
    banco.registrar_reprocesso(a, "ana", 1, 1, 1, {**OCR, "motor": "novo", "texto": "melhor", "confianca": 50.0})
    relogio.avancar(5)
    banco.registrar_sucesso(b, "ana", 1, 1, 1, OCR, 1.0, 0)
    atuais = {l["pagina_id"]: l for l in tabela(banco, "textos_atuais").select("*").execute().data}
    assert atuais[a]["motor"] == "novo" and atuais[a]["texto"] == "melhor" and atuais[b]["motor"] == OCR["motor"]
    assert len(atuais) == 2
    relogio.avancar(5)
    banco.registrar_reprocesso(a, "ana", 1, 1, 1, {**OCR, "texto": "voltou"})  # o motor antigo agora é o mais recente
    assert tabela(banco, "textos_atuais").select("motor,texto").eq("pagina_id", a).execute().data == [
        {"motor": OCR["motor"], "texto": "voltou"}]


def test_panorama_cobre_mais_que_a_decada(banco):
    for bib, ini, fim in (("x", 1845, 1855), ("y", 1850, 1859), ("z", None, None)):
        banco.garantir_acervo(bib, f"Jornal {bib}")
        banco.atualizar_acervo(bib, ano_inicio=ini, ano_fim=fim, total_paginas=100)
        banco.registrar_contagem(bib, "fugido", 25)
    banco.garantir_acervo("w", "Sem lista")
    for i, bib in enumerate(("x", "y", "z", None)):
        banco.registrar_acervo_periodo("RJ", "1850 - 1859", i + 1, f"nome {i}", bib=bib)
    linhas = banco.panorama("RJ", "1850 - 1859", "fugido")
    assert [(l["bib"], l["cobre_mais_que_a_decada"]) for l in linhas] == [("x", True), ("y", False), ("z", None)]
    assert linhas[0]["percentual"] == 0.25 and linhas[0]["nome"] == "Jornal x" and linhas[0]["posicao"] == 1
    assert banco.panorama("RJ", "1850 - 1859", "outro") == []


def test_topicos_por_periodo(banco):
    pa, pb = pagina_do_ano(banco, 1840, 1), pagina_do_ano(banco, 1860, 2)
    banco.registrar_anuncios(pa, "v2", [anuncio(1), anuncio(2)])
    banco.registrar_anuncios(pb, "v2", [anuncio(1)])
    banco.registrar_campos("c6", [{"anuncio_id": 1, "tipo": "fuga"}])
    banco.registrar_campos("c7", [{"anuncio_id": 1, "tipo": "fuga"}])  # duas versões de campos: o anúncio conta uma vez
    banco.registrar_topicos({"versao": "t9", "versao_corpus": "corp3", "n_topicos": 2},
                            [{"topico": 0, "palavra": "x", "peso": 1.0}],
                            [{"anuncio_id": 1, "topico": 0, "proporcao": 0.8}, {"anuncio_id": 2, "topico": 0, "proporcao": 0.4},
                             {"anuncio_id": 3, "topico": 0, "proporcao": 0.5}])
    linhas = {l["periodo_legal"]: l for l in tabela(banco, "topicos_por_periodo").select("*").eq("versao", "t9").execute().data}
    assert linhas["1831–1850 (Feijó → Eusébio)"]["n_anuncios"] == 2
    assert linhas["1831–1850 (Feijó → Eusébio)"]["proporcao_media"] == pytest.approx(0.6)
    assert linhas["1850–1871 (Eusébio → Ventre Livre)"]["n_anuncios"] == 1


# --- busca de texto ---

@pytest.fixture
def com_anuncios(banco, relogio):
    textos = [(1840, "Fugiu o escravo Pedro, crioulo, de 20 annos", "fuga"),
              (1860, "Vende-se uma ama de leite, parda, muito carinhosa", "ama_de_leite"),
              (1860, "Aluga-se uma escrava para todo o serviço", "aluguel"),
              (1880, "Fugiu da Fazenda a escrava Maria; quem a pegar será gratificado", "fuga"),
              (1880, "Vende-se piano português", "outro")]
    for i, (ano, texto, tipo) in enumerate(textos, start=1):
        pid = pagina_do_ano(banco, ano, i)
        banco.registrar_anuncios(pid, "v2" if i < 5 else "v2t", [anuncio(1, texto)])
        banco.registrar_campos("c7", [{"anuncio_id": i, "tipo": tipo}])
    return banco


def test_buscar_anuncios_acha_por_palavra_sem_acento_nem_caixa(com_anuncios):
    achados = com_anuncios.buscar_anuncios("ESCRAVA")
    assert sorted(a["id"] for a in achados) == [3, 4]
    assert [a["id"] for a in com_anuncios.buscar_anuncios("portugues")] == [5]  # acento ignorado
    assert [a["id"] for a in com_anuncios.buscar_anuncios("leite ama")] == [2]  # todas as palavras
    assert [a["id"] for a in com_anuncios.buscar_anuncios('"ama de leite"')] == [2]  # frase
    assert com_anuncios.buscar_anuncios('"leite ama"') == []
    a = com_anuncios.buscar_anuncios("piano")[0]
    assert set(a) == {"id", "texto", "periodo_legal", "c_tipo", "bib", "pagina_fisica", "link", "trecho"}
    assert a["trecho"] == "Vende-se «piano» português" and a["c_tipo"] == "outro" and a["link"] == "https://x/a/5"
    assert a["periodo_legal"] == "1871–1888 (Ventre Livre → Áurea)" and a["pagina_fisica"] == 5


def test_buscar_anuncios_filtros_e_limite(com_anuncios):
    busca = com_anuncios.buscar_anuncios
    assert sorted(a["id"] for a in busca("fugiu", tipo="fuga")) == [1, 4]
    assert [a["id"] for a in busca("fugiu", periodo="1871")] == [4]
    assert [a["id"] for a in busca("escrava", periodo="1850–1871")] == [3]
    assert [a["id"] for a in busca("escrava", tipo="fuga")] == [4]
    assert [a["id"] for a in busca("vende", versao="v2t")] == [5]
    assert sorted(a["id"] for a in busca("vende", versao="v2")) == [2, 5]  # "v2" inclui "v2t"
    assert len(busca("escrava", limite=1)) == 1 and busca("escrava", limite=0) == []
    assert busca("palavraquenaoexiste") == []


def test_buscar_anuncios_consulta_vazia_ou_com_sintaxe_do_fts_nao_quebra(com_anuncios):
    for vazia in ("", "   ", None, '""', "()", "- * +"):
        assert com_anuncios.buscar_anuncios(vazia) == []
    for estranha in ('escrava"', "escrava OR", "NOT escrava", "esc*", "escrava) (", "col:escrava", "^escrava"):
        com_anuncios.buscar_anuncios(estranha)  # só não pode levantar erro


def test_buscar_anuncios_acompanha_regravacao_dos_anuncios(com_anuncios):
    assert [a["id"] for a in com_anuncios.buscar_anuncios("piano")] == [5]
    com_anuncios.registrar_anuncios(5, "v2t", [anuncio(1, "Vende-se um cavalo")])  # o anúncio velho sai do índice
    assert com_anuncios.buscar_anuncios("piano") == []
    assert len(com_anuncios.buscar_anuncios("cavalo")) == 1


def test_anuncio_com_varias_versoes_de_campos_aparece_uma_vez(com_anuncios, relogio):
    relogio.avancar(1)
    com_anuncios.registrar_campos("c8", [{"anuncio_id": 2, "tipo": "venda"}])
    achados = com_anuncios.buscar_anuncios("leite")
    assert [(a["id"], a["c_tipo"]) for a in achados] == [(2, "venda")]  # vale a versão mais recente
    assert com_anuncios.buscar_anuncios("leite", tipo="ama_de_leite") == []


# --- paridade com o BancoMemoria ---

def popular(b, relogio):
    """Mesma sequência de operações nos dois backends, com o relógio andando a cada passo."""
    def passo():
        relogio.avancar(1)

    for i, (bib, pagfis, ano, termo) in enumerate([("a", 1, 1850, "fugido"), ("a", 2, 1850, "fugido"), ("a", 3, 1861, "fugido"),
                                                   ("b", 1, 1875, "fugido"), ("b", 2, 1875, "escravo"), ("a", 4, None, "escravo")],
                                                  start=1):
        b.registrar_ocorrencia({**linha(bib, pagfis, termo=termo, posicao=i), "ano": str(ano) if ano else None})
        passo()
    b.registrar_ocorrencia({**linha("a", 1, termo="fugido", posicao=7), "total_ocorrencias": 20, "ano": "1850"})
    r = b.reservar("ana", 3, bib="a")
    passo()
    b.registrar_sucesso(r[0]["id"], "ana", 100, 200, 300, OCR, 12.0, 2)
    passo()
    b.registrar_sucesso(r[1]["id"], "ana", 100, 200, 300, {**OCR, "motor": "outro", "confianca": 70.0}, 8.5, 1)
    passo()
    b.registrar_erro(r[2]["id"], None, "ocr", "texto curto", 2.0, 1)
    passo()
    r2 = b.reservar("bia", 2, bib="b")
    b.registrar_sucesso(r2[0]["id"], "bia", 1, 1, 1, {**OCR, "confianca": 60.0}, 5.0, 0)
    passo()
    b.registrar_erro(r2[1]["id"], "bia", "captura", "caiu", 1.0, 0)
    passo()
    b.registrar_reprocesso(r[2]["id"], "bia", 1, 2, 3, {**OCR, "confianca": 40.0})
    passo()
    b.registrar_anuncios(r[0]["id"], "v2", [{**anuncio(1), "largo": True}, anuncio(2), anuncio(3)])
    b.registrar_anuncios(r[1]["id"], "v2", [anuncio(1)])
    b.registrar_anuncios(r2[0]["id"], "v2t", [anuncio(1)])
    b.registrar_campos("c7", [
        {"anuncio_id": 1, "tipo": "fuga", "sexo": "m", "idade_min": 20, "nacoes": ["Mina", "Congo"], "nomes": ["Pedro"], "recompensa": True},
        {"anuncio_id": 2, "tipo": "fuga", "sexo": "f", "nacoes": ["Mina"], "recompensa": False},
        {"anuncio_id": 3, "tipo": "venda", "sexo": "f", "nomes": []},
        {"anuncio_id": 4, "tipo": None, "sexo": None, "idade_min": 30},
        {"anuncio_id": 5, "tipo": "fuga", "sexo": "m", "nacoes": ["Congo", "Mina", "Mina"], "nomes": ["Ana", "Rui"]}])
    b.registrar_campos("c6", [{"anuncio_id": 1, "tipo": "outro"}])
    for bib, nome in (("a", "Jornal A"), ("b", "Jornal B")):
        b.garantir_acervo(bib, nome)
    b.atualizar_acervo("a", ano_inicio=1845, ano_fim=1855, total_paginas=200)
    b.atualizar_acervo("b", ano_inicio=1850, ano_fim=1859, total_paginas=0)
    for pos, bib in enumerate(("a", "b", None), start=1):
        b.registrar_acervo_periodo("RJ", "1850 - 1859", pos, f"lista {pos}", bib=bib, erro="falhou" if bib is None else None)
    b.registrar_acervo_periodo("SP", "1860 - 1869", 1, "lista", bib="a")
    b.registrar_contagem("a", "fugido", 50)
    b.registrar_contagem("a", "escravo", 0)
    b.registrar_contagem("b", "fugido", 7)


@pytest.fixture
def par():
    """(memória, sqlite) com os mesmos dados."""
    bancos = []
    for criar in (lambda r: BancoMemoria(agora=r), lambda r: BancoSQLite(":memory:", agora=r)):
        relogio = Relogio()
        b = criar(relogio)
        popular(b, relogio)
        bancos.append(b)
    yield bancos
    bancos[1].fechar()


def test_status_igual_ao_do_banco_memoria(par):
    memoria, sqlite = par
    assert sqlite.status() == memoria.status()
    assert sqlite.status()["paginas_por_captcha"] is not None and len(sqlite.status()["ultimos_erros"]) == 2


def test_relatorio_igual_ao_do_banco_memoria(par):
    memoria, sqlite = par
    esperado, obtido = memoria.relatorio(), sqlite.relatorio()
    for b in obtido["buscas"]:  # o BancoMemoria não guarda a data da coleta; o SQLite sim, como o Postgres
        assert b.pop("primeira_coleta") <= b.pop("ultima_coleta")
    for b in esperado["buscas"]:
        b.pop("primeira_coleta"), b.pop("ultima_coleta")
    assert obtido == esperado
    assert obtido["campos"][1]["nacoes"][0] == {"nacao": "Mina", "n": 4} and obtido["capturas"][0]["quem"] == "(sem nome)"


def test_relatorio_vazio_tem_as_mesmas_chaves(banco):
    r = banco.relatorio()
    assert set(r) == {"gerado_em", "buscas", "capturas", "ocr", "anuncios", "campos", "panorama"}
    assert r["ocr"] == {"motores": [], "acervos": []} and r["panorama"] == {"periodos": [], "termos": []}


def test_panorama_igual_ao_do_banco_memoria(par):
    memoria, sqlite = par
    for termo in ("fugido", "escravo"):
        assert sqlite.panorama("RJ", "1850 - 1859", termo) == memoria.panorama("RJ", "1850 - 1859", termo)
    assert [l["bib"] for l in sqlite.panorama("RJ", "1850 - 1859", "fugido")] == ["a", "b"]


@pytest.mark.parametrize("metodo,args", [
    ("paginas_por_ano", ("a", "fugido")), ("paginas_antes_do_ano", ("b", 1880)), ("paginas_sem_anuncios", ()),
    ("paginas_com_anuncios", ("v2",)), ("anuncios_para_campos", ("v2",)), ("anuncios_para_corpus", ("c7",)),
    ("acervos_do_periodo", ("RJ", "1850 - 1859")), ("acervo", ("a",)), ("contagem", ("a", "fugido")),
    ("contar_ocorrencias", ("a", "fugido")), ("texto_da_pagina", (1,))])
def test_consultas_iguais_as_do_banco_memoria(par, metodo, args):
    memoria, sqlite = par
    esperado, obtido = getattr(memoria, metodo)(*args), getattr(sqlite, metodo)(*args)
    assert obtido == esperado


def test_anuncios_do_corpus_usa_os_campos_mais_recentes(banco, relogio):
    pid = pagina_do_ano(banco, 1860, 1)
    banco.registrar_anuncios(pid, "v2", [anuncio(1)])
    banco.registrar_campos("c6", [{"anuncio_id": 1, "tipo": "outro", "sexo": "m", "idade_min": 10}])
    relogio.avancar(1)
    banco.registrar_campos("c7", [{"anuncio_id": 1, "tipo": "fuga", "sexo": "f", "idade_min": 22}])
    banco.registrar_corpus("corp3", [{"anuncio_id": 1, "texto_padrao": "fugiu escravo", "n_palavras": 2}])
    assert banco.anuncios_do_corpus("corp3") == [{
        "id": 1, "texto_padrao": "fugiu escravo", "periodo_legal": "1850–1871 (Eusébio → Ventre Livre)",
        "c_tipo": "fuga", "c_sexo": "f", "c_idade_min": 22, "ano": 1860}]
    assert banco.ids_do_corpus("corp3") == [1] and banco.remover_do_corpus("corp3", [1, 2]) == 2 and banco.ids_do_corpus("corp3") == []


def test_palavras_ida_e_volta_e_substituicao(banco):
    pid = pagina_do_ano(banco, 1850, 1)
    assert banco.palavras_da_pagina(pid) is None and banco.paginas_com_palavras() == set()
    dados = {"largura": 100, "altura": 200, "palavras": [{"t": "fugiu", "x": 1, "y": 2, "w": 3, "h": 4, "c": 90, "b": 1, "p": 1, "l": 1}]}
    banco.registrar_palavras(pid, dados)
    banco.registrar_palavras(pid, {**dados, "palavras": []})
    assert banco.palavras_da_pagina(pid) == {"largura": 100, "altura": 200, "palavras": []} and banco.paginas_com_palavras() == {pid}


def test_topicos_regravar_a_versao_substitui_tudo(banco):
    pid = pagina_do_ano(banco, 1850, 1)
    banco.registrar_anuncios(pid, "v2", [anuncio(1)])
    modelo = {"versao": "t9", "versao_corpus": "corp3", "n_topicos": 2, "semente": 0, "n_docs": 1, "n_vocab": 2, "perplexidade": 12.5}
    palavras = [{"topico": 0, "palavra": "a", "peso": 0.9}, {"topico": 1, "palavra": "b", "peso": 0.1}]
    assert banco.registrar_topicos(modelo, palavras, [{"anuncio_id": 1, "topico": 0, "proporcao": 0.7},
                                                     {"anuncio_id": 1, "topico": 1, "proporcao": 0.3}]) == 2
    banco.registrar_topicos({**modelo, "n_topicos": 1}, palavras[:1], [{"anuncio_id": 1, "topico": 0, "proporcao": 1.0}])
    assert [l["peso"] for l in tabela(banco, "topico_palavras").select("peso").execute().data] == [0.9]
    assert tabela(banco, "anuncio_topicos").select("topico,proporcao").execute().data == [{"topico": 0, "proporcao": 1.0}]
    assert tabela(banco, "topico_modelos").select("n_topicos,perplexidade").execute().data == [{"n_topicos": 1, "perplexidade": 12.5}]


def test_regravar_anuncios_apaga_campos_em_cascata(banco):
    pid = pagina_do_ano(banco, 1850, 1)
    banco.registrar_anuncios(pid, "v2", [anuncio(1)])
    banco.registrar_campos("c7", [{"anuncio_id": 1, "tipo": "fuga"}])
    banco.registrar_anuncios(pid, "v2", [anuncio(1)])  # como no Postgres: o anúncio ganha id novo e os campos vão embora
    assert tabela(banco, "anuncio_campos").select("*").execute().data == []
    assert [a["id"] for a in banco.anuncios(pid)] == [2]


def test_campos_exigem_anuncio_existente_como_no_postgres(banco):
    with pytest.raises(sqlite3.IntegrityError):
        banco.registrar_campos("c7", [{"anuncio_id": 99, "tipo": "fuga"}])
    assert tabela(banco, "anuncio_campos").select("*").execute().data == []  # a transação voltou atrás


# --- arquivo, threads e escolha do banco ---

def test_persistencia_fechar_e_reabrir(tmp_path):
    caminho = tmp_path / "pasta" / "nova" / "hdb.sqlite"
    b = BancoSQLite(caminho)
    b.registrar_ocorrencia({**linha("a", 1), "ano": "1850"})
    b.registrar_anuncios(1, "v2", [anuncio(1, "fugiu um escravo")])
    b.registrar_campos("c7", [{"anuncio_id": 1, "tipo": "fuga", "nacoes": ["Mina"]}])
    assert b._con.execute("pragma journal_mode").fetchone()[0] == "wal" and b._con.execute("pragma foreign_keys").fetchone()[0] == 1
    b.fechar()
    b = BancoSQLite(caminho)
    try:
        assert b.pagina("a", 1)["id"] == 1 and [a["texto"] for a in b.anuncios(1)] == ["fugiu um escravo"]
        assert tabela(b, "anuncio_campos").select("nacoes").execute().data == [{"nacoes": ["Mina"]}]
        assert [a["id"] for a in b.buscar_anuncios("fugiu")] == [1]  # o índice de busca também persiste
        assert b._con.execute("select versao from esquema_versao").fetchall() == [(3,)]  # esquema aplicado uma vez só
    finally:
        b.fechar()


def test_caminho_padrao_fica_em_data(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    b = BancoSQLite()
    b.fechar()
    assert (tmp_path / "data" / "hdb.sqlite").exists()


def test_uso_a_partir_de_outra_thread(banco):
    erros = []

    def trabalho(n):
        try:
            for i in range(20):
                banco.registrar_ocorrencia({**linha("a", n * 100 + i, posicao=n * 100 + i), "ano": "1850"})
                banco.cliente.table("paginas").select("id").execute()
        except Exception as e:  # noqa: BLE001
            erros.append(e)

    threads = [threading.Thread(target=trabalho, args=(n,)) for n in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert erros == [] and banco.contar_ocorrencias("a", "fugido") == 80


def test_reserva_nao_repete_pagina_nem_dentro_da_mesma_transacao(banco):
    for i in range(1, 6):
        banco.registrar_ocorrencia(linha("a", i, posicao=i))
    um, dois = banco.reservar("ana", 3), banco.reservar("bia", 3)
    assert [p["pagina_fisica"] for p in um] == [1, 2, 3] and [p["pagina_fisica"] for p in dois] == [4, 5]
    assert set(um[0]) == {"id", "bib", "pagina_fisica", "ano", "edicao", "pagina", "link"} and um[0]["ano"] == 1850


@pytest.fixture
def ambiente_limpo(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "RAIZ", tmp_path)  # sem .env
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    for v in ("HDB_BANCO", "HDB_SQLITE"):
        monkeypatch.delenv(v, raising=False)
    return tmp_path


def test_abrir_banco_padrao_e_local(ambiente_limpo):
    b = modulo_banco.abrir_banco()
    try:
        assert isinstance(b, BancoSQLite) and b.caminho == str(ambiente_limpo / "data" / "hdb.sqlite")
    finally:
        b.fechar()


@pytest.mark.parametrize("modo", ["local", "ambos", "LOCAL", " ambos "])
def test_abrir_banco_local_e_ambos_devolvem_sqlite(ambiente_limpo, monkeypatch, modo):
    monkeypatch.setenv("HDB_BANCO", modo)
    b = modulo_banco.abrir_banco()
    b.fechar()
    assert isinstance(b, BancoSQLite)


def test_abrir_banco_supabase(ambiente_limpo, monkeypatch):
    class Falso:
        pass

    monkeypatch.setattr(modulo_banco, "BancoSupabase", Falso)
    monkeypatch.setenv("HDB_BANCO", "supabase")
    assert isinstance(modulo_banco.abrir_banco(), Falso)
    monkeypatch.setenv("HDB_BANCO", "local")
    assert isinstance(modulo_banco.abrir_banco("supabase"), Falso)  # o argumento vale mais que o ambiente


def test_abrir_banco_modo_invalido(ambiente_limpo, monkeypatch):
    with pytest.raises(RuntimeError, match="nuvem.*local, supabase, ambos"):
        modulo_banco.abrir_banco("nuvem")
    monkeypatch.setenv("HDB_BANCO", "outro")
    with pytest.raises(RuntimeError, match="inválido"):
        modulo_banco.abrir_banco()


def test_abrir_banco_caminho_por_variavel_argumento_e_relativo(ambiente_limpo, monkeypatch):
    monkeypatch.setenv("HDB_SQLITE", str(ambiente_limpo / "x.sqlite"))
    b = modulo_banco.abrir_banco()
    b.fechar()
    assert b.caminho == str(ambiente_limpo / "x.sqlite") and (ambiente_limpo / "x.sqlite").exists()
    monkeypatch.setenv("HDB_SQLITE", "dados/rel.sqlite")  # relativo: a partir da raiz do projeto
    b = modulo_banco.abrir_banco()
    b.fechar()
    assert (ambiente_limpo / "dados" / "rel.sqlite").exists()
    b = modulo_banco.abrir_banco(caminho=":memory:")  # o argumento vale mais que a variável
    b.fechar()
    assert b.caminho == ":memory:"


def test_cli_opcao_banco_define_o_modo_do_comando(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(modulo_banco, "load_dotenv", lambda *a, **k: None)  # sem ler o .env do projeto
    monkeypatch.setenv("HDB_BANCO", "supabase")  # o ambiente pediria o Supabase...
    monkeypatch.setenv("HDB_SQLITE", str(tmp_path / "cli.sqlite"))
    cli.main(["--banco", "local", "status"])  # ...mas a opção manda
    saida = capsys.readouterr().out
    assert "Páginas por status: nenhuma" in saida and (tmp_path / "cli.sqlite").exists()
    with pytest.raises(SystemExit):
        cli.criar_parser().parse_args(["--banco", "nuvem", "status"])


# --- de ponta a ponta: medidas.carregar sobre o SQLite ---

def test_medidas_carregar_sobre_o_sqlite(banco, relogio):
    anos = [1825, 1840, 1860, 1880]
    periodos = ["antes de 1831", "1831–1850", "1850–1871", "1871–1888"]
    paginas = [banco.garantir_pagina({**linha("094170_02", i + 1), "ano": str(a)})["id"] for i, a in enumerate(anos)]
    por_pagina = {p: [] for p in paginas}
    for k in range(30):
        por_pagina[paginas[k % 4]].append(k)
    for p, ks in por_pagina.items():
        banco.registrar_anuncios(p, "v2" if p != paginas[3] else "v2t",
                                 [anuncio(j + 1, f"fugiu um escravo numero {k}") for j, k in enumerate(ks)])
    ids = {}  # k -> id do anúncio
    for p, ks in por_pagina.items():
        for a, k in zip(banco.anuncios(p), ks):
            ids[k] = a["id"]
    relogio.avancar(1)
    banco.registrar_campos(config.VERSAO_CAMPOS_CORPUS, [{"anuncio_id": ids[k], "tipo": "outro"} for k in range(30)])
    relogio.avancar(1)
    banco.registrar_campos(config.VERSAO_CAMPOS, [
        {"anuncio_id": ids[k], "tipo": "fuga" if k % 3 else "aluguel", "sexo": "f" if k % 2 else "m",
         "idade_min": 18 + k % 10, "idade_max": 20 + k % 10, "nacoes": ["Mina"] if k % 5 == 0 else [],
         "recompensa": k % 2 == 0} for k in range(30)])
    banco.registrar_corpus(config.VERSAO_CORPUS, [{"anuncio_id": ids[k], "texto_padrao": f"fugiu escravo {k}", "n_palavras": 3}
                                                  for k in range(30)])
    palavras = [(0, w) for w in ("fugiu", "levou", "nacao", "levar", "sera", "corrente")] \
        + [(1, w) for w in ("leite", "ama", "meses", "carinhosa", "parto")] \
        + [(2, w) for w in ("aluga", "todo", "servico", "moleque", "alugar", "precisa")]
    misturas = [{"anuncio_id": ids[k], "topico": t, "proporcao": p}
                for k in range(30) for t, p in zip((0, 1, 2), ((0.6, 0.3, 0.1), (0.2, 0.5, 0.3), (0.1, 0.1, 0.8))[k % 3])]
    banco.registrar_topicos({"versao": config.VERSAO_TOPICOS, "versao_corpus": config.VERSAO_CORPUS, "n_topicos": 3,
                             "semente": 0, "n_docs": 30, "n_vocab": 17, "perplexidade": 1.0},
                            [{"topico": t, "palavra": w, "peso": 1.0 - i / 20} for i, (t, w) in enumerate(palavras)], misturas)

    df = medidas.carregar(banco, config)

    assert len(df) == 30 and set(df["periodo"]) == set(periodos)
    assert df["id"].is_unique and sorted(df["id"]) == sorted(ids.values())
    por_id = df.set_index("id")
    for k in range(30):
        l = por_id.loc[ids[k]]
        assert l["periodo"] == periodos[k % 4] and l["ano"] == anos[k % 4] and l["bib"] == "094170_02"
        assert l["c_tipo"] == ("fuga" if k % 3 else "aluguel") and l["c_sexo"] == ("f" if k % 2 else "m")  # c7, não c6
        assert l["c_nacoes"] == (["Mina"] if k % 5 == 0 else []) and l["c_recompensa"] == (k % 2 == 0)
        assert l["texto"] == f"fugiu um escravo numero {k}"
        assert l["p_fuga"] == pytest.approx((0.6, 0.2, 0.1)[k % 3]) and l["p_ama"] == pytest.approx((0.3, 0.5, 0.1)[k % 3])
        assert l["p_servico"] == pytest.approx((0.1, 0.3, 0.8)[k % 3])
    r = medidas.calcular(df)  # o resto da análise roda sobre o que veio do SQLite
    assert set(r) == set(medidas.IDS) and r[6]["bruta"]["1850–1871"]["n"] > 0
