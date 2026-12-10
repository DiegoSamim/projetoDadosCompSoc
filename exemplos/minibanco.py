"""Mini-banco SQLite com cinco anúncios para os exemplos 02 e 03.

Os textos são os cinco exemplos do Laboratório da interface (`hdb.app.dados.EXEMPLOS`), com o OCR como saiu, erros
incluídos. Os anos, os jornais e as páginas abaixo são INVENTADOS, só para os anúncios caírem em períodos
diferentes; não dizem de que edição cada texto veio. Não usa rede nem credenciais.
"""
from hdb import campos
from hdb.app.dados import EXEMPLOS
from hdb.banco_sqlite import BancoSQLite

# ano inventado de cada exemplo, na ordem de EXEMPLOS
ANOS = (1846, 1861, 1873, 1829, 1862)

OCR_DA_PAGINA = {"texto": "texto da página (omitido neste exemplo)", "confianca": 85.0, "colunas": 4,
                 "motor": "tesseract (exemplo)", "segundos": 1.0}


def criar(caminho):
    """Cria o banco em `caminho` (arquivo novo), grava os anúncios e os campos e o devolve aberto."""
    banco = BancoSQLite(caminho)
    for i, ((titulo, texto, _), ano) in enumerate(zip(EXEMPLOS, ANOS), start=1):
        bib = "exemplo_01"
        banco.atualizar_acervo(bib, nome="Jornal de exemplo")
        pagina = banco.garantir_pagina({
            "bib": bib, "acervo": "Jornal de exemplo", "termo": "exemplo", "ocorrencia": i, "total_ocorrencias": 5,
            "ano": str(ano), "edicao": "00001", "pagina": "4", "pagina_fisica": str(1000 + i), "link": ""})
        banco.registrar_sucesso(pagina["id"], "exemplo", 100, 100, 1000, OCR_DA_PAGINA, 1.0, 0)
        banco.registrar_anuncios(pagina["id"], "v2", [{
            "ordem": 1, "coluna": 1, "titulo": None, "abertura": texto.split()[0], "texto_bruto": texto,
            "texto": texto, "confianca": 85.0, "x0": 0, "y0": 0, "x1": 1, "y1": 1, "n_linhas": 5, "largo": False}])
        anuncio = banco.anuncios(pagina["id"])[0]
        banco.registrar_campos("c7", [{"anuncio_id": anuncio["id"], **campos.extrair_anuncio({"texto": texto})}])
    return banco
