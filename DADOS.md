# Sobre os dados

## De onde vêm
Os textos analisados são de **jornais do Rio de Janeiro do século XIX** (1821 a 1887), consultados na
[Hemeroteca Digital Brasileira](https://memoria.bn.gov.br), da Biblioteca Nacional. São, principalmente, o
*Jornal do Commercio*, o *Diário do Rio de Janeiro* e o *Diario Fluminense*. Citar sempre o jornal, a data e a
página, e a Hemeroteca como fonte.

## O que o projeto produz
- **Texto de OCR** de cada página, com os erros de leitura que o programa de reconhecimento comete.
- **Anúncios** separados por heurística, **campos** extraídos por regras (tipo, sexo, idade, nação, recompensa,
  marcas no corpo), **corpus** com a grafia padronizada e **tópicos** do modelo LDA.
- **Imagens das páginas:** a ferramenta as apaga depois de guardar o texto. Elas **não** fazem parte do repositório.

## O que fica fora do git
- `data/` (imagens, cache do OCR, bancos locais) e o arquivo `.env` (chaves de acesso).
- O banco compartilhado do grupo (Supabase). Para ver a ferramenta funcionando sem ele, use o banco de
  demonstração (`demo/`), que traz uma amostra pequena de anúncios.

## Licença
O **código** é licenciado sob MIT (ver `LICENSE`). Os **dados derivados** produzidos pelo projeto (campos
extraídos, corpus e tópicos) podem ser reutilizados com a mesma licença, citando o projeto (ver `CITATION.cff`).
Os textos dos jornais são fontes históricas; as condições de uso do acervo digitalizado são as da Biblioteca
Nacional, e quem reutilizar as imagens deve consultá-las.

## Cuidados no uso
- Os anúncios foram escritos por quem comprava, vendia, alugava ou procurava pessoas escravizadas. Eles
  trazem o ponto de vista de quem anunciava, e as descrições (cor, marcas, “qualidades”) são argumentos de venda
  ou de captura.
- Os rótulos de conferência usados para medir a qualidade da extração foram feitos com apoio de um agente auxiliar de
  análise, e não por historiadores; a conferência pelo grupo é um passo pendente.
- A amostra vem de buscas por frases, e não de um sorteio dos jornais. As proporções descrevem o que a busca
  encontrou.
- Pedidos ao site da Biblioteca Nacional: respeitar as pausas da ferramenta, nunca tentar burlar o CAPTCHA (uma
  pessoa o digita) e parar quando o site pedir espera.
