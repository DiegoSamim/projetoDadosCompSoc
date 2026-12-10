"""Cada página do app abre sem exceção (streamlit.testing.v1.AppTest) com o banco sintético e com o banco vazio."""
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest

from auxiliares_app import caminho_sintetico  # noqa: F401  (fixture)
from hdb import banco as modulo_banco
from hdb import medidas
from hdb.app import dados
from hdb.banco_sqlite import BancoSQLite

PASTA = Path(__file__).resolve().parents[1] / "src" / "hdb" / "app"
PRINCIPAL = str(PASTA / "principal.py")


def pagina(nome):
    return str(PASTA / "paginas" / f"{nome}.py")


@pytest.fixture(autouse=True)
def sem_dotenv(monkeypatch):
    """Os testes não leem o .env: o banco vem só das variáveis que o teste define."""
    monkeypatch.setattr(modulo_banco, "load_dotenv", lambda *a, **k: False)


@pytest.fixture
def sintetico(monkeypatch, caminho_sintetico):
    monkeypatch.setenv("HDB_BANCO", "local")
    monkeypatch.setenv("HDB_SQLITE", caminho_sintetico)
    return caminho_sintetico


@pytest.fixture
def vazio(monkeypatch, tmp_path):
    caminho = str(tmp_path / "vazio.sqlite")
    BancoSQLite(caminho).fechar()
    monkeypatch.setenv("HDB_BANCO", "local")
    monkeypatch.setenv("HDB_SQLITE", caminho)
    return caminho


def abrir(nome, timeout=30):
    at = AppTest.from_file(pagina(nome), default_timeout=timeout).run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def textos(at):
    """Todo o texto visível da página, em minúsculas."""
    partes = [e.value for grupo in (at.title, at.header, at.subheader, at.markdown, at.caption, at.info, at.warning,
                                    at.success, at.error) for e in grupo]
    return "\n".join(str(p) for p in partes).lower()


# --- entrada e navegação ---

def test_principal_mostra_o_inicio_e_a_barra_lateral(sintetico):
    at = AppTest.from_file(PRINCIPAL, default_timeout=30).run()
    assert not at.exception
    assert [t.value for t in at.title] == ["Anúncios de pessoas escravizadas na Hemeroteca Digital"]
    lateral = " ".join(str(e.value) for e in at.sidebar.caption)
    assert "local" in lateral and "sintetico.sqlite" in lateral
    assert [m.label for m in at.sidebar.metric] == ["Páginas", "Anúncios"]
    assert [m.value for m in at.sidebar.metric] == ["19", str(dados.descrever(BancoSQLite(sintetico))["anuncios"])]
    assert not at.sidebar.warning


def test_principal_com_banco_vazio_avisa(vazio):
    at = AppTest.from_file(PRINCIPAL, default_timeout=30).run()
    assert not at.exception
    assert "hdb init" in at.sidebar.warning[0].value and "hdb app --demo" in at.sidebar.warning[0].value


def test_menu_tem_as_oito_paginas_e_aceita_novas():
    import ast
    fonte = (PASTA / "principal.py").read_text(encoding="utf-8")
    nomes = [n for n in ast.literal_eval(fonte.split("PAGINAS = ")[1].split("\n)\n")[0] + "\n)") ]
    assert [n[1] for n in nomes] == ["Início", "Painel", "Laboratório", "Explorador", "Tópicos", "Achados", "Conferência", "Captura"]
    assert all((PASTA / "paginas" / n[0]).exists() for n in nomes)


def test_banco_inacessivel_mostra_erro(monkeypatch):
    monkeypatch.setenv("HDB_BANCO", "supabase")
    monkeypatch.delenv("HDB_SQLITE", raising=False)
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SECRET_KEY", raising=False)
    monkeypatch.setattr(modulo_banco, "abrir_banco", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("sem credenciais")))
    at = AppTest.from_file(PRINCIPAL, default_timeout=30).run()
    assert at.error and "sem credenciais" in at.error[0].value


# --- Início ---

def test_inicio_tem_selos_e_limites(sintetico):
    at = abrir("inicio")
    t = textos(at)
    for selo in ("sustentada", "parcial", "frágil", "não sustentada", "descritivo"):
        assert f"-badge[{selo}]" in t
    assert "amostra por busca" in t and "1888 sem páginas" in t and "ocr" in t


# --- Painel ---

