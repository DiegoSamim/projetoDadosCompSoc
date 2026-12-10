"""Captura guiada: o modo `app` de hdb.captura (página falsa, sem navegador) e a página Captura (subprocess falso).

Nada aqui acessa a BN nem resolve CAPTCHA: o código digitado é um texto qualquer escrito por quem testa."""
import json
import os
import signal
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from PIL import Image

from hdb import ambiente, captura, config
from hdb.app import dados
from test_captura import ambiente as ambiente_de_teste, banco_com, navegador_falso  # noqa: F401  (fixtures e apoio)

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402


# --- o modo app de resolver_com_pessoa / esperar_imagem, com uma página falsa ---

class Elemento:
    def __init__(self, pagina, seletor):
        self.pagina, self.seletor = pagina, seletor

    @property
    def first(self):
        return self

    def locator(self, seletor):
        return Elemento(self.pagina, seletor)

    def is_visible(self):
        return self.pagina.captcha

    def screenshot(self, path):
        Path(path).write_bytes(b"imagem-" + str(self.pagina.trocas).encode())

    def fill(self, texto):
        self.pagina.digitado = texto

    def click(self):
        if "LinkButton" in self.seletor:
            self.pagina.trocas += 1
        elif "Enviar" in self.seletor:
            self.pagina.envios.append(self.pagina.digitado)
            if self.pagina.digitado == self.pagina.certo:
                self.pagina.captcha = False


class PaginaFalsa:
    """Mostra um CAPTCHA até receber `certo`. `passos` é o que "a pessoa" faz a cada espera de 500 ms."""

    def __init__(self, passos=(), certo="certo"):
        self.captcha, self.certo, self.trocas, self.digitado, self.envios = True, certo, 0, None, []
        self.passos, self.esperas = list(passos), 0
        self.src = ""

    def frame(self, name):
        assert name == "CaptchaWnd"
        return Elemento(self, "frame")

    def locator(self, seletor):
        return Elemento(self, seletor)

    def wait_for_timeout(self, ms):
        self.esperas += 1
        if ms == 500 and self.passos:  # só a espera do código conta como "a pessoa agiu"
            self.passos.pop(0)(self)

    def evaluate(self, js, *a):
        return self.src


