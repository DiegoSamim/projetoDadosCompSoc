"""Banco local em SQLite: a mesma interface de `BancoSupabase` e `BancoMemoria`, num arquivo só.

As 13 funções SQL de db/schema.sql viram métodos (sem `skip locked`: o banco local é de uma pessoa só; uma
transação `begin immediate` já basta contra dois processos). O esquema está em schema_sqlite.sql. A leitura direta
(`banco.cliente.table(...)`) passa pela fachada de cliente_sqlite.py. As datas são texto ISO 8601 do relógio
injetado (`agora`).
"""
import json
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

from hdb import config
from hdb.banco import _candidato, _dados_pagina, _dados_sucesso, _int, _melhor_texto, _rodizio, _versoes
from hdb.cliente_sqlite import ClienteSQLite
from hdb.palavras import comprimir_palavras, descomprimir_palavras

VERSAO_ESQUEMA = 3  # 2: tabela sync_estado; 3: tabela conferencias
ESQUEMA = Path(__file__).with_name("schema_sqlite.sql")
CAMPOS_ANUNCIO = ("ordem", "coluna", "titulo", "abertura", "texto_bruto", "texto", "confianca",
                  "x0", "y0", "x1", "y1", "n_linhas", "largo")
LISTAS_CAMPOS = ("nacoes", "cores", "nomes", "oficios")


def _bool(valor):
    return None if valor is None else int(bool(valor))


def _lista(valor):
    """JSON de uma lista; o que não for lista vira `[]` (como a função `registrar_campos`)."""
    return json.dumps(list(valor) if isinstance(valor, (list, tuple)) else [], ensure_ascii=False)


def _iso(texto):
    """A data gravada ("2026-01-01 12:00:00") no formato de `datetime.isoformat()`; None fica None."""
    return None if texto is None else texto.replace(" ", "T", 1)


def _consulta_fts(consulta):
    """Consulta do usuário em sintaxe segura do FTS5: cada palavra (ou frase entre aspas) vira uma frase; todas valem (E)."""
    partes = []
    for frase, solta in re.findall(r'"([^"]*)"|(\S+)', consulta or ""):
        palavras = re.findall(r"\w+", frase or solta)
        if palavras:
            partes.append('"' + " ".join(palavras) + '"')
    return " ".join(partes)


