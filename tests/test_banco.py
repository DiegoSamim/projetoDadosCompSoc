from datetime import datetime, timedelta

import pytest

from hdb import banco as modulo_banco
from hdb import config
from hdb.banco import BancoMemoria
from hdb.banco_sqlite import BancoSQLite


class Relogio:
    def __init__(self):
        self.t = datetime(2026, 1, 1, 12, 0)

    def __call__(self):
        return self.t

    def avancar(self, minutos):
        self.t += timedelta(minutes=minutos)


OCR = {"texto": "texto " * 50, "confianca": 91.5, "colunas": 2, "motor": "tesseract-5 por psm4", "segundos": 7.0}


def linha(bib, pagfis, termo="fugido", posicao=1):
    return {"bib": bib, "acervo": f"Acervo {bib}", "termo": termo, "ocorrencia": posicao,
            "total_ocorrencias": 9, "ano": "1850", "edicao": "00012", "pagina": "4",
            "pagina_fisica": str(pagfis), "link": f"https://x/{bib}/{pagfis}"}


@pytest.fixture
def relogio():
    return Relogio()


@pytest.fixture(params=["memoria", "sqlite"])
def fabrica(request, relogio):
    """Cria bancos vazios do backend da vez: os testes de contrato rodam em BancoMemoria e em BancoSQLite."""
    def criar(agora=relogio):
        return BancoMemoria(agora=agora) if request.param == "memoria" else BancoSQLite(":memory:", agora=agora)
    return criar


# Leitura do que o banco guardou, igual nos dois backends (o BancoMemoria expõe dicionários; o SQLite, tabelas).

def _tabela(banco, nome, **filtros):
    consulta = banco.cliente.table(nome).select("*")
    for coluna, valor in filtros.items():
        consulta = consulta.eq(coluna, valor)
    return consulta.order("id").execute().data


def linha_pagina(banco, pagina_id):
    return dict(banco.paginas[pagina_id]) if isinstance(banco, BancoMemoria) else _tabela(banco, "paginas", id=pagina_id)[0]


def todas_paginas(banco):
    return list(banco.paginas.values()) if isinstance(banco, BancoMemoria) else _tabela(banco, "paginas")


def tentativas(banco):
    return list(banco.tentativas) if isinstance(banco, BancoMemoria) else _tabela(banco, "tentativas")


def leituras(banco):
    """{(pagina_id, motor): leitura}"""
    if isinstance(banco, BancoMemoria):
        return dict(banco.leituras)
    return {(l["pagina_id"], l["motor"]): l for l in _tabela(banco, "textos_ocr")}


def campos_gravados(banco):
    """{(anuncio_id, versao): campos}"""
    if isinstance(banco, BancoMemoria):
        return dict(banco.campos)
    return {(c["anuncio_id"], c["versao"]): c
            for c in banco.cliente.table("anuncio_campos").select("*").order("anuncio_id").execute().data}


def _quando(valor):
    return datetime.fromisoformat(valor) if isinstance(valor, str) else valor


@pytest.fixture
def banco(fabrica):
    b = fabrica()
    for i, (bib, pagfis) in enumerate([("b", 5), ("a", 20), ("a", 3), ("a", 10)], start=1):
        b.registrar_ocorrencia(linha(bib, pagfis, posicao=i))
    return b


def paginas(reservadas):
    return [(p["bib"], p["pagina_fisica"]) for p in reservadas]


def test_registrar_ocorrencia_nao_duplica_nem_sobrescreve(banco):
    banco.reservar("ana", 1)
    banco.registrar_ocorrencia(linha("a", 3, posicao=1))  # mesma página, ocorrência nova
    banco.registrar_ocorrencia(linha("a", 3, posicao=1))  # repetida
    assert len(todas_paginas(banco)) == 4
    assert banco.contar_ocorrencias("a", "fugido") == 4  # 3 originais + a nova; a repetida não conta
    assert banco.pagina("a", 3)["status"] == "reservada"  # o upsert não zera o status


def test_contar_ocorrencias_por_bib_e_termo(banco):
    assert banco.contar_ocorrencias("a", "fugido") == 3
    assert banco.contar_ocorrencias("b", "fugido") == 1
    assert banco.contar_ocorrencias("a", "outro") == 0


