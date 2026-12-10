"""Conferência: tabela `conferencias` nos três backends, montagem do gold, métricas, concordância e a página."""
import shutil
from pathlib import Path

import pytest

from auxiliares_app import caminho_sintetico  # noqa: F401  (fixture)
from hdb import banco as modulo_banco
from hdb import campos, config, validacao
from hdb.app import dados
from hdb.banco import BancoMemoria, BancoSupabase
from hdb.banco_sqlite import BancoSQLite
from test_banco import Relogio, anuncio, fabrica, linha, relogio  # noqa: F401  (fixtures)
from test_sync import BancoFalso

ANOS = (1825, 1840, 1860, 1880)
PERIODOS = ("antes de 1831", "1831–1850", "1850–1871", "1871–1888")
CHAVES = {"id", "texto", "periodo", "tipo", "link", "bib", "pagina_fisica"}


def popular(banco, por_periodo=5):
    """4 períodos x `por_periodo` anúncios (tipos alternados fuga/aluguel), todos no corpus menos o último."""
    ids = []
    for k, ano in enumerate(ANOS, start=1):
        banco.registrar_ocorrencia({**linha("a", k, posicao=k), "ano": str(ano)})
        pid = banco.pagina("a", k)["id"]
        banco.registrar_anuncios(pid, "v2", [anuncio(i + 1, f"fugiu um escravo {ano} n. {i}") for i in range(por_periodo)])
        ids += [a["id"] for a in banco.anuncios(pid)]
    banco.registrar_campos("c7", [{"anuncio_id": i, "tipo": "fuga" if n % 2 else "aluguel", "sexo": "m",
                                   "nacoes": ["Mina"], "recompensa": True} for n, i in enumerate(ids)])
    banco.registrar_corpus(config.VERSAO_CORPUS, [{"anuncio_id": i, "texto_padrao": "x", "n_palavras": 1} for i in ids[:-1]])
    return ids


@pytest.fixture
def banco(fabrica):
    b = fabrica()
    b.ids = popular(b)
    return b


# --- contrato nos dois backends ---

def test_registrar_conferencia_faz_upsert_e_decodifica_o_valor(banco):
    a = banco.ids[0]
    valores = {"recompensa": True, "sexo": "f", "nacoes": ["Mina", "Congo"], "idade": [20, 29], "idade_unica": 18,
               "tipo_correto": "fuga", "marcas": None}
    for campo, valor in valores.items():
        banco.registrar_conferencia(a, campo, valor, "ana")
    banco.registrar_conferencia(a, "sexo", "m", "ana")  # upsert: a mesma chave (anúncio, campo, quem)
    banco.registrar_conferencia(a, "sexo", "f", "rui")
    confs = banco.conferencias()
    assert len(confs) == len(valores) + 1
    por = {(c["campo"], c["quem"]): c["valor"] for c in confs}
    assert por[("sexo", "ana")] == "m" and por[("sexo", "rui")] == "f"
    assert por[("nacoes", "ana")] == ["Mina", "Congo"] and por[("idade", "ana")] == [20, 29]
    assert por[("idade_unica", "ana")] == 18 and por[("recompensa", "ana")] is True and por[("marcas", "ana")] is None
    assert all(set(c) == {"id", "anuncio_id", "campo", "valor", "quem", "criado_em"} for c in confs)
    assert {c["quem"] for c in banco.conferencias("rui")} == {"rui"} and len(banco.conferencias("rui")) == 1
    assert banco.conferencias("ninguem") == []


def test_anuncios_para_conferir_nao_repete_o_que_a_pessoa_ja_conferiu(banco):
    antes = banco.anuncios_para_conferir("ana", 100)
    assert len(antes) == len(banco.ids) - 1  # o último não está no corpus
    feito = antes[0]["id"]
    banco.registrar_conferencia(feito, "nao_e_anuncio", True, "ana")
    assert feito not in {a["id"] for a in banco.anuncios_para_conferir("ana", 100)}
    assert feito in {a["id"] for a in banco.anuncios_para_conferir("rui", 100)}  # outra pessoa ainda vê
    assert feito not in {a["id"] for a in banco.anuncios_para_conferir("rui", 100, ignorar_conferidos_por_alguem=True)}


