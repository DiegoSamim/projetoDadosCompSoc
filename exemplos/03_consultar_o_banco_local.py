"""Consultas ao banco local (SQLite): por período, por campo e busca de texto.

Uso, a partir da raiz do projeto:
    PYTHONPATH=src .venv/bin/python exemplos/03_consultar_o_banco_local.py
Cria um mini-banco temporário com cinco anúncios (ver minibanco.py), apagado ao fim. Se existir
`demo/hdb_demo.sqlite` (banco de demonstração; ainda não incluído no repositório), usa esse. Para consultar o seu
banco, troque o caminho pelo de `HDB_SQLITE` (padrão `data/hdb.sqlite`). Não usa rede nem credenciais.
"""
import tempfile
from collections import Counter
from pathlib import Path

import minibanco
from hdb.banco_sqlite import BancoSQLite

DEMO = Path("demo/hdb_demo.sqlite")


def principal(banco):
    tabela = banco.cliente.table("anuncios_completos")

    # 1. Por período: quantos anúncios de cada tipo em cada período legal.
    #    `anuncios_completos` junta o anúncio, o ano da página e os campos mais recentes (colunas c_...).
    linhas = tabela.select("id,periodo_legal,c_tipo").execute().data
    print("1. Anúncios por período e tipo")
    contagem = Counter((l["periodo_legal"] or "sem ano", l["c_tipo"] or "sem tipo") for l in linhas)
    for (periodo, tipo), n in sorted(contagem.items()):
        print(f"   {periodo}: {tipo} = {n}")

    # 2. Por campo: as fugas que citam nação (c_nacoes é uma lista).
    fugas = tabela.select("id,ano,c_nacoes,texto").eq("c_tipo", "fuga").execute().data
    print("\n2. Fugas que citam nação")
    for f in fugas:
        if f["c_nacoes"]:
            print(f"   id {f['id']} ({f['ano']}): {', '.join(f['c_nacoes'])}")

    # 3. Busca de texto (FTS5): sem acento nem maiúsculas; todas as palavras têm de aparecer.
    termo = "ferro"
    print(f"\n3. Busca por '{termo}'")
    for a in banco.buscar_anuncios(termo, limite=5):
        print(f"   id {a['id']} [{a['c_tipo']}] {a['trecho']}")


def main():
    if DEMO.exists():
        print(f"Usando o banco de demonstração {DEMO}\n")
        banco = BancoSQLite(DEMO)
        principal(banco)
        banco.fechar()
        return
    with tempfile.TemporaryDirectory() as pasta:
        banco = minibanco.criar(Path(pasta) / "mini.sqlite")
        principal(banco)
        banco.fechar()


if __name__ == "__main__":
    main()
