import dataclasses
import sqlite3

import pytest

from hdb import cli, sync
from hdb.banco_sqlite import BancoSQLite
from hdb.sync import AdaptadorSupabase, Sincronizador
from test_banco import OCR, Relogio, anuncio, linha

TEXTO_GRANDE = "fugiu um escravo crioulo de nome Joaquim. " * 3000  # ~130 mil caracteres


@pytest.fixture
def relogio():
    return Relogio()


def novo_banco(relogio):
    return BancoSQLite(":memory:", agora=relogio)


@pytest.fixture
def a(relogio):
    banco = novo_banco(relogio)
    yield banco
    banco.fechar()


@pytest.fixture
def b():
    banco = novo_banco(Relogio())
    yield banco
    banco.fechar()


def popular(banco, relogio):
    """Um banco com todas as tabelas sincronizadas, em vários períodos e acervos."""
    anos = {("a", 1): 1830, ("a", 2): 1845, ("a", 3): 1860, ("a", 4): 1875, ("b", 1): 1890, ("b", 2): 1855}
    ids = {}
    for (bib, pagfis), ano in anos.items():
        relogio.avancar(1)
        banco.registrar_ocorrencia({**linha(bib, pagfis, posicao=pagfis), "ano": str(ano)})
        ids[(bib, pagfis)] = banco.pagina(bib, pagfis)["id"]
    banco.atualizar_acervo("a", ano_inicio=1830, ano_fim=1880, total_paginas=500)
    for (bib, pagfis), pid in ids.items():
        relogio.avancar(1)
        if pagfis != 4:  # uma página fica pendente
            banco.registrar_sucesso(pid, "ana", 100, 200, 300, {**OCR, "texto": TEXTO_GRANDE}, 3.0, 1)
        banco.registrar_palavras(pid, {"largura": 10, "altura": 20, "palavras": [{"t": "oi", "x": 1}]})
    achados = []
    for (bib, pagfis), pid in ids.items():
        relogio.avancar(1)
        banco.registrar_anuncios(pid, "v2", [anuncio(1, "vende-se um escravo"), anuncio(2, "fugiu um negro")])
        achados += [a["id"] for a in banco.anuncios(pid, "v2")]
    relogio.avancar(1)
    banco.registrar_campos("c7", [
        {"anuncio_id": i, "tipo": "fuga", "procura": i % 2 == 0, "sexo": "m", "idade_min": 20, "idade_max": 30,
         "nacoes": ["Mina", "Congo"], "cores": ["preta"], "condicao": "escravizado", "nomes": [f"Joaquim{i}"],
         "oficios": [], "recompensa": True, "valor": "100$000", "endereco": "rua X",
         "evidencias": {"sexo": "um negro", "nacoes": "de nação Mina"}} for i in achados])
    relogio.avancar(1)
    banco.registrar_corpus("corp3", [{"anuncio_id": i, "texto_padrao": "escravo fugir", "n_palavras": 2} for i in achados])
    banco.registrar_topicos({"versao": "t1", "versao_corpus": "corp3", "n_topicos": 2, "semente": 7, "n_docs": len(achados),
                             "n_vocab": 5, "perplexidade": 123.456},
                            [{"topico": 0, "palavra": "escravo", "peso": 0.4}, {"topico": 1, "palavra": "fugir", "peso": 0.3}],
                            [{"anuncio_id": i, "topico": t, "proporcao": 0.25 * (t + 1)} for i in achados for t in (0, 1)])
    banco.registrar_contagem("a", "fugido", 77)
    banco.registrar_acervo_periodo("RJ", "1850 - 1859", 1, "Jornal A", bib="a")
    banco.registrar_acervo_periodo("RJ", "1860 - 1869", 1, "Jornal A", bib="a")
    return ids


def com_iscas(banco):
    """Linhas só do destino, para que os ids dele não coincidam com os da origem."""
    for i in range(1, 8):
        banco.registrar_ocorrencia({**linha("zz", i, termo="isca"), "ano": "1800"})
    pid = banco.pagina("zz", 1)["id"]
    banco.registrar_anuncios(pid, "iscas", [anuncio(k) for k in range(1, 6)])
    banco.registrar_sucesso(pid, "x", 1, 1, 1, OCR, 1.0, 0)


