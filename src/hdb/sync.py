"""Sincronização entre o banco local (SQLite) e o remoto (Supabase): `hdb sync enviar | baixar | status`.

O sincronizador trabalha entre dois bancos quaisquer por um adaptador mínimo (ler, contar, gravar, ids), de modo que
os testes usam dois `BancoSQLite` e o Supabase real usa `AdaptadorSupabase`. Os ids de cada banco são diferentes: as
chaves estrangeiras viajam como chave natural (ex.: página = (bib, pagina_fisica)) e são traduzidas para o id do
destino; o mapa é refeito a cada execução, sem tabela de mapeamento. Nada é apagado: a origem prevalece nas linhas
dos dois lados, salvo as proteções de `_decidir`. Marcas d'água (tabela `sync_estado` do banco local) tornam a
execução incremental: só se lê da origem o que tem data maior ou igual à marca (o `>=` repete as linhas de data
igual à da marca, o que é inofensivo porque a gravação é por upsert e o que não mudou não conta como atualizado).
"""
import json
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone

DIRECOES = ("enviar", "baixar")
NUNCA_ENVIAR = ("id", "busca")  # `id` é de cada banco; `busca` é tsvector gerado


@dataclass(frozen=True)
class Tabela:
    """Uma tabela sincronizada. `chaves` são as colunas de conflito do upsert (podem incluir chaves estrangeiras);
    `colunas` as que viajam (sem id, sem colunas geradas e sem as de reserva); `fks` mapeia coluna -> tabela-pai."""
    nome: str
    chaves: tuple
    colunas: tuple
    fks: dict = field(default_factory=dict)
    data: str = None  # coluna de data do incremental; None = tabela sempre comparada inteira
    datas: tuple = ()  # colunas de data (para normalizar e comparar)
    lote: int = 500
    tem_id: bool = True

    @property
    def inteira(self):
        return self.data is None

    @property
    def ordem(self):
        return ([self.data] if self.data else []) + (["id"] if self.tem_id else list(self.chaves))


_TABELAS = (
    Tabela("acervos", ("bib",), ("bib", "nome", "criado_em", "ano_inicio", "ano_fim", "total_paginas"),
           datas=("criado_em",), tem_id=False),
    Tabela("paginas", ("bib", "pagina_fisica"),
           ("bib", "pagina_fisica", "ano", "edicao", "pagina", "link", "status", "tentativas", "ultimo_erro",
            "etapa_erro", "largura", "altura", "bytes", "capturada_em", "criado_em", "atualizado_em"),
           data="atualizado_em", datas=("capturada_em", "criado_em", "atualizado_em")),
    Tabela("ocorrencias", ("bib", "termo", "posicao"),
           ("pagina_id", "bib", "termo", "posicao", "total", "coletada_em"),
           fks={"pagina_id": "paginas"}, data="coletada_em", datas=("coletada_em",)),
    Tabela("textos_ocr", ("pagina_id", "motor"),
           ("pagina_id", "motor", "texto", "confianca", "colunas", "segundos", "criado_em"),
           fks={"pagina_id": "paginas"}, data="criado_em", datas=("criado_em",), lote=20),
    Tabela("paginas_palavras", ("pagina_id",),
           ("pagina_id", "largura", "altura", "palavras_gz", "n_palavras", "criado_em"),
           fks={"pagina_id": "paginas"}, data="criado_em", datas=("criado_em",), lote=50, tem_id=False),
    Tabela("anuncios", ("pagina_id", "versao", "ordem"),
           ("pagina_id", "versao", "ordem", "coluna", "titulo", "abertura", "texto_bruto", "texto", "confianca",
            "x0", "y0", "x1", "y1", "n_linhas", "largo", "criado_em"),
           fks={"pagina_id": "paginas"}, data="criado_em", datas=("criado_em",), lote=200),
    Tabela("anuncio_campos", ("anuncio_id", "versao"),
           ("anuncio_id", "versao", "tipo", "procura", "sexo", "idade_min", "idade_max", "nacoes", "cores",
            "condicao", "nomes", "oficios", "recompensa", "valor", "endereco", "evidencias", "criado_em"),
           fks={"anuncio_id": "anuncios"}, data="criado_em", datas=("criado_em",), tem_id=False),
    Tabela("anuncio_corpus", ("anuncio_id", "versao"),
           ("anuncio_id", "versao", "texto_padrao", "n_palavras", "criado_em"),
           fks={"anuncio_id": "anuncios"}, data="criado_em", datas=("criado_em",), tem_id=False),
    Tabela("topico_modelos", ("versao",),
           ("versao", "versao_corpus", "n_topicos", "semente", "n_docs", "n_vocab", "perplexidade", "criado_em"),
           datas=("criado_em",), tem_id=False),
    Tabela("topico_palavras", ("versao", "topico", "palavra"), ("versao", "topico", "palavra", "peso"),
           tem_id=False),
    Tabela("anuncio_topicos", ("anuncio_id", "versao", "topico"),
           ("anuncio_id", "versao", "topico", "proporcao"), fks={"anuncio_id": "anuncios"}, tem_id=False),
    Tabela("contagens", ("bib", "termo"), ("bib", "termo", "paginas", "contado_em"), datas=("contado_em",)),
    Tabela("acervos_periodos", ("local", "periodo", "posicao"),
           ("local", "periodo", "posicao", "nome_lista", "bib", "erro", "descoberto_em"),
           datas=("descoberto_em",)),
    Tabela("conferencias", ("anuncio_id", "campo", "quem"), ("anuncio_id", "campo", "valor", "quem", "criado_em"),
           fks={"anuncio_id": "anuncios"}, data="criado_em", datas=("criado_em",)),
)
TABELAS = {t.nome: t for t in _TABELAS}