def test_reserva_na_ordem_do_acervo_e_sem_repeticao(banco):
    ana = banco.reservar("ana", 2)
    bia = banco.reservar("bia", 10)
    assert paginas(ana) == [("a", 3), ("a", 10)]  # pagina_fisica numérica, não por texto
    assert paginas(bia) == [("a", 20), ("b", 5)]
    assert banco.reservar("ana", 10) == []


def test_filtros_de_bib_e_termo(banco):
    banco.registrar_ocorrencia(linha("a", 10, termo="escravo", posicao=1))
    assert paginas(banco.reservar("ana", 10, bib="b")) == [("b", 5)]
    assert paginas(banco.reservar("ana", 10, termo="escravo")) == [("a", 10)]


def test_aleatorio_devolve_as_mesmas_paginas(banco):
    assert sorted(paginas(banco.reservar("ana", 10, aleatorio=True))) == [("a", 3), ("a", 10), ("a", 20), ("b", 5)]


def test_erro_volta_para_a_fila_ate_o_limite(banco):
    for tentativa in range(1, config.MAX_TENTATIVAS + 1):
        [p] = banco.reservar("ana", 1)
        assert (p["bib"], p["pagina_fisica"]) == ("a", 3)  # a de erro volta antes das outras
        banco.registrar_erro(p["id"], "ana", "captura", "falhou", 1.0, 0)
        assert linha_pagina(banco, p["id"])["tentativas"] == tentativa
    [seguinte] = banco.reservar("ana", 1)
    assert (seguinte["bib"], seguinte["pagina_fisica"]) == ("a", 10)  # esgotou: não volta mais
    assert linha_pagina(banco, p["id"])["status"] == "erro"
    assert linha_pagina(banco, p["id"])["ultimo_erro"] == "falhou"


def test_erro_de_ocr_nao_volta_para_a_fila(banco):
    [p] = banco.reservar("ana", 1)
    banco.registrar_erro(p["id"], "ana", "ocr", "texto curto", 1.0, 1)
    assert ("a", 3) not in paginas(banco.reservar("ana", 10))
    assert linha_pagina(banco, p["id"])["etapa_erro"] == "ocr"


def test_sucesso_limpa_etapa_do_erro(banco):
    [p] = banco.reservar("ana", 1)
    banco.registrar_erro(p["id"], "ana", "captura", "x", 1.0, 0)
    [p] = banco.reservar("ana", 1)
    banco.registrar_sucesso(p["id"], "ana", 1, 1, 1, OCR, 1.0, 0)
    assert linha_pagina(banco, p["id"])["etapa_erro"] is None


def test_lote_seguinte_nao_repete_pagina_excluida(banco):
    [a] = banco.reservar("ana", 1)
    banco.registrar_erro(a["id"], "ana", "captura", "x", 1.0, 0)  # voltaria à fila...
    seguinte = banco.reservar("ana", 1, excluir=[a["id"]])
    assert paginas(seguinte) == [("a", 10)]  # ...mas esta execução já a tentou


def test_reserva_expirada_volta(banco, relogio):
    assert len(banco.reservar("ana", 4)) == 4
    relogio.avancar(config.RESERVA_MINUTOS - 1)
    assert banco.reservar("bia", 4) == []
    relogio.avancar(2)
    assert len(banco.reservar("bia", 4)) == 4
    assert all(p["reservada_por"] == "bia" for p in todas_paginas(banco))


def test_sucesso_limpa_reserva_e_grava_texto(banco):
    [p] = banco.reservar("ana", 1)
    banco.registrar_sucesso(p["id"], "ana", 5800, 8940, 3_000_000, OCR, 12.0, 1)
    pagina = linha_pagina(banco, p["id"])
    assert (pagina["status"], pagina["reservada_por"], pagina["reservada_em"]) == ("ok", None, None)
    assert (pagina["largura"], pagina["altura"], pagina["bytes"]) == (5800, 8940, 3_000_000)
    assert leituras(banco)[(p["id"], OCR["motor"])]["confianca"] == 91.5
    assert tentativas(banco)[-1]["status"] == "ok" and tentativas(banco)[-1]["captchas"] == 1
    assert [x["pagina_fisica"] for x in banco.reservar("ana", 10)] == [10, 20, 5]  # a ok não volta


def test_sucesso_repetido_atualiza_o_texto(banco):
    [p] = banco.reservar("ana", 1)
    banco.registrar_sucesso(p["id"], "ana", 1, 1, 1, OCR, 1.0, 0)
    banco.registrar_sucesso(p["id"], "ana", 1, 1, 1, {**OCR, "texto": "novo"}, 1.0, 0)
    assert len(leituras(banco)) == 1 and leituras(banco)[(p["id"], OCR["motor"])]["texto"] == "novo"