CHAVES = {  # SQL que traz cada tabela pela chave natural, sem ids
    "acervos": "select bib, nome, ano_inicio, ano_fim, total_paginas, criado_em from acervos",
    "paginas": "select bib, pagina_fisica, ano, edicao, pagina, link, status, tentativas, largura, altura, bytes,"
               " criado_em, atualizado_em, capturada_em from paginas",
    "ocorrencias": "select o.bib, o.termo, o.posicao, o.total, p.bib as pbib, p.pagina_fisica as ppf, o.coletada_em"
                   " from ocorrencias o join paginas p on p.id = o.pagina_id",
    "textos_ocr": "select p.bib, p.pagina_fisica, t.motor, t.texto, t.confianca, t.colunas, t.segundos, t.criado_em"
                  " from textos_ocr t join paginas p on p.id = t.pagina_id",
    "paginas_palavras": "select p.bib, p.pagina_fisica, w.largura, w.altura, w.palavras_gz, w.n_palavras, w.criado_em"
                        " from paginas_palavras w join paginas p on p.id = w.pagina_id",
    "anuncios": "select p.bib, p.pagina_fisica, a.versao, a.ordem, a.coluna, a.titulo, a.abertura, a.texto_bruto, a.texto,"
                " a.confianca, a.x0, a.y0, a.x1, a.y1, a.n_linhas, a.largo, a.criado_em"
                " from anuncios a join paginas p on p.id = a.pagina_id",
    "anuncio_campos": "select p.bib, p.pagina_fisica, a.versao as av, a.ordem, c.versao, c.tipo, c.procura, c.sexo,"
                      " c.idade_min, c.idade_max, c.nacoes, c.cores, c.condicao, c.nomes, c.oficios, c.recompensa,"
                      " c.valor, c.endereco, c.evidencias, c.criado_em from anuncio_campos c"
                      " join anuncios a on a.id = c.anuncio_id join paginas p on p.id = a.pagina_id",
    "anuncio_corpus": "select p.bib, p.pagina_fisica, a.versao as av, a.ordem, c.versao, c.texto_padrao, c.n_palavras,"
                      " c.criado_em from anuncio_corpus c join anuncios a on a.id = c.anuncio_id"
                      " join paginas p on p.id = a.pagina_id",
    "topico_modelos": "select * from topico_modelos",
    "topico_palavras": "select * from topico_palavras",
    "anuncio_topicos": "select p.bib, p.pagina_fisica, a.versao as av, a.ordem, t.versao, t.topico, t.proporcao"
                       " from anuncio_topicos t join anuncios a on a.id = t.anuncio_id join paginas p on p.id = a.pagina_id",
    "contagens": "select bib, termo, paginas, contado_em from contagens",
    "acervos_periodos": "select local, periodo, posicao, nome_lista, bib, erro, descoberto_em from acervos_periodos",
}


def conteudo(banco, nome):
    """{linha inteira como tupla de pares: ...}: o conteúdo de uma tabela sem os ids (comparável entre bancos)."""
    return sorted(tuple(sorted((k, repr(v)) for k, v in l.items())) for l in banco._linhas(CHAVES[nome]))


def mesmo_conteudo(origem, destino):
    for nome in CHAVES:
        faltam = set(conteudo(origem, nome)) - set(conteudo(destino, nome))
        assert not faltam, f"{nome}: {len(faltam)} linhas diferentes ou ausentes, ex.: {sorted(faltam)[0]}"


def total(resultado, campo):
    return sum(c[campo] for c in resultado.values())


def sincronizador(local, remoto):
    return Sincronizador(local, remoto)


def sql(banco, comando, params=()):
    with banco._tx():
        banco._con.execute(comando, params)


# --- (a) baixar para um banco vazio ---

def test_baixar_reproduz_todas_as_tabelas_com_chaves_estrangeiras_certas(a, b, relogio):
    popular(a, relogio)
    com_iscas(b)
    assert b.pagina("a", 1) is None
    resultado = sincronizador(b, a).executar("baixar")
    assert set(resultado) == set(sync.TABELAS)
    mesmo_conteudo(a, b)
    assert b.pagina("a", 1)["id"] != a.pagina("a", 1)["id"]  # os ids de fato diferem
    assert resultado["anuncio_campos"]["criadas"] == 12 and resultado["textos_ocr"]["criadas"] == 5
    campos = b.cliente.table("anuncio_campos").select("*").execute().data
    assert campos[0]["nacoes"] == ["Mina", "Congo"] and campos[0]["evidencias"]["sexo"] == "um negro"
    assert isinstance(campos[0]["recompensa"], bool)
    assert b._linhas("select texto from textos_ocr where texto = ?", (TEXTO_GRANDE,))
    assert b.buscar_anuncios("escravo")  # a busca de texto do destino foi alimentada pelos gatilhos
    assert b.pagina("zz", 1) is not None  # o que só existia no destino continua lá