def escolher_tabelas(nomes=None):
    """As tabelas pedidas ("a,b" ou lista), na ordem de dependência; ValueError se alguma não existe."""
    if not nomes:
        return list(_TABELAS)
    if isinstance(nomes, str):
        nomes = nomes.split(",")
    pedidas = {n.strip() for n in (getattr(n, "nome", n) for n in nomes) if n.strip()}
    desconhecidas = sorted(pedidas - set(TABELAS))
    if desconhecidas:
        raise ValueError(f"tabela desconhecida: {', '.join(desconhecidas)}; use: {', '.join(TABELAS)}")
    return [t for t in _TABELAS if t.nome in pedidas]


def tabela_ausente(erro):
    """O erro do PostgREST (ou do SQLite) para uma tabela que não existe: PGRST205, 42P01, 404 ou a mensagem."""
    resposta = getattr(erro, "response", None)
    texto = f"{getattr(erro, 'code', '')} {getattr(erro, 'message', '')} {erro}".lower()
    return (getattr(resposta, "status_code", None) == 404 or "pgrst205" in texto or "42p01" in texto
            or "could not find the table" in texto
            or ("relation" in texto and "does not exist" in texto))


# --- datas e comparação de valores ---

def _instante(valor):
    """A data como datetime sem fuso, em UTC (texto sem fuso vale como UTC, como o Postgres lê)."""
    d = valor if isinstance(valor, datetime) else datetime.fromisoformat(str(valor).replace(" ", "T", 1))
    return d.astimezone(timezone.utc).replace(tzinfo=None) if d.tzinfo else d


def _data_local(valor):
    """A data no formato do banco local ("2026-01-01 12:00:00", UTC); None fica None."""
    return None if valor is None else _instante(valor).isoformat(sep=" ")


def _igual(a, b, eh_data=False):
    if a is None or b is None:
        return a is None and b is None
    if eh_data:
        return _instante(a) == _instante(b)
    if isinstance(a, bool) or isinstance(b, bool):
        return bool(a) == bool(b)
    if isinstance(a, float) or isinstance(b, float):  # real do Postgres tem menos casas que o double do Python
        return math.isclose(float(a), float(b), rel_tol=1e-6, abs_tol=1e-9)
    return a == b


# --- adaptadores ---

def _filtrar(consulta, onde):
    """Aplica `onde` ({coluna: valor | lista | ("gt"|"gte", valor)}) a uma consulta do cliente."""
    for coluna, valor in (onde or {}).items():
        if isinstance(valor, list):
            consulta = consulta.in_(coluna, valor)
        elif isinstance(valor, tuple):
            consulta = getattr(consulta, valor[0])(coluna, valor[1])
        else:
            consulta = consulta.eq(coluna, valor)
    return consulta


