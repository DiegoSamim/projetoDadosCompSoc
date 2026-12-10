from types import SimpleNamespace

from hdb import ambiente
from hdb.ambiente import AVISO, ERRO, OK


def _estados(itens):
    return {i.nome: i.estado for i in itens}


def test_python_novo_ok_e_antigo_erro():
    assert ambiente.verificar_python((3, 12, 1)).estado == OK
    item = ambiente.verificar_python((3, 8, 0))
    assert item.estado == ERRO and "3.10" in item.detalhe


def test_pacote_base_ausente_e_erro_e_extra_ausente_e_aviso():
    itens = ambiente.verificar_pacotes(lambda m: None if m in ("pandas", "cv2") else object())
    estados = _estados(itens)
    assert estados["Pacotes base"] == ERRO and "pandas" in next(i for i in itens if i.nome == "Pacotes base").detalhe
    assert estados["Extra «captura»"] == AVISO
    assert estados["Extra «app»"] == OK
    captura = next(i for i in itens if i.nome == "Extra «captura»")
    assert "opencv-python-headless" in captura.detalhe and '.[captura]' in captura.dica


def test_tesseract_ausente_sem_portugues_e_completo():
    assert ambiente.verificar_tesseract(lambda n: None).estado == AVISO
    sem_por = lambda *a, **k: SimpleNamespace(stdout="List of available languages (1):\neng\n", stderr="")
    com_por = lambda *a, **k: SimpleNamespace(stdout="List of available languages (2):\neng\npor\n", stderr="")
    assert ambiente.verificar_tesseract(lambda n: "/usr/bin/tesseract", sem_por).estado == AVISO
    assert ambiente.verificar_tesseract(lambda n: "/usr/bin/tesseract", com_por).estado == OK


def test_navegador(tmp_path):
    assert ambiente.verificar_navegador({}, casa=tmp_path).estado == AVISO
    (tmp_path / ".cache" / "ms-playwright" / "chromium-1254").mkdir(parents=True)
    assert ambiente.verificar_navegador({}, casa=tmp_path).estado == OK


def test_env_sem_arquivo_e_modo_invalido(tmp_path):
    nada = lambda caminho: None
    itens = ambiente.verificar_env(tmp_path, {}, nada)
    assert _estados(itens)["Arquivo .env"] == AVISO and _estados(itens)["Modo do banco"] == OK
    invalido = ambiente.verificar_env(tmp_path, {"HDB_BANCO": "nuvem"}, nada)
    assert invalido[0].estado == ERRO


def test_env_supabase_confere_chaves_sem_mostrar_valores(tmp_path):
    (tmp_path / ".env").write_text("x=1")
    segredo = "chave-super-secreta-123"
    itens = ambiente.verificar_env(tmp_path, {"HDB_BANCO": "supabase", "SUPABASE_URL": "https://a.b", "SUPABASE_SECRET_KEY": ""},
                                   lambda caminho: None)
    chaves = next(i for i in itens if i.nome == "Chaves do Supabase")
    assert chaves.estado == ERRO and "SUPABASE_SECRET_KEY" in chaves.detalhe and "SUPABASE_URL" not in chaves.detalhe
    itens = ambiente.verificar_env(tmp_path, {"HDB_BANCO": "supabase", "SUPABASE_URL": "https://a.b", "SUPABASE_SECRET_KEY": segredo},
                                   lambda caminho: None)
    texto = ambiente.formatar(itens)
    assert _estados(itens)["Chaves do Supabase"] == OK and segredo not in texto and "https://a.b" not in texto


def test_env_carrega_o_arquivo_so_se_existe(tmp_path):
    chamadas = []
    ambiente.verificar_env(tmp_path, {}, chamadas.append)
    assert chamadas == []
    (tmp_path / ".env").write_text("")
    ambiente.verificar_env(tmp_path, {}, chamadas.append)
    assert chamadas == [tmp_path / ".env"]


def _sqlite(itens):
    return next((i for i in itens if i.nome == "Banco local (SQLite)"), None)


def test_modo_local_avisa_so_se_o_arquivo_do_sqlite_nao_existe(tmp_path):
    item = _sqlite(ambiente.verificar_env(tmp_path, {"HDB_BANCO": "local"}, lambda c: None))
    assert item.estado == AVISO and "hdb init" in item.dica
    assert _sqlite(ambiente.verificar_env(tmp_path, {"HDB_BANCO": "supabase"}, lambda c: None)) is None