def test_enviar_tambem_reproduz(a, b, relogio):
    popular(a, relogio)
    com_iscas(b)
    sincronizador(a, b).executar("enviar")
    mesmo_conteudo(a, b)


# --- (b), (c) idempotência e atualização ---

def test_repetir_e_idempotente_com_e_sem_marcas(a, b, relogio):
    popular(a, relogio)
    sinc = sincronizador(b, a)
    sinc.executar("baixar")
    for tudo in (False, True):
        resultado = sinc.executar("baixar", tudo=tudo)
        assert total(resultado, "criadas") == 0 and total(resultado, "atualizadas") == 0
        assert total(resultado, "ignoradas") == 0
    assert b._con.execute("select count(*) from anuncios").fetchone()[0] == 12


def test_mudar_uma_linha_atualiza_so_ela(a, b, relogio):
    popular(a, relogio)
    sinc = sincronizador(b, a)
    sinc.executar("baixar")
    relogio.avancar(60)
    sql(a, "update paginas set link = 'https://novo', atualizado_em = ? where bib = 'a' and pagina_fisica = 2",
        (relogio().isoformat(sep=" "),))
    for tudo in (False, True):
        resultado = sinc.executar("baixar", tudo=tudo)
        assert total(resultado, "atualizadas") == (1 if not tudo else 0) and total(resultado, "criadas") == 0
    assert b._linhas("select link from paginas where bib = 'a' and pagina_fisica = 2") == [{"link": "https://novo"}]


def test_texto_do_ocr_alterado_atualiza_o_texto_e_o_indice(a, b, relogio):
    popular(a, relogio)
    sinc = sincronizador(b, a)
    sinc.executar("baixar")
    relogio.avancar(60)
    sql(a, "update textos_ocr set texto = 'zumbi dos palmares', criado_em = ? where pagina_id = ?",
        (relogio().isoformat(sep=" "), a.pagina("a", 1)["id"]))
    resultado = sinc.executar("baixar", tabelas=["textos_ocr"])
    assert resultado["textos_ocr"]["atualizadas"] == 1
    assert b._con.execute("select count(*) from textos_fts where textos_fts match 'zumbi'").fetchone()[0] == 1


# --- (d), (e), (f) proteções ---

def test_pagina_ok_no_destino_nao_volta_para_outro_status(a, b, relogio):
    popular(a, relogio)
    sinc = sincronizador(b, a)
    sinc.executar("baixar")
    relogio.avancar(60)
    sql(a, "update paginas set status = 'erro', etapa_erro = 'captura', atualizado_em = ? where bib = 'a' and pagina_fisica = 1",
        (relogio().isoformat(sep=" "),))
    resultado = sinc.executar("baixar", tabelas=["paginas"], tudo=True)
    assert resultado["paginas"]["ignoradas"] == 1 and resultado["paginas"]["atualizadas"] == 0
    assert b.pagina("a", 1)["status"] == "ok"
    # o contrário vale: pendente no destino e ok na origem atualiza
    sql(b, "update paginas set status = 'pendente' where bib = 'a' and pagina_fisica = 2")
    assert sinc.executar("baixar", tabelas=["paginas"], tudo=True)["paginas"]["atualizadas"] == 1
    assert b.pagina("a", 2)["status"] == "ok"


def test_reserva_vira_pendente_ao_enviar_e_sem_campos_de_reserva(a, b, relogio):
    for i in (1, 2, 3):
        a.registrar_ocorrencia({**linha("a", i), "pagina_fisica": str(i)})
    reservadas = a.reservar("ana", 2)
    assert len(reservadas) == 2 and a._con.execute("select count(*) from paginas where status = 'reservada'").fetchone()[0] == 2
    sincronizador(a, b).executar("enviar")
    assert b._linhas("select status, reservada_por, reservada_em from paginas") == [
        {"status": "pendente", "reservada_por": None, "reservada_em": None}] * 3


