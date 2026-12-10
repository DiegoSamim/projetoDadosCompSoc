"""Banco SQLite sintético (e realista) para testar o app: ~300 anúncios em 4 períodos e 3 jornais, com campos, corpus
e um modelo de 6 tópicos. Tudo inventado; nenhum dado real."""
import random

import pytest

from hdb import campos, config, corpus
from hdb.banco_sqlite import BancoSQLite
from test_banco import OCR, Relogio, anuncio, linha

JORNAIS = {"094170_02": "Jornal do Commercio", "094170_01": "Diário do Rio de Janeiro", "706744": "Correio Mercantil"}
# período -> (anos, nº de anúncios, parcela de [fuga, aluguel, venda, ama, outro])
PERIODOS = [
    ((1825, 1828), 70, (0.50, 0.15, 0.20, 0.05, 0.10)),
    ((1840, 1845), 70, (0.45, 0.20, 0.15, 0.08, 0.12)),
    ((1860, 1865), 90, (0.35, 0.30, 0.15, 0.08, 0.12)),
    ((1880, 1885), 70, (0.30, 0.35, 0.10, 0.10, 0.15)),
]
TIPOS = ("fuga", "aluguel", "venda", "ama", "outro")
NOMES = ("Luiz", "Pedro", "Joaquim", "Manoel", "Antonio", "Francisco", "Jose", "Rosa", "Maria", "Joana", "Benedicta")
NACOES = ("Mina", "Benguela", "Cabinda", "Congo", "Angola")
RUAS = ("rua do Ouvidor", "rua do Cano", "rua da Quitanda", "largo da Batelha", "rua do Hospicio", "rua dos Ourives")

TOPICOS = {  # tópico -> palavras (as de referência de `topicos.REFERENCIAS`, para o nome sugerido sair)
    0: ["anos", "escravo", "tiver", "nome", "contra", "souber", "dias", "cor", "idade", "dia", "senhor", "rua"],
    1: ["levou", "nacao", "fugiu", "levar", "sera", "corrente", "preto", "camisa", "calcas", "algodao", "ferro", "dia"],
    2: ["leite", "ama", "meses", "carinhosa", "parto", "criancas", "parda", "sadia", "bom", "casa", "rua", "filho"],
    3: ["aluga", "todo", "servico", "moleque", "pretas", "alugao", "duas", "precisa", "alugar", "casa", "rua", "dois"],
    4: ["lava", "lavar", "cozinha", "cozinhar", "engoma", "engomar", "sabe", "preta", "faz", "bem", "cose", "casa"],
    5: ["preco", "perfeito", "bonita", "pardo", "forno", "bem", "todo", "servico", "vende", "bom", "rua", "casa"],
}


def _fuga(r, p):
    """Anúncio de fuga; recompensa, nação e marcas diminuem com o período `p` (0 a 3)."""
    sexo = r.random() < 0.25
    cor = r.choice(("preta", "parda")) if sexo else r.choice(("preto", "pardo", "crioulo"))
    t = f"FUGIO {'no dia %d do corrente, ' % r.randint(1, 28) if r.random() < 0.6 else ''}"
    t += f"{r.choice(RUAS)} n. {r.randint(1, 90)}, {'uma' if sexo else 'um'} {cor} por nome {r.choice(NOMES)}"
    if r.random() < 0.7 - 0.2 * p:
        t += f", de nação {r.choice(NACOES)}"
    if r.random() < 0.35 + 0.1 * p:
        t += f", de {r.randint(15, 45)} annos de idade"
    t += ", com camisa de algodão e calças de baeta"
    if r.random() < 0.6 - 0.15 * p:
        t += ", tem uma marca de ferro no peito e cicatrizes nas costas"
    t += "."
    if r.random() < 0.85 - 0.15 * p:
        t += f" Quem o levar à {r.choice(RUAS)} será gratificado com {r.choice((20, 50, 100))}$000."
    return t


def _aluguel(r, p):
    mulher = r.random() < 0.55 + 0.1 * p
    if mulher:
        return (f"ALUGA-SE uma preta que {r.choice(('cose, lava e engomma', 'cozinha e lava', 'lava e engomma bem'))}; "
                f"na {r.choice(RUAS)} n. {r.randint(1, 90)}.")
    return f"ALUGA-SE um moleque de {r.randint(12, 16)} annos para todo o serviço; na {r.choice(RUAS)} n. {r.randint(1, 90)}."


def _venda(r, p):
    return (f"VENDE-SE um escravo pardo, de {r.randint(20, 35)} annos, bom official de {r.choice(('sapateiro', 'pedreiro', 'carpina'))}"
            f", sem vícios nem achaques; trata-se na {r.choice(RUAS)} n. {r.randint(1, 90)}.")


def _ama(r, p):
    return (f"ALUGA-SE uma boa ama de leite, parda, com {r.randint(2, 8)} meses de parto, sadia e carinhosa; "
            f"na {r.choice(RUAS)} n. {r.randint(1, 90)}.")


