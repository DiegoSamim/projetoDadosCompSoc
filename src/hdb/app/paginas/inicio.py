"""Início: o que é o projeto, como usar cada página, os selos e os limites."""
import streamlit as st

from hdb.app import comum

st.title("Anúncios de pessoas escravizadas na Hemeroteca Digital")
st.markdown(
    "Este projeto captura páginas de jornais do século XIX da Hemeroteca Digital Brasileira, lê o texto por OCR e "
    "separa os anúncios.  \n"
    "De cada anúncio, regras extraem o tipo (fuga, aluguel, venda, ama de leite) e campos como sexo, idade, nação, "
    "recompensa e marcas no corpo.  \n"
    "Os anúncios de pessoas formam um corpus, e um modelo de tópicos (LDA) agrupa os textos parecidos.  \n"
    "A pergunta é se o que se anunciava mudou entre os períodos legais (1831, 1850, 1871, 1888).  \n"
    "Só as páginas Conferência e Captura gravam no banco; todas as outras só leem.")

st.subheader("Como usar")
st.markdown(
    "- **Painel**: o que o banco tem hoje (páginas lidas, anúncios, cobertura por jornal e década, anos sem página).\n"
    "- **Laboratório**: cole um anúncio e veja o que o código extrai, com o trecho que justificou cada campo.\n"
    "- **Explorador**: busque uma palavra ou frase nos anúncios e compare o texto original com o padronizado.\n"
    "- **Tópicos**: as palavras de cada tópico, o peso por período, anúncios típicos e a estabilidade entre sementes.\n"
    "- **Achados**: o quadro das nove afirmações, com selo de força e intervalos de confiança.")

st.subheader("Selos de força")
for selo, (_, _, sentido) in comum.SELOS.items():
    st.markdown(f"{comum.selo_md(selo)} {sentido}")

st.subheader("Limites")
st.markdown(
    "- **Amostra por busca**: as páginas vêm de frases de busca, não de sorteio; as proporções descrevem o que a busca "
    "encontrou, não o jornal inteiro.\n"
    "- **OCR**: o texto tem erros de leitura; o código perde parte dos campos (por exemplo, recompensas).\n"
    "- **Rótulos do assistente**: as conferências feitas até agora foram rotuladas por um assistente, não pelo grupo; "
    "os nomes dos tópicos são sugestões.\n"
    "- **1888 sem páginas**: o ano da Abolição não tem páginas lidas, então o último período termina antes dele.")