def test_linha_mais_nova_no_destino_nao_e_sobrescrita(a, b, relogio):
    popular(a, relogio)
    sinc = sincronizador(b, a)
    sinc.executar("baixar")
    relogio.avancar(60)
    sql(a, "update paginas set link = 'origem', atualizado_em = ? where bib = 'b' and pagina_fisica = 1",
        (relogio().isoformat(sep=" "),))
    relogio.avancar(60)
    sql(b, "update paginas set link = 'destino', atualizado_em = ? where bib = 'b' and pagina_fisica = 1",
        (relogio().isoformat(sep=" "),))
    resultado = sinc.executar("baixar", tabelas=["paginas"], tudo=True)
    assert resultado["paginas"]["ignoradas"] == 1 and resultado["paginas"]["atualizadas"] == 0
    assert b._linhas("select link from paginas where bib = 'b' and pagina_fisica = 1") == [{"link": "destino"}]


def test_nada_e_apagado_do_destino(a, b, relogio):
    popular(a, relogio)
    com_iscas(b)
    antes = b._con.execute("select count(*) from paginas where bib = 'zz'").fetchone()[0]
    sincronizador(b, a).executar("baixar", tudo=True)
    assert b._con.execute("select count(*) from paginas where bib = 'zz'").fetchone()[0] == antes == 7


# --- (g) simular ---

def test_simular_nao_grava_nem_move_marcas(a, b, relogio):
    popular(a, relogio)
    sinc = sincronizador(b, a)
    plano = sinc.executar("baixar", simular=True)
    assert plano["paginas"]["criadas"] == 6 and plano["anuncios"]["criadas"] == 12
    assert plano["anuncio_campos"]["criadas"] == 12  # conta mesmo com o pai ainda ausente no destino
    assert all(b._con.execute(f"select count(*) from {n}").fetchone()[0] == 0 for n in sync.TABELAS)
    assert b._con.execute("select count(*) from sync_estado").fetchone()[0] == 0
    real = sinc.executar("baixar")
    assert {n: (c["criadas"], c["atualizadas"]) for n, c in real.items()} == \
           {n: (c["criadas"], c["atualizadas"]) for n, c in plano.items()}
    assert b._con.execute("select count(*) from sync_estado").fetchone()[0] > 0
    marcas = b._con.execute("select * from sync_estado order by tabela").fetchall()
    sinc.executar("baixar", simular=True, tudo=True)
    assert b._con.execute("select * from sync_estado order by tabela").fetchall() == marcas


# --- (h) retomada ---

@pytest.fixture
def lotes_pequenos(monkeypatch):
    novas = tuple(dataclasses.replace(t, lote=2) for t in sync._TABELAS)
    monkeypatch.setattr(sync, "_TABELAS", novas)
    monkeypatch.setattr(sync, "TABELAS", {t.nome: t for t in novas})


def test_falha_no_meio_nao_perde_nem_duplica_e_a_marca_so_avanca_nos_lotes_gravados(a, b, relogio, lotes_pequenos):
    popular(a, relogio)
    sinc = sincronizador(b, a)
    gravar, chamadas = sinc.adaptadores["local"].gravar, []

    def falha(tabela, linhas, chaves):
        chamadas.append(tabela)
        if tabela == "paginas" and chamadas.count("paginas") == 2:
            raise ConnectionError("caiu")
        return gravar(tabela, linhas, chaves)

    sinc.adaptadores["local"].gravar = falha
    with pytest.raises(ConnectionError):
        sinc.executar("baixar", tabelas=["acervos", "paginas"])
    assert b._con.execute("select count(*) from paginas").fetchone()[0] == 2
    segunda_data = a._linhas("select atualizado_em from paginas order by atualizado_em, id")[1]["atualizado_em"]
    assert b.marca_sync("paginas", "baixar") == segunda_data  # só o primeiro lote foi gravado
    sinc.adaptadores["local"].gravar = gravar
    resultado = sinc.executar("baixar", tabelas=["acervos", "paginas"])
    assert resultado["paginas"]["criadas"] == 4 and resultado["paginas"]["iguais"] == 1  # retoma da marca (>=)
    assert b._con.execute("select count(*) from paginas").fetchone()[0] == 6
    assert conteudo(a, "paginas") == conteudo(b, "paginas")


# --- (i) --tabelas ---