def test_anuncios_para_conferir_so_entrega_o_corpus_sem_campos_extraidos(banco):
    achados = banco.anuncios_para_conferir("ana", 100)
    assert banco.ids[-1] not in {a["id"] for a in achados}
    for a in achados:
        assert set(a) == CHAVES and a["periodo"] in PERIODOS and a["tipo"] in ("fuga", "aluguel")
        assert a["texto"].startswith("fugiu um escravo") and a["link"].startswith("https://x/a/")


def test_anuncios_para_conferir_faz_rodizio_entre_periodos(banco):
    achados = banco.anuncios_para_conferir("ana", 100)
    assert [a["periodo"] for a in achados[:4]] and set(a["periodo"] for a in achados[:4]) == set(PERIODOS)
    assert set(a["periodo"] for a in achados[4:8]) == set(PERIODOS)
    assert len(banco.anuncios_para_conferir("ana", 6)) == 6 and banco.anuncios_para_conferir("ana", 0) == []


def test_anuncios_para_conferir_semente_estavel_e_filtros(banco):
    ordem = lambda **k: [a["id"] for a in banco.anuncios_para_conferir("ana", 100, **k)]
    assert ordem(semente=7) == ordem(semente=7)
    assert any(ordem(semente=s) != ordem(semente=7) for s in range(8, 14))  # a semente muda a ordem
    assert sorted(ordem(semente=1)) == sorted(ordem(semente=2))
    do_periodo = banco.anuncios_para_conferir("ana", 100, periodo="1850–1871")
    assert do_periodo and {a["periodo"] for a in do_periodo} == {"1850–1871"}
    do_tipo = banco.anuncios_para_conferir("ana", 100, tipo="fuga")
    assert do_tipo and {a["tipo"] for a in do_tipo} == {"fuga"}


def test_sqlite_de_versao_2_ganha_conferencias_sem_perder_dados(tmp_path):
    caminho = tmp_path / "velho.sqlite"
    b = BancoSQLite(caminho)
    ids = popular(b)
    b._con.execute("drop table conferencias")
    b._con.execute("update esquema_versao set versao = 2")
    b.fechar()
    for _ in range(2):  # reabrir de novo não muda nada (idempotente)
        b = BancoSQLite(caminho)
        try:
            assert b._con.execute("select versao from esquema_versao").fetchall() == [(3,)]
            assert len(b.ids_do_corpus(config.VERSAO_CORPUS)) == len(ids) - 1
            b.registrar_conferencia(ids[0], "sexo", "f", "ana")
            assert len(b.conferencias()) == 1
        finally:
            b.fechar()


def test_sqlite_valor_de_anuncio_campos_continua_texto(banco_sqlite_com_campos):
    """`valor` é JSON em `conferencias` e texto em `anuncio_campos`; um não pode contaminar o outro."""
    b = banco_sqlite_com_campos
    b.registrar_campos("c7", [{"anuncio_id": b.ids[0], "tipo": "venda", "valor": "100$000"}])
    b.registrar_conferencia(b.ids[0], "idade", [20, 29], "ana")
    assert b.cliente.table("anuncio_campos").select("valor").eq("anuncio_id", b.ids[0]).eq("versao", "c7").execute().data \
        == [{"valor": "100$000"}]
    assert b.cliente.table("conferencias").select("valor").execute().data == [{"valor": [20, 29]}]


@pytest.fixture
def banco_sqlite_com_campos():
    b = BancoSQLite(":memory:")
    b.ids = popular(b)
    yield b
    b.fechar()


# --- BancoSupabase com um cliente falso ---

