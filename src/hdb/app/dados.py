"""Dados das páginas do app: funções puras que leem o banco e devolvem dicts, listas e DataFrames.

Nada aqui importa o Streamlit nem grava no banco; as páginas só desenham o que estas funções devolvem.
Funcionam com o banco vazio (devolvem estruturas vazias) e com qualquer backend que tenha a fachada `.cliente`.
"""
import html
import json
import os
import re
import signal
import subprocess
import sys
import unicodedata
import zlib
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from hdb import afirmacoes, ambiente, campos, categorias, config, corpus, medidas, pontos_mudanca, topicos, validacao
from hdb.banco import _todas
from hdb.consenso import MIN_ESTAVEL
from hdb.relatorio import num

PERIODOS = list(medidas.PERIODOS)
ANO_INICIO, ANO_FIM = 1821, 1888
STATUS = ("ok", "pendente", "reservada", "erro")
SEM_ANO = "sem ano"
CONSENSO_JSON = config.DATA_DIR / "consenso_topicos.json"
CONFIANCA_LAB = 90  # confiança do OCR usada no Laboratório para decidir se o texto entra no corpus
MOTIVOS = {
    None: "Entra no corpus.",
    "tipo": "Fica fora: o tipo achado não é de pessoas (outro).",
    "incerto": "Fica fora: aluguel incerto (sem marca explícita de pessoa escravizada).",
    "confianca": "Fica fora: confiança do OCR abaixo do mínimo.",
    "curto": f"Fica fora: menos de {config.CORPUS_PALAVRAS_MIN} palavras (pedaço de anúncio).",
    "longo": f"Fica fora: mais de {config.CORPUS_CARACTERES_MAX} caracteres (provavelmente anúncios colados).",
    "sem_pessoa": "Fica fora: nenhum sinal de pessoa no texto.",
}


def periodo_curto(p):
    """'1850–1871 (Eusébio → ...)' vira '1850–1871'; nulo vira None."""
    return None if not p else medidas.periodo_curto(p)


def _tabela(banco, nome, colunas, ordem="id", **filtros):
    consulta = banco.cliente.table(nome).select(colunas)
    for coluna, valor in filtros.items():
        consulta = consulta.eq(coluna, valor)
    return _todas(consulta.order(ordem))


def chave_banco(banco):
    """Identifica o conteúdo do banco para os caches: (caminho, data de modificação, tamanho); None em bancos remotos."""
    caminho = getattr(banco, "caminho", None)
    if not caminho or caminho == ":memory:":
        return (None, 0, 0)
    saida = [str(caminho)]
    for sufixo in ("", "-wal"):
        try:
            e = os.stat(str(caminho) + sufixo)
            saida += [e.st_mtime_ns, e.st_size]
        except OSError:
            saida += [0, 0]
    return tuple(saida)


# --- barra lateral e Painel ---

def descrever(banco, modo=None):
    """{modo, onde, caminho, paginas, anuncios, vazio}; nunca traz chaves nem endereços de servidor."""
    modo = (modo or os.environ.get("HDB_BANCO") or "local").strip().lower()
    caminho = getattr(banco, "caminho", None)
    paginas = len(_tabela(banco, "paginas", "id"))
    anuncios = len(_tabela(banco, "anuncios", "id"))
    return {"modo": modo, "onde": "SQLite local" if caminho else "Supabase (remoto)", "caminho": caminho,
            "paginas": paginas, "anuncios": anuncios, "vazio": paginas == 0 and anuncios == 0}


def paginas_por_status(banco):
    """{status: n}, com os quatro status sempre presentes."""
    achados = dict((banco.status() or {}).get("por_status") or {})
    return {**{s: 0 for s in STATUS}, **achados}


def anuncios_campos(banco):
    """DataFrame com um anúncio por linha (campos da versão atual): id, periodo_legal, periodo, ano, c_tipo, pessoa."""
    cols = ["id", "periodo_legal", "periodo", "ano", "c_tipo", "pessoa"]
    linhas = _todas(banco.cliente.table("anuncios_completos").select("id,periodo_legal,ano,c_tipo")
                    .in_("versao", list(config.VERSOES_ANUNCIOS)).eq("c_versao", config.VERSAO_CAMPOS).order("id"))
    if not linhas:
        return pd.DataFrame(columns=cols)
    df = pd.DataFrame(linhas).drop_duplicates("id")
    df["periodo"] = df["periodo_legal"].map(periodo_curto)
    df["pessoa"] = df["c_tipo"].map(lambda t: t not in (None, "outro") and isinstance(t, str))
    return df[cols].reset_index(drop=True)


def metricas(banco, anuncios=None):
    """{paginas_por_status, textos, pessoas, fugas}: textos separados, anúncios de pessoas e fugas."""
    df = anuncios_campos(banco) if anuncios is None else anuncios
    return {"paginas_por_status": paginas_por_status(banco), "textos": len(df),
            "pessoas": int(df["pessoa"].sum()) if len(df) else 0,
            "fugas": int((df["c_tipo"] == "fuga").sum()) if len(df) else 0}