def _outro(r, p):
    return f"ALUGA-SE uma casa com quintal e cocheira na {r.choice(RUAS)} n. {r.randint(1, 90)}; trata-se no mesmo lugar."


GERADORES = (_fuga, _aluguel, _venda, _ama, _outro)
DOMINANTE = {"fuga": (0, 1), "aluguel": (3, 4), "venda": (5, 3), "aluguel_incerto": (3, 4), "ama_de_leite": (2, 2)}


def _mistura(r, tipo, k):
    dom = DOMINANTE.get(tipo, (5, 5))[k % 2]
    p = r.uniform(0.55, 0.75)
    resto = r.random()
    outros = [t for t in TOPICOS if t != dom]
    pesos = [r.uniform(0.5, 1.5) for _ in outros]
    return {dom: p, **{t: (1 - p) * w / sum(pesos) for t, w in zip(outros, pesos)}}


def criar_banco_sintetico(caminho):
    """Cria o arquivo SQLite em `caminho` (~300 anúncios) e o devolve fechado."""
    relogio = Relogio()
    banco = BancoSQLite(caminho, agora=relogio)
    r = random.Random(11)
    registros = []  # (anuncio_id, texto, tipo)
    for p, (anos, n, partes) in enumerate(PERIODOS):
        por_pagina = {}
        for k in range(n):
            bib = "094170_02" if k % 10 < 8 else "094170_01" if k % 10 < 9 else "706744"
            ano = anos[k % 2]
            tipo = r.choices(range(5), weights=partes)[0]
            por_pagina.setdefault((bib, ano), []).append(GERADORES[tipo](r, p))
        for (bib, ano), textos in por_pagina.items():
            pagfis = ano * 10 + len(registros) % 7
            pid = banco.garantir_pagina({**linha(bib, pagfis), "acervo": JORNAIS[bib], "ano": str(ano)})["id"]
            banco.atualizar_acervo(bib, nome=JORNAIS[bib])
            banco.registrar_sucesso(pid, "ana", 5800, 8940, 3_000_000, OCR, 10.0, 0)
            banco.registrar_anuncios(pid, "v2" if p < 3 else "v2t", [anuncio(i + 1, t) for i, t in enumerate(textos)])
            for a in banco.anuncios(pid):
                registros.append((a["id"], a["texto"], pid))
    for bib, pagfis in (("094170_02", 9001), ("094170_01", 9002)):  # páginas na fila e uma com erro
        banco.garantir_pagina({**linha(bib, pagfis), "acervo": JORNAIS[bib], "ano": "1870"})
    pe = banco.garantir_pagina({**linha("706744", 9003), "acervo": JORNAIS["706744"], "ano": "1870"})["id"]
    banco.registrar_erro(pe, "ana", "captura", "tempo esgotado", 3.0, 0)

    relogio.avancar(1)
    extraidos = [(i, campos.extrair_anuncio({"texto": t}), t) for i, t, _ in registros]
    banco.registrar_campos(config.VERSAO_CAMPOS_CORPUS, [{"anuncio_id": i, "tipo": c["tipo"]} for i, c, _ in extraidos])
    relogio.avancar(1)
    banco.registrar_campos(config.VERSAO_CAMPOS, [{"anuncio_id": i, **c} for i, c, _ in extraidos])
    entram = [(i, c["tipo"], t) for i, c, t in extraidos
              if corpus.motivo_descarte({"texto": t, "confianca": 80.0, "c_tipo": c["tipo"]}) is None]
    banco.registrar_corpus(config.VERSAO_CORPUS, [corpus.linha_corpus(i, corpus.padronizar(t)) for i, _, t in entram])
    palavras = [{"topico": t, "palavra": w, "peso": 1.0 - j / 20} for t, ws in TOPICOS.items() for j, w in enumerate(ws)]
    misturas = [{"anuncio_id": i, "topico": t, "proporcao": v}
                for k, (i, tipo, _) in enumerate(entram) for t, v in _mistura(r, tipo, k).items()]
    banco.registrar_topicos({"versao": config.VERSAO_TOPICOS, "versao_corpus": config.VERSAO_CORPUS, "n_topicos": 6,
                             "semente": 0, "n_docs": len(entram), "n_vocab": 60, "perplexidade": 100.0}, palavras, misturas)
    banco.fechar()
    return caminho


@pytest.fixture(scope="session")
def caminho_sintetico(tmp_path_factory):
    """Caminho do banco sintético (criado uma vez por sessão de testes; só leitura)."""
    return str(criar_banco_sintetico(tmp_path_factory.mktemp("app") / "sintetico.sqlite"))


@pytest.fixture
def banco_sintetico(caminho_sintetico):
    b = BancoSQLite(caminho_sintetico)
    yield b
    b.fechar()


@pytest.fixture
def banco_vazio(tmp_path):
    b = BancoSQLite(tmp_path / "vazio.sqlite")
    yield b
    b.fechar()
