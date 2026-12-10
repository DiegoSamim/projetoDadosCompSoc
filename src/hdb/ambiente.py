"""Conferência do ambiente (`hdb doctor`) e preparo do primeiro uso (`hdb init`).

Nada aqui mostra o conteúdo do `.env`: só se o arquivo e as variáveis existem. As funções recebem como parâmetro
o que tocaria o sistema (procurar pacote, procurar programa, ambiente), para os testes rodarem sem depender
da máquina.
"""
import importlib.util
import os
import shutil
import sqlite3
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from hdb import config

OK, AVISO, ERRO = "ok", "aviso", "erro"
MODOS_BANCO = ("local", "supabase", "ambos")
SQLITE_DISPONIVEL = True  # o banco local (SQLite) existe; False só nos testes do aviso antigo
PYTHON_MINIMO = (3, 10)

# extra do pyproject -> (módulo importável, pacote para instalar). "base" é obrigatório; os demais, conforme o uso.
PACOTES = {
    "base": [("requests", "requests"), ("httpx", "httpx"), ("dotenv", "python-dotenv"), ("bs4", "beautifulsoup4"),
             ("lxml", "lxml"), ("numpy", "numpy"), ("pandas", "pandas"), ("scipy", "scipy"),
             ("sklearn", "scikit-learn"), ("matplotlib", "matplotlib")],
    "captura": [("playwright", "playwright"), ("cv2", "opencv-python-headless"), ("pytesseract", "pytesseract")],
    "supabase": [("supabase", "supabase")],
    "cadernos": [("nbformat", "nbformat"), ("nbclient", "nbclient"), ("ipykernel", "ipykernel")],
    "app": [("streamlit", "streamlit")],
    "dev": [("pytest", "pytest")],
}
USO_DOS_EXTRAS = {
    "captura": "capturar páginas e fazer OCR", "supabase": "usar o banco compartilhado (Supabase)",
    "cadernos": "gerar os cadernos de análise", "app": "abrir a interface", "dev": "rodar os testes",
}


@dataclass
class Item:
    nome: str
    estado: str  # OK, AVISO ou ERRO
    detalhe: str
    dica: str = ""


def verificar_python(versao=None):
    versao = versao or sys.version_info[:3]
    texto = ".".join(str(n) for n in versao)
    if tuple(versao[:2]) >= PYTHON_MINIMO:
        return Item("Python", OK, texto)
    minimo = ".".join(str(n) for n in PYTHON_MINIMO)
    return Item("Python", ERRO, f"{texto} (precisa de {minimo} ou mais)", f"instale o Python {minimo} ou mais novo")


def verificar_pacotes(procurar=importlib.util.find_spec):
    """Um item para o conjunto base (obrigatório) e um por extra (aviso, só necessário para aquele uso)."""
    itens = []
    for extra, pacotes in PACOTES.items():
        faltam = [pip for modulo, pip in pacotes if procurar(modulo) is None]
        if extra == "base":
            if faltam:
                itens.append(Item("Pacotes base", ERRO, "faltam: " + ", ".join(faltam), 'pip install -e .'))
            else:
                itens.append(Item("Pacotes base", OK, "todos instalados"))
        elif faltam:
            itens.append(Item(f"Extra «{extra}»", AVISO, f"faltam: {', '.join(faltam)} (para {USO_DOS_EXTRAS[extra]})",
                              f'pip install -e ".[{extra}]"'))
        else:
            itens.append(Item(f"Extra «{extra}»", OK, "instalado"))
    return itens


def verificar_tesseract(procurar=shutil.which, executar=subprocess.run):
    """O programa Tesseract (OCR) e o idioma português, necessários só para capturar páginas."""
    caminho = procurar("tesseract")
    if not caminho:
        return Item("Tesseract (OCR)", AVISO, "não encontrado (só é preciso para capturar páginas)",
                    "Linux: sudo apt install tesseract-ocr tesseract-ocr-por")
    try:
        saida = executar([caminho, "--list-langs"], capture_output=True, text=True, timeout=15)
        idiomas = (saida.stdout or "") + (saida.stderr or "")
    except (OSError, subprocess.SubprocessError):
        return Item("Tesseract (OCR)", AVISO, "instalado, mas não consegui listar os idiomas")
    if "por" not in idiomas.split():
        return Item("Tesseract (OCR)", AVISO, "instalado, mas sem o idioma português", "sudo apt install tesseract-ocr-por")
    return Item("Tesseract (OCR)", OK, "instalado, com português")