class _Adaptador:
    """O que os dois adaptadores têm em comum: a leitura paginada pelo cliente e o mapa de ids."""

    def __init__(self, banco):
        self.banco = banco

    def ler(self, tabela, colunas=None, onde=None, lote=1000, ordem=None):
        """Gera lotes (listas de dicts) de até `lote` linhas, paginando; o Supabase devolve no máximo 1000."""
        lote, inicio = min(lote, 1000), 0
        while True:
            consulta = _filtrar(self.banco.cliente.table(tabela).select(", ".join(colunas) if colunas else "*"), onde)
            for coluna in ordem or ():
                consulta = consulta.order(coluna)
            dados = consulta.range(inicio, inicio + lote - 1).execute().data
            if dados:
                yield dados
            if len(dados) < lote:
                return
            inicio += lote

    def ids(self, tabela, chaves):
        """{valores das colunas `chaves` (tupla): id da linha} da tabela inteira."""
        mapa = {}
        for lote in self.ler(tabela, ["id", *chaves], ordem=["id"]):
            mapa.update({tuple(l[c] for c in chaves): l["id"] for l in lote})
        return mapa


class AdaptadorSQLite(_Adaptador):
    """SQL direto na conexão do `BancoSQLite` (JSON gravado como texto e booleanos como 0/1)."""

    def _colunas(self, tabela):
        return [l[1] for l in self.banco._con.execute(f'pragma table_info("{tabela}")').fetchall()]

    def contar(self, tabela, onde=None):
        colunas, filtros, params = self._colunas(tabela), [], []
        for coluna, valor in (onde or {}).items():
            if coluna not in colunas:
                raise ValueError(f"coluna desconhecida em {tabela}: {coluna!r}")
            operador, valor = ({"gt": ">", "gte": ">="}[valor[0]], valor[1]) if isinstance(valor, tuple) else ("=", valor)
            filtros.append(f'"{coluna}" {operador} ?')
            params.append(valor)
        sql = f'select count(*) from "{tabela}"' + (" where " + " and ".join(filtros) if filtros else "")
        with self.banco._trava:
            return self.banco._con.execute(sql, params).fetchone()[0]

    def gravar(self, tabela, linhas, chaves_conflito):
        """Upsert em lote; só vão as colunas que o esquema local declara (e nunca `id` nem as geradas)."""
        if not linhas:
            return 0
        existentes = set(self._colunas(tabela))
        colunas = [c for c in linhas[0] if c in existentes and c not in NUNCA_ENVIAR]
        datas = TABELAS[tabela].datas if tabela in TABELAS else ()
        json_, bool_ = self.banco.cliente.json_da_tabela(tabela), self.banco.cliente.colunas_bool

        def valor(coluna, v):
            if v is None:
                return None
            if coluna in json_:
                return json.dumps(v, ensure_ascii=False)
            if coluna in bool_:
                return int(bool(v))
            return _data_local(v) if coluna in datas else v

        mudar = [c for c in colunas if c not in chaves_conflito]
        sql = (f'insert into "{tabela}" ({", ".join(colunas)}) values ({", ".join("?" * len(colunas))})'
               f' on conflict ({", ".join(chaves_conflito)}) '
               + (f'do update set {", ".join(f"{c} = excluded.{c}" for c in mudar)}' if mudar else "do nothing"))
        with self.banco._tx():
            self.banco._con.executemany(sql, [[valor(c, l.get(c)) for c in colunas] for l in linhas])
        return len(linhas)


class AdaptadorSupabase(_Adaptador):
    """O Supabase pelo cliente do `BancoSupabase` (que já refaz as chamadas nas falhas passageiras)."""

    def contar(self, tabela, onde=None):
        t = TABELAS[tabela]
        coluna = "id" if t.tem_id else t.chaves[0]
        consulta = _filtrar(self.banco.cliente.table(tabela).select(coluna, count="exact"), onde)
        return consulta.limit(1).execute().count

    def gravar(self, tabela, linhas, chaves_conflito):
        if not linhas:
            return 0
        limpas = [{c: v for c, v in l.items() if c not in NUNCA_ENVIAR} for l in linhas]
        self.banco.cliente.table(tabela).upsert(limpas, on_conflict=",".join(chaves_conflito)).execute()
        return len(limpas)


def adaptador_para(banco):
    return AdaptadorSQLite(banco) if hasattr(banco, "_con") else AdaptadorSupabase(banco)


# --- o sincronizador ---

def _contagem():
    return {"criadas": 0, "atualizadas": 0, "iguais": 0, "ignoradas": 0, "sem_pai": 0}