def test_tabelas_limita_e_filhas_sem_pai_no_destino_sao_ignoradas(a, b, relogio):
    popular(a, relogio)
    sinc = sincronizador(b, a)
    resultado = sinc.executar("baixar", tabelas="acervos,contagens")
    assert list(resultado) == ["acervos", "contagens"]
    assert b._con.execute("select count(*) from paginas").fetchone()[0] == 0
    sem_pai = sinc.executar("baixar", tabelas="ocorrencias")["ocorrencias"]
    assert sem_pai["criadas"] == 0 and sem_pai["sem_pai"] == 6 and sem_pai["ignoradas"] == 6
    assert b.marca_sync("ocorrencias", "baixar") is None  # a marca não passa de linhas não copiadas
    sinc.executar("baixar", tabelas=["paginas"])
    assert sinc.executar("baixar", tabelas=["ocorrencias"])["ocorrencias"]["criadas"] == 6
    with pytest.raises(ValueError, match="desconhecida"):
        sync.escolher_tabelas("paginas,nao_existe")


# --- (j) status ---

def test_status_conta_o_que_ha_de_novo_em_cada_direcao(a, b, relogio):
    popular(a, relogio)
    sinc = sincronizador(b, a)
    antes = {l["tabela"]: l for l in sinc.status()}
    assert antes["paginas"] == {"tabela": "paginas", "local": 0, "remoto": 6, "enviar": 0, "baixar": 6}
    assert antes["anuncios"]["baixar"] == 12 and antes["acervos"]["baixar"] == 2
    sinc.executar("baixar")
    depois = {l["tabela"]: l for l in sinc.status(["paginas", "anuncios", "contagens"])}
    # as marcas são por direção: o que se baixou ainda não foi "enviado" (um `enviar` o compararia e acharia iguais)
    assert depois["paginas"] == {"tabela": "paginas", "local": 6, "remoto": 6, "enviar": 6, "baixar": 0}
    assert sinc.executar("enviar", tabelas=["paginas"])["paginas"]["iguais"] == 6
    assert sinc.status(["paginas"])[0]["enviar"] == 0
    assert depois["anuncios"]["baixar"] == 0 and depois["contagens"]["baixar"] == 0
    relogio.avancar(60)
    a.registrar_ocorrencia({**linha("a", 9), "pagina_fisica": "9"})
    assert {l["tabela"]: l["baixar"] for l in sinc.status(["paginas"])} == {"paginas": 1}
    assert "a baixar" in sync.formatar_status(sinc.status(["paginas"]))


# --- v1 -> v2 do esquema ---

def test_banco_de_versao_1_ganha_sync_estado_sem_perder_dados(tmp_path):
    caminho = tmp_path / "velho.sqlite"
    banco = BancoSQLite(caminho)
    banco.registrar_ocorrencia(linha("a", 1))
    sql(banco, "drop table sync_estado")
    sql(banco, "update esquema_versao set versao = 1")
    banco.fechar()
    banco = BancoSQLite(caminho)
    try:
        assert banco._con.execute("select versao from esquema_versao").fetchall() == [(3,)]
        assert banco.marca_sync("paginas", "baixar") is None
        assert banco.pagina("a", 1) is not None
        banco.gravar_marca_sync("paginas", "baixar", "x")
        banco.gravar_marca_sync("paginas", "baixar", "y")
        assert banco.marca_sync("paginas", "baixar") == "y"
    finally:
        banco.fechar()


# --- (k) AdaptadorSupabase contra um cliente falso ---