def paginas_lidas(banco):
    """DataFrame jornal, ano, n: páginas com status ok por nome do acervo e ano."""
    nomes = {a["bib"]: a["nome"] for a in _tabela(banco, "acervos", "bib,nome", ordem="bib")}
    linhas = _tabela(banco, "paginas", "id,bib,ano", status="ok")
    cont = Counter((nomes.get(p["bib"]) or p["bib"], p["ano"]) for p in linhas if p.get("ano"))
    return pd.DataFrame([{"jornal": j, "ano": a, "n": n} for (j, a), n in sorted(cont.items())],
                        columns=["jornal", "ano", "n"])


def cobertura_decada(lidas):
    """Tabela jornal x década (ex.: '1850s') com o nº de páginas lidas; vazia se não há páginas."""
    if lidas.empty:
        return pd.DataFrame()
    d = lidas.assign(decada=(lidas["ano"] // 10 * 10).map(lambda x: f"{x}s"))
    return d.pivot_table(index="jornal", columns="decada", values="n", aggfunc="sum", fill_value=0).astype(int)


def anos_sem_pagina(lidas, inicio=ANO_INICIO, fim=ANO_FIM):
    """Anos de `inicio` a `fim` sem nenhuma página lida (todos, se não há páginas)."""
    com = set(lidas["ano"]) if len(lidas) else set()
    return [a for a in range(inicio, fim + 1) if a not in com]


def anuncios_por_periodo_tipo(df, incluir_outro=False):
    """Tabela período x tipo (contagens), períodos na ordem cronológica; sem `outro` por padrão (não são pessoas)."""
    if df.empty:
        return pd.DataFrame()
    d = df.assign(periodo=df["periodo"].fillna(SEM_ANO), c_tipo=df["c_tipo"].fillna("sem tipo"))
    if not incluir_outro:
        d = d[d["c_tipo"] != "outro"]
    if d.empty:
        return pd.DataFrame()
    t = d.pivot_table(index="periodo", columns="c_tipo", values="id", aggfunc="count", fill_value=0)
    t = t.reindex([p for p in PERIODOS + [SEM_ANO] if p in t.index])
    return t[sorted(t.columns, key=lambda c: -t[c].sum())].astype(int)


def versoes(banco):
    """{"em_uso": versões de config, "no_banco": {camada: [versões encontradas]}}."""
    def distintas(tabela):
        return sorted({l["versao"] for l in _tabela(banco, tabela, "versao", ordem="versao") if l.get("versao")})
    return {
        "em_uso": {"segmentação": ", ".join(config.VERSOES_ANUNCIOS), "campos": config.VERSAO_CAMPOS,
                   "campos do corpus": config.VERSAO_CAMPOS_CORPUS, "corpus": config.VERSAO_CORPUS,
                   "tópicos": config.VERSAO_TOPICOS},
        "no_banco": {"segmentação": distintas("anuncios"), "campos": distintas("anuncio_campos"),
                     "corpus": distintas("anuncio_corpus"), "tópicos": distintas("topico_modelos")},
    }


def erros_recentes(banco):
    """Últimos erros de captura de `banco.status()` (lista de dicts; vazia se não houver)."""
    return list((banco.status() or {}).get("ultimos_erros") or [])


# --- Laboratório ---

def _plano(texto):
    """Minúsculas e sem acento, com o mesmo tamanho do texto (para achar trechos ignorando acento e caixa)."""
    return "".join((unicodedata.normalize("NFD", c) or c)[0].lower() for c in texto)


def trechos_de_evidencia(evidencias):
    """Lista plana dos trechos de `evidencias` (cada valor é um texto, uma lista ou separado por vírgulas)."""
    saida = []
    for valor in (evidencias or {}).values():
        for v in (valor if isinstance(valor, (list, tuple)) else [valor]):
            if isinstance(v, str):
                saida += [p.strip() for p in [v] + (v.split(", ") if ", " in v else []) if p.strip()]
    return list(dict.fromkeys(saida))


def destacar(texto, trechos):
    """HTML do texto (escapado) com `<mark>` nos trechos achados, sem distinguir acento nem maiúsculas."""
    plano, spans = _plano(texto), []
    for t in trechos:
        p, i = _plano(t), 0
        while p and (i := plano.find(p, i)) >= 0:
            spans.append((i, i + len(p)))
            i += len(p)
    fundidos = []
    for a, b in sorted(spans):
        if fundidos and a <= fundidos[-1][1]:
            fundidos[-1] = (fundidos[-1][0], max(b, fundidos[-1][1]))
        else:
            fundidos.append((a, b))
    saida, pos = [], 0
    for a, b in fundidos:
        saida += [html.escape(texto[pos:a]), "<mark>", html.escape(texto[a:b]), "</mark>"]
        pos = b
    saida.append(html.escape(texto[pos:]))
    return "".join(saida).replace("\n", "<br>")


def analisar(texto):
    """O que o código extrai de um texto: tipo, campos, evidências, marcas no corpo, texto padronizado e
    se entra no corpus (com confiança fixa em 90). None se o texto está vazio."""
    texto = (texto or "").strip()
    if not texto:
        return None
    tipo, procura = campos.classificar({"texto": texto})
    c = campos.extrair(texto)
    motivo = corpus.motivo_descarte({"texto": texto, "confianca": CONFIANCA_LAB, "c_tipo": tipo})
    evidencias = dict(c.get("evidencias") or {})
    return {"tipo": tipo, "procura": procura, "campos": {k: v for k, v in c.items() if k != "evidencias"},
            "evidencias": evidencias, "trechos": trechos_de_evidencia(evidencias),
            "marcas": categorias.categorias(texto), "padronizado": corpus.padronizar(texto),
            "motivo": motivo, "entra": motivo is None, "explicacao": MOTIVOS.get(motivo, f"Fica fora: {motivo}.")}


SEXOS = {"f": "feminino", "m": "masculino", "ambos": "ambos"}


def _valor_campo(chave, c):
    v = c.get(chave)
    if chave == "idade":
        lo, hi = c.get("idade_min"), c.get("idade_max")
        return None if lo is None else (f"{lo} anos" if lo == hi else f"{lo} a {hi} anos")
    if chave == "sexo":
        return SEXOS.get(v, v)
    if chave == "recompensa":
        return "sim" if v else None
    if isinstance(v, (list, tuple)):
        return ", ".join(v) or None
    return v


def linhas_campos(analise):
    """Linhas {Campo, Valor, Trecho que justificou} dos campos da análise; o que o código não achou fica 'não reconhecido'."""
    rotulos = (("sexo", "Sexo"), ("idade", "Idade"), ("nacoes", "Nações"), ("cores", "Cores"), ("nomes", "Nomes"),
               ("oficios", "Ofícios"), ("recompensa", "Recompensa"), ("valor", "Valor"), ("condicao", "Condição"),
               ("endereco", "Endereço"))
    saida = []
    for chave, rotulo in rotulos:
        v = _valor_campo(chave, analise["campos"])
        if chave in ("condicao", "endereco") and v is None:
            continue
        ev = analise["evidencias"].get(chave)
        ev = ", ".join(ev) if isinstance(ev, (list, tuple)) else ev
        saida.append({"Campo": rotulo, "Valor": "não reconhecido" if v is None else str(v), "Trecho que justificou": ev or "–"})
    return saida


# Textos reais (OCR sem correção) para experimentar no Laboratório: (rótulo, texto, nota).
EXEMPLOS = (
    ("Fuga com recompensa mal lida",
     "PRETO FUGIDO. Evadio-se o preto Crioulo por nome Luiz, que estay ; O em casa do seu senhor, por tentativas de "
     "crimes, Lise vendido para fór: lr eh ro elo de «tem slgn: Je chagas antigas nas pern: parece ter 40 annos de "
     "idade , e costuma acuutar-se |imatos de Santa Thereza , onde está elle bem conhecido. ver acoutado . que elle "
     "comprou se muito , úvista das circumsanci er) referidas tambem aos Srs. pedestres que se dará 205 a quem levar "
     "na ladeira da Gloria, portão de ferro n. na na",
     "O anúncio oferece recompensa (\"se dará 205 a quem levar\"), mas o OCR estragou a palavra e o código não a reconhece."),
    ("Aluguel de lavadeira",
     "ALUGA-SE uma preta que cose, lava e engomma; no largo da Batelha n. 6.", ""),
    ("Ama de leite",
     "ALUGA-SE uma boa ama de leite; na rua da Bella Visia no Engenho Velho n 19.", ""),
    ("Fuga com nação",
     "FUGIO, no dia 8 do corrente, da rua do Cano n. 72, um preto por nome Valentim, de nação Cabinda, com camisa de "
     "baeta escura por cima de outra, é calças de algodão branco.", ""),
    ("Fuga com ferro no pescoço",
     "Fugio uma preta por nome Rosa, nação Benguella, é alta, robusta, traz um ferro no pescoço, é lavodeira; quando "
     "anda lugida tras o ferro escondido debaixo do lenço ou de um panno riscado, da costa ; quem a levar à rua do "
     "Ouvidor n. 55, terá a gratificação acima mencionada.", ""),
)


# --- Explorador ---

def tem_busca(banco):
    """O backend sabe buscar texto (só o BancoSQLite)?"""
    return hasattr(banco, "buscar_anuncios")


def marcar_trecho(trecho):
    """Trecho do FTS5 (palavras entre « e ») como HTML escapado com `<mark>`."""
    return html.escape(trecho or "").replace("«", "<mark>").replace("»", "</mark>")


def buscar(banco, consulta, periodo=None, tipo=None, versao=None, limite=200):
    """Resultados da busca de texto, com `periodo` curto e `trecho_html`; lista vazia se a consulta é vazia."""
    if not (consulta or "").strip() or not tem_busca(banco):
        return []
    achados = banco.buscar_anuncios(consulta, limite=limite, periodo=periodo or None, tipo=tipo or None,
                                    versao=versao or None)
    return [{**a, "periodo": periodo_curto(a.get("periodo_legal")) or SEM_ANO, "trecho_html": marcar_trecho(a.get("trecho"))}
            for a in achados]


def opcoes_filtro(banco):
    """{periodos, tipos, versoes} para os filtros do Explorador."""
    df = anuncios_campos(banco)
    tipos = sorted(t for t in df["c_tipo"].dropna().unique()) if len(df) else []
    achadas = versoes(banco)["no_banco"]["segmentação"]
    return {"periodos": PERIODOS, "tipos": tipos, "versoes": achadas or list(config.VERSOES_ANUNCIOS)}


def detalhe_anuncio(banco, anuncio_id):
    """{texto, padronizado, campos} de um anúncio (campos mais recentes); None se não existe."""
    linhas = _tabela(banco, "anuncios_completos", "*", ordem="c_criado_em", id=int(anuncio_id))
    if not linhas:
        return None
    a = linhas[-1]
    pad = _tabela(banco, "anuncio_corpus", "texto_padrao", ordem="versao", anuncio_id=int(anuncio_id),
                  versao=config.VERSAO_CORPUS)
    chaves = ("tipo", "sexo", "idade_min", "idade_max", "nacoes", "cores", "nomes", "oficios", "recompensa", "valor",
              "endereco")
    return {"texto": a.get("texto") or "", "padronizado": pad[0]["texto_padrao"] if pad else None,
            "campos": {k: a.get(f"c_{k}") for k in chaves if a.get(f"c_{k}") not in (None, [], "")},
            "versao_campos": a.get("c_versao")}


# --- Tópicos ---

def modelos_topicos(banco):
    """Modelos gravados, do mais novo ao mais antigo: [{versao, versao_corpus, n_topicos, n_docs, perplexidade}]."""
    linhas = _tabela(banco, "topico_modelos", "versao,versao_corpus,n_topicos,n_docs,perplexidade,criado_em",
                     ordem="criado_em")
    return list(reversed(linhas))


def palavras_dos_topicos(banco, versao, n=config.TOPICOS_PALAVRAS):
    """{tópico: [as n palavras de maior peso]}."""
    saida = {}
    for l in _todas(banco.cliente.table("topico_palavras").select("topico,palavra,peso").eq("versao", versao)
                    .order("topico").order("peso", desc=True)):
        saida.setdefault(l["topico"], []).append(l["palavra"])
    return {t: p[:n] for t, p in saida.items()}


def nomes_dos_topicos(palavras):
    """{tópico: nome sugerido} (sugestão; o grupo confirma)."""
    return topicos.nomear(palavras) if palavras else {}


def tabela_topicos(banco, versao):
    """DataFrame Tópico, Nome sugerido, Palavras (as 12 de maior peso)."""
    palavras = palavras_dos_topicos(banco, versao)
    nomes = nomes_dos_topicos(palavras)
    return pd.DataFrame([{"Tópico": t, "Nome sugerido": nomes[t], "Palavras": ", ".join(p)}
                         for t, p in sorted(palavras.items())], columns=["Tópico", "Nome sugerido", "Palavras"])


def peso_por_periodo(banco, versao):
    """DataFrame nome do tópico x período curto com o peso médio (%)."""
    palavras = palavras_dos_topicos(banco, versao)
    linhas = _tabela(banco, "topicos_por_periodo", "periodo_legal,topico,proporcao_media,n_anuncios", ordem="topico",
                     versao=versao)
    if not linhas or not palavras:
        return pd.DataFrame()
    nomes = nomes_dos_topicos(palavras)
    df = pd.DataFrame(linhas)
    df["periodo"] = df["periodo_legal"].map(periodo_curto)
    df = df[df["periodo"].isin(PERIODOS)]
    if df.empty:
        return pd.DataFrame()
    df["nome"] = df["topico"].map(lambda t: f"T{t}: {nomes.get(t, t)}")
    tab = df.pivot_table(index="nome", columns="periodo", values="proporcao_media", aggfunc="first") * 100
    tab = tab.reindex(columns=[p for p in PERIODOS if p in tab.columns])
    return tab.reindex(sorted(tab.index, key=lambda n: int(n.split(":")[0][1:])))


def n_por_periodo(banco, versao):
    """{período curto: nº de anúncios com mistura de tópicos no modelo}."""
    linhas = _tabela(banco, "topicos_por_periodo", "periodo_legal,n_anuncios", ordem="topico", versao=versao)
    n = {}
    for l in linhas:
        p = periodo_curto(l["periodo_legal"])
        n[p] = max(n.get(p, 0), l["n_anuncios"])
    return {p: n[p] for p in PERIODOS if p in n}


def anuncios_tipicos(banco, versao, topico, n=config.TOPICOS_TIPICOS):
    """Os `n` anúncios de maior proporção do tópico: [{id, proporcao, texto, periodo, link}]."""
    top = banco.cliente.table("anuncio_topicos").select("anuncio_id,proporcao").eq("versao", versao) \
        .eq("topico", topico).order("proporcao", desc=True).limit(n).execute().data
    if not top:
        return []
    achados = {}
    for l in banco.cliente.table("anuncios_completos").select("id,texto,periodo_legal,link,bib,pagina_fisica") \
            .in_("id", [t["anuncio_id"] for t in top]).execute().data:
        achados.setdefault(l["id"], l)
    return [{"id": t["anuncio_id"], "proporcao": t["proporcao"], "texto": achados[t["anuncio_id"]]["texto"],
             "periodo": periodo_curto(achados[t["anuncio_id"]]["periodo_legal"]) or SEM_ANO,
             "link": achados[t["anuncio_id"]]["link"]} for t in top if t["anuncio_id"] in achados]


def consenso(caminho=None):
    """O JSON de `scripts/consenso_topicos.py` (estabilidade entre sementes) ou None se não existe ou não lê."""
    caminho = caminho or CONSENSO_JSON
    try:
        with open(caminho, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) and d.get("temas") else None


def estabilidade(c):
    """DataFrame com um tema do consenso por linha: Tema, Palavras, Estabilidade (%), Situação."""
    if not c:
        return pd.DataFrame()
    minimo = c.get("min_estavel", MIN_ESTAVEL)
    return pd.DataFrame([{"Tema": t["nome"], "Palavras": ", ".join(t.get("palavras") or []),
                          "Estabilidade (%)": round(100 * t["estabilidade"], 1),
                          "Situação": "instável" if t.get("instavel", t["estabilidade"] < minimo) else "estável"}
                         for t in c["temas"]])


# --- Achados ---

def carregar_corpus(banco):
    """DataFrame de `medidas.carregar` (um anúncio do corpus por linha, com campos e parcelas de tema); vazio sem corpus."""
    try:
        return medidas.carregar(banco, config)
    except KeyError:  # banco sem corpus: `medidas.carregar` não acha as colunas
        return pd.DataFrame()


def checar_dados(df):
    """Mensagem dizendo por que não dá para calcular as afirmações, ou None se dá."""
    if df is None or df.empty:
        return ("Não há anúncios no corpus desta versão. Rode `hdb campos`, `hdb corpus` e `hdb topicos`, "
                "ou abra o banco de demonstração (`hdb app --demo`).")
    if df["periodo"].nunique() < 2:
        return "O corpus só tem anúncios de um período; as afirmações comparam períodos."
    return None


def calcular_achados(df, com_pontos=False, rep_pontos=None):
    """{"resultados": medidas.calcular, "pontos": calcular_pontos ou None, "quadro": afirmacoes.quadro}."""
    resultados = medidas.calcular(df)
    pontos = None
    if com_pontos:
        pontos = pontos_mudanca.calcular_pontos(df) if rep_pontos is None else pontos_mudanca.calcular_pontos(df, rep=rep_pontos)
    return {"resultados": resultados, "pontos": pontos, "quadro": afirmacoes.quadro(resultados, pontos)}


def selo(linha):
    """O selo da afirmação: o veredito, ou 'descritivo' quando é sustentada mas descreve a amostra (afirmações 6 a 9)."""
    v = linha["veredito"]
    if v.startswith("sustentada") and linha["natureza"] != afirmacoes.DENTRO:
        return "descritivo"
    return v


def _ic(d):
    return afirmacoes._dif(d, "")


def quadro_tabela(quadro):
    """DataFrame legível do quadro: um por afirmação, com selo, bases, valores e diferenças com IC."""
    linhas = []
    for l in quadro:
        difs = [_ic(l["dif_bruta"]), _ic(l["dif_jc"])] + ([_ic(l["dif_ajustada"])] if "dif_ajustada" in l else [])
        linhas.append({
            "#": l["id"], "Afirmação": l["texto"], "Natureza": l["natureza"], "Selo": selo(l),
            "Base": afirmacoes._base_txt(l), "Bruta: base → último": afirmacoes._par(l, "bruta"),
            "Só JC: base → último": afirmacoes._par(l, "jc"),
            "n base / último (bruta)": f"{l['n_base_bruta']} / {l['n_ultimo_bruta']}",
            "Diferença [IC 95%] (bruta | só JC | ajustada)": " | ".join(difs) + ("" if l["unidade"] == "%" else l["unidade"]),
            "p ajustado": afirmacoes._p(l["p_ajustado"]), "Forma": l["forma"], "Ano da mudança": l["ano_mudanca"],
            "Motivo": l["motivo"]})
    return pd.DataFrame(linhas)


def serie_afirmacao(resultados, i):
    """DataFrame periodo, visao, valor, baixo, alto, n da afirmação `i` (só as células com valor)."""
    r = resultados.get(i) or {}
    linhas = []
    for visao in medidas.VISOES:
        for p in PERIODOS:
            c = (r.get(visao) or {}).get(p)
            if c and not (isinstance(c["valor"], float) and np.isnan(c["valor"])):
                linhas.append({"periodo": p, "visao": visao, "valor": c["valor"], "baixo": c["baixo"], "alto": c["alto"],
                               "n": c["n"]})
    return pd.DataFrame(linhas, columns=["periodo", "visao", "valor", "baixo", "alto", "n"])


def numero(x, casas=0):
    """Número no formato pt-BR (reexporta `relatorio.num` para as páginas)."""
    return num(x, casas)


# --- Conferência (rótulos do grupo, às cegas) ---

MIN_ROTULADOS = 20  # anúncios rotulados por quem para liberar o resultado
CAMPOS_FUGA = ("recompensa", "nacoes", "idade", "marcas", "sexo")
SEXOS_ROTULO = {"f": "feminino", "m": "masculino", "ambos": "ambos", "nao_diz": "o anúncio não diz"}
NOMES_CAMPOS = {"recompensa": "recompensa", "nacao": "nação", "marcas": "marcas no corpo", "idade": "idade (tem ou não)",
                "idade_acerto": "idade (acertou o valor)", "sexo": "sexo (tem ou não)", "sexo_acerto": "sexo (acertou)",
                "nacoes": "nações", "tipo_correto": "tipo", "nao_e_anuncio": "não é anúncio"}


def campos_do_tipo(tipo):
    """Os campos que o conferente rotula: cinco para fugas, só o sexo nos demais tipos."""
    return CAMPOS_FUGA if tipo == "fuga" else ("sexo",)


def ler_idade(texto):
    """'' -> None; '20' -> 20; '20-29' (ou '20 a 29', '20–29') -> [20, 29]. ValueError se não entende."""
    texto = (texto or "").strip()
    if not texto:
        return None
    m = re.fullmatch(r"(\d{1,3})(?:\s*(?:-|–|a|até)\s*(\d{1,3}))?", texto)
    if not m:
        raise ValueError(f"não entendi a idade {texto!r}; use 20 ou 20-29, ou deixe vazio")
    minimo, maximo = int(m.group(1)), int(m.group(2) or m.group(1))
    if minimo > maximo:
        raise ValueError("a idade mínima é maior que a máxima")
    return minimo if m.group(2) is None else [minimo, maximo]


def ler_nacoes(texto):
    """'Mina, Congo' -> ['Mina', 'Congo']; vazio -> []."""
    return [n.strip() for n in re.split(r"[,;]", texto or "") if n.strip()]


def rotulos_do_formulario(tipo, recompensa=False, nacoes="", idade="", marcas=False, sexo="nao_diz"):
    """{campo: valor} do que a pessoa respondeu, só dos campos do tipo. ValueError se a idade não é válida."""
    todos = {"recompensa": bool(recompensa), "nacoes": ler_nacoes(nacoes), "idade": ler_idade(idade),
             "marcas": bool(marcas), "sexo": sexo if sexo in SEXOS_ROTULO else "nao_diz"}
    return {c: todos[c] for c in campos_do_tipo(tipo)}


def gravar_rotulos(banco, anuncio_id, quem, tipo, rotulos):
    """Grava o tipo confirmado (`tipo_correto`) e cada rótulo; é a única escrita do app, na tabela `conferencias`."""
    banco.registrar_conferencia(anuncio_id, "tipo_correto", tipo, quem)
    for campo, valor in rotulos.items():
        banco.registrar_conferencia(anuncio_id, campo, valor, quem)


def marcar_nao_anuncio(banco, anuncio_id, quem):
    """Marca o item como lixo (não é anúncio de pessoa): sai da fila de quem e não entra nas métricas."""
    banco.registrar_conferencia(anuncio_id, "nao_e_anuncio", True, quem)


def semente_de(nome):
    """Semente estável da fila de uma pessoa (cada pessoa percorre os anúncios em ordem diferente)."""
    return zlib.crc32((nome or "").encode()) % 100000


def fila_conferencia(banco, quem, periodo=None, tipo=None, so_ineditos=False, limite=30):
    """Os próximos anúncios a conferir (sem o que o código extraiu, só o tipo)."""
    return banco.anuncios_para_conferir(quem, limite, periodo=periodo, tipo=tipo, semente=semente_de(quem),
                                        ignorar_conferidos_por_alguem=so_ineditos)


def info_anuncios(banco, ids):
    """{id: {texto, periodo, tipo, link}} dos anúncios `ids` (campos mais recentes)."""
    ids, saida, ref = sorted(set(int(i) for i in ids)), {}, {}
    for i in range(0, len(ids), 100):
        consulta = banco.cliente.table("anuncios_completos").select("id,texto,periodo_legal,c_tipo,link,c_criado_em")
        for l in _todas(consulta.in_("id", ids[i:i + 100]).order("id")):
            if l["id"] not in ref or (l.get("c_criado_em") or "") > ref[l["id"]]:
                ref[l["id"]] = l.get("c_criado_em") or ""
                saida[l["id"]] = {"texto": l.get("texto") or "", "periodo": periodo_curto(l.get("periodo_legal")),
                                  "tipo": l.get("c_tipo"), "link": l.get("link")}
    return saida


def _por_anuncio(conferencias, quem=None):
    """{anuncio_id: {campo: valor}}; com vários conferentes no mesmo campo vale o rótulo mais antigo."""
    saida = {}
    for c in sorted(conferencias, key=lambda c: (str(c.get("criado_em")), c.get("id", 0))):
        if quem is None or c["quem"] == quem:
            saida.setdefault(c["anuncio_id"], {}).setdefault(c["campo"], c["valor"])
    return saida


def montar_gold(info, conferencias, quem=None):
    """Os rótulos no formato do gold ([{id, periodo, tipo, texto, rotulos}], como `validacao.comparar` espera).

    Só entram anúncios com `info` e período conhecido, que não foram marcados como lixo e têm algum rótulo de campo.
    O tipo é o `tipo_correto` do conferente (ou o do código, se ele não corrigiu). `quem` limita aos rótulos de uma pessoa."""
    gold = []
    for anuncio_id, rotulos in sorted(_por_anuncio(conferencias, quem).items()):
        a = info.get(anuncio_id)
        if a is None or not a["periodo"] or rotulos.get("nao_e_anuncio"):
            continue
        tipo = rotulos.get("tipo_correto") or a["tipo"]
        campos_do_item = {c: rotulos[c] for c in campos_do_tipo(tipo) if c in rotulos}
        if campos_do_item:
            gold.append({"id": anuncio_id, "periodo": a["periodo"], "tipo": tipo, "texto": a["texto"],
                         "rotulos": campos_do_item})
    return gold


def tabela_metricas(gold):
    """Precisão e cobertura de cada campo (com Wilson de 95%), no total e por período: um DataFrame.

    Colunas: campo, periodo, n, precisao, prec_baixo, prec_alto, cobertura, cob_baixo, cob_alto. Nos campos de acerto
    (idade e sexo, entre os que o rótulo e o código têm) só a precisão tem sentido."""
    comparacao = validacao.comparar(gold)
    linhas = []
    for campo in validacao.CAMPOS:
        for periodo in [validacao.TOTAL, *validacao.PERIODOS]:
            c = comparacao[campo].get(periodo)
            if c is None:
                continue
            m = validacao.metricas(c)
            cob = (float("nan"),) * 3 if campo.endswith("_acerto") else m["cobertura"]
            linhas.append({"campo": campo, "periodo": periodo, "n": m["n"],
                           "precisao": m["precisao"][0], "prec_baixo": m["precisao"][1], "prec_alto": m["precisao"][2],
                           "cobertura": cob[0], "cob_baixo": cob[1], "cob_alto": cob[2]})
    return pd.DataFrame(linhas, columns=["campo", "periodo", "n", "precisao", "prec_baixo", "prec_alto",
                                         "cobertura", "cob_baixo", "cob_alto"])


def formatar_intervalo(valor, baixo, alto):
    """'83% (74%–90%)'; '–' se o valor não existe (denominador zero)."""
    if valor != valor:
        return "–"
    return f"{valor:.0%} ({baixo:.0%}–{alto:.0%})"


def _normalizar_rotulo(campo, valor):
    if campo == "nacoes":
        return tuple(sorted({validacao._simples(str(n)) for n in valor or []}))
    if campo == "idade":
        return validacao._intervalo_rotulado(valor)
    return valor


def concordancia(conferencias):
    """Concordância entre conferentes nos mesmos anúncios, por campo: [{campo, pares, concordam, pct}].

    Cada par de pessoas que rotulou o mesmo campo do mesmo anúncio é um par. Sem pares, a lista é vazia."""
    por = {}
    for c in conferencias:
        por.setdefault((c["anuncio_id"], c["campo"]), {})[c["quem"]] = _normalizar_rotulo(c["campo"], c["valor"])
    contagem = {}
    for (_, campo), valores in por.items():
        v = list(valores.values())
        for i in range(len(v)):
            for j in range(i + 1, len(v)):
                c = contagem.setdefault(campo, [0, 0])
                c[0] += 1
                c[1] += v[i] == v[j]
    return [{"campo": campo, "pares": n, "concordam": k, "pct": k / n} for campo, (n, k) in sorted(contagem.items())]


def progresso(banco, quem):
    """Quanto `quem` já rotulou: {total, lixo, por_periodo, por_tipo} (contagens de anúncios)."""
    confs = banco.conferencias(quem)
    info = info_anuncios(banco, {c["anuncio_id"] for c in confs})
    por = _por_anuncio(confs)
    saida = {"total": 0, "lixo": 0, "por_periodo": Counter(), "por_tipo": Counter()}
    for anuncio_id, rotulos in por.items():
        a = info.get(anuncio_id)
        if rotulos.get("nao_e_anuncio"):
            saida["lixo"] += 1
        elif a:
            saida["total"] += 1
            saida["por_periodo"][a["periodo"] or SEM_ANO] += 1
            saida["por_tipo"][rotulos.get("tipo_correto") or a["tipo"] or "sem tipo"] += 1
    return saida


def comparar_com_o_codigo(texto, tipo, rotulos):
    """Linhas [{campo, rotulo, codigo, confere}] do que a pessoa respondeu contra o que o código extrai do texto."""
    ext = validacao.extrair_para_comparar(texto)
    linhas = []
    for campo in campos_do_tipo(tipo):
        r, c = rotulos.get(campo), ext[campo]
        if campo == "nacoes":
            igual = bool(r) == bool(c)
        elif campo == "idade":
            real, achada = validacao._intervalo_rotulado(r), c
            igual = (real is None) == (achada is None) and (real is None or real[0] - validacao.TOLERANCIA_IDADE
                                                            <= achada[0] <= real[1] + validacao.TOLERANCIA_IDADE)
        elif campo == "sexo":  # como `validacao`: tem sexo (f ou m) nos dois e, se tem, é o mesmo
            igual = (r in ("f", "m")) == (c in ("f", "m")) and (r not in ("f", "m") or r == c)
        else:
            igual = r == c
        linhas.append({"campo": campo, "rotulo": r, "codigo": c, "confere": bool(igual)})
    return linhas


# --- Captura guiada ---

ESTADO_PADRAO = {"rodando": False, "aguardando_codigo": False, "imagem": None, "pagina": None, "capturadas": 0,
                 "erros": 0, "quem": None, "atualizado_em": None}
SEM_SINAL = 180  # segundos sem atualizar o estado para dizer que o processo parou de responder
_BIB = re.compile(r"^[\w.\-]+$")


def caminho_captura(nome):
    """Arquivo do protocolo da captura em `config.CAPTURA_DIR` (estado.json, codigo.txt, captcha.png, captura.log)."""
    return Path(config.CAPTURA_DIR) / nome


def ler_estado(caminho=None):
    """O estado da captura (dict com todas as chaves de `ESTADO_PADRAO`); None se não há arquivo ou ele não se lê."""
    try:
        bruto = json.loads(Path(caminho or caminho_captura("estado.json")).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(bruto, dict):
        return None
    estado = {**ESTADO_PADRAO, **{k: v for k, v in bruto.items() if k in ESTADO_PADRAO}}
    for chave in ("capturadas", "erros"):
        try:
            estado[chave] = int(estado[chave])
        except (TypeError, ValueError):
            estado[chave] = 0
    estado["rodando"], estado["aguardando_codigo"] = bool(estado["rodando"]), bool(estado["aguardando_codigo"])
    return estado


def sem_sinal(estado, agora=None, limite=SEM_SINAL):
    """Diz se um estado "rodando" parou de ser atualizado (processo morto sem avisar)."""
    try:
        ultima = datetime.fromisoformat(estado["atualizado_em"])
    except (TypeError, ValueError, KeyError):
        return False
    return (agora or datetime.now()).timestamp() - ultima.timestamp() > limite


def _gravar_atomico(caminho, texto):
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_name(caminho.name + ".tmp")
    temporario.write_text(texto, encoding="utf-8")
    os.replace(temporario, caminho)


def escrever_codigo(texto):
    """Grava em codigo.txt o código que a pessoa digitou (nada além disso). ValueError se está vazio."""
    texto = (texto or "").strip()
    if not texto:
        raise ValueError("digite o código que aparece na imagem")
    _gravar_atomico(caminho_captura("codigo.txt"), texto)


def pedir_outra_imagem():
    """Grava em codigo.txt só uma quebra de linha: o processo troca a imagem do CAPTCHA."""
    _gravar_atomico(caminho_captura("codigo.txt"), "\n")


def requisitos_captura():
    """(faltas, avisos): `Item`s de `hdb.ambiente`. Com faltas (playwright, pytesseract/cv2, Tesseract) não se captura."""
    faltas = [i for i in ambiente.verificar_pacotes() if i.nome.startswith("Extra «captura") and i.estado != ambiente.OK]
    tesseract = ambiente.verificar_tesseract()
    if tesseract.estado != ambiente.OK:
        faltas.append(tesseract)
    navegador = ambiente.verificar_navegador()
    return faltas, ([navegador] if navegador.estado != ambiente.OK else [])


def validar_acervo(bib, termo=None, obrigatorio=False):
    """Mensagem de erro para o acervo (e o termo, se obrigatório); None se está certo."""
    if not _BIB.match((bib or "").strip()):
        return "informe o código do acervo (bib), ex.: 364568_04"
    if obrigatorio and not (termo or "").strip():
        return "informe o termo"
    return None


def _base_comando(modo):
    return [sys.executable, "-m", "hdb", "--banco", modo or os.environ.get("HDB_BANCO") or "local"]


def comando_buscar(bib, termo, limite=None, modo=None):
    """`python -m hdb buscar ...` (lista de argumentos, sem shell)."""
    comando = [*_base_comando(modo), "buscar", "--bib", bib.strip(), "--termo", termo.strip()]
    return comando + (["--limite", str(int(limite))] if limite else [])


def comando_capturar(quem, bib=None, termo=None, max_paginas=config.MAX_PAGINAS, aleatorio=False, modo=None):
    """`python -m hdb capturar --modo app ...`; o CAPTCHA é sempre digitado por uma pessoa na página."""
    comando = [*_base_comando(modo), "capturar", "--modo", "app", "--quem", quem.strip(), "--max-paginas", str(int(max_paginas))]
    if (bib or "").strip():
        comando += ["--bib", bib.strip()]
    if (termo or "").strip():
        comando += ["--termo", termo.strip()]
    return comando + (["--aleatorio"] if aleatorio else [])


def ambiente_do_subprocesso():
    """O ambiente atual, com o pacote `hdb` no caminho e a saída sem buffer (para o log andar)."""
    raiz_do_pacote = str(Path(__file__).resolve().parents[2])
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [raiz_do_pacote, env.get("PYTHONPATH")]))
    return env


def executar_busca(comando, timeout=3600):
    """Roda a busca e devolve (código de saída, saída); a busca faz pedidos à BN, sem CAPTCHA, com pausas fixas."""
    r = subprocess.run(comando, capture_output=True, text=True, cwd=str(config.RAIZ), env=ambiente_do_subprocesso(),
                       timeout=timeout)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def iniciar_captura(comando):
    """Inicia a captura em segundo plano, com a saída em data/captura/captura.log. Devolve o processo."""
    log = caminho_captura("captura.log")
    log.parent.mkdir(parents=True, exist_ok=True)
    for velho in ("estado.json", "codigo.txt"):  # nada da captura anterior (nem código esquecido) vale para esta
        caminho_captura(velho).unlink(missing_ok=True)
    with open(log, "w", encoding="utf-8") as saida:
        return subprocess.Popen(comando, stdout=saida, stderr=subprocess.STDOUT, cwd=str(config.RAIZ),
                                env=ambiente_do_subprocesso())


def parar_captura(processo):
    """Manda SIGINT (como o Ctrl+C do terminal): as páginas reservadas voltam para a fila. False se já terminou."""
    if processo is None or processo.poll() is not None:
        return False
    processo.send_signal(signal.SIGINT)
    return True


def ultimas_linhas(n=15):
    """As últimas `n` linhas do log da captura (vazio se não há)."""
    try:
        return "\n".join(caminho_captura("captura.log").read_text(encoding="utf-8", errors="replace").splitlines()[-n:])
    except OSError:
        return ""
