"""Início: de onde vem o projeto, o que ele faz e por onde começar."""
import streamlit as st

from hdb.app import comum

st.title("Anúncios de pessoas escravizadas na Hemeroteca Digital")

st.subheader("De onde vem este projeto")
st.markdown(
    "Esta ferramenta nasceu de um trabalho do curso de **Computador e Sociedade (ECI) da UFRJ**.  \n"
    "Nos jornais do Rio de Janeiro do século XIX havia muitos anúncios de pessoas escravizadas: fugas, vendas, "
    "aluguéis, amas de leite. Lê-los um a um é lento; com o computador dá para ler milhares e **comparar épocas**.  \n"
    "A pergunta do trabalho: **o que se anunciava mudou depois das leis de 1831, 1850, 1871 e 1888?**  \n"
    "O que começou como código do trabalho virou esta ferramenta, para que outras pessoas possam consultar os "
    "dados e repetir a análise.")

st.subheader("O que ela faz")
st.markdown(
    "1. **Captura** páginas dos jornais na [Hemeroteca Digital](https://memoria.bn.gov.br) e lê o texto (OCR).\n"
    "2. **Separa** os anúncios e anota o tipo (fuga, venda, aluguel...) e dados como sexo, idade e recompensa.\n"
    "3. **Compara** os períodos e mostra o que mudou, dizendo quão firme é cada conclusão.")

st.subheader("Por onde começar")
st.markdown(
    "- **Quero ver o que mudou** → abra **Achados**. Exemplo: veja se a recompensa nas fugas diminuiu.\n"
    "- **Quero procurar uma palavra** → abra **Explorador** e busque, por exemplo, `fugio` ou `ama de leite`.\n"
    "- **Quero testar um anúncio** → abra **Laboratório**, cole um texto e veja o que a ferramenta entende dele.\n"
    "- **Quero saber o tamanho da base** → abra **Painel**.\n"
    "- **Quero ajudar a conferir** → abra **Conferência** e diga, às cegas, o tipo de alguns anúncios.")
st.caption("Também há **Tópicos** (temas que o computador encontrou) e **Captura** (buscar páginas novas). "
           "Só Conferência e Captura gravam no banco; as outras só leem.")

st.subheader("Como ler os resultados")
st.markdown("Cada achado vem com um selo que diz quão firme ele é:")
for selo, (_, _, sentido) in comum.SELOS.items():
    st.markdown(f"{comum.selo_md(selo)} {sentido}")

st.subheader("Limites")
st.markdown(
    "- **Amostra por busca**: as páginas vêm de frases de busca, não de sorteio; os números descrevem o que a busca "
    "encontrou, não o jornal inteiro.\n"
    "- **OCR**: o texto tem erros de leitura, e parte dos campos (como recompensas) se perde.\n"
    "- **Rótulos do assistente**: as conferências feitas até agora foram rotuladas por um assistente, não pelo grupo.\n"
    "- **1888 sem páginas**: o ano da Abolição não tem páginas lidas, então o último período termina antes dele.")