def test_supabase_registrar_listar_e_fila_com_cliente_falso():
    falso = BancoFalso()
    b = object.__new__(BancoSupabase)
    b.cliente, b._espera = falso.cliente, (0, 0)
    tabelas = falso.cliente.tabelas
    tabelas["anuncio_corpus"] = [{"anuncio_id": i, "versao": config.VERSAO_CORPUS} for i in (1, 2, 3)]
    tabelas["anuncios_completos"] = [
        {"id": 1, "texto": "um", "periodo_legal": "antes de 1831", "c_tipo": "fuga", "link": "l1", "bib": "a",
         "pagina_fisica": 1, "c_criado_em": "2026-01-01"},
        {"id": 1, "texto": "um", "periodo_legal": "antes de 1831", "c_tipo": "venda", "link": "l1", "bib": "a",
         "pagina_fisica": 1, "c_criado_em": "2026-02-01"},  # campos mais novos: valem
        {"id": 2, "texto": "dois", "periodo_legal": "1850–1871 (Eusébio → Ventre Livre)", "c_tipo": "fuga", "link": "l2",
         "bib": "a", "pagina_fisica": 2, "c_criado_em": "2026-01-01"},
        {"id": 3, "texto": "três", "periodo_legal": "1850–1871 (Eusébio → Ventre Livre)", "c_tipo": "aluguel", "link": "l3",
         "bib": "a", "pagina_fisica": 3, "c_criado_em": "2026-01-01"}]
    b.registrar_conferencia(3, "sexo", "f", "ana")
    b.registrar_conferencia(3, "sexo", "m", "ana")  # upsert
    chamada = falso.cliente.chamadas[-1]
    assert chamada[0] == "conferencias" and chamada[2] == "anuncio_id,campo,quem"
    assert chamada[1][0]["valor"] == "m" and chamada[1][0]["quem"] == "ana"
    assert [(c["anuncio_id"], c["valor"]) for c in b.conferencias("ana")] == [(3, "m")]
    assert b.conferencias("rui") == []
    fila = b.anuncios_para_conferir("ana", 10)
    assert {a["id"] for a in fila} == {1, 2} and {a["id"]: a["tipo"] for a in fila}[1] == "venda"
    assert {a["id"] for a in b.anuncios_para_conferir("rui", 10, periodo="1850–1871")} == {2, 3}
    assert {a["id"] for a in b.anuncios_para_conferir("rui", 10, ignorar_conferidos_por_alguem=True)} == {1, 2}


# --- gold e métricas ---

def info_sintetica():
    return {1: {"texto": "Fugio hoje um escravo de nação Mina, de 20 annos, dão alviçaras ao que o trouxer.",
                "periodo": "antes de 1831", "tipo": "fuga", "link": None},
            2: {"texto": "Fugio uma escrava de nação Congo, dão gratificação.", "periodo": "1831–1850", "tipo": "fuga",
                "link": None},
            3: {"texto": "Aluga-se uma preta que lava e engomma.", "periodo": "1850–1871", "tipo": "aluguel", "link": None},
            4: {"texto": "Aluga-se uma casa.", "periodo": "1850–1871", "tipo": "outro", "link": None},
            5: {"texto": "lixo ilegível", "periodo": "1871–1888", "tipo": "fuga", "link": None}}


def conf(i, anuncio_id, campo, valor, quem="ana", criado="2026-01-01 10:00:00"):
    return {"id": i, "anuncio_id": anuncio_id, "campo": campo, "valor": valor, "quem": quem, "criado_em": criado}


CONFS = [
    conf(1, 1, "tipo_correto", "fuga"), conf(2, 1, "recompensa", True), conf(3, 1, "nacoes", ["Mina"]),
    conf(4, 1, "idade", 20), conf(5, 1, "marcas", False), conf(6, 1, "sexo", "m"),
    conf(7, 2, "tipo_correto", "fuga"), conf(8, 2, "recompensa", True), conf(9, 2, "nacoes", ["Congo"]),
    conf(10, 2, "idade", None), conf(11, 2, "marcas", False), conf(12, 2, "sexo", "f"),
    conf(13, 3, "tipo_correto", "aluguel"), conf(14, 3, "sexo", "f"),
    conf(15, 4, "tipo_correto", "outro"), conf(16, 4, "sexo", "nao_diz"),
    conf(17, 5, "nao_e_anuncio", True),
    conf(18, 99, "sexo", "m"),  # anúncio desconhecido: ignorado
]


def test_montar_gold_no_formato_do_gold_e_sem_lixo():
    gold = dados.montar_gold(info_sintetica(), CONFS)
    assert [g["id"] for g in gold] == [1, 2, 3, 4]  # 5 é lixo e 99 não tem info
    assert set(gold[0]) == {"id", "periodo", "tipo", "texto", "rotulos"}
    assert gold[0]["rotulos"] == {"recompensa": True, "nacoes": ["Mina"], "idade": 20, "marcas": False, "sexo": "m"}
    assert gold[2]["rotulos"] == {"sexo": "f"} and gold[2]["tipo"] == "aluguel"


