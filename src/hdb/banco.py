"""Banco das páginas, ocorrências e textos: SQLite local (padrão), Supabase compartilhado, memória nos testes.

As classes têm a mesma interface (`BancoSQLite` está em banco_sqlite.py; `abrir_banco` escolhe pela configuração). `BancoMemoria` reproduz a semântica das funções SQL de
db/schema.sql (reserva sem repetição, novas tentativas, reserva expirada), para os testes
rodarem sem rede.
"""
import hashlib
import json
import os
import random
import re
import time
from datetime import datetime, timedelta

import httpx
from dotenv import load_dotenv

from hdb import config
from hdb.palavras import comprimir_palavras, descomprimir_palavras


def _int(valor):
    """Número inteiro de um valor vindo de CSV, HTML ou JSON; None se vazio."""
    return int(valor) if valor not in (None, "") else None


def _dados_pagina(linha):
    """Campos da tabela `paginas` a partir de uma linha da busca (ou do .json de uma captura)."""
    return {"bib": str(linha["bib"]), "pagina_fisica": int(linha["pagina_fisica"]),
            "ano": _int(linha.get("ano")), "edicao": linha.get("edicao"),
            "pagina": linha.get("pagina"), "link": linha.get("link")}


def _dados_sucesso(ocr, segundos):
    """Campos de `textos_ocr` e o tempo total, na forma que as duas classes usam."""
    return {"motor": ocr["motor"], "texto": ocr["texto"], "confianca": ocr["confianca"],
            "colunas": ocr["colunas"], "segundos_ocr": ocr["segundos"], "segundos": segundos}


def anos_da_decada(periodo):
    """(início, fim) da década de um período como "1850 - 1859"; None se o texto não tem dois anos."""
    m = re.search(r"(\d{4})\D+(\d{4})", periodo)
    return (int(m.group(1)), int(m.group(2))) if m else None


def cobre_mais_que_a_decada(periodo, ano_inicio, ano_fim):
    """O acervo começa antes ou termina depois do período? None se algum dos anos é desconhecido."""
    decada = anos_da_decada(periodo)
    if decada is None or ano_inicio is None or ano_fim is None:
        return None
    return ano_inicio < decada[0] or ano_fim > decada[1]


def periodo_legal_do_ano(ano):
    """Período legal de um ano, como a view `anuncios_completos` (por ano; 1831, 1850 e 1871 abrem o período seguinte)."""
    if ano is None:
        return None
    for limite, nome in ((1831, "antes de 1831"), (1850, "1831–1850 (Feijó → Eusébio)"),
                         (1871, "1850–1871 (Eusébio → Ventre Livre)"), (1889, "1871–1888 (Ventre Livre → Áurea)")):
        if ano < limite:
            return nome
    return "depois de 1888"


def _agora_iso():
    return datetime.now().isoformat(sep=" ")


def _periodo_curto(periodo):
    """'1850–1871 (Eusébio → ...)' vira '1850–1871'; nulo fica nulo."""
    return None if not periodo else (periodo if periodo.startswith("antes") else periodo.split(" ")[0])


def _candidato(linha):
    """Anúncio a conferir: só o texto, o período, o tipo do código (para escolher o formulário) e o link."""
    return {"id": linha["id"], "texto": linha.get("texto") or "", "periodo": _periodo_curto(linha.get("periodo_legal")),
            "tipo": linha.get("c_tipo"), "link": linha.get("link"), "bib": linha.get("bib"),
            "pagina_fisica": linha.get("pagina_fisica")}


def _rodizio(candidatos, limite, semente=0, periodo=None, tipo=None):
    """Até `limite` candidatos em ordem pseudoaleatória estável pela `semente`, em rodízio entre os períodos
    (um de cada período por rodada), depois de filtrar por `periodo` e `tipo`."""
    grupos = {}
    for c in candidatos:
        if (periodo and c["periodo"] != periodo) or (tipo and c["tipo"] != tipo):
            continue
        grupos.setdefault(c["periodo"] or "", []).append(c)
    sorteio = lambda c: hashlib.md5(f"{semente}:{c['id']}".encode()).hexdigest()
    filas = [sorted(g, key=sorteio) for _, g in sorted(grupos.items())]
    saida = []
    for rodada in range(max((len(f) for f in filas), default=0)):
        saida += [f[rodada] for f in filas if rodada < len(f)]
    return saida[:max(int(limite), 0)]


ESPERAS = (1, 3)  # segundos antes da 2ª e da 3ª tentativa (3 tentativas no total)
_ERROS_DE_REDE = (httpx.ReadTimeout, httpx.ConnectTimeout, httpx.RemoteProtocolError)


def _status_http(erro):
    """Código HTTP de um erro do cliente (httpx ou PostgREST), ou None se não há."""
    resposta = getattr(erro, "response", None)
    for valor in (getattr(resposta, "status_code", None), getattr(erro, "status", None), getattr(erro, "code", None)):
        if isinstance(valor, int) or (isinstance(valor, str) and valor.isdigit() and len(valor) == 3):
            return int(valor)
    return None


def _retentavel(erro):
    """Só falha passageira: tempo esgotado, conexão cortada, HTTP 5xx ou 429. Erro 4xx (SQL, permissão) não."""
    if isinstance(erro, _ERROS_DE_REDE):
        return True
    status = _status_http(erro)
    return status is not None and (status >= 500 or status == 429)


def _com_tentativas(chamar, esperas=ESPERAS):
    """Executa `chamar()`; nas falhas passageiras espera `esperas[i]` s e tenta de novo (len(esperas)+1 vezes)."""
    for espera in esperas:
        try:
            return chamar()
        except Exception as erro:
            if not _retentavel(erro):
                raise
            time.sleep(espera)
    return chamar()


class _Retentando:
    """Envolve o cliente do Supabase: todo `.execute()` da cadeia de consulta é refeito nas falhas passageiras."""

    def __init__(self, objeto, banco):
        self._objeto, self._banco = objeto, banco

    def __getattr__(self, nome):
        atributo = getattr(self._objeto, nome)
        if nome == "execute":
            return lambda *a, **k: _com_tentativas(lambda: atributo(*a, **k), self._banco._espera)
        if callable(atributo):
            return lambda *a, **k: _Retentando(atributo(*a, **k), self._banco)
        return atributo


VERSOES_ANUNCIOS = ("v2", "v2t")  # v2 = segmentação com posições; v2t = a partir do texto do OCR (hdb.anuncios_texto)