def test_liberar_reservas_so_de_quem_pediu(banco):
    banco.reservar("ana", 2)
    banco.reservar("bia", 1)
    assert banco.liberar_reservas("ana") == 2
    assert sorted(paginas(banco.reservar("cris", 10))) == [("a", 3), ("a", 10), ("b", 5)]
    assert banco.pagina("a", 20)["status"] == "reservada"  # a de bia continua dela


def test_pagina_inexistente(fabrica):
    assert fabrica().pagina("x", 1) is None


def test_status(banco):
    a, b = banco.reservar("ana", 2)
    banco.registrar_sucesso(a["id"], "ana", 1, 1, 1, OCR, 1.0, 2)
    banco.registrar_erro(b["id"], "ana", "ocr", "texto curto", 1.0, 0)
    s = banco.status()
    assert s["por_status"] == {"ok": 1, "erro": 1, "pendente": 2}
    assert s["por_acervo"]["a"] == {"ok": 1, "erro": 1, "pendente": 1}
    assert s["por_termo"]["fugido"]["pendente"] == 2
    assert s["ultimos_erros"][0]["etapa"] == "ocr" and s["ultimos_erros"][0]["pagina_fisica"] == 10
    assert s["paginas_por_captcha"] == 0.5  # 1 ok para 2 CAPTCHAs


def test_status_sem_captcha_registrado(fabrica):
    assert fabrica().status()["paginas_por_captcha"] is None


def test_supabase_exige_credenciais(monkeypatch, tmp_path):
    monkeypatch.setattr(modulo_banco.config, "RAIZ", tmp_path)  # sem .env
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError, match="SUPABASE_URL e SUPABASE_SECRET_KEY"):
        modulo_banco.BancoSupabase()


def test_reprocesso_recupera_pagina_em_erro(banco):
    p = banco.reservar("ana", 1)[0]
    banco.registrar_erro(p["id"], "ana", "ocr", "texto curto", 2.0, 0)
    banco.registrar_reprocesso(p["id"], "bia", 5800, 8940, 1234, OCR)
    pagina = linha_pagina(banco, p["id"])
    assert pagina["status"] == "ok" and pagina["ultimo_erro"] is None and pagina["etapa_erro"] is None
    assert (pagina["largura"], pagina["altura"], pagina["bytes"]) == (5800, 8940, 1234)
    assert pagina["capturada_em"] is not None
    ultima = tentativas(banco)[-1]
    assert (ultima["quem"], ultima["status"], ultima["etapa"], ultima["captchas"]) == ("bia", "ok", "ocr", 0)


def test_reprocesso_de_pagina_ok_so_muda_o_texto(banco):
    p = banco.reservar("ana", 1)[0]
    banco.registrar_sucesso(p["id"], "ana", 100, 200, 300, OCR, 9.0, 1)
    antes = linha_pagina(banco, p["id"])
    banco.registrar_reprocesso(p["id"], "bia", 1, 2, 3, {**OCR, "motor": "outro"})
    assert linha_pagina(banco, p["id"]) == antes
    assert len(tentativas(banco)) == 1


def test_dois_motores_coexistem_e_textos_devolve_os_dois(banco, relogio):
    p = banco.reservar("ana", 1)[0]
    banco.registrar_sucesso(p["id"], "ana", 100, 200, 300, OCR, 9.0, 1)
    relogio.avancar(5)
    banco.registrar_reprocesso(p["id"], "bia", 1, 2, 3, {**OCR, "motor": "novo", "confianca": 70.0})
    textos = banco.textos(p["id"])
    assert {t["motor"] for t in textos} == {OCR["motor"], "novo"}
    assert set(textos[0]) == {"motor", "confianca", "texto", "criado_em"}
    assert max(textos, key=lambda t: _quando(t["criado_em"]))["motor"] == "novo"
    relogio.avancar(5)
    banco.registrar_reprocesso(p["id"], "bia", 1, 2, 3, {**OCR, "confianca": 10.0})  # mesmo motor: atualiza
    textos = {t["motor"]: t for t in banco.textos(p["id"])}
    assert len(textos) == 2 and _quando(textos[OCR["motor"]]["criado_em"]) == relogio.t
    assert banco.textos(9999) == []