class ConsultaFalsa:
    def __init__(self, cliente, nome):
        self.cliente, self.nome = cliente, nome
        self.filtros, self.ordem, self.faixa, self.limite, self.colunas, self.contar, self.upserts = [], [], None, None, None, False, None

    def select(self, colunas="*", count=None):
        self.colunas, self.contar = [c.strip() for c in colunas.split(",")], count == "exact"
        return self

    def eq(self, c, v):
        self.filtros.append(lambda l: l.get(c) == v)
        return self

    def gt(self, c, v):
        self.filtros.append(lambda l: l.get(c) > v)
        return self

    def gte(self, c, v):
        self.filtros.append(lambda l: l.get(c) >= v)
        return self

    def in_(self, c, vs):
        self.filtros.append(lambda l: l.get(c) in vs)
        return self

    def order(self, c, desc=False):
        self.ordem.append(c)
        return self

    def range(self, i, f):
        self.faixa = (i, min(f, i + 999))  # o Supabase corta em 1000 linhas
        return self

    def limit(self, n):
        self.limite = n
        return self

    def upsert(self, linhas, on_conflict=""):
        self.upserts = (linhas, on_conflict)
        return self

    def execute(self):
        cliente, linhas = self.cliente, self.cliente.tabelas.setdefault(self.nome, [])
        if self.upserts:
            novas, conflito = self.upserts
            cliente.chamadas.append((self.nome, novas, conflito))
            chaves = conflito.split(",")
            for nova in novas:
                existente = next((l for l in linhas if all(l.get(c) == nova[c] for c in chaves)), None)
                if existente:
                    existente.update(nova)
                else:
                    cliente.proximo += 1
                    linhas.append({"id": cliente.proximo, **nova})
            return Resposta(None, None)
        achadas = [l for l in linhas if all(f(l) for f in self.filtros)]
        for c in reversed(self.ordem):
            achadas.sort(key=lambda l: (l.get(c) is None, l.get(c)))
        total_ = len(achadas)
        if self.faixa:
            achadas = achadas[self.faixa[0]:self.faixa[1] + 1]
        if self.limite is not None:
            achadas = achadas[:self.limite]
        return Resposta([{c: l.get(c) for c in self.colunas} if self.colunas != ["*"] else dict(l) for l in achadas],
                        total_ if self.contar else None)


class Resposta:
    def __init__(self, data, count):
        self.data, self.count = data, count


class ClienteFalso:
    def __init__(self):
        self.tabelas, self.chamadas, self.proximo = {}, [], 100

    def table(self, nome):
        return ConsultaFalsa(self, nome)


class BancoFalso:
    def __init__(self):
        self.cliente = ClienteFalso()


def test_adaptador_supabase_pagina_conta_e_grava_com_on_conflict():
    banco = BancoFalso()
    banco.cliente.tabelas["paginas"] = [{"id": i, "bib": "a", "pagina_fisica": i} for i in range(1, 2501)]
    adaptador = AdaptadorSupabase(banco)
    lotes = list(adaptador.ler("paginas", ["id", "bib"], lote=5000, ordem=["id"]))
    assert [len(l) for l in lotes] == [1000, 1000, 500] and lotes[0][0] == {"id": 1, "bib": "a"}
    assert adaptador.contar("paginas") == 2500
    assert adaptador.contar("paginas", {"id": ("gt", 2400)}) == 100
    assert len(adaptador.ids("paginas", ("bib", "pagina_fisica"))) == 2500
    adaptador.gravar("paginas", [{"id": 9, "bib": "a", "pagina_fisica": 1, "busca": "x", "status": "ok"}], ["bib", "pagina_fisica"])
    tabela, enviadas, conflito = banco.cliente.chamadas[-1]
    assert (tabela, conflito) == ("paginas", "bib,pagina_fisica")
    assert enviadas == [{"bib": "a", "pagina_fisica": 1, "status": "ok"}]  # sem id nem coluna gerada


def test_enviar_para_o_supabase_falso_traduz_ids_e_nao_manda_id(a, relogio):
    popular(a, relogio)
    remoto = BancoFalso()
    remoto.cliente.tabelas["paginas"] = [{"id": 900 + i, "bib": "iscas", "pagina_fisica": i} for i in range(5)]
    sinc = Sincronizador(a, remoto)
    resultado = sinc.executar("enviar", tabelas=["acervos", "paginas", "ocorrencias", "anuncios", "anuncio_campos"])
    assert resultado["anuncio_campos"]["criadas"] == 12
    for tabela, linhas, conflito in remoto.cliente.chamadas:
        assert all("id" not in l and "busca" not in l for l in linhas)
        assert conflito == ",".join(sync.TABELAS[tabela].chaves)
    paginas = {l["id"]: (l["bib"], l["pagina_fisica"]) for l in remoto.cliente.tabelas["paginas"]}
    ocorrencias = remoto.cliente.tabelas["ocorrencias"]
    assert len(ocorrencias) == 6 and all(paginas[o["pagina_id"]][0] == o["bib"] for o in ocorrencias)
    campos = remoto.cliente.tabelas["anuncio_campos"]
    assert campos[0]["nacoes"] == ["Mina", "Congo"] and campos[0]["recompensa"] is True  # listas e booleanos, não texto/0-1
    assert {c["anuncio_id"] for c in campos} == {l["id"] for l in remoto.cliente.tabelas["anuncios"]}
    mudou = sinc.executar("enviar", tabelas=["paginas", "anuncios"])  # repetir não grava de novo
    assert total(mudou, "criadas") == 0 and total(mudou, "atualizadas") == 0


