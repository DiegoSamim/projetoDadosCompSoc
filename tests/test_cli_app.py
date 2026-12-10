"""O comando `hdb app` (o servidor nunca é aberto: subprocess é trocado por um falso)."""
import importlib.util
import subprocess
import sys

import pytest

from hdb import cli, config


class Chamadas(list):
    codigo = 0  # código de saída do falso `subprocess.run`


@pytest.fixture
def chamadas(monkeypatch):
    registro = Chamadas()

    def falso(comando, env=None, **_):
        registro.append((comando, env))
        return subprocess.CompletedProcess(comando, registro.codigo)

    monkeypatch.setenv("HDB_BANCO", "local")  # `main` grava HDB_BANCO no ambiente; assim o teste o restaura
    monkeypatch.delenv("HDB_BANCO")
    monkeypatch.setattr(cli.subprocess, "run", falso)
    monkeypatch.setattr(cli, "abrir_banco", lambda *a, **k: pytest.fail("o comando não deve abrir o banco"))
    return registro


def test_hdb_app_roda_o_streamlit_como_subprocesso(chamadas):
    cli.main(["app"])
    [(comando, env)] = chamadas
    assert comando[:4] == [sys.executable, "-m", "streamlit", "run"] and comando[4].endswith("hdb/app/principal.py")
    assert comando[comando.index("--server.port") + 1] == "8501"
    assert comando[comando.index("--browser.gatherUsageStats") + 1] == "false"
    assert "HDB_BANCO" not in env


def test_porta_e_banco(chamadas):
    cli.main(["app", "--porta", "9001", "--banco", "local"])
    comando, env = chamadas[0]
    assert comando[comando.index("--server.port") + 1] == "9001" and env["HDB_BANCO"] == "local"


def test_banco_global_antes_do_comando(chamadas):
    cli.main(["--banco", "ambos", "app"])
    assert chamadas[0][1]["HDB_BANCO"] == "ambos"


def test_a_opcao_do_comando_vale_mais_que_a_global(chamadas):
    cli.main(["--banco", "ambos", "app", "--banco", "local"])
    assert chamadas[0][1]["HDB_BANCO"] == "local"


def test_demo_aponta_para_o_arquivo_de_demonstracao(chamadas, monkeypatch, tmp_path):
    demo = tmp_path / "demo" / "hdb_demo.sqlite"
    demo.parent.mkdir()
    demo.touch()
    monkeypatch.setattr(cli, "caminho_demo", lambda: demo)
    cli.main(["app", "--demo"])
    env = chamadas[0][1]
    assert env["HDB_SQLITE"] == str(demo) and env["HDB_BANCO"] == "local"


def test_demo_sem_arquivo_sai_com_erro(chamadas, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(cli, "caminho_demo", lambda: tmp_path / "demo" / "hdb_demo.sqlite")
    with pytest.raises(SystemExit) as e:
        cli.main(["app", "--demo"])
    assert e.value.code == 1 and "o banco de demonstração ainda não foi criado" in capsys.readouterr().out
    assert chamadas == []


def test_sem_streamlit_instalado(chamadas, monkeypatch, capsys):
    real = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec", lambda nome, *a: None if nome == "streamlit" else real(nome, *a))
    with pytest.raises(SystemExit) as e:
        cli.main(["app"])
    assert e.value.code == 1 and 'pip install -e ".[app]"' in capsys.readouterr().out
    assert chamadas == []


def test_codigo_de_saida_do_streamlit_e_repassado(chamadas):
    chamadas.codigo = 3
    with pytest.raises(SystemExit) as e:
        cli.main(["app"])
    assert e.value.code == 3


def test_ctrl_c_encerra_sem_erro(monkeypatch):
    def interrompe(*a, **k):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli.subprocess, "run", interrompe)
    cli.main(["app"])  # não lança


def test_o_caminho_da_demonstracao_e_relativo_a_raiz():
    assert cli.caminho_demo() == config.RAIZ / "demo" / "hdb_demo.sqlite"