class Sincronizador:
    """Sincroniza `local` (BancoSQLite, onde ficam as marcas) com `remoto`, que pode ser outro BancoSQLite (testes)."""

    def __init__(self, local, remoto, saida=None):
        self.local, self.remoto = local, remoto
        self.adaptadores = {"local": adaptador_para(local), "remoto": adaptador_para(remoto)}
        self.saida = saida or (lambda texto: None)
        self._papeis, self._mapas = {}, {}

    @staticmethod
    def _lados(direcao):
        """(origem, destino) como chaves de `adaptadores`."""
        if direcao not in DIRECOES:
            raise ValueError(f"direção inválida: {direcao!r}; use enviar ou baixar")
        return ("local", "remoto") if direcao == "enviar" else ("remoto", "local")

    # mapa de ids: {id: chave natural} e {chave natural: id} de cada lado, lido uma vez por tabela-pai

    def _natural(self, lado, tabela, valores):
        """A chave natural (tupla achatada): cada chave estrangeira vira a chave natural da linha-pai."""
        nat = []
        for coluna, valor in zip(tabela.chaves, valores):
            if coluna in tabela.fks:
                pai = self._mapa(lado, tabela.fks[coluna])[0].get(valor)
                if pai is None:
                    return None
                nat.extend(pai)
            else:
                nat.append(valor)
        return tuple(nat)

    def _mapa(self, lado, nome):
        if (lado, nome) not in self._mapas:
            tabela = TABELAS[nome]
            id_nat = {}
            for bruta, id_ in self._adaptador(lado).ids(nome, tabela.chaves).items():
                nat = self._natural(lado, tabela, bruta)
                if nat is not None:
                    id_nat[id_] = nat
            self._mapas[(lado, nome)] = (id_nat, {nat: id_ for id_, nat in id_nat.items()})
        return self._mapas[(lado, nome)]

    def _adaptador(self, lado):
        return self.adaptadores[self._papeis[lado]]

    # --- execução ---

    def executar(self, direcao, tabelas=None, simular=False, tudo=False):
        """Copia da origem para o destino; devolve {tabela: contagens}. Com `simular` só calcula (não grava nem move marcas)."""
        origem, destino = self._lados(direcao)
        self._papeis = {"origem": origem, "destino": destino}
        self._mapas = {}
        resultado = {}
        for tabela in escolher_tabelas(tabelas):
            try:
                resultado[tabela.nome] = self._tabela(tabela, direcao, simular, tudo)
            except Exception as e:
                if not tabela_ausente(e):
                    raise
                resultado[tabela.nome] = {**_contagem(), "ausente": True}
                self.saida(f"a tabela {tabela.nome} ainda não existe no {self._nome_do_banco('remoto')}; "
                           "aplique db/schema.sql (pulei essa tabela)")
                continue
            self.saida(f"{tabela.nome}: {resultado[tabela.nome]}")
        return resultado

    @staticmethod
    def _nome_do_banco(lado):
        return "Supabase" if lado == "remoto" else "banco local"

    def _tabela(self, t, direcao, simular, tudo):
        origem, destino = self._adaptador("origem"), self._adaptador("destino")
        marca = None if tudo or t.inteira else self.local.marca_sync(t.nome, direcao)
        onde = {t.data: ("gte", marca)} if marca else None
        conta, bloqueada = _contagem(), False
        for lote in origem.ler(t.nome, list(t.colunas), onde, t.lote, t.ordem):
            novas = []
            for linha in lote:
                nova = self._converter(t, linha)
                if nova is None:
                    conta["sem_pai"] += 1
                    conta["ignoradas"] += 1
                else:
                    novas.append(nova)
            antigas = self._existentes(t, destino, novas)
            gravar = []
            for nova in novas:
                if not simular and any(nova[c] is None for c in t.fks):  # o pai não está no destino
                    conta["sem_pai"] += 1
                    conta["ignoradas"] += 1
                    continue
                acao = self._decidir(t, nova, antigas.get(tuple(nova[c] for c in t.chaves)), simular)
                conta[acao] += 1
                if acao in ("criadas", "atualizadas"):
                    gravar.append(nova)
            if gravar and not simular:
                destino.gravar(t.nome, gravar, list(t.chaves))
                self._mapas.pop(("destino", t.nome), None)
            bloqueada = bloqueada or bool(conta["sem_pai"])  # a marca não passa de linhas ainda não copiadas
            if not simular and not bloqueada and t.data and lote[-1].get(t.data):
                if marca is None or str(lote[-1][t.data]) > str(marca):
                    marca = str(lote[-1][t.data])
                    self.local.gravar_marca_sync(t.nome, direcao, marca)
        return conta

    def _converter(self, t, linha):
        """A linha da origem pronta para o destino (chaves estrangeiras pelo id do destino); None se a origem não tem o pai."""
        nova = {c: linha[c] for c in t.colunas}
        for coluna, pai in t.fks.items():
            nat = self._mapa("origem", pai)[0].get(linha[coluna])
            if nat is None:
                return None
            nova[coluna] = self._mapa("destino", pai)[1].get(nat)  # None: o pai ainda não está no destino
        if t.nome == "paginas" and nova["status"] == "reservada":  # a reserva é de quem a fez: nunca viaja
            nova["status"] = "pendente"
        return nova

    def _existentes(self, t, destino, novas):
        """{chave: linha} do destino para as chaves do lote (consulta por IN em cada coluna; o resto se confere aqui)."""
        resolvidas = [n for n in novas if all(n[c] is not None for c in t.chaves)]
        if not resolvidas:
            return {}
        onde = {c: sorted({n[c] for n in resolvidas}, key=str) for c in t.chaves}
        achadas = {}
        for lote in destino.ler(t.nome, list(t.colunas), onde, 1000, t.ordem):
            achadas.update({tuple(l[c] for c in t.chaves): l for l in lote})
        return achadas

    def _decidir(self, t, nova, antiga, simular):
        """"criadas", "atualizadas", "iguais" ou "ignoradas" (por proteção ou por falta do pai no destino)."""
        if any(nova[c] is None for c in t.fks):
            return "criadas" if simular else "ignoradas"
        if antiga is None:
            return "criadas"
        if all(_igual(nova[c], antiga.get(c), c in t.datas) for c in t.colunas):
            return "iguais"
        if t.nome == "paginas" and antiga["status"] == "ok" and nova["status"] != "ok":
            return "ignoradas"  # uma página capturada não volta a pendente
        if "atualizado_em" in t.colunas and _instante(antiga["atualizado_em"]) > _instante(nova["atualizado_em"]):
            return "ignoradas"  # o destino é mais novo
        return "atualizadas"

    # --- status ---

    def status(self, tabelas=None):
        """Por tabela: linhas local e remoto e quantas há de novas em cada direção (segundo as marcas)."""
        linhas = []
        for t in escolher_tabelas(tabelas):
            try:
                local, remoto = (self.adaptadores[l].contar(t.nome) for l in ("local", "remoto"))
            except Exception as e:
                if not tabela_ausente(e):
                    raise
                linhas.append({"tabela": t.nome, "local": 0, "remoto": 0, "enviar": 0, "baixar": 0, "ausente": True})
                continue
            linha = {"tabela": t.nome, "local": local, "remoto": remoto}
            for direcao, (origem, destino) in (("enviar", (local, remoto)), ("baixar", (remoto, local))):
                if t.inteira:  # sem data: a diferença de contagem é uma estimativa
                    novas = max(0, origem - destino)
                else:
                    marca = self.local.marca_sync(t.nome, direcao)
                    lado = "local" if direcao == "enviar" else "remoto"
                    novas = self.adaptadores[lado].contar(t.nome, {t.data: ("gt", marca)} if marca else None)
                linha[direcao] = novas
            linhas.append(linha)
        return linhas