def test_painel(sintetico):
    at = abrir("painel")
    metricas = {m.label: m.value for m in at.metric}
    assert metricas["Páginas lidas"] == "16" and metricas["Na fila"] == "2" and metricas["Com erro"] == "1"
    assert int(metricas["Fugas"]) > 0 and int(metricas["Anúncios de pessoas"]) > int(metricas["Fugas"])
    t = textos(at)
    assert "anos sem nenhuma página lida (1821–1888): 60 de 68" in t
    assert "erros recentes de captura" in t
    assert len(at.dataframe) >= 4  # tipos, cobertura, versões, erros


def test_painel_com_banco_vazio(vazio):
    at = abrir("painel")
    assert "banco está vazio" in at.info[0].value and not at.metric


# --- Laboratório ---

def test_laboratorio_sem_banco_e_sem_texto():
    at = abrir("laboratorio")  # nenhuma variável de banco: o Laboratório não precisa dele
    assert [b.label for b in at.button] == [e[0] for e in dados.EXEMPLOS] + ["Analisar"]
    assert not at.metric  # nada é analisado antes de pedir


def test_laboratorio_exemplo_a_fuga_sem_recompensa_reconhecida(vazio):
    at = abrir("laboratorio")
    at.button(key="exemplo_0").click().run()
    assert not at.exception
    assert at.text_area[0].value.startswith("PRETO FUGIDO. Evadio-se")
    assert at.metric[0].label == "Tipo" and at.metric[0].value == "fuga"
    campos = {l["Campo"]: l for l in at.dataframe[0].value.to_dict("records")}
    assert campos["Recompensa"]["Valor"] == "não reconhecido" and campos["Idade"]["Valor"] == "40 anos"
    assert "o código não a reconhece" in at.warning[0].value  # a nota do exemplo mostra a falha, sem esconder
    destaque = " ".join(str(m.value) for m in at.markdown)
    assert "<mark>40 annos</mark>" in destaque
    assert any("ferida" in str(m.value) for m in at.markdown)
    assert "entra no corpus" in at.success[0].value.lower()


@pytest.mark.parametrize("i,tipo", [(1, "aluguel"), (2, "ama_de_leite"), (3, "fuga"), (4, "fuga")])
def test_laboratorio_outros_exemplos(i, tipo):
    at = abrir("laboratorio")
    at.button(key=f"exemplo_{i}").click().run()
    assert not at.exception and at.metric[0].value == tipo


def test_laboratorio_texto_proprio_e_motivo_de_ficar_fora():
    at = abrir("laboratorio")
    at.text_area[0].set_value("ALUGA-SE uma casa com quintal na rua do Ouvidor n. 5, para família pequena e sossegada.").run()
    at.button[-1].click().run()  # Analisar
    assert not at.exception and at.metric[0].value == "outro"
    assert "fica fora" in at.warning[0].value.lower()


def test_laboratorio_texto_vazio_nao_quebra():
    at = abrir("laboratorio")
    at.button[-1].click().run()
    assert not at.exception and "digite ou cole" in at.info[0].value.lower() and not at.metric


# --- Explorador ---

def test_explorador_sem_consulta_mostra_instrucoes(sintetico):
    at = abrir("explorador")
    assert "digite uma palavra" in at.info[0].value.lower() and not at.exception
    assert [s.label for s in at.selectbox] == ["Período", "Tipo", "Versão da segmentação"]


def test_explorador_busca_com_filtros_e_paginacao(sintetico):
    at = abrir("explorador")
    at.text_input[0].set_value("preto").run()
    assert not at.exception
    assert "anúncios encontrados" in at.markdown[0].value or any("anúncios encontrados" in str(e.value) for e in at.markdown)
    assert len(at.expander) == 20  # 20 por página
    assert any("<mark>" in str(m.value) for m in at.markdown)
    assert at.number_input and at.number_input[0].max > 1
    at.number_input[0].set_value(2).run()
    assert not at.exception and len(at.expander) >= 1
    at.selectbox(key="exp_tipo").select("ama_de_leite").run()
    assert not at.exception
    at.text_input[0].set_value("palavrainexistente").run()
    assert at.warning[0].value == "Nenhum anúncio encontrado."


def test_explorador_mostra_original_padronizado_e_campos(sintetico):
    at = abrir("explorador")
    at.text_input[0].set_value("gratificado").run()
    assert not at.exception
    assert any("Original" in str(m.value) for m in at.expander[0].markdown)
    assert any("Padronizado" in str(m.value) for m in at.expander[0].markdown)
    assert at.expander[0].json


def test_explorador_com_banco_vazio(vazio):
    at = abrir("explorador")
    assert "banco está vazio" in at.info[0].value