@pytest.fixture
def pasta(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CAPTURA_DIR", tmp_path / "captura")
    monkeypatch.setattr(captura, "_estado_app", {})
    (tmp_path / "captura").mkdir()
    return tmp_path / "captura"


def digitar(texto):
    """O passo de uma pessoa: escreve codigo.txt (como a página faz, de forma atômica)."""
    def passo(pagina):
        dados._gravar_atomico(config.CAPTURA_DIR / "codigo.txt", texto)
    return passo


def estado_em_disco():
    return json.loads((config.CAPTURA_DIR / "estado.json").read_text(encoding="utf-8"))


def test_modo_app_le_o_codigo_apaga_o_arquivo_e_resolve(pasta):
    visto = {}

    def olhar(pagina):  # a pessoa vê a página: o estado pede o código e aponta a imagem
        visto.update(estado_em_disco())
    pagina = PaginaFalsa([olhar, digitar("certo")])
    captura.resolver_com_pessoa(pagina, "app")
    assert pagina.envios == ["certo"] and pagina.captcha is False
    assert not (pasta / "codigo.txt").exists()  # lido e apagado
    assert visto["aguardando_codigo"] is True and visto["imagem"] == str(pasta / "captcha.png")
    assert (pasta / "captcha.png").read_bytes() == b"imagem-0"
    assert estado_em_disco()["aguardando_codigo"] is False


def test_modo_app_so_quebra_de_linha_troca_a_imagem(pasta):
    pagina = PaginaFalsa([digitar("\n"), digitar("certo")])
    captura.resolver_com_pessoa(pagina, "app")
    assert pagina.trocas == 1 and pagina.envios == ["certo"]  # trocou e depois enviou
    assert (pasta / "captcha.png").read_bytes() == b"imagem-1"  # a imagem nova foi gravada


def test_modo_app_codigo_errado_pede_outro(pasta):
    estados = []

    def olhar(pagina):
        estados.append(estado_em_disco()["aguardando_codigo"])
    pagina = PaginaFalsa([digitar("errado"), olhar, digitar("certo")])
    captura.resolver_com_pessoa(pagina, "app")
    assert pagina.envios == ["errado", "certo"] and estados == [True]  # voltou a esperar depois do erro


def test_modo_app_ignora_arquivo_vazio_ainda_sendo_escrito(pasta):
    def vazio(pagina):
        (config.CAPTURA_DIR / "codigo.txt").write_bytes(b"")
    pagina = PaginaFalsa([vazio, vazio, digitar("certo")])
    captura.resolver_com_pessoa(pagina, "app")
    assert pagina.envios == ["certo"] and pagina.trocas == 0  # arquivo vazio não é "trocar imagem"


def test_modo_app_expira_o_tempo_de_espera(pasta):
    pagina = PaginaFalsa()
    with pytest.raises(captura.TempoDeCodigoEsgotado, match="ninguém digitou o código") as e:
        captura.resolver_com_pessoa(pagina, "app", limite_codigo=0.05)
    assert isinstance(e.value, EOFError) and pagina.envios == []  # `capturar` trata como entrada encerrada
    assert estado_em_disco()["aguardando_codigo"] is False


def test_tempo_limite_padrao_e_de_15_minutos():
    assert config.TIMEOUT_CODIGO_APP == 15 * 60


def test_esperar_imagem_no_modo_app_resolve_o_captcha_e_devolve_a_imagem(pasta):
    pagina = PaginaFalsa([digitar("certo")])

    def mostrar_imagem(js, *a):
        return "https://x/cache/1.jpg" if not pagina.captcha else ""
    pagina.evaluate = mostrar_imagem
    src, captchas = captura.esperar_imagem(pagina, "", "app", timeout=5, limite_codigo=5)
    assert (src, captchas) == ("https://x/cache/1.jpg", 1)


def test_estado_e_gravado_de_forma_atomica(pasta, monkeypatch):
    trocas = []
    real = os.replace

    def espiao(origem, destino):
        trocas.append((Path(origem).name, Path(destino).name, json.loads(Path(origem).read_text(encoding="utf-8"))))
        real(origem, destino)
    monkeypatch.setattr(captura.os, "replace", espiao)
    captura.atualizar_estado(rodando=True, quem="ana", capturadas=2, pagina="364568_04/10")
    assert trocas[0][:2] == ("estado.json.tmp", "estado.json")  # o temporário já estava completo ao ser trocado
    assert trocas[0][2]["capturadas"] == 2
    assert [p.name for p in pasta.iterdir()] == ["estado.json"]  # nenhum temporário sobra
    estado = estado_em_disco()
    assert set(estado) == {"rodando", "aguardando_codigo", "imagem", "pagina", "capturadas", "erros", "quem", "atualizado_em"}
    assert estado["quem"] == "ana" and estado["pagina"] == "364568_04/10" and estado["erros"] == 0
    datetime.fromisoformat(estado["atualizado_em"])


def test_capturar_no_modo_app_atualiza_o_estado_a_cada_pagina(ambiente_de_teste, monkeypatch):
    contexto, chamadas = navegador_falso(monkeypatch)
    lancamentos = []
    original = sys.modules["playwright.sync_api"].sync_playwright

    class Registrando(original):
        def __enter__(self):
            p = super().__enter__()
            antigo = p.chromium.launch_persistent_context
            p.chromium.launch_persistent_context = lambda *a, **k: (lancamentos.append(k), antigo(*a, **k))[1]
            return p
    sys.modules["playwright.sync_api"].sync_playwright = Registrando
    monkeypatch.setattr(captura, "_estado_app", {})
    config.CAPTURA_DIR.mkdir(parents=True, exist_ok=True)
    (config.CAPTURA_DIR / "codigo.txt").write_text("velho")  # código esquecido de outra execução
    paginas_vistas = []
    interna = captura._capturar_pagina

    def olhando(page, context, pagina, modo, tamanho, abrir):
        e = estado_em_disco()
        paginas_vistas.append((e["pagina"], e["rodando"], e["capturadas"], modo))
        return interna(page, context, pagina, modo, tamanho, abrir)
    monkeypatch.setattr(captura, "_capturar_pagina", olhando)
    banco = banco_com([10, 11, 12])
    captura.capturar(banco, "ana", modo="app")
    assert [v[:2] for v in paginas_vistas] == [("1/10", True), ("1/11", True), ("1/12", True)]
    assert {v[3] for v in paginas_vistas} == {"app"} and lancamentos[0]["headless"] is True  # sem janela, como no terminal
    assert not (config.CAPTURA_DIR / "codigo.txt").exists()
    final = estado_em_disco()
    assert final["rodando"] is False and final["aguardando_codigo"] is False and final["quem"] == "ana"
    assert final["capturadas"] + final["erros"] == 3 and final["capturadas"] >= 1
    assert contexto.fechado


def test_capturar_no_modo_app_encerra_quando_ninguem_digita(ambiente_de_teste, monkeypatch, capsys):
    navegador_falso(monkeypatch)

    def sem_codigo(*a):
        raise captura.TempoDeCodigoEsgotado("ninguém digitou o código do CAPTCHA em 900 s; captura encerrada")
    monkeypatch.setattr(captura, "_capturar_pagina", sem_codigo)
    monkeypatch.setattr(captura, "_estado_app", {})
    banco = banco_com([10, 11])
    captura.capturar(banco, "ana", modo="app")
    assert "ninguém digitou o código" in capsys.readouterr().out
    assert all(p["status"] == "pendente" for p in banco.paginas.values())  # nada gasto: voltam para a fila
    assert estado_em_disco()["rodando"] is False


def test_modos_do_cli_incluem_app():
    from hdb import cli

    args = cli.criar_parser().parse_args(["capturar", "--modo", "app", "--quem", "ana"])
    assert args.modo == "app"
    with pytest.raises(SystemExit):
        cli.criar_parser().parse_args(["capturar", "--modo", "outro"])


# --- lógica pura em dados.py ---

def test_ler_estado_e_tolerante(pasta):
    assert dados.ler_estado() is None  # sem arquivo
    (pasta / "estado.json").write_text("{pela metade", encoding="utf-8")
    assert dados.ler_estado() is None  # JSON quebrado
    (pasta / "estado.json").write_text("[1, 2]", encoding="utf-8")
    assert dados.ler_estado() is None  # não é um objeto
    (pasta / "estado.json").write_text(json.dumps({"rodando": 1, "capturadas": "3", "erros": None, "extra": 1}), encoding="utf-8")
    e = dados.ler_estado()
    assert e == {**dados.ESTADO_PADRAO, "rodando": True, "capturadas": 3}  # completa o que falta, ignora o que não conhece


def test_sem_sinal():
    agora = datetime(2026, 1, 1, 12, 0, 0)
    assert dados.sem_sinal({"atualizado_em": (agora - timedelta(seconds=300)).isoformat()}, agora)
    assert not dados.sem_sinal({"atualizado_em": (agora - timedelta(seconds=30)).isoformat()}, agora)
    assert not dados.sem_sinal({"atualizado_em": None}, agora)


def test_escrever_codigo_grava_so_o_texto_digitado(pasta):
    dados.escrever_codigo("  Ab12 \n")
    assert (pasta / "codigo.txt").read_text(encoding="utf-8") == "Ab12"
    assert [p.name for p in pasta.iterdir()] == ["codigo.txt"]
    for vazio in ("", "   ", None):
        with pytest.raises(ValueError):
            dados.escrever_codigo(vazio)
    dados.pedir_outra_imagem()
    assert (pasta / "codigo.txt").read_text(encoding="utf-8") == "\n"


def test_comandos_sem_shell_e_com_o_modo_app():
    c = dados.comando_capturar(" ana ", "364568_04", "fugido", 20, True, "local")
    assert c[:3] == [sys.executable, "-m", "hdb"] and c[3:5] == ["--banco", "local"]
    assert c[5:] == ["capturar", "--modo", "app", "--quem", "ana", "--max-paginas", "20", "--bib", "364568_04",
                     "--termo", "fugido", "--aleatorio"]
    assert "--bib" not in dados.comando_capturar("ana", "", None, 5, False, "local")
    assert dados.comando_buscar("364568_04", "fugido", 30, "supabase")[3:] == [
        "--banco", "supabase", "buscar", "--bib", "364568_04", "--termo", "fugido", "--limite", "30"]
    assert "--limite" not in dados.comando_buscar("x", "y", None, "local")
    assert dados.validar_acervo("364568_04") is None and dados.validar_acervo("a b; rm") and dados.validar_acervo("x", "", True)


# --- a página Captura, com subprocess falso ---

PAGINA = str(Path(__file__).resolve().parents[1] / "src" / "hdb" / "app" / "paginas" / "captura.py")


class ProcessoFalso:
    def __init__(self, comando=None, codigo=None):
        self.comando, self.codigo, self.sinais = comando, codigo, []

    def poll(self):
        return self.codigo

    @property
    def returncode(self):
        return self.codigo

    def send_signal(self, sinal):
        self.sinais.append(sinal)


@pytest.fixture
def tudo_certo(monkeypatch, tmp_path):
    """Requisitos presentes, pasta de captura temporária e subprocess falso (nenhum processo de verdade)."""
    monkeypatch.setattr(config, "CAPTURA_DIR", tmp_path / "captura")
    ok = lambda nome: (lambda *a, **k: ambiente.Item(nome, ambiente.OK, "instalado"))
    monkeypatch.setattr(ambiente, "verificar_pacotes", lambda *a, **k: [ambiente.Item("Extra «captura»", ambiente.OK, "instalado")])
    monkeypatch.setattr(ambiente, "verificar_tesseract", ok("Tesseract (OCR)"))
    monkeypatch.setattr(ambiente, "verificar_navegador", ok("Navegador (Playwright)"))
    monkeypatch.setenv("HDB_BANCO", "local")
    monkeypatch.setenv("HDB_SQLITE", str(tmp_path / "x.sqlite"))
    from hdb.banco_sqlite import BancoSQLite
    BancoSQLite(tmp_path / "x.sqlite").fechar()
    lancados, buscas = [], []

    def popen(comando, **k):
        lancados.append((comando, k))
        return ProcessoFalso(comando)

    def run(comando, **k):
        buscas.append(comando)
        return subprocess.CompletedProcess(comando, 0, stdout="12 de 12 ocorrências de 'fugido' no banco.\n", stderr="")
    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(subprocess, "run", run)
    from hdb import banco as modulo_banco
    monkeypatch.setattr(modulo_banco, "load_dotenv", lambda *a, **k: False)
    return types_ns(lancados=lancados, buscas=buscas, pasta=tmp_path / "captura")


def types_ns(**k):
    import types
    return types.SimpleNamespace(**k)


def abrir(sessao=None):
    at = AppTest.from_file(PAGINA, default_timeout=30)
    for chave, valor in (sessao or {}).items():
        at.session_state[chave] = valor
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def imagens(at):
    return [e for e in at.main if type(e).__name__ == "Image"]


def botoes(at):
    return [b.label for b in at.button]


def escrever_estado(pasta, **campos):
    pasta.mkdir(parents=True, exist_ok=True)
    estado = {**dados.ESTADO_PADRAO, "atualizado_em": datetime.now().isoformat(timespec="seconds"), **campos}
    (pasta / "estado.json").write_text(json.dumps(estado), encoding="utf-8")


def texto(at):
    return "\n".join(str(e.value) for g in (at.markdown, at.caption, at.info, at.warning, at.success, at.error, at.code)
                     for e in g)


def test_ocioso_mostra_o_formulario_e_nenhum_captcha(tudo_certo):
    at = abrir()
    assert "Nenhuma captura em andamento" in texto(at)
    assert "Iniciar captura" in botoes(at) and "Buscar páginas" in botoes(at)
    assert "Enviar código" not in botoes(at) and "Parar" not in botoes(at) and not imagens(at)


def test_requisitos_faltando_mostra_o_que_instalar_e_sem_botao(tudo_certo, monkeypatch):
    monkeypatch.setattr(ambiente, "verificar_tesseract", lambda *a, **k: ambiente.Item(
        "Tesseract (OCR)", ambiente.AVISO, "não encontrado", "Linux: sudo apt install tesseract-ocr tesseract-ocr-por"))
    monkeypatch.setattr(ambiente, "verificar_pacotes", lambda *a, **k: [ambiente.Item(
        "Extra «captura»", ambiente.AVISO, "faltam: playwright", 'pip install -e ".[captura]"')])
    at = abrir()
    t = texto(at)
    assert "sudo apt install tesseract-ocr" in t and 'pip install -e ".[captura]"' in t
    assert "Iniciar captura" not in botoes(at) and "Buscar páginas" in botoes(at)


def test_iniciar_captura_chama_o_subprocesso_no_modo_app(tudo_certo):
    at = abrir({"conferente": "ana"})
    campos_texto = {t.label: t for t in at.text_input}
    campos_texto["Acervo (bib; vazio = todos)"].set_value("364568_04")
    campos_texto["Termo (opcional)"].set_value("fugido")
    next(b for b in at.button if b.label == "Iniciar captura").click().run()
    assert not at.exception and len(tudo_certo.lancados) == 1
    comando, k = tudo_certo.lancados[0]
    assert comando[3:] == ["--banco", "local", "capturar", "--modo", "app", "--quem", "ana",
                           "--max-paginas", str(config.MAX_PAGINAS), "--bib", "364568_04", "--termo", "fugido"]
    assert k["stderr"] == subprocess.STDOUT and Path(k["env"]["PYTHONPATH"].split(os.pathsep)[0]).name == "src"
    assert (tudo_certo.pasta / "captura.log").exists()
    assert "Parar" in botoes(at)  # processo vivo


def test_iniciar_sem_nome_nao_inicia(tudo_certo):
    at = abrir()
    next(b for b in at.button if b.label == "Iniciar captura").click().run()
    assert tudo_certo.lancados == [] and any("Informe quem captura" in e.value for e in at.error)


def test_rodando_mostra_andamento_e_parar_envia_sigint(tudo_certo):
    escrever_estado(tudo_certo.pasta, rodando=True, capturadas=3, erros=1, pagina="364568_04/17", quem="ana")
    processo = ProcessoFalso()
    at = abrir({"captura_proc": processo})
    valores = {m.label: m.value for m in at.metric}
    assert valores == {"Capturadas": "3", "Erros": "1", "Página atual": "364568_04/17"}
    assert "Enviar código" not in botoes(at) and not imagens(at)
    next(b for b in at.button if b.label == "Parar").click().run()
    assert processo.sinais == [signal.SIGINT]


def test_aguardando_captcha_mostra_a_imagem_e_envia_so_o_codigo_digitado(tudo_certo):
    pasta = tudo_certo.pasta
    pasta.mkdir(parents=True)
    Image.new("RGB", (60, 20), "white").save(pasta / "captcha.png")
    escrever_estado(pasta, rodando=True, aguardando_codigo=True, imagem=str(pasta / "captcha.png"), pagina="1/10")
    at = abrir({"captura_proc": ProcessoFalso()})
    assert imagens(at) and "Enviar código" in botoes(at) and "Trocar imagem" in botoes(at)
    antes = {p.name for p in pasta.iterdir()}
    at.text_input(key="captura_codigo").set_value("Xy7q")
    next(b for b in at.button if b.label == "Enviar código").click().run()
    assert not at.exception
    assert (pasta / "codigo.txt").read_text(encoding="utf-8") == "Xy7q"
    assert {p.name for p in pasta.iterdir()} == antes | {"codigo.txt"}  # nada mais foi escrito
    assert at.text_input(key="captura_codigo").value == ""  # o campo volta vazio


def test_enviar_codigo_vazio_nao_grava_nada(tudo_certo):
    pasta = tudo_certo.pasta
    escrever_estado(pasta, rodando=True, aguardando_codigo=True, imagem=str(pasta / "nao_existe.png"))
    at = abrir({"captura_proc": ProcessoFalso()})
    assert "ainda não está disponível" in texto(at)  # sem imagem: a página não quebra
    next(b for b in at.button if b.label == "Enviar código").click().run()
    assert not (pasta / "codigo.txt").exists() and "digite o código" in texto(at)


def test_trocar_imagem_grava_so_uma_quebra_de_linha(tudo_certo):
    pasta = tudo_certo.pasta
    escrever_estado(pasta, rodando=True, aguardando_codigo=True, imagem=str(pasta / "captcha.png"))
    at = abrir({"captura_proc": ProcessoFalso()})
    next(b for b in at.button if b.label == "Trocar imagem").click().run()
    assert (pasta / "codigo.txt").read_text(encoding="utf-8") == "\n"


def test_terminou_mostra_o_fim_e_sem_captcha_nem_parar(tudo_certo):
    escrever_estado(tudo_certo.pasta, rodando=False, capturadas=5, erros=0, pagina="1/20", aguardando_codigo=True)
    at = abrir({"captura_proc": ProcessoFalso(codigo=0)})
    assert {m.label: m.value for m in at.metric}["Capturadas"] == "5"
    assert "terminou" in texto(at) and "Parar" not in botoes(at) and "Enviar código" not in botoes(at)


def test_log_aparece_na_pagina(tudo_certo):
    escrever_estado(tudo_certo.pasta, rodando=True)
    (tudo_certo.pasta / "captura.log").write_text("\n".join(f"linha {i}" for i in range(40)), encoding="utf-8")
    at = abrir({"captura_proc": ProcessoFalso()})
    t = texto(at)
    assert "linha 39" in t and "linha 20" not in t


def test_buscar_chama_o_subprocesso_e_mostra_a_saida(tudo_certo):
    at = abrir()
    assert any("pedidos à Biblioteca Nacional" in e.value and "pausas fixas" in e.value for e in at.warning)
    campos_texto = {t.label: t for t in at.text_input}
    campos_texto["Acervo (bib)"].set_value("364568_04")
    campos_texto["Termo"].set_value("fugido")
    next(b for b in at.button if b.label == "Buscar páginas").click().run()
    assert tudo_certo.buscas[0][3:] == ["--banco", "local", "buscar", "--bib", "364568_04", "--termo", "fugido"]
    assert "12 de 12 ocorrências" in texto(at)


def test_buscar_sem_termo_nao_chama_nada(tudo_certo):
    at = abrir()
    {t.label: t for t in at.text_input}["Acervo (bib)"].set_value("364568_04")
    next(b for b in at.button if b.label == "Buscar páginas").click().run()
    assert tudo_certo.buscas == [] and any("informe o termo" in e.value for e in at.error)
