"""Laboratório de campos na linha de comando: lê um anúncio e mostra o que o código extrai.

Uso, a partir da raiz do projeto:
    PYTHONPATH=src .venv/bin/python exemplos/02_laboratorio_de_campos.py "ALUGA-SE uma preta que cose e lava; rua do Cano n. 3."
    echo "Fugio um preto por nome Pedro, de nação Mina" | PYTHONPATH=src .venv/bin/python exemplos/02_laboratorio_de_campos.py
Sem argumento e sem stdin redirecionado, analisa um anúncio de exemplo. Com o pacote instalado (`pip install -e .`),
`PYTHONPATH=src` não é preciso. Não usa banco, rede nem credenciais.
"""
import sys

from hdb import campos

EXEMPLO = ("Fugio uma preta por nome Rosa, nação Benguella, é alta, robusta, traz um ferro no pescoço, é lavodeira; "
           "quem a levar à rua do Ouvidor n. 55, terá a gratificação acima mencionada.")

ROTULOS = (("sexo", "sexo"), ("idade_min", "idade (mínima)"), ("idade_max", "idade (máxima)"), ("nacoes", "nações"),
           ("cores", "cores"), ("condicao", "condição"), ("nomes", "nomes"), ("oficios", "ofícios"),
           ("recompensa", "recompensa"), ("valor", "valor"), ("endereco", "endereço"))


def ler_texto():
    if len(sys.argv) > 1:
        return " ".join(sys.argv[1:])
    lido = "" if sys.stdin.isatty() else sys.stdin.read().strip()
    if lido:
        return lido
    print("(nenhum texto dado; usando o anúncio de exemplo)\n")
    return EXEMPLO


def main():
    texto = ler_texto()
    if not texto:
        sys.exit("Texto vazio.")
    r = campos.extrair_anuncio({"texto": texto})
    print(f"Texto: {texto}\n")
    print(f"Tipo: {r['tipo']}" + ("  (procura: o anunciante quer comprar ou achar)" if r["procura"] else ""))
    print("Campos:")
    for chave, rotulo in ROTULOS:
        valor = r.get(chave)
        if valor not in (None, "", [], False):
            print(f"  {rotulo}: {valor}")
    print("Evidências (o trecho do texto que sustenta cada campo):")
    for campo, trecho in (r.get("evidencias") or {}).items():
        print(f"  {campo}: {trecho}")
    print(f"\nVersão da extração: {r['versao']}. Campos ausentes podem ser perda do OCR, não ausência no original.")


if __name__ == "__main__":
    main()