def test_montar_gold_usa_o_tipo_corrigido_e_o_rotulo_mais_antigo():
    confs = [conf(1, 3, "tipo_correto", "fuga"), conf(2, 3, "recompensa", True), conf(3, 3, "sexo", "f"),
             conf(4, 3, "sexo", "m", quem="rui", criado="2026-01-01 09:00:00")]  # rui rotulou antes
    gold = dados.montar_gold(info_sintetica(), confs)
    assert gold[0]["tipo"] == "fuga" and gold[0]["rotulos"] == {"recompensa": True, "sexo": "m"}
    assert dados.montar_gold(info_sintetica(), confs, quem="ana")[0]["rotulos"]["sexo"] == "f"
    assert dados.montar_gold(info_sintetica(), confs, quem="outra") == []


def test_metricas_por_campo_batem_com_validacao_comparar():
    gold = dados.montar_gold(info_sintetica(), CONFS)
    tabela = dados.tabela_metricas(gold)
    esperado = validacao.comparar(gold)
    assert len(tabela) > 0
    for r in tabela.itertuples():
        m = validacao.metricas(esperado[r.campo][r.periodo])
        assert r.n == m["n"]
        assert (r.precisao, r.prec_baixo, r.prec_alto) == pytest.approx(m["precisao"], nan_ok=True)
        if not r.campo.endswith("_acerto"):
            assert (r.cobertura, r.cob_baixo, r.cob_alto) == pytest.approx(m["cobertura"], nan_ok=True)
    total = tabela[(tabela.campo == "recompensa") & (tabela.periodo == validacao.TOTAL)].iloc[0]
    assert total.n == 2 and total.precisao == 1.0  # os dois textos de fuga têm recompensa e o código acha
    assert 0 < total.prec_baixo < 1  # Wilson: intervalo com n pequeno
    assert tabela[tabela.campo == "sexo_acerto"].cobertura.isna().all()
    assert dados.tabela_metricas([]).empty


def test_formatar_intervalo():
    assert dados.formatar_intervalo(0.5, 0.25, 0.75) == "50% (25%–75%)"
    assert dados.formatar_intervalo(float("nan"), float("nan"), float("nan")) == "–"


def test_concordancia_entre_dois_conferentes():
    confs = [conf(1, 1, "sexo", "m"), conf(2, 1, "sexo", "m", quem="rui"),
             conf(3, 1, "idade", 20), conf(4, 1, "idade", [20, 20], quem="rui"),  # mesma idade, outra forma
             conf(5, 1, "nacoes", ["Mina"]), conf(6, 1, "nacoes", ["Congo"], quem="rui"),
             conf(7, 2, "sexo", "f"), conf(8, 2, "sexo", "m", quem="rui"),
             conf(9, 3, "sexo", "f")]  # só ana: não conta
    por = {l["campo"]: l for l in dados.concordancia(confs)}
    assert por["sexo"] == {"campo": "sexo", "pares": 2, "concordam": 1, "pct": 0.5}
    assert por["idade"]["pct"] == 1.0 and por["nacoes"]["pct"] == 0.0
    assert dados.concordancia([conf(1, 1, "sexo", "m")]) == []


def test_ler_idade_e_nacoes_e_rotulos_do_formulario():
    assert dados.ler_idade("") is None and dados.ler_idade("20") == 20
    assert dados.ler_idade("20-29") == [20, 29] and dados.ler_idade("20 a 29") == [20, 29] and dados.ler_idade("20–29") == [20, 29]
    for ruim in ("vinte", "30-20", "20-"):
        with pytest.raises(ValueError):
            dados.ler_idade(ruim)
    assert dados.ler_nacoes("Mina, Congo; ") == ["Mina", "Congo"] and dados.ler_nacoes("") == []
    assert dados.rotulos_do_formulario("fuga", True, "Mina", "20-29", False, "f") == {
        "recompensa": True, "nacoes": ["Mina"], "idade": [20, 29], "marcas": False, "sexo": "f"}
    assert dados.rotulos_do_formulario("aluguel", True, "Mina", "20", True, "m") == {"sexo": "m"}


def test_comparar_com_o_codigo_mostra_rotulo_e_codigo():
    info = info_sintetica()[1]
    linhas = {l["campo"]: l for l in dados.comparar_com_o_codigo(
        info["texto"], "fuga", {"recompensa": True, "nacoes": ["Mina"], "idade": 20, "marcas": False, "sexo": "m"})}
    assert set(linhas) == set(dados.CAMPOS_FUGA)
    assert linhas["recompensa"]["codigo"] is True and linhas["recompensa"]["confere"]
    assert linhas["idade"]["confere"] and linhas["nacoes"]["confere"]