def _versoes(versao_anuncios):
    """Versões a ler: "v2" (a padrão) vale também para "v2t"; outra string vale só ela; tupla/lista vale como veio."""
    if isinstance(versao_anuncios, str):
        return VERSOES_ANUNCIOS if versao_anuncios == VERSOES_ANUNCIOS[0] else (versao_anuncios,)
    return tuple(versao_anuncios)


def _melhor_texto(leituras):
    """(texto, confianca) da leitura de maior confiança; (None, None) sem leituras."""
    if not leituras:
        return None, None
    melhor = max(leituras, key=lambda t: t.get("confianca") or 0)
    return melhor["texto"], melhor["confianca"]


def _todas(consulta, tamanho=1000):
    """Todas as linhas de uma consulta ordenada; a API devolve no máximo 1000 por chamada (cada uma com novas tentativas)."""
    linhas, inicio = [], 0
    while True:
        lote = consulta.range(inicio, inicio + tamanho - 1).execute().data
        linhas += lote
        if len(lote) < tamanho:
            return linhas
        inicio += tamanho


class BancoSupabase:
    """Acesso ao Supabase com a chave secreta (ignora RLS), lida do .env.

    As chamadas ao banco são refeitas (até 3 tentativas; esperas em `_espera`) em tempo esgotado, conexão cortada e
    HTTP 5xx/429; erros 4xx sobem direto."""

    _espera = ESPERAS

    @property
    def cliente(self):
        return _Retentando(self._cliente, self)

    @cliente.setter
    def cliente(self, valor):
        self._cliente = valor

    def __init__(self):
        from supabase import create_client

        load_dotenv(config.RAIZ / ".env")
        url, chave = os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_SECRET_KEY")
        faltam = [n for n, v in (("SUPABASE_URL", url), ("SUPABASE_SECRET_KEY", chave)) if not v]
        if faltam:
            raise RuntimeError(f"faltam {' e '.join(faltam)} no arquivo {config.RAIZ / '.env'} "
                               "(ver README, seção Banco e captura)")
        self._cliente = create_client(url, chave)

    def _rpc(self, nome, **params):
        return self.cliente.rpc(nome, params).execute().data

    def garantir_acervo(self, bib, nome):
        self.cliente.table("acervos").upsert(
            {"bib": str(bib), "nome": nome}, on_conflict="bib", ignore_duplicates=True).execute()

    def pagina(self, bib, pagina_fisica):
        """A página como {id, bib, pagina_fisica, status}, ou None se não existe."""
        dados = (self.cliente.table("paginas").select("id,bib,pagina_fisica,status")
                 .eq("bib", str(bib)).eq("pagina_fisica", int(pagina_fisica)).limit(1).execute().data)
        return dados[0] if dados else None

    def garantir_pagina(self, linha):
        """Cria a página como pendente se não existir (sem mexer na que existe). Devolve a página."""
        self.garantir_acervo(linha["bib"], linha.get("acervo"))
        dados = _dados_pagina(linha)
        self.cliente.table("paginas").upsert(
            dados, on_conflict="bib,pagina_fisica", ignore_duplicates=True).execute()
        return self.pagina(dados["bib"], dados["pagina_fisica"])

    def registrar_ocorrencia(self, linha):
        """Grava a página (pendente, se nova) e a ocorrência `linha` (colunas dos CSVs da busca)."""
        pagina = self.garantir_pagina(linha)
        self.cliente.table("ocorrencias").upsert(
            {"pagina_id": pagina["id"], "bib": str(linha["bib"]), "termo": linha["termo"],
             "posicao": int(linha["ocorrencia"]), "total": _int(linha.get("total_ocorrencias"))},
            on_conflict="bib,termo,posicao", ignore_duplicates=True).execute()

    def paginas_antes_do_ano(self, bib, ano):
        """Ids das páginas ainda por capturar (pendentes ou com erro) de `bib` com ano anterior a `ano`.

        Servem de `excluir` na reserva: assim a captura pede só os anos de `ano` em diante, sem filtro novo no SQL."""
        consulta = self.cliente.table("paginas").select("id").lt("ano", int(ano)).in_("status", ["pendente", "erro"])
        if bib:
            consulta = consulta.eq("bib", str(bib))
        return [l["id"] for l in _todas(consulta.order("id"))]

    def paginas_por_ano(self, bib, termo):
        """{ano: {"ok": n, "total": n}} das páginas listadas dessa busca (ano None fica de fora)."""
        linhas = _todas(self.cliente.table("ocorrencias").select("id,pagina_id,paginas(ano,status)")
                        .eq("bib", str(bib)).eq("termo", termo).order("id"))
        vistas, anos = set(), {}
        for l in linhas:
            pg = l.get("paginas")
            if l["pagina_id"] in vistas or not pg or pg.get("ano") is None:
                continue
            vistas.add(l["pagina_id"])
            d = anos.setdefault(pg["ano"], {"ok": 0, "total": 0})
            d["total"] += 1
            d["ok"] += pg["status"] == "ok"
        return anos

    def contar_ocorrencias(self, bib, termo):
        resposta = (self.cliente.table("ocorrencias").select("id", count="exact", head=True)
                    .eq("bib", str(bib)).eq("termo", termo).execute())
        return resposta.count

    def reservar(self, quem, limite, bib=None, termo=None, aleatorio=False, excluir=(), equilibrar=False):
        """Reserva até `limite` páginas para `quem` (sem os ids de `excluir`); devolve a lista de dicts.

        Com `equilibrar`, sorteia uma página de cada ano por rodada (anos mal cobertos não ficam para trás)."""
        params = dict(p_quem=quem, p_limite=limite, p_bib=bib, p_termo=termo,
                      p_max_tentativas=config.MAX_TENTATIVAS, p_expira_min=config.RESERVA_MINUTOS,
                      p_excluir=list(excluir))
        if equilibrar:
            return self._rpc("reservar_paginas_equilibradas", **params)
        return self._rpc("reservar_paginas", p_aleatorio=aleatorio, **params)

    def registrar_sucesso(self, pagina_id, quem, largura, altura, nbytes, ocr, segundos, captchas):
        d = _dados_sucesso(ocr, segundos)
        self._rpc("registrar_sucesso", p_pagina_id=pagina_id, p_quem=quem, p_largura=largura,
                  p_altura=altura, p_bytes=nbytes, p_motor=d["motor"], p_texto=d["texto"],
                  p_confianca=d["confianca"], p_colunas=d["colunas"],
                  p_segundos_ocr=d["segundos_ocr"], p_segundos=segundos, p_captchas=captchas)

    def registrar_reprocesso(self, pagina_id, quem, largura, altura, nbytes, ocr):
        d = _dados_sucesso(ocr, ocr["segundos"])
        self._rpc("registrar_reprocesso", p_pagina_id=pagina_id, p_quem=quem, p_largura=largura,
                  p_altura=altura, p_bytes=nbytes, p_motor=d["motor"], p_texto=d["texto"],
                  p_confianca=d["confianca"], p_colunas=d["colunas"], p_segundos_ocr=d["segundos_ocr"])

    def textos(self, pagina_id):
        """As leituras da página como [{motor, confianca, texto, criado_em}]."""
        return (self.cliente.table("textos_ocr").select("motor,confianca,texto,criado_em")
                .eq("pagina_id", pagina_id).execute().data)

    def registrar_anuncios(self, pagina_id, versao, anuncios):
        """Substitui os anúncios da página nessa versão pelos de `anuncios`. Devolve quantos ficaram."""
        return self._rpc("registrar_anuncios", p_pagina_id=pagina_id, p_versao=versao, p_anuncios=anuncios)

    def anuncios(self, pagina_id, versao=None):
        """Os anúncios da página (de uma versão, ou de todas) em ordem de leitura."""
        consulta = self.cliente.table("anuncios").select("*").eq("pagina_id", pagina_id)
        if versao is not None:
            consulta = consulta.eq("versao", versao)
        return consulta.order("versao").order("ordem").execute().data

    def paginas_com_anuncios(self, versao):
        """O conjunto de `pagina_id` que já têm anúncios gravados nessa versão."""
        linhas = _todas(self.cliente.table("anuncios").select("id,pagina_id").eq("versao", versao).order("id"))
        return {l["pagina_id"] for l in linhas}

    def paginas_sem_anuncios(self, versao_anuncios="v2"):
        """`pagina_id`s (ordenados) com status 'ok' e texto do OCR que não têm anúncios de nenhuma das versões
        (`versao_anuncios` e, se for "v2", também "v2t"); são as candidatas à segmentação só pelo texto."""
        ok = {l["id"] for l in _todas(self.cliente.table("paginas").select("id").eq("status", "ok").order("id"))}
        com_texto = {l["pagina_id"] for l in _todas(self.cliente.table("textos_ocr").select("pagina_id")
                                                    .order("pagina_id"))}
        feitas = set()
        for v in _versoes(versao_anuncios):
            feitas |= self.paginas_com_anuncios(v)
        return sorted((ok & com_texto) - feitas)

    def texto_da_pagina(self, pagina_id):
        """(texto, confianca) da leitura de maior confiança da página; (None, None) se não há."""
        return _melhor_texto(self.textos(pagina_id))

    def registrar_palavras(self, pagina_id, dados):
        """Grava (ou substitui) as palavras do OCR da página; `dados` = {largura, altura, palavras}."""
        self._rpc("registrar_palavras", p_pagina_id=pagina_id, p_largura=dados["largura"],
                  p_altura=dados["altura"], p_palavras_gz=comprimir_palavras(dados), p_n=len(dados["palavras"]))

    def palavras_da_pagina(self, pagina_id):
        """{largura, altura, palavras} da página, ou None se não há palavras gravadas."""
        linhas = (self.cliente.table("paginas_palavras").select("largura,altura,palavras_gz")
                  .eq("pagina_id", pagina_id).limit(1).execute().data)
        if not linhas:
            return None
        return descomprimir_palavras(linhas[0]["palavras_gz"], linhas[0]["largura"], linhas[0]["altura"])

    def paginas_com_palavras(self):
        """O conjunto de `pagina_id` que já têm palavras gravadas."""
        return {l["pagina_id"] for l in _todas(self.cliente.table("paginas_palavras").select("pagina_id")
                                               .order("pagina_id"))}

    def anuncios_para_campos(self, versao_anuncios):
        """Todos os anúncios da versão como [{id, titulo, abertura, texto}], por id ("v2" inclui "v2t"; ver `_versoes`)."""
        return _todas(self.cliente.table("anuncios").select("id,titulo,abertura,texto")
                      .in_("versao", list(_versoes(versao_anuncios))).order("id"))

    def registrar_campos(self, versao, campos):
        """Grava (upsert por anúncio e versão) as linhas [{anuncio_id, tipo, ...}]. Devolve quantas."""
        return self._rpc("registrar_campos", p_versao=versao, p_campos=campos)

    def anuncios_para_corpus(self, versao_campos):
        """Anúncios com campos dessa versão como [{id, texto, confianca, ano, periodo_legal, c_tipo}], por id."""
        return _todas(self.cliente.table("anuncios_completos").select("id,texto,confianca,ano,periodo_legal,c_tipo")
                      .eq("c_versao", versao_campos).order("id"))

    def registrar_corpus(self, versao, linhas):
        """Grava (upsert por anúncio e versão) as linhas [{anuncio_id, texto_padrao, n_palavras}]. Devolve quantas."""
        return self._rpc("registrar_corpus", p_versao=versao, p_linhas=linhas)

    def ids_do_corpus(self, versao):
        """Os `anuncio_id` gravados no corpus dessa versão."""
        return [l["anuncio_id"] for l in _todas(self.cliente.table("anuncio_corpus").select("anuncio_id")
                                                .eq("versao", versao).order("anuncio_id"))]

    def remover_do_corpus(self, versao, ids):
        """Apaga do corpus dessa versão os anúncios `ids` (os que deixaram de ser selecionados). Devolve quantos."""
        ids = list(ids)
        for i in range(0, len(ids), 100):
            self.cliente.table("anuncio_corpus").delete().eq("versao", versao).in_("anuncio_id", ids[i:i + 100]).execute()
        return len(ids)

    def anuncios_do_corpus(self, versao_corpus):
        """Anúncios do corpus como [{id, texto_padrao, periodo_legal, c_tipo, c_sexo, c_idade_min, ano}], por id."""
        corpus = _todas(self.cliente.table("anuncio_corpus").select("anuncio_id,texto_padrao")
                        .eq("versao", versao_corpus).order("anuncio_id"))
        colunas = "id,periodo_legal,c_tipo,c_sexo,c_idade_min,ano,c_criado_em"
        por_id = {}
        for i in range(0, len(corpus), 100):
            ids = [c["anuncio_id"] for c in corpus[i:i + 100]]
            for l in _todas(self.cliente.table("anuncios_completos").select(colunas).in_("id", ids).order("id")):
                antigo = por_id.get(l["id"])  # várias versões de campos: fica a mais recente
                if antigo is None or (l.get("c_criado_em") or "") > (antigo.get("c_criado_em") or ""):
                    por_id[l["id"]] = l
        return [{"id": c["anuncio_id"], "texto_padrao": c["texto_padrao"],
                 **{k: por_id.get(c["anuncio_id"], {}).get(k)
                    for k in ("periodo_legal", "c_tipo", "c_sexo", "c_idade_min", "ano")}} for c in corpus]

    def registrar_topicos(self, modelo, palavras, misturas):
        """Grava o modelo, as palavras por tópico e as misturas por anúncio; regravar a versão substitui tudo."""
        return self._rpc("registrar_topicos", p_modelo=modelo, p_palavras=palavras, p_misturas=misturas)

    def registrar_erro(self, pagina_id, quem, etapa, erro, segundos, captchas):
        self._rpc("registrar_erro", p_pagina_id=pagina_id, p_quem=quem, p_etapa=etapa,
                  p_erro=erro, p_segundos=segundos, p_captchas=captchas)

    def registrar_acervo_periodo(self, local, periodo, posicao, nome_lista, bib=None, erro=None):
        """Grava (ou regrava) a posição da lista de periódicos de (local, período) com o bib descoberto ou o erro."""
        self.cliente.table("acervos_periodos").upsert(
            {"local": local, "periodo": periodo, "posicao": int(posicao), "nome_lista": nome_lista,
             "bib": bib, "erro": erro, "descoberto_em": datetime.now().isoformat()},
            on_conflict="local,periodo,posicao").execute()

    def acervos_do_periodo(self, local, periodo):
        """As posições já gravadas, em ordem, como [{posicao, nome_lista, bib, erro}]."""
        return _todas(self.cliente.table("acervos_periodos").select("posicao,nome_lista,bib,erro")
                      .eq("local", local).eq("periodo", periodo).order("posicao"))

    def acervo(self, bib):
        """{bib, nome, ano_inicio, ano_fim, total_paginas} do acervo, ou None."""
        dados = (self.cliente.table("acervos").select("bib,nome,ano_inicio,ano_fim,total_paginas")
                 .eq("bib", str(bib)).limit(1).execute().data)
        return dados[0] if dados else None

    def atualizar_acervo(self, bib, nome=None, ano_inicio=None, ano_fim=None, total_paginas=None):
        """Preenche só o que vier (o que for None fica como está)."""
        campos = {k: v for k, v in (("nome", nome), ("ano_inicio", ano_inicio), ("ano_fim", ano_fim),
                                    ("total_paginas", total_paginas)) if v is not None}
        if campos:
            self.cliente.table("acervos").update(campos).eq("bib", str(bib)).execute()

    def registrar_contagem(self, bib, termo, paginas, contado_em=None):
        """Grava (ou atualiza) em quantas páginas do acervo o termo aparece."""
        self.cliente.table("contagens").upsert(
            {"bib": str(bib), "termo": termo, "paginas": int(paginas),
             "contado_em": contado_em or datetime.now().isoformat()}, on_conflict="bib,termo").execute()

    def contagem(self, bib, termo):
        """Páginas com o termo no acervo, ou None se ainda não foi contado."""
        dados = (self.cliente.table("contagens").select("paginas")
                 .eq("bib", str(bib)).eq("termo", termo).limit(1).execute().data)
        return dados[0]["paginas"] if dados else None

    def panorama(self, local, periodo, termo):
        """As linhas da view `panorama` de (local, período, termo)."""
        return _todas(self.cliente.table("panorama").select("*").eq("local", local).eq("periodo", periodo)
                      .eq("termo", termo).order("posicao"))

    def relatorio(self):
        """Os números do relatório metodológico, agregados no banco (função `relatorio_coleta`)."""
        return self._rpc("relatorio_coleta")

    def liberar_reservas(self, quem):
        return self._rpc("liberar_reservas", p_quem=quem)

    def status(self):
        return self._rpc("resumo_status")

    # --- conferência (rótulos do grupo) ---

    def registrar_conferencia(self, anuncio_id, campo, valor, quem):
        """Grava (upsert por anúncio, campo e quem) o rótulo `valor` (bool, texto, lista, número, par ou None)."""
        self.cliente.table("conferencias").upsert(
            [{"anuncio_id": int(anuncio_id), "campo": campo, "valor": valor, "quem": quem, "criado_em": _agora_iso()}],
            on_conflict="anuncio_id,campo,quem").execute()

    def conferencias(self, quem=None):
        """Os rótulos como [{id, anuncio_id, campo, valor, quem, criado_em}], por id; só os de `quem` se dado."""
        consulta = self.cliente.table("conferencias").select("id,anuncio_id,campo,valor,quem,criado_em")
        if quem:
            consulta = consulta.eq("quem", quem)
        return _todas(consulta.order("id"))

    def anuncios_para_conferir(self, quem, limite, periodo=None, tipo=None, semente=0,
                               ignorar_conferidos_por_alguem=False):
        """Anúncios do corpus ainda não conferidos por `quem` ([{id, texto, periodo, tipo, link, bib, pagina_fisica}]),
        em ordem pseudoaleatória estável pela `semente` e em rodízio entre os períodos. Não traz o que o código extraiu
        além do tipo. Com `ignorar_conferidos_por_alguem`, também sai quem já foi conferido por outra pessoa."""
        feitos = {c["anuncio_id"] for c in self.conferencias(None if ignorar_conferidos_por_alguem else quem)}
        ids = [i for i in self.ids_do_corpus(config.VERSAO_CORPUS) if i not in feitos]
        por_id = {}
        colunas = "id,texto,periodo_legal,c_tipo,link,bib,pagina_fisica,c_criado_em"
        for i in range(0, len(ids), 100):
            for l in _todas(self.cliente.table("anuncios_completos").select(colunas).in_("id", ids[i:i + 100]).order("id")):
                antigo = por_id.get(l["id"])  # várias versões de campos: fica a mais recente
                if antigo is None or (l.get("c_criado_em") or "") > (antigo.get("c_criado_em") or ""):
                    por_id[l["id"]] = l
        return _rodizio([_candidato(l) for l in por_id.values()], limite, semente, periodo, tipo)