def test_explorador_com_outro_backend(monkeypatch, sintetico):
    class Outro:
        caminho = None
    monkeypatch.setattr(modulo_banco, "abrir_banco", lambda *a, **k: Outro())
    monkeypatch.setenv("HDB_SQLITE", sintetico + ".outro")  # outra chave no cache do banco aberto
    at = AppTest.from_file(pagina("explorador"), default_timeout=30).run()
    assert not at.exception and "exige o banco local" in at.info[0].value and "--banco local" in at.info[0].value


# --- Tópicos ---

def test_topicos(sintetico):
    at = abrir("topicos")
    assert "não leia a variação como mudança histórica" in at.warning[0].value
    assert at.selectbox[0].options == ["t5"]
    tabela = at.dataframe[0].value
    assert len(tabela) == 6 and "Ama de leite" in set(tabela.iloc[:, 1])
    assert any("sugestão; o grupo confirma" in c for c in tabela.columns)
    assert len(at.dataframe[1].value) == 6  # peso por período
    assert len(at.get("vega_lite_chart")) == 1
    assert len(at.expander) == 0
    assert any("% do tópico" in str(c.value) for c in at.caption)  # anúncios típicos
    at.selectbox[1].select(2).run()  # trocar o tópico dos anúncios típicos
    assert not at.exception


def test_topicos_consenso(sintetico, monkeypatch, tmp_path):
    import json
    monkeypatch.setattr(dados, "CONSENSO_JSON", tmp_path / "nao_existe.json")
    assert "scripts/consenso_topicos.py" in "\n".join(i.value for i in abrir("topicos").info)
    arq = tmp_path / "consenso.json"
    arq.write_text(json.dumps({"min_estavel": 0.7, "n_sementes": 30, "n_anuncios": 100, "temas": [
        {"nome": "Ama de leite", "palavras": ["leite"], "estabilidade": 0.9, "instavel": False}]}), encoding="utf-8")
    monkeypatch.setattr(dados, "CONSENSO_JSON", arq)
    at = abrir("topicos")
    assert at.dataframe[-1].value["Situação"].tolist() == ["estável"]


def test_topicos_sem_modelo(vazio):
    at = abrir("topicos")
    assert "ainda não tem modelo de tópicos" in at.info[0].value


# --- Achados ---

def test_achados_calcula_ao_clicar(sintetico, monkeypatch):
    monkeypatch.setattr(medidas, "REPETICOES", 60)
    at = abrir("achados")
    assert at.button(key="ach_calcular") and not at.dataframe  # nada é calculado antes do clique
    assert "como ler os selos" in [e.label.lower() for e in at.expander]
    at.button(key="ach_calcular").click().run(timeout=120)
    assert not at.exception, [e.value for e in at.exception]
    assert "Calculado sobre" in at.success[0].value
    quadro = at.dataframe[0].value
    assert list(quadro["#"]) == list(range(1, 10)) and "Ano da mudança" not in quadro.columns
    assert set(quadro["Selo"]) <= {"sustentada", "parcial", "frágil", "não sustentada", "descritivo"}
    assert quadro.loc[5, "Selo"] in {"descritivo", "parcial", "não sustentada", "frágil"}
    assert len(at.get("vega_lite_chart")) == 5  # afirmações 1 a 5


def test_achados_com_ano_da_mudanca(sintetico, monkeypatch):
    from hdb import pontos_mudanca
    monkeypatch.setattr(medidas, "REPETICOES", 40)
    original = pontos_mudanca.calcular_pontos
    monkeypatch.setattr(pontos_mudanca, "calcular_pontos", lambda df, rep=30: original(df, rep=30))
    at = abrir("achados")
    at.checkbox(key="ach_pontos").check()
    at.button(key="ach_calcular").click().run(timeout=120)
    assert not at.exception and "Ano da mudança" in at.dataframe[0].value.columns


def test_achados_com_banco_vazio(vazio):
    at = abrir("achados")
    assert "banco está vazio" in at.info[0].value


def test_achados_banco_sem_corpus(monkeypatch, tmp_path):
    caminho = str(tmp_path / "sem_corpus.sqlite")
    b = BancoSQLite(caminho)
    b.garantir_pagina({"bib": "x", "acervo": "X", "pagina_fisica": "1", "ano": "1850"})  # tem página, mas nada de corpus
    b.fechar()
    monkeypatch.setenv("HDB_BANCO", "local")
    monkeypatch.setenv("HDB_SQLITE", caminho)
    at = abrir("achados")
    at.button(key="ach_calcular").click().run()
    assert not at.exception and "hdb corpus" in at.warning[0].value