def test_progresso_conta_por_periodo_e_tipo(caminho_sintetico, tmp_path):
    copia = tmp_path / "p.sqlite"
    shutil.copy(caminho_sintetico, copia)
    b = BancoSQLite(copia)
    try:
        fila = b.anuncios_para_conferir("ana", 8)
        for a in fila[:6]:
            dados.gravar_rotulos(b, a["id"], "ana", a["tipo"], dados.rotulos_do_formulario(a["tipo"]))
        dados.marcar_nao_anuncio(b, fila[6]["id"], "ana")
        p = dados.progresso(b, "ana")
        assert p["total"] == 6 and p["lixo"] == 1 and sum(p["por_periodo"].values()) == 6
        assert sum(p["por_tipo"].values()) == 6
        assert dados.progresso(b, "outra")["total"] == 0
    finally:
        b.fechar()


# --- a página ---

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

PAGINA = str(Path(__file__).resolve().parents[1] / "src" / "hdb" / "app" / "paginas" / "conferencia.py")


@pytest.fixture(autouse=True)
def sem_dotenv(monkeypatch):
    monkeypatch.setattr(modulo_banco, "load_dotenv", lambda *a, **k: False)


@pytest.fixture
def copia(monkeypatch, tmp_path, caminho_sintetico):
    """Cópia gravável do banco sintético (a página grava na tabela conferencias)."""
    destino = tmp_path / "conf.sqlite"
    shutil.copy(caminho_sintetico, destino)
    monkeypatch.setenv("HDB_BANCO", "local")
    monkeypatch.setenv("HDB_SQLITE", str(destino))
    return destino


def abrir(nome="ana"):
    at = AppTest.from_file(PAGINA, default_timeout=30)
    if nome:
        at.session_state["conferente"] = nome
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def botao(at, rotulo):
    return next(b for b in at.button if b.label == rotulo)


def meus_rotulos(caminho, quem="ana"):
    b = BancoSQLite(caminho)
    try:
        return b.conferencias(quem)
    finally:
        b.fechar()


def texto_da_pagina(at):
    partes = [e.value for g in (at.title, at.header, at.subheader, at.markdown, at.caption, at.info, at.warning,
                                at.success, at.error, at.text) for e in g]
    return "\n".join(str(p) for p in partes)


def test_pagina_sem_nome_so_mostra_instrucoes(copia):
    at = abrir(nome=None)
    assert "Digite seu nome" in texto_da_pagina(at) and "às cegas" in texto_da_pagina(at)
    assert not at.button and not at.tabs


def test_pagina_com_nome_mostra_o_texto_original_sem_os_campos_do_codigo(copia):
    at = abrir()
    assert [t.label for t in at.tabs] == ["Conferir", "Progresso", "Resultado"]
    atual = at.text[0].value
    assert atual and "nº" in "".join(c.value for c in at.caption)
    # os campos que o código extrai não aparecem, e o formulário começa neutro
    assert not at.json and not at.expander and not any("código" in d.value.columns for d in at.dataframe)
    for w in at.checkbox:
        if w.label.startswith(("Oferece", "Cita")):
            assert w.value is False
    for w in at.text_input:
        if w.label.startswith(("Nações", "Idade")):
            assert w.value == ""
    assert at.radio[0].value == "nao_diz"
    visivel = texto_da_pagina(at)
    for chave in ("idade_min", "nacoes", "evidencias", "c_sexo", "c_recompensa"):
        assert chave not in visivel
    # o tipo é o único dado do código na tela (serve para escolher o formulário)
    assert next(s for s in at.selectbox if s.label.startswith("Tipo do anúncio")).value == campos.extrair_anuncio(
        {"texto": atual})["tipo"]


def test_salvar_grava_so_na_tabela_conferencias_e_abre_o_expansor(copia):
    at = abrir()
    primeiro = at.text[0].value
    tipo = next(s for s in at.selectbox if s.label.startswith("Tipo do anúncio")).value
    if tipo == "fuga":
        next(w for w in at.checkbox if w.label.startswith("Oferece")).set_value(True)
        next(w for w in at.text_input if w.label.startswith("Nações")).set_value("Mina, Congo")
        next(w for w in at.text_input if w.label.startswith("Idade")).set_value("20-29")
    at.radio[0].set_value("f")
    botao(at, "Salvar e próximo").click().run()
    assert not at.exception
    rotulos = {r["campo"]: r["valor"] for r in meus_rotulos(copia)}
    assert rotulos["tipo_correto"] == tipo and rotulos["sexo"] == "f"
    if tipo == "fuga":
        assert rotulos["recompensa"] is True and rotulos["nacoes"] == ["Mina", "Congo"] and rotulos["idade"] == [20, 29]
    assert at.text[0].value != primeiro  # o próximo anúncio
    assert any("o que o código achou" in e.label for e in at.expander)
    banco = BancoSQLite(copia)
    try:  # nada além de `conferencias` mudou
        assert banco._con.execute("select count(*) from anuncios").fetchone()[0] > 100
        assert {r["quem"] for r in banco.conferencias()} == {"ana"}
    finally:
        banco.fechar()


