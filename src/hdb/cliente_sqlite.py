"""Fachada do cliente do supabase-py sobre o SQLite local: `cliente.table(nome).select(...).eq(...).execute().data`.

Só o que o projeto usa: select, eq, neq, in_, lt, gt, gte, lte, order, range, limit e execute. Nomes de tabela e de
coluna são conferidos contra o esquema (lista branca) e os valores sempre vão como parâmetros SQL. Na leitura as
colunas JSON viram listas/dicts e as booleanas viram True/False/None, inclusive nas views (que perdem o tipo
declarado), por um mapa de colunas por nome.
"""
import json
import re

_NOME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_INTERNAS = ("sqlite_", "anuncios_fts", "textos_fts")  # tabelas do próprio SQLite e do índice de busca
_VIEWS_BOOLEANAS = ("cobre_mais_que_a_decada",)  # booleanas que só existem em views


def mapas_de_tipos(con, por_tabela=False):
    """(colunas JSON, colunas booleanas) pelo tipo declarado no esquema; `anuncio_campos` vale também com `c_`.

    Um nome que é JSON numa tabela e outro tipo em outra (`valor`, em `conferencias` e `anuncio_campos`) é ambíguo:
    sai do mapa global e só vale com a tabela conhecida. Com `por_tabela`, devolve também {tabela: colunas JSON}."""
    json_, bool_, outros, tabelas = set(), set(_VIEWS_BOOLEANAS), set(), {}
    for (nome,) in con.execute("select name from sqlite_master where type = 'table'").fetchall():
        tabelas[nome] = set()
        for _, coluna, tipo, *_ in con.execute(f'pragma table_info("{nome}")').fetchall():
            alvo = json_ if tipo.upper() == "JSON" else bool_ if tipo.upper() == "BOOLEAN" else None
            if tipo.upper() == "JSON":
                tabelas[nome].add(coluna)
            elif alvo is None:
                outros.add(coluna)
            if alvo is not None:
                alvo.add(coluna)
                if nome == "anuncio_campos":
                    alvo.add("c_" + coluna)
    json_ -= outros
    return (json_, bool_, tabelas) if por_tabela else (json_, bool_)


class Resposta:
    """O que `.execute()` devolve: `.data` (lista de dicts) e `.count`."""

    def __init__(self, dados):
        self.data = dados
        self.count = len(dados)


class ClienteSQLite:
    """`table(nome)` devolve uma consulta encadeável; `con` e `trava` vêm do `BancoSQLite`."""

    def __init__(self, con, trava):
        self.con, self.trava = con, trava
        self.colunas_json, self.colunas_bool, self._json_por_tabela = mapas_de_tipos(con, por_tabela=True)

    def json_da_tabela(self, tabela):
        """Colunas JSON de uma tabela (as ambíguas entre tabelas só aparecem aqui)."""
        return self._json_por_tabela.get(tabela, set()) | self.colunas_json

    def decodificar(self, linha, tabela=None):
        """Dict de uma linha lida: JSON em texto vira lista/dict e 0/1 vira False/True."""
        json_ = self.json_da_tabela(tabela) if tabela else self.colunas_json
        for chave, valor in linha.items():
            if valor is None:
                continue
            if chave in json_ and isinstance(valor, str):
                linha[chave] = json.loads(valor)
            elif chave in self.colunas_bool:
                linha[chave] = bool(valor)
        return linha

    def ler(self, sql, params=(), tabela=None):
        """Executa um select e devolve as linhas como dicts já decodificados."""
        with self.trava:
            cursor = self.con.execute(sql, params)
            nomes = [d[0] for d in cursor.description]
            return [self.decodificar(dict(zip(nomes, linha)), tabela) for linha in cursor.fetchall()]

    def _colunas(self, tabela):
        return [l[1] for l in self.con.execute(f'pragma table_info("{tabela}")').fetchall()]

    def table(self, nome):
        with self.trava:
            existentes = {n for (n,) in self.con.execute(
                "select name from sqlite_master where type in ('table', 'view')").fetchall()
                if not n.startswith(_INTERNAS)}
            if nome not in existentes or not _NOME.match(nome):
                raise ValueError(f"tabela desconhecida: {nome!r}")
            return Consulta(self, nome, self._colunas(nome))


class Consulta:
    """Uma consulta em montagem; cada método devolve ela mesma."""

    def __init__(self, cliente, tabela, colunas):
        self._cliente, self._tabela, self._colunas = cliente, tabela, colunas
        self._selecao = list(colunas)
        self._filtros, self._parametros, self._ordem = [], [], []
        self._limite = self._inicio = None

    def _coluna(self, nome):
        if nome not in self._colunas:
            raise ValueError(f"coluna desconhecida em {self._tabela}: {nome!r}")
        return f'"{nome}"'

    def select(self, colunas="*", **_):
        """`"a,b,c"` ou `"*"`; `count=`/`head=` do supabase-py são aceitos e ignorados."""
        if colunas.strip() == "*":
            self._selecao = list(self._colunas)
        else:
            self._selecao = [c.strip() for c in colunas.split(",") if c.strip()]
            for c in self._selecao:
                self._coluna(c)
        return self

    def _comparar(self, coluna, operador, valor):
        self._filtros.append(f"{self._coluna(coluna)} {operador} ?")
        self._parametros.append(valor)
        return self

    def eq(self, coluna, valor):
        if valor is None:
            self._filtros.append(f"{self._coluna(coluna)} is null")
            return self
        return self._comparar(coluna, "=", valor)

    def neq(self, coluna, valor):
        if valor is None:
            self._filtros.append(f"{self._coluna(coluna)} is not null")
            return self
        return self._comparar(coluna, "<>", valor)

    def lt(self, coluna, valor):
        return self._comparar(coluna, "<", valor)

    def gt(self, coluna, valor):
        return self._comparar(coluna, ">", valor)

    def lte(self, coluna, valor):
        return self._comparar(coluna, "<=", valor)

    def gte(self, coluna, valor):
        return self._comparar(coluna, ">=", valor)

    def in_(self, coluna, valores):
        self._filtros.append(f"{self._coluna(coluna)} in (select value from json_each(?))")
        self._parametros.append(json.dumps(list(valores)))
        return self

    def order(self, coluna, desc=False):
        """Como o Postgres: nulos por último no crescente e primeiro no decrescente."""
        self._ordem.append(f"{self._coluna(coluna)} {'desc nulls first' if desc else 'asc nulls last'}")
        return self

    def range(self, inicio, fim):
        """Linhas de `inicio` a `fim`, os dois inclusive."""
        self._inicio, self._limite = int(inicio), int(fim) - int(inicio) + 1
        return self

    def limit(self, n):
        self._limite = int(n)
        return self

    def execute(self):
        sql = f'select {", ".join(self._coluna(c) for c in self._selecao)} from "{self._tabela}"'
        if self._filtros:
            sql += " where " + " and ".join(self._filtros)
        if self._ordem:
            sql += " order by " + ", ".join(self._ordem)
        parametros = list(self._parametros)
        if self._limite is not None or self._inicio is not None:
            sql += " limit ? offset ?"
            parametros += [-1 if self._limite is None else self._limite, self._inicio or 0]
        return Resposta(self._cliente.ler(sql, parametros, self._tabela))