def test_modo_local_conta_paginas_e_anuncios_em_modo_de_leitura(tmp_path):
    from hdb.banco_sqlite import BancoSQLite

    banco = BancoSQLite(tmp_path / "data" / "hdb.sqlite")
    banco.registrar_ocorrencia({"bib": "a", "acervo": "A", "termo": "t", "ocorrencia": 1, "ano": "1850", "pagina_fisica": "1"})
    banco.fechar()
    item = _sqlite(ambiente.verificar_env(tmp_path, {"HDB_BANCO": "ambos"}, lambda c: None))
    assert item.estado == OK and "1 páginas, 0 anúncios" in item.detalhe


def test_hdb_sqlite_escolhe_o_arquivo_e_arquivo_estranho_e_erro(tmp_path):
    (tmp_path / "outro.sqlite").write_text("isto não é um banco")
    item = _sqlite(ambiente.verificar_env(tmp_path, {"HDB_BANCO": "local", "HDB_SQLITE": "outro.sqlite"}, lambda c: None))
    assert item.estado == ERRO and "outro.sqlite" in item.detalhe


def test_aviso_antigo_se_o_sqlite_nao_estiver_disponivel(tmp_path, monkeypatch):
    monkeypatch.setattr(ambiente, "SQLITE_DISPONIVEL", False)
    assert _sqlite(ambiente.verificar_env(tmp_path, {"HDB_BANCO": "local"}, lambda c: None)).estado == AVISO


def test_formatar_conta_erros_e_avisos():
    itens = [ambiente.Item("A", OK, "bem"), ambiente.Item("B", AVISO, "meio", "faça isto"), ambiente.Item("C", ERRO, "mal")]
    texto = ambiente.formatar(itens)
    assert "[ERRO] C: mal" in texto and "-> faça isto" in texto and "1 erro(s), 1 aviso(s)" in texto
    assert ambiente.ha_erro(itens) and not ambiente.ha_erro(itens[:2])


def test_diagnosticar_junta_tudo(tmp_path):
    itens = ambiente.diagnosticar(tmp_path, {"HDB_BANCO": "local"}, lambda c: None, lambda m: object(), lambda n: None,
                                  lambda *a, **k: None)
    nomes = [i.nome for i in itens]
    assert nomes[0] == "Python" and "Pacotes base" in nomes and "Tesseract (OCR)" in nomes and "Navegador (Playwright)" in nomes


def test_init_cria_env_e_data_sem_sobrescrever(tmp_path):
    (tmp_path / ".env.example").write_text("HDB_BANCO=local\n")
    primeira = ambiente.inicializar(tmp_path, {})
    assert (tmp_path / ".env").read_text() == "HDB_BANCO=local\n" and (tmp_path / "data").is_dir()
    assert any("Criei o arquivo .env" in m for m in primeira)
    (tmp_path / ".env").write_text("MINHA=configuracao\n")
    segunda = ambiente.inicializar(tmp_path, {})
    assert (tmp_path / ".env").read_text() == "MINHA=configuracao\n"
    assert any("já existe; não foi alterado" in m for m in segunda)


def test_init_cria_o_sqlite_vazio_no_modo_local_e_nunca_sobrescreve(tmp_path):
    primeira = ambiente.inicializar(tmp_path, {})
    banco = tmp_path / "data" / "hdb.sqlite"
    assert banco.exists() and any("Criei o banco local vazio" in m for m in primeira)
    antes = banco.stat().st_mtime_ns
    segunda = ambiente.inicializar(tmp_path, {})
    assert banco.stat().st_mtime_ns == antes and any("já existe; não foi alterado" in m and "banco local" in m for m in segunda)


def test_init_no_modo_supabase_nao_cria_o_sqlite(tmp_path):
    mensagens = ambiente.inicializar(tmp_path, {"HDB_BANCO": "supabase"})
    assert not (tmp_path / "data" / "hdb.sqlite").exists() and not any("banco local" in m for m in mensagens)


def test_init_segue_o_hdb_banco_e_o_hdb_sqlite_do_env(tmp_path):
    (tmp_path / ".env").write_text("HDB_BANCO=local\nHDB_SQLITE=dados/meu.sqlite\n")
    ambiente.inicializar(tmp_path, {})
    assert (tmp_path / "dados" / "meu.sqlite").exists()


def test_init_sem_exemplo_avisa(tmp_path):
    mensagens = ambiente.inicializar(tmp_path, {})
    assert not (tmp_path / ".env").exists() and any(".env.example" in m for m in mensagens)