def test_idade_invalida_nao_salva(copia):
    at = abrir()
    if next(s for s in at.selectbox if s.label.startswith("Tipo do anúncio")).value != "fuga":
        next(s for s in at.selectbox if s.label.startswith("Tipo do anúncio")).set_value("fuga").run()
    next(w for w in at.text_input if w.label.startswith("Idade")).set_value("vinte")
    botao(at, "Salvar e próximo").click().run()
    assert any("não entendi a idade" in e.value for e in at.error) and meus_rotulos(copia) == []


def test_pular_nao_grava_e_mostra_outro_anuncio(copia):
    at = abrir()
    primeiro = at.text[0].value
    botao(at, "Pular").click().run()
    assert not at.exception and at.text[0].value != primeiro and meus_rotulos(copia) == []


def test_nao_e_anuncio_grava_o_lixo_e_tira_da_fila(copia):
    at = abrir()
    primeiro = at.text[0].value
    botao(at, "Isto não é anúncio de pessoa").click().run()
    assert [(r["campo"], r["valor"]) for r in meus_rotulos(copia)] == [("nao_e_anuncio", True)]
    assert at.text[0].value != primeiro
    assert not any(e.label.startswith("Ver o que o código achou") for e in at.expander)


def test_resultado_so_aparece_com_20_anuncios_rotulados_por_quem(copia):
    b = BancoSQLite(copia)
    try:
        fila = b.anuncios_para_conferir("ana", 25)
        for a in fila[:19]:
            dados.gravar_rotulos(b, a["id"], "ana", a["tipo"], dados.rotulos_do_formulario(a["tipo"], True, "Mina", "20", False, "m"))
    finally:
        b.fechar()
    at = abrir()
    assert any("Faltam 1" in e.value for e in at.info) and not any("precisão" in d.value.columns for d in at.dataframe)
    b = BancoSQLite(copia)
    try:
        a = fila[19]
        dados.gravar_rotulos(b, a["id"], "ana", a["tipo"], dados.rotulos_do_formulario(a["tipo"], True, "Mina", "20", False, "m"))
        for a in fila[20:24]:  # outra pessoa também rotula (e discorda do sexo em alguns)
            dados.gravar_rotulos(b, a["id"], "rui", a["tipo"], dados.rotulos_do_formulario(a["tipo"], False, "", "", False, "f"))
        for a in fila[:3]:
            dados.gravar_rotulos(b, a["id"], "rui", a["tipo"], dados.rotulos_do_formulario(a["tipo"], True, "Mina", "20", False, "f"))
    finally:
        b.fechar()
    at = abrir()
    assert any("rótulos do grupo" in e.value and "confiável" in e.value for e in at.warning)
    tabelas = [d.value for d in at.dataframe if "campo" in d.value.columns]
    campos_vistos = {l for t in tabelas for l in t["campo"]}
    assert "recompensa" in campos_vistos and "sexo (tem ou não)" in campos_vistos
    assert any("precisão" in t.columns and "cobertura" in t.columns for t in tabelas)
    assert any("concordância" in t.columns for t in tabelas)  # ana e rui rotularam os mesmos 3
    assert not [b for b in at.button if "xport" in b.label] and not at.get("download_button")
    next(r for r in at.radio if r.label.startswith("Rótulos comparados")).set_value("Só os meus").run()
    assert not at.exception


def test_pagina_com_banco_vazio_nao_quebra(monkeypatch, tmp_path):
    caminho = tmp_path / "vazio.sqlite"
    BancoSQLite(caminho).fechar()
    monkeypatch.setenv("HDB_BANCO", "local")
    monkeypatch.setenv("HDB_SQLITE", str(caminho))
    at = abrir()
    assert any("Não há mais anúncios" in e.value for e in at.success) and "Faltam 20" in "".join(e.value for e in at.info)