class BancoSQLite:
    """Banco em arquivo (ou `":memory:"` nos testes). `agora` permite simular o tempo."""

    def __init__(self, caminho=None, agora=datetime.now):
        self.agora = agora
        self.caminho = str(caminho) if caminho is not None else str(config.DATA_DIR / "hdb.sqlite")
        em_memoria = self.caminho == ":memory:"
        if not em_memoria:
            Path(self.caminho).parent.mkdir(parents=True, exist_ok=True)
        self._trava = threading.RLock()  # o Streamlit usa threads; uma conexão só, uma operação por vez
        self._nivel = 0
        self._con = sqlite3.connect(self.caminho, check_same_thread=False, isolation_level=None, timeout=30)
        self._con.execute("pragma foreign_keys = on")
        if not em_memoria:
            self._con.execute("pragma journal_mode = wal")
        existe = self._con.execute("select 1 from sqlite_master where name = 'esquema_versao'").fetchone() is not None
        versao = (self._con.execute("select max(versao) from esquema_versao").fetchone()[0] or 0) if existe else 0
        if versao < VERSAO_ESQUEMA:  # arquivo novo ou de versão antiga: o script é idempotente e não perde dados
            self._con.executescript(ESQUEMA.read_text(encoding="utf-8"))
        self._cliente = ClienteSQLite(self._con, self._trava)

    @property
    def cliente(self):
        return self._cliente

    def fechar(self):
        with self._trava:
            self._con.close()

    # --- sincronização (hdb.sync) ---

    def marca_sync(self, tabela, direcao):
        """A marca d'água de (tabela, direção), ou None se nunca sincronizou."""
        achada = self._um("select marca from sync_estado where tabela = ? and direcao = ?", (tabela, direcao))
        return achada["marca"] if achada else None

    def gravar_marca_sync(self, tabela, direcao, marca):
        with self._tx():
            self._con.execute(
                "insert into sync_estado (tabela, direcao, marca, atualizado_em) values (?, ?, ?, ?)"
                " on conflict (tabela, direcao) do update set marca = excluded.marca, atualizado_em = excluded.atualizado_em",
                (tabela, direcao, marca, self._agora()))

    # --- utilidades internas ---

    def _agora(self):
        return self.agora().isoformat(sep=" ")

    @contextmanager
    def _tx(self):
        """Transação (`begin immediate`); aninhada, vale a de fora."""
        with self._trava:
            if self._nivel:
                yield
                return
            self._con.execute("begin immediate")
            self._nivel = 1
            try:
                yield
                self._con.execute("commit")
            except BaseException:
                self._con.execute("rollback")
                raise
            finally:
                self._nivel = 0

    def _filas(self, sql, params=()):
        with self._trava:
            return self._con.execute(sql, params).fetchall()

    def _linhas(self, sql, params=()):
        return self._cliente.ler(sql, params)

    def _um(self, sql, params=()):
        linhas = self._linhas(sql, params)
        return linhas[0] if linhas else None

    # --- acervos, páginas e ocorrências ---

    def garantir_acervo(self, bib, nome):
        with self._tx():
            self._con.execute("insert or ignore into acervos (bib, nome, criado_em) values (?, ?, ?)",
                              (str(bib), nome, self._agora()))

    def pagina(self, bib, pagina_fisica):
        """A página como {id, bib, pagina_fisica, status}, ou None se não existe."""
        return self._um("select id, bib, pagina_fisica, status from paginas where bib = ? and pagina_fisica = ?",
                        (str(bib), int(pagina_fisica)))

    def garantir_pagina(self, linha):
        """Cria a página como pendente se não existir (sem mexer na que existe). Devolve a página."""
        dados = _dados_pagina(linha)
        with self._tx():
            self.garantir_acervo(linha["bib"], linha.get("acervo"))
            agora = self._agora()
            self._con.execute(
                "insert or ignore into paginas (bib, pagina_fisica, ano, edicao, pagina, link, criado_em, atualizado_em)"
                " values (?, ?, ?, ?, ?, ?, ?, ?)",
                (dados["bib"], dados["pagina_fisica"], dados["ano"], dados["edicao"], dados["pagina"], dados["link"],
                 agora, agora))
        return self.pagina(dados["bib"], dados["pagina_fisica"])

    def registrar_ocorrencia(self, linha):
        with self._tx():
            pagina = self.garantir_pagina(linha)
            self._con.execute(
                "insert or ignore into ocorrencias (pagina_id, bib, termo, posicao, total, coletada_em)"
                " values (?, ?, ?, ?, ?, ?)",
                (pagina["id"], str(linha["bib"]), linha["termo"], int(linha["ocorrencia"]),
                 _int(linha.get("total_ocorrencias")), self._agora()))

    def paginas_antes_do_ano(self, bib, ano):
        """Ids das páginas ainda por capturar (pendentes ou com erro) de `bib` com ano anterior a `ano`."""
        sql, params = "select id from paginas where ano < ? and status in ('pendente', 'erro')", [int(ano)]
        if bib:
            sql, params = sql + " and bib = ?", params + [str(bib)]
        return [f[0] for f in self._filas(sql + " order by id", params)]

    def paginas_por_ano(self, bib, termo):
        """{ano: {"ok": n, "total": n}} das páginas listadas dessa busca (ano None fica de fora)."""
        filas = self._filas(
            "select p.ano, count(*), coalesce(sum(p.status = 'ok'), 0) from paginas p where p.ano is not null"
            " and p.id in (select pagina_id from ocorrencias where bib = ? and termo = ?) group by p.ano",
            (str(bib), termo))
        return {ano: {"ok": ok, "total": total} for ano, total, ok in filas}

    def contar_ocorrencias(self, bib, termo):
        return self._filas("select count(*) from ocorrencias where bib = ? and termo = ?", (str(bib), termo))[0][0]

    # --- reserva e registro das capturas ---

    def reservar(self, quem, limite, bib=None, termo=None, aleatorio=False, excluir=(), equilibrar=False):
        """Reserva até `limite` páginas para `quem` (sem os ids de `excluir`); devolve a lista de dicts.

        Entram as pendentes, as com erro de captura que ainda têm tentativas e as reservadas há mais de
        RESERVA_MINUTOS. Com `equilibrar`, sorteia uma página de cada ano por rodada."""
        agora = self.agora()
        expira = (agora - timedelta(minutes=config.RESERVA_MINUTOS)).isoformat(sep=" ")
        onde = ["(p.status = 'pendente' or (p.status = 'erro' and p.etapa_erro = 'captura' and p.tentativas < ?)"
                " or (p.status = 'reservada' and p.reservada_em < ?))",
                "p.id not in (select value from json_each(?))"]
        params = [config.MAX_TENTATIVAS, expira, json.dumps(list(excluir))]
        if bib is not None:
            onde.append("p.bib = ?")
            params.append(str(bib))
        if termo is not None:
            onde.append("exists (select 1 from ocorrencias o where o.pagina_id = p.id and o.termo = ?)")
            params.append(termo)
        filtro = " and ".join(onde)
        if equilibrar:  # rodada = posição da página entre as do seu ano, já sorteadas
            sql = ("select id from (select p.id, row_number() over (partition by p.ano order by random()) as rodada"
                   f" from paginas p where {filtro}) order by rodada, random() limit ?")
        else:
            ordem = "random()" if aleatorio else "p.bib, p.pagina_fisica"
            sql = f"select p.id from paginas p where {filtro} order by {ordem} limit ?"
        with self._tx():
            ids = [f[0] for f in self._con.execute(sql, params + [int(limite)]).fetchall()]
            if not ids:
                return []
            self._con.execute(
                "update paginas set status = 'reservada', reservada_por = ?, reservada_em = ?, atualizado_em = ?"
                " where id in (select value from json_each(?))", (quem, agora.isoformat(sep=" "),
                                                                    agora.isoformat(sep=" "), json.dumps(ids)))
            linhas = {l["id"]: l for l in self._linhas(
                "select id, bib, pagina_fisica, ano, edicao, pagina, link from paginas"
                " where id in (select value from json_each(?))", (json.dumps(ids),))}
        return [linhas[i] for i in ids]

    def _tentativa(self, pagina_id, quem, status, etapa, segundos, captchas, erro, agora):
        self._con.execute(
            "insert into tentativas (pagina_id, quem, quando, status, etapa, segundos, captchas, erro)"
            " values (?, ?, ?, ?, ?, ?, ?, ?)", (pagina_id, quem, agora, status, etapa, segundos, captchas, erro))

    def _gravar_texto(self, pagina_id, d, agora):
        self._con.execute(
            "insert into textos_ocr (pagina_id, motor, texto, confianca, colunas, segundos, criado_em)"
            " values (?, ?, ?, ?, ?, ?, ?) on conflict (pagina_id, motor) do update set"
            " texto = excluded.texto, confianca = excluded.confianca, colunas = excluded.colunas,"
            " segundos = excluded.segundos, criado_em = excluded.criado_em",
            (pagina_id, d["motor"], d["texto"], d["confianca"], d["colunas"], d["segundos_ocr"], agora))

    def _marcar_ok(self, pagina_id, largura, altura, nbytes, agora, manter_captura=False):
        captura = "coalesce(capturada_em, ?)" if manter_captura else "?"
        self._con.execute(
            "update paginas set status = 'ok', ultimo_erro = null, etapa_erro = null, reservada_por = null,"
            f" reservada_em = null, largura = ?, altura = ?, bytes = ?, capturada_em = {captura}, atualizado_em = ?"
            " where id = ?", (largura, altura, nbytes, agora, agora, pagina_id))

    def registrar_sucesso(self, pagina_id, quem, largura, altura, nbytes, ocr, segundos, captchas):
        d, agora = _dados_sucesso(ocr, segundos), self._agora()
        with self._tx():
            self._gravar_texto(pagina_id, d, agora)
            self._marcar_ok(pagina_id, largura, altura, nbytes, agora)
            self._tentativa(pagina_id, quem, "ok", "banco", segundos, captchas, None, agora)

    def registrar_reprocesso(self, pagina_id, quem, largura, altura, nbytes, ocr):
        d, agora = _dados_sucesso(ocr, ocr["segundos"]), self._agora()
        with self._tx():
            self._gravar_texto(pagina_id, d, agora)
            if self._con.execute("select 1 from paginas where id = ? and status <> 'ok'", (pagina_id,)).fetchone():
                self._marcar_ok(pagina_id, largura, altura, nbytes, agora, manter_captura=True)
                self._tentativa(pagina_id, quem, "ok", "ocr", d["segundos_ocr"], 0, None, agora)

    def registrar_erro(self, pagina_id, quem, etapa, erro, segundos, captchas):
        agora = self._agora()
        with self._tx():
            self._con.execute(
                "update paginas set status = 'erro', tentativas = tentativas + 1, ultimo_erro = ?, etapa_erro = ?,"
                " reservada_por = null, reservada_em = null, atualizado_em = ? where id = ?",
                (erro, etapa, agora, pagina_id))
            self._tentativa(pagina_id, quem, "erro", etapa, segundos, captchas, erro, agora)

    def liberar_reservas(self, quem):
        """Devolve a pendente o que `quem` deixou reservado. Retorna quantas."""
        with self._tx():
            return self._con.execute(
                "update paginas set status = 'pendente', reservada_por = null, reservada_em = null, atualizado_em = ?"
                " where status = 'reservada' and reservada_por = ?", (self._agora(), quem)).rowcount

    # --- textos, anúncios e palavras ---

    def textos(self, pagina_id):
        """As leituras da página como [{motor, confianca, texto, criado_em}]."""
        return self._linhas("select motor, confianca, texto, criado_em from textos_ocr where pagina_id = ? order by id",
                            (pagina_id,))

    def texto_da_pagina(self, pagina_id):
        """(texto, confianca) da leitura de maior confiança da página; (None, None) se não há."""
        return _melhor_texto(self.textos(pagina_id))

    def registrar_anuncios(self, pagina_id, versao, anuncios):
        """Substitui os anúncios da página nessa versão pelos de `anuncios`. Devolve quantos ficaram."""
        linhas = [(pagina_id, versao, *(_bool(a.get(c)) if c == "largo" else a.get(c) for c in CAMPOS_ANUNCIO),
                   self._agora()) for a in anuncios]
        with self._tx():
            self._con.execute("delete from anuncios where pagina_id = ? and versao = ?", (pagina_id, versao))
            self._con.executemany(
                f"insert into anuncios (pagina_id, versao, {', '.join(CAMPOS_ANUNCIO)}, criado_em)"
                f" values (?, ?, {', '.join('?' * len(CAMPOS_ANUNCIO))}, ?)", linhas)
        return len(linhas)

    def anuncios(self, pagina_id, versao=None):
        """Os anúncios da página (de uma versão, ou de todas) em ordem de leitura."""
        sql, params = "select * from anuncios where pagina_id = ?", [pagina_id]
        if versao is not None:
            sql, params = sql + " and versao = ?", params + [versao]
        return self._linhas(sql + " order by versao, ordem", params)

    def paginas_com_anuncios(self, versao):
        """O conjunto de `pagina_id` que já têm anúncios gravados nessa versão."""
        return {f[0] for f in self._filas("select distinct pagina_id from anuncios where versao = ?", (versao,))}

    def paginas_sem_anuncios(self, versao_anuncios="v2"):
        """`pagina_id`s (ordenados) com status 'ok' e texto do OCR que não têm anúncios de nenhuma das versões."""
        return [f[0] for f in self._filas(
            "select p.id from paginas p where p.status = 'ok' and exists (select 1 from textos_ocr t where t.pagina_id = p.id)"
            " and not exists (select 1 from anuncios a where a.pagina_id = p.id"
            " and a.versao in (select value from json_each(?))) order by p.id",
            (json.dumps(list(_versoes(versao_anuncios))),))]

    def registrar_palavras(self, pagina_id, dados):
        """Grava (ou substitui) as palavras do OCR da página; `dados` = {largura, altura, palavras}."""
        with self._tx():
            self._con.execute(
                "insert into paginas_palavras (pagina_id, largura, altura, palavras_gz, n_palavras, criado_em)"
                " values (?, ?, ?, ?, ?, ?) on conflict (pagina_id) do update set largura = excluded.largura,"
                " altura = excluded.altura, palavras_gz = excluded.palavras_gz, n_palavras = excluded.n_palavras,"
                " criado_em = excluded.criado_em",
                (pagina_id, dados["largura"], dados["altura"], comprimir_palavras(dados), len(dados["palavras"]),
                 self._agora()))

    def palavras_da_pagina(self, pagina_id):
        """{largura, altura, palavras} da página, ou None se não há palavras gravadas."""
        linha = self._um("select largura, altura, palavras_gz from paginas_palavras where pagina_id = ?", (pagina_id,))
        return descomprimir_palavras(linha["palavras_gz"], linha["largura"], linha["altura"]) if linha else None

    def paginas_com_palavras(self):
        """O conjunto de `pagina_id` que já têm palavras gravadas."""
        return {f[0] for f in self._filas("select pagina_id from paginas_palavras")}

    # --- campos, corpus e tópicos ---

    def anuncios_para_campos(self, versao_anuncios):
        """Todos os anúncios da versão como [{id, titulo, abertura, texto}], por id ("v2" inclui "v2t")."""
        return self._linhas("select id, titulo, abertura, texto from anuncios"
                            " where versao in (select value from json_each(?)) order by id",
                            (json.dumps(list(_versoes(versao_anuncios))),))

    def registrar_campos(self, versao, campos):
        """Grava (upsert por anúncio e versão) as linhas [{anuncio_id, tipo, ...}]. Devolve quantas."""
        agora = self._agora()
        linhas = [(c["anuncio_id"], versao, c.get("tipo"), _bool(c.get("procura")), c.get("sexo"), c.get("idade_min"),
                   c.get("idade_max"), *(_lista(c.get(k)) for k in LISTAS_CAMPOS[:2]), c.get("condicao"),
                   *(_lista(c.get(k)) for k in LISTAS_CAMPOS[2:]), _bool(c.get("recompensa")), c.get("valor"),
                   c.get("endereco"),
                   None if c.get("evidencias") is None else json.dumps(c["evidencias"], ensure_ascii=False), agora)
                  for c in campos]
        with self._tx():
            self._con.executemany(
                "insert into anuncio_campos (anuncio_id, versao, tipo, procura, sexo, idade_min, idade_max, nacoes,"
                " cores, condicao, nomes, oficios, recompensa, valor, endereco, evidencias, criado_em)"
                " values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " on conflict (anuncio_id, versao) do update set tipo = excluded.tipo, procura = excluded.procura,"
                " sexo = excluded.sexo, idade_min = excluded.idade_min, idade_max = excluded.idade_max,"
                " nacoes = excluded.nacoes, cores = excluded.cores, condicao = excluded.condicao,"
                " nomes = excluded.nomes, oficios = excluded.oficios, recompensa = excluded.recompensa,"
                " valor = excluded.valor, endereco = excluded.endereco, evidencias = excluded.evidencias,"
                " criado_em = excluded.criado_em", linhas)
        return len(linhas)

    def anuncios_para_corpus(self, versao_campos):
        """Anúncios com campos dessa versão como [{id, texto, confianca, ano, periodo_legal, c_tipo}], por id."""
        return self._linhas("select id, texto, confianca, ano, periodo_legal, c_tipo from anuncios_completos"
                            " where c_versao = ? order by id", (versao_campos,))

    def registrar_corpus(self, versao, linhas):
        """Grava (upsert por anúncio e versão) as linhas [{anuncio_id, texto_padrao, n_palavras}]. Devolve quantas."""
        agora = self._agora()
        with self._tx():
            self._con.executemany(
                "insert into anuncio_corpus (anuncio_id, versao, texto_padrao, n_palavras, criado_em)"
                " values (?, ?, ?, ?, ?) on conflict (anuncio_id, versao) do update set"
                " texto_padrao = excluded.texto_padrao, n_palavras = excluded.n_palavras, criado_em = excluded.criado_em",
                [(l["anuncio_id"], versao, l.get("texto_padrao"), l.get("n_palavras"), agora) for l in linhas])
        return len(linhas)

    def ids_do_corpus(self, versao):
        """Os `anuncio_id` gravados no corpus dessa versão."""
        return [f[0] for f in self._filas("select anuncio_id from anuncio_corpus where versao = ? order by anuncio_id",
                                          (versao,))]

    def remover_do_corpus(self, versao, ids):
        """Apaga do corpus dessa versão os anúncios `ids` (os que deixaram de ser selecionados). Devolve quantos."""
        ids = list(ids)
        with self._tx():
            self._con.execute("delete from anuncio_corpus where versao = ?"
                              " and anuncio_id in (select value from json_each(?))", (versao, json.dumps(ids)))
        return len(ids)

    def anuncios_do_corpus(self, versao_corpus):
        """Anúncios do corpus como [{id, texto_padrao, periodo_legal, c_tipo, c_sexo, c_idade_min, ano}], por id.

        Com várias versões de campos, vale a mais recente."""
        return self._linhas(
            "select c.anuncio_id as id, c.texto_padrao, x.periodo_legal, x.c_tipo, x.c_sexo, x.c_idade_min, x.ano"
            " from anuncio_corpus c left join (select id, periodo_legal, c_tipo, c_sexo, c_idade_min, ano,"
            " row_number() over (partition by id order by c_criado_em desc nulls last) as rn from anuncios_completos) x"
            " on x.id = c.anuncio_id and x.rn = 1 where c.versao = ? order by c.anuncio_id", (versao_corpus,))

    def registrar_topicos(self, modelo, palavras, misturas):
        """Grava o modelo, as palavras por tópico e as misturas por anúncio; regravar a versão substitui tudo."""
        versao = modelo["versao"]
        with self._tx():
            self._con.execute("delete from topico_modelos where versao = ?", (versao,))  # em cascata: palavras e misturas
            self._con.execute(
                "insert into topico_modelos (versao, versao_corpus, n_topicos, semente, n_docs, n_vocab, perplexidade,"
                " criado_em) values (?, ?, ?, ?, ?, ?, ?, ?)",
                (versao, modelo.get("versao_corpus"), modelo.get("n_topicos"), modelo.get("semente"),
                 modelo.get("n_docs"), modelo.get("n_vocab"), modelo.get("perplexidade"), self._agora()))
            self._con.executemany(
                "insert into topico_palavras (versao, topico, palavra, peso) values (?, ?, ?, ?)"
                " on conflict (versao, topico, palavra) do update set peso = excluded.peso",
                [(versao, p["topico"], p["palavra"], p["peso"]) for p in palavras])
            self._con.executemany(
                "insert into anuncio_topicos (anuncio_id, versao, topico, proporcao) values (?, ?, ?, ?)"
                " on conflict (anuncio_id, versao, topico) do update set proporcao = excluded.proporcao",
                [(m["anuncio_id"], versao, m["topico"], m["proporcao"]) for m in misturas])
        return len(misturas)

    # --- panorama de acervos ---

    def registrar_acervo_periodo(self, local, periodo, posicao, nome_lista, bib=None, erro=None):
        """Grava (ou regrava) a posição da lista de periódicos de (local, período) com o bib descoberto ou o erro."""
        with self._tx():
            self._con.execute(
                "insert into acervos_periodos (local, periodo, posicao, nome_lista, bib, erro, descoberto_em)"
                " values (?, ?, ?, ?, ?, ?, ?) on conflict (local, periodo, posicao) do update set"
                " nome_lista = excluded.nome_lista, bib = excluded.bib, erro = excluded.erro,"
                " descoberto_em = excluded.descoberto_em",
                (local, periodo, int(posicao), nome_lista, bib, erro, self._agora()))

    def acervos_do_periodo(self, local, periodo):
        """As posições já gravadas, em ordem, como [{posicao, nome_lista, bib, erro}]."""
        return self._linhas("select posicao, nome_lista, bib, erro from acervos_periodos"
                            " where local = ? and periodo = ? order by posicao", (local, periodo))

    def acervo(self, bib):
        """{bib, nome, ano_inicio, ano_fim, total_paginas} do acervo, ou None."""
        return self._um("select bib, nome, ano_inicio, ano_fim, total_paginas from acervos where bib = ?", (str(bib),))

    def atualizar_acervo(self, bib, nome=None, ano_inicio=None, ano_fim=None, total_paginas=None):
        """Preenche só o que vier (o que for None fica como está)."""
        campos = {k: v for k, v in (("nome", nome), ("ano_inicio", ano_inicio), ("ano_fim", ano_fim),
                                    ("total_paginas", total_paginas)) if v is not None}
        if campos:
            with self._tx():
                self._con.execute(f"update acervos set {', '.join(f'{k} = ?' for k in campos)} where bib = ?",
                                  (*campos.values(), str(bib)))

    def registrar_contagem(self, bib, termo, paginas, contado_em=None):
        """Grava (ou atualiza) em quantas páginas do acervo o termo aparece."""
        with self._tx():
            self._con.execute(
                "insert into contagens (bib, termo, paginas, contado_em) values (?, ?, ?, ?)"
                " on conflict (bib, termo) do update set paginas = excluded.paginas, contado_em = excluded.contado_em",
                (str(bib), termo, int(paginas), contado_em or self._agora()))

    def contagem(self, bib, termo):
        """Páginas com o termo no acervo, ou None se ainda não foi contado."""
        linha = self._filas("select paginas from contagens where bib = ? and termo = ?", (str(bib), termo))
        return linha[0][0] if linha else None

    def panorama(self, local, periodo, termo):
        """As linhas da view `panorama` de (local, período, termo)."""
        return self._linhas("select * from panorama where local = ? and periodo = ? and termo = ? order by posicao",
                            (local, periodo, termo))

    # --- relatório e status ---

    def relatorio(self):
        """Os números do relatório metodológico, com as chaves de `relatorio_coleta` (db/schema.sql)."""
        return {"gerado_em": self.agora().isoformat(), "buscas": self._rel_buscas(), "capturas": self._rel_capturas(),
                "ocr": self._rel_ocr(), "anuncios": self._rel_anuncios(), "campos": self._rel_campos(),
                "panorama": self._rel_panorama()}

    @staticmethod
    def _media(valor):
        return None if valor is None else round(valor, 1)

    def _rel_buscas(self):
        paginas = {}
        for termo, bib, status, n in self._filas(
                "select o.termo, o.bib, p.status, count(distinct p.id) from ocorrencias o"
                " join paginas p on p.id = o.pagina_id group by o.termo, o.bib, p.status"):
            paginas.setdefault((termo, bib), {})[status] = n
        return [{"termo": termo, "bib": bib, "acervo": nome, "total_servidor": total, "listadas": listadas,
                 "primeira_coleta": _iso(primeira), "ultima_coleta": _iso(ultima),
                 "paginas": paginas.get((termo, bib), {})}
                for termo, bib, nome, total, listadas, primeira, ultima in self._filas(
                    "select o.termo, o.bib, a.nome, max(o.total), count(*), min(o.coletada_em), max(o.coletada_em)"
                    " from ocorrencias o left join acervos a on a.bib = o.bib"
                    " group by o.termo, o.bib, a.nome order by o.termo, o.bib")]

    def _rel_capturas(self):
        erros = {}
        for quem, etapa, n in self._filas(
                "select coalesce(quem, '(sem nome)'), etapa, count(*) from tentativas where status = 'erro'"
                " group by 1, 2"):
            erros.setdefault(quem, {})[etapa] = n
        return [{"quem": quem, "ok": ok, "erros": erros.get(quem, {}), "captchas": captchas,
                 "segundos_medios": self._media(media), "primeira": _iso(primeira), "ultima": _iso(ultima)}
                for quem, ok, captchas, media, primeira, ultima in self._filas(
                    "select coalesce(quem, '(sem nome)') as q, sum(status = 'ok'), sum(captchas), avg(segundos),"
                    " min(quando), max(quando) from tentativas group by q order by q")]

    def _rel_ocr(self):
        return {"motores": [{"motor": m, "paginas": n, "confianca_media": self._media(c)} for m, n, c in self._filas(
                    "select motor, count(*), avg(confianca) from textos_ocr group by motor order by motor")],
                "acervos": [{"bib": b, "acervo": nome, "paginas": n, "confianca_media": self._media(c)}
                            for b, nome, n, c in self._filas(
                                "select p.bib, a.nome, count(*), avg(t.confianca) from textos_atuais t"
                                " join paginas p on p.id = t.pagina_id left join acervos a on a.bib = p.bib"
                                " group by p.bib, a.nome order by p.bib")]}

    def _rel_anuncios(self):
        return [{"versao": v, "total": total, "largos": largos, "paginas": paginas} for v, total, largos, paginas
                in self._filas("select versao, count(*), coalesce(sum(largo), 0), count(distinct pagina_id)"
                               " from anuncios group by versao order by versao")]

    def _rel_campos(self):
        def por(coluna):
            saida = {}
            for versao, valor, n in self._filas(
                    f"select versao, coalesce({coluna}, '(sem {coluna})'), count(*) from anuncio_campos"
                    " group by 1, 2"):
                saida.setdefault(versao, {})[valor] = n
            return saida

        tipos, sexos, nacoes = por("tipo"), por("sexo"), {}
        for versao, nacao, n in self._filas(
                "select ac.versao, j.value, count(*) as n from anuncio_campos ac, json_each(ac.nacoes) j"
                " group by ac.versao, j.value order by ac.versao, n desc, j.value"):
            if len(nacoes.setdefault(versao, [])) < 10:
                nacoes[versao].append({"nacao": nacao, "n": n})
        return [{"versao": versao, "total": total, "por_tipo": tipos.get(versao, {}), "por_sexo": sexos.get(versao, {}),
                 "com_idade": idade, "com_nome": nome, "com_recompensa": recompensa, "nacoes": nacoes.get(versao, [])}
                for versao, total, idade, nome, recompensa in self._filas(
                    "select versao, count(*), sum(idade_min is not null), sum(coalesce(json_array_length(nomes), 0) > 0),"
                    " sum(coalesce(recompensa, 0)) from anuncio_campos group by versao order by versao")]

    def _rel_panorama(self):
        return {"periodos": [{"local": l, "periodo": p, "na_lista": n, "com_bib": b, "com_erro": e}
                             for l, p, n, b, e in self._filas(
                                 "select local, periodo, count(*), sum(bib is not null), sum(erro is not null)"
                                 " from acervos_periodos group by local, periodo order by local, periodo")],
                "termos": [{"local": l, "periodo": p, "termo": t, "acervos": a, "paginas": n}
                           for l, p, t, a, n in self._filas(
                               "select ap.local, ap.periodo, c.termo, count(distinct case when c.paginas > 0 then c.bib end),"
                               " coalesce(sum(c.paginas), 0) from acervos_periodos ap join contagens c on c.bib = ap.bib"
                               " group by ap.local, ap.periodo, c.termo order by ap.local, ap.periodo, c.termo")]}

    def status(self):
        """Dados do `hdb status`: contagens por status, acervo e termo, últimos erros e páginas por CAPTCHA."""
        por_acervo, por_termo = {}, {}
        for bib, status, n in self._filas("select bib, status, count(*) from paginas group by bib, status order by bib"):
            por_acervo.setdefault(bib, {})[status] = n
        for termo, status, n in self._filas(
                "select o.termo, p.status, count(distinct p.id) from ocorrencias o"
                " join paginas p on p.id = o.pagina_id group by o.termo, p.status order by o.termo"):
            por_termo.setdefault(termo, {})[status] = n
        oks, captchas = self._filas("select coalesce(sum(status = 'ok'), 0), coalesce(sum(captchas), 0) from tentativas")[0]
        return {
            "por_status": dict(self._filas("select status, count(*) from paginas group by status")),
            "por_acervo": por_acervo,
            "por_termo": por_termo,
            "ultimos_erros": [{"bib": b, "pagina_fisica": pf, "etapa": etapa, "erro": erro, "quando": _iso(quando)}
                              for b, pf, etapa, erro, quando in self._filas(
                                  "select p.bib, p.pagina_fisica, t.etapa, t.erro, t.quando from tentativas t"
                                  " join paginas p on p.id = t.pagina_id where t.status = 'erro'"
                                  " order by t.quando desc, t.id desc limit 10")],
            "paginas_por_captcha": round(oks / captchas, 1) if captchas else None,
        }

    # --- busca de texto (nova; usada pelo Explorador) ---

    def buscar_anuncios(self, consulta, limite=50, periodo=None, tipo=None, versao=None):
        """Anúncios que contêm todas as palavras de `consulta` (FTS5, sem acento nem maiúsculas), do mais ao menos
        relevante, como [{id, texto, periodo_legal, c_tipo, bib, pagina_fisica, link, trecho}]; o `trecho` marca
        as palavras achadas entre « e ». `periodo` é o começo do período legal ("1850–1871"), `tipo` o tipo
        dos campos e `versao` a versão da segmentação ("v2" inclui "v2t"). Consulta vazia devolve lista vazia."""
        busca = _consulta_fts(consulta)
        if not busca or int(limite) <= 0:
            return []
        onde, params = ["anuncios_fts match ?", "a.c_versao is (select c2.versao from anuncio_campos c2"
                        " where c2.anuncio_id = a.id order by c2.criado_em desc, c2.versao desc limit 1)"], [busca]
        if periodo:
            onde.append("substr(a.periodo_legal, 1, length(?)) = ?")
            params += [periodo, periodo]
        if tipo:
            onde.append("a.c_tipo = ?")
            params.append(tipo)
        if versao:
            onde.append("a.versao in (select value from json_each(?))")
            params.append(json.dumps(list(_versoes(versao))))
        return self._linhas(
            "select a.id, a.texto, a.periodo_legal, a.c_tipo, a.bib, a.pagina_fisica, a.link,"
            " snippet(anuncios_fts, 0, '«', '»', '…', 16) as trecho from anuncios_fts"
            f" join anuncios_completos a on a.id = anuncios_fts.rowid where {' and '.join(onde)}"
            " order by anuncios_fts.rank limit ?", params + [int(limite)])

    # --- conferência (rótulos do grupo) ---

    def registrar_conferencia(self, anuncio_id, campo, valor, quem):
        """Grava (upsert por anúncio, campo e quem) o rótulo `valor` (bool, texto, lista, número, par ou None)."""
        with self._tx():
            self._con.execute(
                "insert into conferencias (anuncio_id, campo, valor, quem, criado_em) values (?, ?, ?, ?, ?)"
                " on conflict (anuncio_id, campo, quem) do update set valor = excluded.valor,"
                " criado_em = excluded.criado_em",
                (int(anuncio_id), campo, json.dumps(valor, ensure_ascii=False), quem, self._agora()))

    def conferencias(self, quem=None):
        """Os rótulos como [{id, anuncio_id, campo, valor, quem, criado_em}], por id; só os de `quem` se dado."""
        onde, params = ("where quem = ? ", (quem,)) if quem else ("", ())
        return [{**l, "criado_em": _iso(l["criado_em"])} for l in self._cliente.ler(
            "select id, anuncio_id, campo, valor, quem, criado_em from conferencias " + onde + "order by id", params,
            "conferencias")]

    def anuncios_para_conferir(self, quem, limite, periodo=None, tipo=None, semente=0,
                               ignorar_conferidos_por_alguem=False):
        """Anúncios do corpus ainda não conferidos por `quem` ([{id, texto, periodo, tipo, link, bib, pagina_fisica}]),
        em ordem pseudoaleatória estável pela `semente` e em rodízio entre os períodos. Não traz o que o código extraiu
        além do tipo. Com `ignorar_conferidos_por_alguem`, também sai quem já foi conferido por outra pessoa."""
        ja = "" if ignorar_conferidos_por_alguem else " and c.quem = ?"
        linhas = self._linhas(
            "select a.id, a.texto, a.periodo_legal, a.c_tipo, a.link, a.bib, a.pagina_fisica from anuncios_completos a"
            " join anuncio_corpus k on k.anuncio_id = a.id and k.versao = ?"
            " where a.c_versao is (select c2.versao from anuncio_campos c2 where c2.anuncio_id = a.id"
            " order by c2.criado_em desc, c2.versao desc limit 1)"
            f" and not exists (select 1 from conferencias c where c.anuncio_id = a.id{ja})",
            (config.VERSAO_CORPUS,) + (() if ignorar_conferidos_por_alguem else (quem,)))
        return _rodizio([_candidato(l) for l in linhas], limite, semente, periodo, tipo)