# --- (l) CLI ---

@pytest.fixture
def cli_com_bancos(a, b, relogio, monkeypatch):
    """`a` faz o papel de Supabase e `b` o de banco local."""
    popular(a, relogio)
    monkeypatch.setattr(cli, "abrir_banco", lambda modo, caminho=None: {"local": b, "supabase": a}[modo])
    return a, b


def test_cli_status(cli_com_bancos, capsys):
    cli.main(["sync", "status", "--tabelas", "paginas,anuncios"])
    saida = capsys.readouterr().out
    assert "paginas" in saida and "anuncios" in saida and "contagens" not in saida
    assert saida.splitlines()[1].split() == ["paginas", "0", "6", "0", "6"]


def test_cli_baixar_pergunta_e_so_grava_com_s(cli_com_bancos, capsys, monkeypatch):
    a, b = cli_com_bancos
    perguntas = []
    monkeypatch.setattr("builtins.input", lambda texto="": perguntas.append(texto) or "n")
    cli.main(["sync", "baixar"])
    assert perguntas == ["Continuar? [s/N] "] and "Cancelado" in capsys.readouterr().out
    assert b._con.execute("select count(*) from paginas").fetchone()[0] == 0
    monkeypatch.setattr("builtins.input", lambda texto="": "s")
    cli.main(["sync", "baixar"])
    saida = capsys.readouterr().out
    assert "Tempo:" in saida and "criadas" in saida
    assert b._con.execute("select count(*) from paginas").fetchone()[0] == 6
    cli.main(["sync", "baixar"])
    assert "Nada a sincronizar" in capsys.readouterr().out


def test_cli_sim_nao_pergunta_e_simular_nao_grava(cli_com_bancos, capsys, monkeypatch):
    a, b = cli_com_bancos
    monkeypatch.setattr("builtins.input", lambda texto="": pytest.fail("não devia perguntar"))
    cli.main(["sync", "baixar", "--simular"])
    assert "seriam criadas" in capsys.readouterr().out
    assert b._con.execute("select count(*) from paginas").fetchone()[0] == 0
    cli.main(["sync", "baixar", "--sim", "--tabelas", "acervos"])
    assert b._con.execute("select count(*) from acervos").fetchone()[0] == 2
    assert b._con.execute("select count(*) from paginas").fetchone()[0] == 0


def test_cli_enviar_avisa_que_o_remoto_e_compartilhado(cli_com_bancos, capsys, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda texto="": "s")
    cli.main(["sync", "enviar", "--simular"])
    assert "compartilhado" in capsys.readouterr().out


def test_cli_sem_chaves_do_supabase_da_erro_claro(monkeypatch, capsys):
    def abrir(modo, caminho=None):
        if modo == "supabase":
            raise RuntimeError("faltam SUPABASE_URL e SUPABASE_SECRET_KEY no arquivo .env")
        return novo_banco(Relogio())

    monkeypatch.setattr(cli, "abrir_banco", abrir)
    with pytest.raises(SystemExit) as e:
        cli.main(["sync", "status"])
    assert "SUPABASE_URL" in str(e.value)


def test_cli_tabela_desconhecida(cli_com_bancos):
    with pytest.raises(SystemExit) as e:
        cli.main(["sync", "baixar", "--tabelas", "xyz"])
    assert "xyz" in str(e.value)


def test_doctor_no_modo_ambos_sugere_hdb_sync_status(tmp_path):
    from hdb import ambiente

    itens = ambiente.verificar_env(tmp_path, {"HDB_BANCO": "ambos", "SUPABASE_URL": "u", "SUPABASE_SECRET_KEY": "k"},
                                   lambda c: None)
    assert any("hdb sync status" in i.detalhe for i in itens)


# --- tabela conferencias e remoto sem ela ---

class ConsultaSemTabela(ConsultaFalsa):
    """Como o PostgREST sem a tabela: qualquer consulta a ela levanta PGRST205."""

    def execute(self):
        if self.nome == "conferencias":
            raise APIErroFalso({"code": "PGRST205", "message": "Could not find the table 'public.conferencias' in the schema cache"})
        return super().execute()