def verificar_navegador(ambiente=None, casa=None):
    """O navegador do Playwright (Chromium), usado na captura."""
    ambiente = os.environ if ambiente is None else ambiente
    pasta = Path(ambiente.get("PLAYWRIGHT_BROWSERS_PATH") or (casa or Path.home()) / ".cache" / "ms-playwright")
    if pasta.exists() and any(p.name.startswith("chromium") for p in pasta.iterdir()):
        return Item("Navegador (Playwright)", OK, "Chromium instalado")
    return Item("Navegador (Playwright)", AVISO, "Chromium não encontrado (só é preciso para capturar páginas)",
                "python -m playwright install chromium")


def caminho_sqlite(raiz, ambiente):
    """O arquivo do banco local: HDB_SQLITE (relativo à raiz do projeto) ou `data/hdb.sqlite`."""
    escolhido = ambiente.get("HDB_SQLITE")
    return Path(raiz) / escolhido if escolhido else Path(raiz) / "data" / "hdb.sqlite"


def verificar_sqlite(caminho):
    """O banco local existe? Se sim, abre só para leitura e conta páginas e anúncios."""
    if not caminho.exists():
        return Item("Banco local (SQLite)", AVISO, f"{caminho} ainda não existe", "rode `hdb init` para criá-lo vazio")
    try:
        con = sqlite3.connect(f"{caminho.resolve().as_uri()}?mode=ro", uri=True)
        try:
            paginas = con.execute("select count(*) from paginas").fetchone()[0]
            anuncios = con.execute("select count(*) from anuncios").fetchone()[0]
        finally:
            con.close()
    except sqlite3.Error as e:
        return Item("Banco local (SQLite)", ERRO, f"{caminho} não abriu como banco do projeto ({e})",
                    "confira HDB_SQLITE ou apague o arquivo e rode `hdb init`")
    return Item("Banco local (SQLite)", OK, f"{caminho}: {paginas} páginas, {anuncios} anúncios")


def verificar_env(raiz=None, ambiente=None, carregar=None):
    """Existência do `.env` e das variáveis do modo de banco escolhido, sem mostrar valores."""
    raiz = Path(raiz or config.RAIZ)
    if carregar is None:
        from dotenv import load_dotenv
        carregar = lambda caminho: load_dotenv(caminho)
    arquivo = raiz / ".env"
    if arquivo.exists():
        carregar(arquivo)
    ambiente = os.environ if ambiente is None else ambiente
    modo = (ambiente.get("HDB_BANCO") or "local").strip().lower()
    if modo not in MODOS_BANCO:
        return [Item("Configuração (.env)", ERRO, f"HDB_BANCO tem um valor inválido; use um de: {', '.join(MODOS_BANCO)}")]
    itens = []
    if not arquivo.exists():
        itens.append(Item("Arquivo .env", AVISO, "não existe", "rode `hdb init` para criá-lo a partir de .env.example"))
    else:
        itens.append(Item("Arquivo .env", OK, "existe"))
    itens.append(Item("Modo do banco", OK, modo))
    if modo in ("supabase", "ambos"):
        faltam = [v for v in ("SUPABASE_URL", "SUPABASE_SECRET_KEY") if not ambiente.get(v)]
        if faltam:
            itens.append(Item("Chaves do Supabase", ERRO, "ausentes: " + ", ".join(faltam),
                              "preencha no .env (peça a chave a quem administra o banco)"))
        else:
            itens.append(Item("Chaves do Supabase", OK, "definidas"))
        if modo == "ambos":
            itens.append(Item("Sincronização", OK, "use `hdb sync status` para ver o que falta enviar ou baixar"))
    if modo in ("local", "ambos"):
        if SQLITE_DISPONIVEL:
            itens.append(verificar_sqlite(caminho_sqlite(raiz, ambiente)))
        else:
            itens.append(Item("Banco local (SQLite)", AVISO, "ainda não disponível nesta versão",
                              "use HDB_BANCO=supabase por enquanto"))
    return itens