def anuncio(ordem, texto="vende-se um escravo"):
    return {"ordem": ordem, "coluna": 1, "titulo": None, "abertura": "VENDE-SE", "texto_bruto": texto,
            "texto": texto, "confianca": 80.0, "x0": 1, "y0": 2, "x1": 3, "y1": 4, "n_linhas": 1, "largo": False}


def test_registrar_anuncios_devolve_quantos_e_lista_em_ordem(banco):
    assert banco.registrar_anuncios(1, "v1", [anuncio(2), anuncio(1)]) == 2
    achados = banco.anuncios(1)
    assert [a["ordem"] for a in achados] == [1, 2]
    assert all(a["pagina_id"] == 1 and a["versao"] == "v1" for a in achados)


def test_registrar_anuncios_substitui_a_mesma_versao_e_mantem_as_outras(banco):
    banco.registrar_anuncios(1, "v1", [anuncio(1), anuncio(2)])
    banco.registrar_anuncios(1, "v2", [anuncio(1, "outra versao")])
    banco.registrar_anuncios(1, "v1", [anuncio(1, "refeito")])
    assert [a["texto"] for a in banco.anuncios(1, "v1")] == ["refeito"]
    assert [a["texto"] for a in banco.anuncios(1, "v2")] == ["outra versao"]
    assert len(banco.anuncios(1)) == 2


def test_anuncios_sao_por_pagina(banco):
    banco.registrar_anuncios(1, "v1", [anuncio(1)])
    assert banco.anuncios(2) == [] and banco.anuncios(1, "v9") == []


def test_anuncios_para_campos_lista_so_a_versao_com_id(banco):
    banco.registrar_anuncios(1, "v1", [anuncio(1, "a")])
    banco.registrar_anuncios(2, "v2", [anuncio(1, "b"), anuncio(2, "c")])
    achados = banco.anuncios_para_campos("v2")
    assert [a["texto"] for a in achados] == ["b", "c"]
    assert set(achados[0]) == {"id", "titulo", "abertura", "texto"} and achados[0]["id"] != achados[1]["id"]
    assert banco.anuncios_para_campos("v9") == []


def test_paginas_com_anuncios_so_da_versao(banco):
    banco.registrar_anuncios(1, "v1", [anuncio(1), anuncio(2)])
    banco.registrar_anuncios(2, "v2", [anuncio(1)])
    banco.registrar_anuncios(3, "v1", [])  # sem anúncios não conta
    assert banco.paginas_com_anuncios("v1") == {1}
    assert banco.paginas_com_anuncios("v2") == {2} and banco.paginas_com_anuncios("v9") == set()