class APIErroFalso(Exception):
    def __init__(self, dados):
        super().__init__(dados)
        self.code, self.message = dados["code"], dados["message"]


class ClienteSemTabela(ClienteFalso):
    def table(self, nome):
        return ConsultaSemTabela(self, nome)


def test_conferencias_vao_e_voltam_pela_chave_natural(a, b, relogio):
    popular(a, relogio)
    relogio.avancar(1)
    com_iscas(b)
    sinc = Sincronizador(a, b)
    sinc.executar("enviar")
    anuncio_a = a.anuncios(a.pagina("a", 1)["id"], "v2")[0]["id"]
    relogio.avancar(1)
    a.registrar_conferencia(anuncio_a, "idade", [20, 29], "ana")
    a.registrar_conferencia(anuncio_a, "sexo", "f", "ana")
    a.registrar_conferencia(anuncio_a, "sexo", "m", "rui")
    resultado = sinc.executar("enviar", tabelas=["conferencias"])
    assert resultado["conferencias"]["criadas"] == 3
    destino = {(c["campo"], c["quem"]): c["valor"] for c in b.conferencias()}
    assert destino == {("idade", "ana"): [20, 29], ("sexo", "ana"): "f", ("sexo", "rui"): "m"}
    anuncio_b = b.cliente.table("conferencias").select("anuncio_id").execute().data[0]["anuncio_id"]
    assert b.cliente.table("anuncios").select("ordem,versao").eq("id", anuncio_b).execute().data == [{"ordem": 1, "versao": "v2"}]
    assert sinc.executar("enviar", tabelas=["conferencias"])["conferencias"]["iguais"] == 3  # nada a refazer
    relogio.avancar(1)
    b.registrar_conferencia(anuncio_b, "sexo", "f", "rui")  # o remoto discorda de rui
    c = Sincronizador(a, b).executar("baixar", tabelas=["conferencias"])["conferencias"]
    assert c["atualizadas"] == 1 and {(x["campo"], x["quem"]): x["valor"] for x in a.conferencias()}[("sexo", "rui")] == "f"


def test_sincronizacao_pula_conferencias_quando_o_remoto_nao_tem_a_tabela(a, relogio):
    popular(a, relogio)
    a.registrar_conferencia(a.anuncios(a.pagina("a", 1)["id"], "v2")[0]["id"], "sexo", "f", "ana")
    remoto = BancoFalso()
    remoto.cliente = ClienteSemTabela()
    mensagens = []
    sinc = Sincronizador(a, remoto, saida=mensagens.append)
    resultado = sinc.executar("enviar", tabelas=["acervos", "paginas", "ocorrencias", "anuncios", "conferencias"])
    assert resultado["conferencias"].get("ausente") is True and resultado["paginas"]["criadas"] == 6
    assert any("a tabela conferencias ainda não existe no Supabase; aplique db/schema.sql" in m for m in mensagens)
    assert "aplique db/schema.sql" in sync.formatar_resumo(resultado)
    assert len(remoto.cliente.tabelas["anuncios"]) == 12  # as demais seguiram
    estado = {l["tabela"]: l for l in sinc.status(["paginas", "conferencias"])}
    assert estado["conferencias"]["ausente"] is True and "aplique db/schema.sql" in sync.formatar_status(list(estado.values()))


def test_tabela_ausente_reconhece_os_erros_do_postgrest_e_nao_engole_os_outros():
    assert sync.tabela_ausente(APIErroFalso({"code": "PGRST205", "message": "x"}))
    assert sync.tabela_ausente(RuntimeError("Could not find the table 'public.conferencias' in the schema cache"))
    assert sync.tabela_ausente(RuntimeError('relation "public.conferencias" does not exist'))
    assert not sync.tabela_ausente(RuntimeError("timeout"))


def test_erro_diferente_de_tabela_ausente_continua_subindo(a, relogio):
    popular(a, relogio)

    class Quebrado(ConsultaFalsa):
        def execute(self):
            raise RuntimeError("falha de verdade")

    remoto = BancoFalso()
    remoto.cliente.table = lambda nome: Quebrado(remoto.cliente, nome)
    with pytest.raises(RuntimeError, match="falha de verdade"):
        Sincronizador(a, remoto).executar("enviar", tabelas=["acervos"])