class BancoMemoria:
    """Mesma interface de `BancoSupabase`, em dicionários. `agora` permite simular o tempo."""

    def __init__(self, agora=datetime.now):
        self.agora = agora
        self.acervos = {}  # bib -> nome
        self.paginas = {}  # id -> dict
        self.ocorrencias = {}  # (bib, termo, posicao) -> dict
        self.leituras = {}  # (pagina_id, motor) -> dict
        self.tentativas = []
        self.lista_anuncios = {}  # (pagina_id, versao) -> lista de dicts
        self.palavras = {}  # pagina_id -> {largura, altura, palavras_gz, n_palavras}
        self.campos = {}  # (anuncio_id, versao) -> dict
        self.corpus = {}  # (anuncio_id, versao) -> dict
        self.topico_modelos = {}  # versao -> dict
        self.topico_palavras = {}  # (versao, topico, palavra) -> peso
        self.anuncio_topicos = {}  # (anuncio_id, versao, topico) -> proporcao
        self.proximo_anuncio = 1
        self.dados_acervos = {}  # bib -> {ano_inicio, ano_fim, total_paginas}
        self.periodos = {}  # (local, periodo, posicao) -> {nome_lista, bib, erro}
        self.contagens = {}  # (bib, termo) -> paginas
        self.rotulos = {}  # (anuncio_id, campo, quem) -> dict (a tabela conferencias)

    def garantir_acervo(self, bib, nome):
        self.acervos.setdefault(str(bib), nome)

    def pagina(self, bib, pagina_fisica):
        for p in self.paginas.values():
            if p["bib"] == str(bib) and p["pagina_fisica"] == int(pagina_fisica):
                return {c: p[c] for c in ("id", "bib", "pagina_fisica", "status")}
        return None

    def garantir_pagina(self, linha):
        self.garantir_acervo(linha["bib"], linha.get("acervo"))
        dados = _dados_pagina(linha)
        if not self.pagina(dados["bib"], dados["pagina_fisica"]):
            id_ = len(self.paginas) + 1
            self.paginas[id_] = {**dados, "id": id_, "status": "pendente", "tentativas": 0,
                                 "ultimo_erro": None, "etapa_erro": None, "reservada_por": None, "reservada_em": None}
        return self.pagina(dados["bib"], dados["pagina_fisica"])

    def registrar_ocorrencia(self, linha):
        pagina = self.garantir_pagina(linha)
        chave = (str(linha["bib"]), linha["termo"], int(linha["ocorrencia"]))
        self.ocorrencias.setdefault(chave, {"pagina_id": pagina["id"], "bib": chave[0], "termo": chave[1],
                                            "posicao": chave[2], "total": _int(linha.get("total_ocorrencias"))})

    def contar_ocorrencias(self, bib, termo):
        return sum(1 for b, t, _ in self.ocorrencias if b == str(bib) and t == termo)

    def paginas_antes_do_ano(self, bib, ano):
        return sorted(p["id"] for p in self.paginas.values()
                      if (not bib or p["bib"] == str(bib)) and p["ano"] is not None and int(p["ano"]) < int(ano)
                      and p["status"] in ("pendente", "erro"))

    def paginas_por_ano(self, bib, termo):
        ids = {o["pagina_id"] for o in self.ocorrencias.values() if o["bib"] == str(bib) and o["termo"] == termo}
        anos = {}
        for i in ids:
            p = self.paginas[i]
            if p["ano"] is None:
                continue
            d = anos.setdefault(p["ano"], {"ok": 0, "total": 0})
            d["total"] += 1
            d["ok"] += p["status"] == "ok"
        return anos

    def _elegivel(self, p):
        expirada = p["reservada_em"] is not None and p["reservada_em"] < (
            self.agora() - timedelta(minutes=config.RESERVA_MINUTOS))
        return (p["status"] == "pendente"
                or (p["status"] == "erro" and p["etapa_erro"] == "captura"
                    and p["tentativas"] < config.MAX_TENTATIVAS)
                or (p["status"] == "reservada" and expirada))

    def reservar(self, quem, limite, bib=None, termo=None, aleatorio=False, excluir=(), equilibrar=False):
        com_termo = {o["pagina_id"] for o in self.ocorrencias.values() if o["termo"] == termo}
        candidatas = [p for p in self.paginas.values() if self._elegivel(p) and p["id"] not in excluir
                      and (bib is None or p["bib"] == bib) and (termo is None or p["id"] in com_termo)]
        candidatas.sort(key=lambda p: (p["bib"], p["pagina_fisica"]))
        if aleatorio or equilibrar:
            random.shuffle(candidatas)
        if equilibrar:  # rodada = posição da página entre as do seu ano, já sorteadas; sort estável mantém o sorteio
            vistos = {}
            rodada = {}
            for p in candidatas:
                vistos[p["ano"]] = vistos.get(p["ano"], 0) + 1
                rodada[p["id"]] = vistos[p["ano"]]
            candidatas.sort(key=lambda p: rodada[p["id"]])
        escolhidas = candidatas[:limite]
        for p in escolhidas:
            p.update(status="reservada", reservada_por=quem, reservada_em=self.agora())
        return [{c: p[c] for c in ("id", "bib", "pagina_fisica", "ano", "edicao", "pagina", "link")}
                for p in escolhidas]

    def _tentativa(self, pagina_id, quem, status, etapa, segundos, captchas, erro=None):
        self.tentativas.append({"pagina_id": pagina_id, "quem": quem, "quando": self.agora(),
                                "status": status, "etapa": etapa, "segundos": segundos,
                                "captchas": captchas, "erro": erro})

    def _gravar_texto(self, pagina_id, d):
        self.leituras[(pagina_id, d["motor"])] = {
            "texto": d["texto"], "confianca": d["confianca"], "colunas": d["colunas"],
            "segundos": d["segundos_ocr"], "criado_em": self.agora()}

    def registrar_sucesso(self, pagina_id, quem, largura, altura, nbytes, ocr, segundos, captchas):
        d = _dados_sucesso(ocr, segundos)
        self._gravar_texto(pagina_id, d)
        self.paginas[pagina_id].update(
            status="ok", ultimo_erro=None, etapa_erro=None, reservada_por=None, reservada_em=None,
            largura=largura, altura=altura, bytes=nbytes, capturada_em=self.agora())
        self._tentativa(pagina_id, quem, "ok", "banco", segundos, captchas)

    def registrar_reprocesso(self, pagina_id, quem, largura, altura, nbytes, ocr):
        d = _dados_sucesso(ocr, ocr["segundos"])
        self._gravar_texto(pagina_id, d)
        p = self.paginas[pagina_id]
        if p["status"] != "ok":
            p.update(status="ok", ultimo_erro=None, etapa_erro=None, reservada_por=None, reservada_em=None,
                     largura=largura, altura=altura, bytes=nbytes,
                     capturada_em=p.get("capturada_em") or self.agora())
            self._tentativa(pagina_id, quem, "ok", "ocr", d["segundos_ocr"], 0)

    def textos(self, pagina_id):
        return [{"motor": motor, "confianca": t["confianca"], "texto": t["texto"], "criado_em": t["criado_em"]}
                for (id_, motor), t in self.leituras.items() if id_ == pagina_id]

    def registrar_anuncios(self, pagina_id, versao, anuncios):
        novos = []
        for a in anuncios:  # como no banco, cada anúncio gravado ganha um id novo
            novos.append({**a, "id": self.proximo_anuncio, "pagina_id": pagina_id, "versao": versao,
                          "criado_em": self.agora()})
            self.proximo_anuncio += 1
        self.lista_anuncios[(pagina_id, versao)] = novos
        return len(anuncios)

    def anuncios(self, pagina_id, versao=None):
        return [dict(a) for (id_, v), lista in sorted(self.lista_anuncios.items())
                if id_ == pagina_id and versao in (None, v) for a in sorted(lista, key=lambda a: a["ordem"])]

    def paginas_com_anuncios(self, versao):
        return {id_ for (id_, v), lista in self.lista_anuncios.items() if v == versao and lista}

    def paginas_sem_anuncios(self, versao_anuncios="v2"):
        feitas = set()
        for v in _versoes(versao_anuncios):
            feitas |= self.paginas_com_anuncios(v)
        com_texto = {id_ for (id_, _) in self.leituras}
        return sorted(i for i in com_texto if self.paginas.get(i, {}).get("status") == "ok" and i not in feitas)

    def texto_da_pagina(self, pagina_id):
        return _melhor_texto(self.textos(pagina_id))

    def registrar_palavras(self, pagina_id, dados):
        self.palavras[pagina_id] = {"largura": dados["largura"], "altura": dados["altura"],
                                    "palavras_gz": comprimir_palavras(dados), "n_palavras": len(dados["palavras"])}

    def palavras_da_pagina(self, pagina_id):
        p = self.palavras.get(pagina_id)
        return descomprimir_palavras(p["palavras_gz"], p["largura"], p["altura"]) if p else None

    def paginas_com_palavras(self):
        return set(self.palavras)

    def anuncios_para_campos(self, versao_anuncios):
        achados = [a for (_, v), lista in self.lista_anuncios.items() if v in _versoes(versao_anuncios) for a in lista]
        return [{k: a.get(k) for k in ("id", "titulo", "abertura", "texto")} for a in sorted(achados, key=lambda a: a["id"])]

    def registrar_campos(self, versao, campos):
        for c in campos:
            self.campos[(c["anuncio_id"], versao)] = {**c, "versao": versao, "criado_em": self.agora()}
        return len(campos)

    def anuncios_para_corpus(self, versao_campos):
        achados = []
        for (pagina_id, _), lista in self.lista_anuncios.items():
            ano = self.paginas.get(pagina_id, {}).get("ano")
            for a in lista:
                c = self.campos.get((a["id"], versao_campos))
                if c is not None:
                    achados.append({"id": a["id"], "texto": a.get("texto"), "confianca": a.get("confianca"), "ano": ano,
                                    "periodo_legal": periodo_legal_do_ano(ano), "c_tipo": c.get("tipo")})
        return sorted(achados, key=lambda a: a["id"])

    def registrar_corpus(self, versao, linhas):
        for l in linhas:
            self.corpus[(l["anuncio_id"], versao)] = {**l, "versao": versao, "criado_em": self.agora()}
        return len(linhas)

    def ids_do_corpus(self, versao):
        return sorted(i for (i, v) in self.corpus if v == versao)

    def remover_do_corpus(self, versao, ids):
        ids = list(ids)
        for i in ids:
            self.corpus.pop((i, versao), None)
        return len(ids)

    def anuncios_do_corpus(self, versao_corpus):
        ids = {a["id"]: self.paginas.get(pid, {}).get("ano") for (pid, _), lista in self.lista_anuncios.items() for a in lista}
        saida = []
        for (anuncio_id, v), c in sorted(self.corpus.items()):
            if v != versao_corpus:
                continue
            campos = [x for (i, _), x in sorted(self.campos.items()) if i == anuncio_id]
            campo = campos[-1] if campos else {}
            ano = ids.get(anuncio_id)
            saida.append({"id": anuncio_id, "texto_padrao": c.get("texto_padrao"), "periodo_legal": periodo_legal_do_ano(ano),
                          "c_tipo": campo.get("tipo"), "c_sexo": campo.get("sexo"),
                          "c_idade_min": campo.get("idade_min"), "ano": ano})
        return saida

    def registrar_topicos(self, modelo, palavras, misturas):
        versao = modelo["versao"]
        self.topico_modelos.pop(versao, None)
        for d in (self.topico_palavras, self.anuncio_topicos):
            for k in [k for k in d if k[0 if d is self.topico_palavras else 1] == versao]:
                del d[k]
        self.topico_modelos[versao] = {**modelo, "criado_em": self.agora()}
        for p in palavras:
            self.topico_palavras[(versao, p["topico"], p["palavra"])] = p["peso"]
        for m in misturas:
            self.anuncio_topicos[(m["anuncio_id"], versao, m["topico"])] = m["proporcao"]
        return len(misturas)

    def registrar_erro(self, pagina_id, quem, etapa, erro, segundos, captchas):
        p = self.paginas[pagina_id]
        p.update(status="erro", tentativas=p["tentativas"] + 1, ultimo_erro=erro, etapa_erro=etapa,
                 reservada_por=None, reservada_em=None)
        self._tentativa(pagina_id, quem, "erro", etapa, segundos, captchas, erro)

    def registrar_acervo_periodo(self, local, periodo, posicao, nome_lista, bib=None, erro=None):
        self.periodos[(local, periodo, int(posicao))] = {"nome_lista": nome_lista, "bib": bib, "erro": erro}

    def acervos_do_periodo(self, local, periodo):
        return [{"posicao": pos, **dados} for (l, p, pos), dados in sorted(self.periodos.items())
                if (l, p) == (local, periodo)]

    def acervo(self, bib):
        bib = str(bib)
        if bib not in self.acervos:
            return None
        return {"bib": bib, "nome": self.acervos[bib], "ano_inicio": None, "ano_fim": None,
                "total_paginas": None, **self.dados_acervos.get(bib, {})}

    def atualizar_acervo(self, bib, nome=None, ano_inicio=None, ano_fim=None, total_paginas=None):
        bib = str(bib)
        if bib not in self.acervos:
            return
        if nome is not None:
            self.acervos[bib] = nome
        novos = {"ano_inicio": ano_inicio, "ano_fim": ano_fim, "total_paginas": total_paginas}
        self.dados_acervos.setdefault(bib, {}).update({k: v for k, v in novos.items() if v is not None})

    def registrar_contagem(self, bib, termo, paginas, contado_em=None):
        self.contagens[(str(bib), termo)] = int(paginas)

    def contagem(self, bib, termo):
        return self.contagens.get((str(bib), termo))

    def panorama(self, local, periodo, termo):
        linhas = []
        for item in self.acervos_do_periodo(local, periodo):
            bib = item["bib"]
            paginas = self.contagem(bib, termo) if bib else None
            if paginas is None or bib not in self.acervos:
                continue
            a = self.acervo(bib)
            total = a["total_paginas"]
            linhas.append({
                "local": local, "periodo": periodo, "posicao": item["posicao"], "nome_lista": item["nome_lista"],
                "bib": bib, "nome": a["nome"], "ano_inicio": a["ano_inicio"], "ano_fim": a["ano_fim"],
                "total_paginas": total, "termo": termo, "paginas": paginas,
                "percentual": paginas / total if total else None,
                "cobre_mais_que_a_decada": cobre_mais_que_a_decada(periodo, a["ano_inicio"], a["ano_fim"])})
        return linhas

    def relatorio(self):
        """Mesmas chaves de `relatorio_coleta` (db/schema.sql), calculadas dos dicionários."""
        return {"gerado_em": self.agora().isoformat(), "buscas": self._rel_buscas(),
                "capturas": self._rel_capturas(), "ocr": self._rel_ocr(), "anuncios": self._rel_anuncios(),
                "campos": self._rel_campos(), "panorama": self._rel_panorama()}

    def _rel_buscas(self):
        grupos = {}
        for o in self.ocorrencias.values():
            grupos.setdefault((o["termo"], o["bib"]), []).append(o)
        saida = []
        for (termo, bib), lista in sorted(grupos.items()):
            paginas = {}
            for i in {o["pagina_id"] for o in lista}:
                status = self.paginas[i]["status"]
                paginas[status] = paginas.get(status, 0) + 1
            saida.append({"termo": termo, "bib": bib, "acervo": self.acervos.get(bib),
                          "total_servidor": max((o["total"] for o in lista if o["total"] is not None), default=None),
                          "listadas": len(lista), "primeira_coleta": None, "ultima_coleta": None,
                          "paginas": paginas})
        return saida

    def _rel_capturas(self):
        saida = []
        for quem in sorted({t["quem"] or "(sem nome)" for t in self.tentativas}):
            ts = [t for t in self.tentativas if (t["quem"] or "(sem nome)") == quem]
            erros = {}
            for t in ts:
                if t["status"] == "erro":
                    erros[t["etapa"]] = erros.get(t["etapa"], 0) + 1
            segundos = [t["segundos"] for t in ts if t["segundos"] is not None]
            saida.append({"quem": quem, "ok": sum(t["status"] == "ok" for t in ts), "erros": erros,
                          "captchas": sum(t["captchas"] for t in ts),
                          "segundos_medios": round(sum(segundos) / len(segundos), 1) if segundos else None,
                          "primeira": min(t["quando"] for t in ts).isoformat(),
                          "ultima": max(t["quando"] for t in ts).isoformat()})
        return saida

    def _rel_ocr(self):
        def media(valores):
            valores = [v for v in valores if v is not None]
            return round(sum(valores) / len(valores), 1) if valores else None

        motores = {}
        for (_, motor), t in self.leituras.items():
            motores.setdefault(motor, []).append(t["confianca"])
        atuais = {}  # a leitura mais recente de cada página
        for (pid, _), t in self.leituras.items():
            if pid not in atuais or t["criado_em"] > atuais[pid]["criado_em"]:
                atuais[pid] = t
        por_acervo = {}
        for pid, t in atuais.items():
            por_acervo.setdefault(self.paginas[pid]["bib"], []).append(t["confianca"])
        return {"motores": [{"motor": m, "paginas": len(c), "confianca_media": media(c)}
                            for m, c in sorted(motores.items())],
                "acervos": [{"bib": b, "acervo": self.acervos.get(b), "paginas": len(c),
                             "confianca_media": media(c)} for b, c in sorted(por_acervo.items())]}

    def _rel_anuncios(self):
        versoes = {}
        for (pid, versao), lista in self.lista_anuncios.items():
            v = versoes.setdefault(versao, {"total": 0, "largos": 0, "paginas": set()})
            v["total"] += len(lista)
            v["largos"] += sum(bool(a.get("largo")) for a in lista)
            v["paginas"].add(pid)
        return [{"versao": versao, "total": v["total"], "largos": v["largos"], "paginas": len(v["paginas"])}
                for versao, v in sorted(versoes.items())]

    def _rel_campos(self):
        saida = []
        for versao in sorted({v for _, v in self.campos}):
            cs = [c for (_, v), c in self.campos.items() if v == versao]
            por_tipo, por_sexo, nacoes = {}, {}, {}
            for c in cs:
                tipo, sexo = c.get("tipo") or "(sem tipo)", c.get("sexo") or "(sem sexo)"
                por_tipo[tipo] = por_tipo.get(tipo, 0) + 1
                por_sexo[sexo] = por_sexo.get(sexo, 0) + 1
                for n in c.get("nacoes") or []:
                    nacoes[n] = nacoes.get(n, 0) + 1
            top = sorted(nacoes.items(), key=lambda x: (-x[1], x[0]))[:10]
            saida.append({"versao": versao, "total": len(cs), "por_tipo": por_tipo, "por_sexo": por_sexo,
                          "com_idade": sum(c.get("idade_min") is not None for c in cs),
                          "com_nome": sum(bool(c.get("nomes")) for c in cs),
                          "com_recompensa": sum(bool(c.get("recompensa")) for c in cs),
                          "nacoes": [{"nacao": n, "n": q} for n, q in top]})
        return saida

    def _rel_panorama(self):
        grupos = {}
        for (local, periodo, _), d in self.periodos.items():
            g = grupos.setdefault((local, periodo), {"na_lista": 0, "com_bib": 0, "com_erro": 0})
            g["na_lista"] += 1
            g["com_bib"] += d["bib"] is not None
            g["com_erro"] += d["erro"] is not None
        termos = {}
        for (local, periodo, _), d in self.periodos.items():
            for (bib, termo), paginas in self.contagens.items():
                if bib == d["bib"]:
                    t = termos.setdefault((local, periodo, termo), {"bibs": set(), "paginas": 0})
                    if paginas > 0:
                        t["bibs"].add(bib)
                    t["paginas"] += paginas
        return {"periodos": [{"local": l, "periodo": p, **g} for (l, p), g in sorted(grupos.items())],
                "termos": [{"local": l, "periodo": p, "termo": t, "acervos": len(v["bibs"]),
                            "paginas": v["paginas"]} for (l, p, t), v in sorted(termos.items())]}

    def registrar_conferencia(self, anuncio_id, campo, valor, quem):
        antigo = self.rotulos.get((int(anuncio_id), campo, quem))
        self.rotulos[(int(anuncio_id), campo, quem)] = {
            "id": antigo["id"] if antigo else len(self.rotulos) + 1, "anuncio_id": int(anuncio_id), "campo": campo,
            "valor": json.loads(json.dumps(valor)), "quem": quem, "criado_em": self.agora().isoformat(sep=" ")}

    def conferencias(self, quem=None):
        return [dict(r) for r in sorted(self.rotulos.values(), key=lambda r: r["id"]) if quem in (None, r["quem"])]

    def anuncios_para_conferir(self, quem, limite, periodo=None, tipo=None, semente=0,
                               ignorar_conferidos_por_alguem=False):
        feitos = {r["anuncio_id"] for r in self.conferencias(None if ignorar_conferidos_por_alguem else quem)}
        por_id = {}
        for (pagina_id, _), lista in self.lista_anuncios.items():
            pagina = self.paginas.get(pagina_id, {})
            for a in lista:
                por_id[a["id"]] = {**a, "ano": pagina.get("ano"), "link": pagina.get("link"), "bib": pagina.get("bib"),
                                   "pagina_fisica": pagina.get("pagina_fisica")}
        candidatos = []
        for anuncio_id in self.ids_do_corpus(config.VERSAO_CORPUS):
            a = por_id.get(anuncio_id)
            if a is None or anuncio_id in feitos:
                continue
            campos = [c for (i, _), c in sorted(self.campos.items(), key=lambda kv: kv[1]["criado_em"]) if i == anuncio_id]
            candidatos.append(_candidato({**a, "periodo_legal": periodo_legal_do_ano(a["ano"]),
                                          "c_tipo": campos[-1].get("tipo") if campos else None}))
        return _rodizio(candidatos, limite, semente, periodo, tipo)

    def liberar_reservas(self, quem):
        minhas = [p for p in self.paginas.values() if p["status"] == "reservada" and p["reservada_por"] == quem]
        for p in minhas:
            p.update(status="pendente", reservada_por=None, reservada_em=None)
        return len(minhas)

    def status(self):
        def contar(paginas):
            c = {}
            for p in paginas:
                c[p["status"]] = c.get(p["status"], 0) + 1
            return c

        paginas = list(self.paginas.values())
        termos = {o["termo"] for o in self.ocorrencias.values()}
        erros = sorted((t for t in self.tentativas if t["status"] == "erro"),
                       key=lambda t: t["quando"], reverse=True)[:10]
        captchas = sum(t["captchas"] for t in self.tentativas)
        oks = sum(1 for t in self.tentativas if t["status"] == "ok")
        return {
            "por_status": contar(paginas),
            "por_acervo": {b: contar(p for p in paginas if p["bib"] == b)
                           for b in sorted({p["bib"] for p in paginas})},
            "por_termo": {t: contar(self.paginas[i] for i in
                                    {o["pagina_id"] for o in self.ocorrencias.values() if o["termo"] == t})
                          for t in sorted(termos)},
            "ultimos_erros": [{"bib": self.paginas[t["pagina_id"]]["bib"],
                               "pagina_fisica": self.paginas[t["pagina_id"]]["pagina_fisica"],
                               "etapa": t["etapa"], "erro": t["erro"], "quando": t["quando"].isoformat()}
                              for t in erros],
            "paginas_por_captcha": round(oks / captchas, 1) if captchas else None,
        }