def test_supabase_paginas_com_anuncios_pagina_e_deduplica(monkeypatch):
    linhas = [{"id": i, "pagina_id": i // 3} for i in range(2500)]

    class Consulta:
        def __init__(self):
            self.chamadas = []

        def select(self, *_):
            return self

        def eq(self, *_):
            return self

        def order(self, *_):
            return self

        def range(self, a, b):
            self.chamadas.append((a, b))
            self.lote = linhas[a:b + 1]
            return self

        def execute(self):
            return type("R", (), {"data": self.lote})()

    consulta = Consulta()
    banco = modulo_banco.BancoSupabase.__new__(modulo_banco.BancoSupabase)
    banco.cliente = type("C", (), {"table": lambda self, nome: consulta})()
    assert banco.paginas_com_anuncios("v1") == {i // 3 for i in range(2500)}
    assert len(consulta.chamadas) == 3


def test_registrar_campos_faz_upsert_e_versoes_coexistem(banco):
    banco.registrar_anuncios(1, "v1", [anuncio(1), anuncio(2)])  # ids 1 e 2 (o campo precisa de um anúncio, como no Postgres)
    assert banco.registrar_campos("c1", [{"anuncio_id": 1, "tipo": "venda"}, {"anuncio_id": 2, "tipo": "fuga"}]) == 2
    banco.registrar_campos("c1", [{"anuncio_id": 1, "tipo": "outro"}])
    banco.registrar_campos("c2", [{"anuncio_id": 1, "tipo": "compra"}])
    campos = campos_gravados(banco)
    assert campos[(1, "c1")]["tipo"] == "outro" and campos[(2, "c1")]["tipo"] == "fuga"
    assert campos[(1, "c2")]["tipo"] == "compra" and len(campos) == 3


def _banco_por_ano(fabrica, anos):
    """Banco com uma página por item de `anos` (lista de anos), todas da mesma busca."""
    b = fabrica()
    for i, ano in enumerate(anos, start=1):
        b.registrar_ocorrencia({**linha("a", i, termo="fugido", posicao=i), "ano": str(ano)})
    return b


def test_equilibrar_sorteia_um_de_cada_ano_antes_de_repetir(fabrica):
    import random

    for semente in range(20):
        random.seed(semente)
        b = _banco_por_ano(fabrica, [1880] * 6 + [1884] * 3 + [1886])
        anos = [linha_pagina(b, r["id"])["ano"] for r in b.reservar("ana", 6, termo="fugido", equilibrar=True)]
        assert sorted(anos[:3]) == [1880, 1884, 1886]  # a 1ª rodada tem os três anos
        assert sorted(anos[3:5]) == [1880, 1884]       # a 2ª, os dois que ainda têm páginas
        assert anos[5] == 1880 or anos[5] == 1884


def test_equilibrar_so_reserva_o_que_existe(fabrica):
    b = _banco_por_ano(fabrica, [1880, 1880, 1881])
    assert len(b.reservar("ana", 10, termo="fugido", equilibrar=True)) == 3
    assert b.reservar("bia", 10, termo="fugido", equilibrar=True) == []


def test_sem_equilibrar_a_ordem_continua_a_do_acervo(fabrica):
    b = _banco_por_ano(fabrica, [1880, 1880, 1881, 1881])
    assert [r["pagina_fisica"] for r in b.reservar("ana", 4, termo="fugido")] == [1, 2, 3, 4]


def test_paginas_por_ano_conta_ok_e_total(fabrica):
    b = _banco_por_ano(fabrica, [1880, 1880, 1881])
    b.registrar_ocorrencia({**linha("a", 1, termo="fugido", posicao=9), "ano": "1880"})  # 2ª ocorrência da mesma página
    b.registrar_ocorrencia({**linha("a", 50, termo="outro", posicao=1), "ano": "1890"})  # outra busca
    b.registrar_sucesso(1, "ana", 1, 1, 1, OCR, 1.0, 0)  # a página 1 fica ok
    assert b.paginas_por_ano("a", "fugido") == {1880: {"ok": 1, "total": 2}, 1881: {"ok": 0, "total": 1}}


def test_supabase_sem_equilibrar_chama_o_rpc_antigo_com_os_mesmos_argumentos():
    chamadas = []
    b = object.__new__(modulo_banco.BancoSupabase)
    b._rpc = lambda nome, **params: chamadas.append((nome, params)) or []
    b.reservar("ana", 5, bib="a", termo="t", aleatorio=True, excluir=(7,))
    assert chamadas == [("reservar_paginas", dict(
        p_quem="ana", p_limite=5, p_bib="a", p_termo="t", p_aleatorio=True,
        p_max_tentativas=config.MAX_TENTATIVAS, p_expira_min=config.RESERVA_MINUTOS, p_excluir=[7]))]


def test_supabase_equilibrar_chama_a_funcao_nova_sem_p_aleatorio():
    chamadas = []
    b = object.__new__(modulo_banco.BancoSupabase)
    b._rpc = lambda nome, **params: chamadas.append((nome, params)) or []
    b.reservar("ana", 5, bib="a", termo="t", equilibrar=True)
    nome, params = chamadas[0]
    assert nome == "reservar_paginas_equilibradas" and "p_aleatorio" not in params and "p_equilibrar" not in params


# --- novas tentativas em falhas passageiras ---

import httpx


class _Falha:
    """Cliente simulado: `.rpc(...).execute()` falha `falhas` vezes com `erro` e depois devolve dados."""

    def __init__(self, falhas, erro):
        self.falhas, self.erro, self.chamadas = falhas, erro, 0

    def rpc(self, nome, params):
        return self

    def table(self, nome):
        return self

    def select(self, *a, **k):
        return self

    def range(self, a, b):
        return self

    def execute(self):
        self.chamadas += 1
        if self.chamadas <= self.falhas:
            raise self.erro
        return type("R", (), {"data": [1, 2]})()


def _banco_com(cliente):
    b = object.__new__(modulo_banco.BancoSupabase)
    b.cliente = cliente
    b._espera = (0, 0)
    return b


def _erro_http(status):
    req = httpx.Request("POST", "https://x")
    return httpx.HTTPStatusError("falha", request=req, response=httpx.Response(status, request=req))


@pytest.mark.parametrize("erro", [httpx.ReadTimeout("t"), httpx.ConnectTimeout("t"),
                                  httpx.RemoteProtocolError("p"), _erro_http(503), _erro_http(429)])
def test_rpc_e_todas_tentam_de_novo_em_falha_passageira(erro):
    cliente = _Falha(2, erro)
    assert _banco_com(cliente)._rpc("f") == [1, 2]
    assert cliente.chamadas == 3
    cliente = _Falha(2, erro)
    assert modulo_banco._todas(_banco_com(cliente).cliente.table("t").select("*")) == [1, 2]
    assert cliente.chamadas == 3


def test_falha_sempre_levanta_o_erro_original_depois_de_3_tentativas():
    erro = httpx.ReadTimeout("sem resposta")
    cliente = _Falha(99, erro)
    with pytest.raises(httpx.ReadTimeout) as e:
        _banco_com(cliente)._rpc("f")
    assert e.value is erro and cliente.chamadas == 3


def test_erro_4xx_nao_e_retentado():
    cliente = _Falha(99, _erro_http(400))
    with pytest.raises(httpx.HTTPStatusError):
        _banco_com(cliente)._rpc("f")
    assert cliente.chamadas == 1


def test_espera_crescente_entre_as_tentativas(monkeypatch):
    dormiu = []
    monkeypatch.setattr(modulo_banco.time, "sleep", dormiu.append)
    b = _banco_com(_Falha(2, httpx.ReadTimeout("t")))
    b._espera = modulo_banco.ESPERAS
    b._rpc("f")
    assert dormiu == [1, 3]


def test_paginas_antes_do_ano_serve_de_excluir_na_reserva(fabrica):
    b = fabrica()
    for i, ano in enumerate([1880, 1884, 1886, 1887, 1888], start=1):
        b.registrar_ocorrencia({"bib": "364568_07", "acervo": "x", "termo": "t", "ocorrencia": i, "total_ocorrencias": 5,
                                "ano": str(ano), "edicao": "1", "pagina": "1", "pagina_fisica": str(i), "link": "l"})
    antes = b.paginas_antes_do_ano("364568_07", 1886)
    assert antes == [1, 2]
    b.registrar_sucesso(1, "ana", 1, 1, 1, OCR, 1.0, 0)  # já capturada não é "por capturar"
    assert b.paginas_antes_do_ano("364568_07", 1886) == [2]
    reservadas = b.reservar("ana", 10, bib="364568_07", termo="t", excluir=antes)
    assert sorted(p["ano"] for p in reservadas) == [1886, 1887, 1888]


# --- conferência (rótulos do grupo) ---

def test_conferencias_upsert_e_filtro_por_quem(banco):
    banco.registrar_anuncios(1, "v2", [anuncio(1)])
    a = banco.anuncios(1)[0]["id"]
    banco.registrar_conferencia(a, "sexo", "f", "ana")
    banco.registrar_conferencia(a, "sexo", "m", "ana")  # mesma chave (anúncio, campo, quem): substitui
    banco.registrar_conferencia(a, "idade", [20, 29], "ana")
    banco.registrar_conferencia(a, "sexo", "f", "rui")
    por = {(c["campo"], c["quem"]): c["valor"] for c in banco.conferencias()}
    assert por == {("sexo", "ana"): "m", ("idade", "ana"): [20, 29], ("sexo", "rui"): "f"}
    assert [c["campo"] for c in banco.conferencias("rui")] == ["sexo"]


def test_anuncios_para_conferir_so_do_corpus_e_sem_repetir(banco):
    banco.registrar_anuncios(1, "v2", [anuncio(1, "um"), anuncio(2, "dois")])
    a, b = (x["id"] for x in banco.anuncios(1))
    banco.registrar_campos("c7", [{"anuncio_id": a, "tipo": "fuga"}, {"anuncio_id": b, "tipo": "venda"}])
    banco.registrar_corpus(config.VERSAO_CORPUS, [{"anuncio_id": a, "texto_padrao": "um", "n_palavras": 1}])
    achados = banco.anuncios_para_conferir("ana", 10)
    assert [(x["id"], x["texto"], x["tipo"]) for x in achados] == [(a, "um", "fuga")]
    banco.registrar_conferencia(a, "sexo", "f", "ana")
    assert banco.anuncios_para_conferir("ana", 10) == []
    assert len(banco.anuncios_para_conferir("rui", 10)) == 1