def formatar_resumo(resultado, simulado=False):
    """Tabela de texto com criadas, atualizadas, iguais e ignoradas por tabela."""
    verbo = ("seriam criadas", "seriam atualizadas") if simulado else ("criadas", "atualizadas")
    linhas = [f"{'tabela':<18}{verbo[0]:>16}{verbo[1]:>18}{'iguais':>10}{'ignoradas':>11}"]
    for nome, c in resultado.items():
        if c.get("ausente"):
            linhas.append(f"{nome:<18}  (a tabela não existe no Supabase; aplique db/schema.sql)")
            continue
        linhas.append(f"{nome:<18}{c['criadas']:>16}{c['atualizadas']:>18}{c['iguais']:>10}{c['ignoradas']:>11}")
    sem_pai = sum(c["sem_pai"] for c in resultado.values())
    if sem_pai:
        linhas.append(f"({sem_pai} linhas ignoradas porque a linha-pai não está no destino; sincronize a tabela-pai antes)")
    return "\n".join(linhas)


def formatar_status(linhas):
    cabecalho = f"{'tabela':<18}{'local':>10}{'remoto':>10}{'a enviar':>10}{'a baixar':>10}"
    return "\n".join([cabecalho] + [
        f"{l['tabela']:<18}  (a tabela não existe no Supabase; aplique db/schema.sql)" if l.get("ausente") else
        f"{l['tabela']:<18}{l['local']:>10}{l['remoto']:>10}{l['enviar']:>10}{l['baixar']:>10}" for l in linhas])