MODOS_BANCO = ("local", "supabase", "ambos")


def abrir_banco(modo=None, caminho=None):
    """O banco escolhido: `modo` (ou HDB_BANCO; padrão "local") e, no local, `caminho` (ou HDB_SQLITE).

    "local" e "ambos" abrem o SQLite; "supabase", o Supabase. Em "ambos" o SQLite é o banco de trabalho e o
    Supabase o espelho: por enquanto é igual a "local" (a sincronização vem com `hdb sync`).
    Um caminho relativo em HDB_SQLITE vale a partir da raiz do projeto."""
    load_dotenv(config.RAIZ / ".env")
    modo = (modo or os.environ.get("HDB_BANCO") or "local").strip().lower()
    if modo not in MODOS_BANCO:
        raise RuntimeError(f"modo de banco inválido: {modo!r}; use um de: {', '.join(MODOS_BANCO)} "
                           "(opção --banco ou variável HDB_BANCO)")
    if modo == "supabase":
        return BancoSupabase()
    from hdb.banco_sqlite import BancoSQLite  # aqui para evitar o ciclo (banco_sqlite importa deste módulo)

    caminho = caminho or os.environ.get("HDB_SQLITE")
    if caminho and caminho != ":memory:" and not os.path.isabs(caminho):
        caminho = config.RAIZ / caminho
    return BancoSQLite(caminho or None)