def diagnosticar(raiz=None, ambiente=None, carregar=None, procurar_pacote=importlib.util.find_spec,
                 procurar_programa=shutil.which, executar=subprocess.run):
    itens = [verificar_python()]
    itens += verificar_pacotes(procurar_pacote)
    itens.append(verificar_tesseract(procurar_programa, executar))
    itens.append(verificar_navegador(ambiente))
    itens += verificar_env(raiz, ambiente, carregar)
    return itens


SIMBOLO = {OK: "[ok]  ", AVISO: "[aviso]", ERRO: "[ERRO]"}


def formatar(itens):
    linhas = []
    for i in itens:
        linhas.append(f"{SIMBOLO[i.estado]} {i.nome}: {i.detalhe}")
        if i.dica and i.estado != OK:
            linhas.append(f"         -> {i.dica}")
    erros = sum(i.estado == ERRO for i in itens)
    avisos = sum(i.estado == AVISO for i in itens)
    linhas.append("")
    linhas.append(f"{erros} erro(s), {avisos} aviso(s)." + (" Corrija os erros antes de usar." if erros else
                  (" Os avisos só importam para os usos indicados." if avisos else " Tudo pronto.")))
    return "\n".join(linhas)


def ha_erro(itens):
    return any(i.estado == ERRO for i in itens)


def inicializar(raiz=None, ambiente=None):
    """Cria o `.env` (a partir de `.env.example`, sem sobrescrever), a pasta `data/` e, no modo local, o banco
    SQLite vazio (se não existir). Devolve as mensagens."""
    raiz = Path(raiz or config.RAIZ)
    ambiente = os.environ if ambiente is None else ambiente
    mensagens = []
    exemplo, env = raiz / ".env.example", raiz / ".env"
    if env.exists():
        mensagens.append("O arquivo .env já existe; não foi alterado.")
    elif exemplo.exists():
        shutil.copyfile(exemplo, env)
        mensagens.append("Criei o arquivo .env a partir de .env.example. Abra-o e preencha o que for usar.")
    else:
        mensagens.append("Não achei .env.example para copiar; crie o .env à mão (veja o README).")
    data = raiz / "data"
    if data.exists():
        mensagens.append("A pasta data/ já existe.")
    else:
        data.mkdir(parents=True)
        mensagens.append("Criei a pasta data/ (imagens, cache do OCR e bancos locais; o git a ignora).")
    modo = (ambiente.get("HDB_BANCO") or _do_env(env, "HDB_BANCO") or "local").strip().lower()
    if modo == "local":
        mensagens.append(_criar_sqlite(caminho_sqlite(raiz, {"HDB_SQLITE": ambiente.get("HDB_SQLITE")
                                                             or _do_env(env, "HDB_SQLITE")})))
    mensagens.append("Próximo passo: `hdb doctor` confere se o ambiente está pronto.")
    return mensagens


def _do_env(arquivo, nome):
    """O valor de uma variável do `.env`, sem tocar no ambiente do processo; None se não há."""
    if not arquivo.exists():
        return None
    from dotenv import dotenv_values
    return dotenv_values(arquivo).get(nome)


def _criar_sqlite(caminho):
    """Cria o banco local vazio com o esquema; nunca mexe em um arquivo que já existe."""
    if caminho.exists():
        return f"O banco local {caminho} já existe; não foi alterado."
    from hdb.banco_sqlite import BancoSQLite

    BancoSQLite(caminho).fechar()
    return f"Criei o banco local vazio em {caminho} (SQLite, com o esquema do projeto)."
