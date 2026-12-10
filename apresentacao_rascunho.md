# PROMPT — Apresentação: anúncios de pessoas escravizadas nos jornais do Rio (1821–1887)

## Instruções para quem vai montar os slides
- **Público:** turma e professor de um curso de dados e ciências sociais computacionais. Sabem o básico de programação, não necessariamente de história do Brasil.
- **Duração:** cerca de 20 minutos. São 24 slides, e os marcados com "(opcional)" podem cair se o tempo for 15 minutos. Há 4 slides de reserva para as perguntas.
- **Apresentadores:** Diego (blocos 2 e 3) e os pesquisadores 1, 2 e 3 (um período cada no bloco 4). Abertura e fechamento são compartilhados.
- **Tom e linguagem:**
  - Sóbrio e respeitoso. O tema é a escravidão.
  - Use "pessoas escravizadas" e "escravizadores/anunciantes". Escreva "escravo" só em citação de fonte.
  - Nada de imagem sensacionalista de violência.
  - Imagens de páginas e anúncios originais da Hemeroteca Digital são bem-vindas. Cite sempre jornal e data.
- **Visual:** um gráfico por slide no máximo, com números grandes e legíveis. Cada achado leva um **selo de força**: *sustentado*, *parcial*, *frágil*, *pista* (descritivo, sem conferência) ou *não sustentado*.
- **Números:** usar exatamente os da seção "Dados para os gráficos" no fim. Percentuais com vírgula. Não arredondar intervalos para esconder incerteza.
- **Notas do apresentador:** cada slide tem uma "Fala", com o roteiro em 2 a 4 frases. Coloque nas notas, não no slide.

---

## BLOCO 1 — Contexto e linha do tempo (4 slides, ~3 min)

### Slide 1 — Capa
- Título: **Anúncios de pessoas escravizadas nos jornais do Rio de Janeiro (1821–1887): o que muda entre as leis?**
- Subtítulo: modelagem de tópicos e extração de dados na Hemeroteca Digital Brasileira.
- Grupo, disciplina, data.
- Visual: recorte de uma página do Jornal do Commercio com anúncios ("ESCRAVOS FUGIDOS").
- Fala: apresentar o grupo e dizer em uma frase o que fizemos: lemos com o computador milhares de anúncios de jornal do século XIX para ver como eles mudam ao longo das leis que levaram à abolição.

### Slide 2 — A pergunta
- **Pergunta:** como o conteúdo dos anúncios de fuga, venda, aluguel e ama de leite se transforma entre a Lei Feijó (1831) e a Lei Áurea (1888)?
- Três entregas combinadas com a orientação:
  - os tópicos extraídos por processamento de linguagem natural;
  - a contextualização histórica;
  - esta apresentação.
- Fala: a pergunta veio da orientação. Os anúncios são uma das poucas fontes em que as pessoas escravizadas aparecem descritas no cotidiano: corpo, idade, ofício, origem. O ponto de vista, porém, é o de quem anuncia.

### Slide 3 — Por que o Rio e por que anúncios
- **O Rio:**
  - Capital do Império e principal porto do tráfico atlântico.
  - Por volta de 1849, perto de 4 em cada 10 habitantes da cidade eram escravizados (conferir: censo de 1849).
  - Escravidão urbana: aluguel, "ganho", serviço doméstico, amas de leite.
- **Os anúncios:**
  - Jornais como o Jornal do Commercio (fundado em 1827) publicavam todos os dias anúncios de venda, aluguel, compra e fuga.
  - Gilberto Freyre já usou essa fonte em *O escravo nos anúncios de jornais brasileiros do século XIX* (1963).
- Visual: dois anúncios curtos lado a lado, um de aluguel e um de fuga.
  - Ex. 1 (aluguel, anúncio 34212): "ALUGA-SE uma preta que cose, lava e engomma; no largo da Batelha n. 6."
  - Ex. 2 (fuga, anúncio 33748): "FUGIO, no dia 8 do corrente, da rua do Cano n. 72, um preto por nome Valentim, de nação Cabinda, com camisa de baeta escura…"
- Fala: o anúncio era uma ferramenta do mercado e do controle. Lido em massa, mostra quem era alugado, vendido e quem fugia, e como se descrevia essas pessoas.

### Slide 4 — Linha do tempo: as leis e nossos 4 períodos
- Linha do tempo horizontal:
  - **1831 — Lei Feijó** (7 nov.): declara livres os africanos desembarcados a partir dela. O tráfico continua, ilegal, por quase vinte anos ("lei para inglês ver") (conferir).
  - **1850 — Lei Eusébio de Queirós** (4 set.): reprime de fato o tráfico atlântico. O preço sobe e cresce o tráfico interno entre províncias, sobretudo para o café do Sudeste (conferir).
  - **1871 — Lei do Ventre Livre** (Rio Branco, 28 set.): filhos de mulher escravizada nascem livres ("ingênuos"), mas ficam sob tutela do senhor. Cria a **matrícula** obrigatória dos escravizados e o fundo de emancipação (conferir).
  - **1885 — Lei dos Sexagenários** (Saraiva-Cotegipe, 28 set.): liberta os maiores de 60 anos, com anos de serviço como "indenização" (conferir).
  - **1888 — Lei Áurea** (13 mai.).
- Abaixo da linha, os 4 períodos que usamos: **antes de 1831 · 1831–1850 · 1850–1871 · 1871–1888**.
- Nota pequena: não separamos 1885–1888 porque há pouquíssimos anúncios nesses anos.
- Fala: dividimos os dados pelos marcos legais, como pedido. Cada pesquisador vai contar, no bloco 4, o que acontece no seu período.

---

## BLOCO 2 — Como conseguimos os dados (6 slides, ~5 min)

### Slide 5 — Conseguir o texto foi o primeiro desafio
Quadro "o problema → o que fizemos":

| O problema | O que fizemos |
|---|---|
| A Hemeroteca mostra a **foto** da página, não o texto. Não há arquivo para baixar | A ferramenta guarda a foto e um programa de leitura de imagem (OCR) transforma a foto em texto |
| Desde outubro de 2025 o site pede um **código de verificação** (CAPTCHA) para mostrar as páginas | Não tentamos burlar: **uma pessoa digita o código** e a ferramenta continua sozinha. Em geral basta um código por jornal aberto |
| A biblioteca indicada no começo do projeto parou de funcionar quando o site mudou de endereço | Construímos uma ferramenta própria, aproveitando as ideias dessa biblioteca |
| O site **bloqueou** nossos acessos por excesso de pedidos | Pausas entre os pedidos. Quando o site pede para esperar, a ferramenta espera e, se o bloqueio continua, para e avisa, sem perder o que já fez |
| Palavras como "preto" ou "escravo" aparecem em quase todas as páginas e não filtram nada | Buscamos **frases inteiras** típicas de cada anúncio ("escravos fugidos", "aluga-se uma preta"), escolhidas depois de contar em quantas páginas cada uma aparece |

- Fala: antes de analisar qualquer coisa, foi preciso transformar fotos de jornais de 150 anos em texto. Essa etapa consumiu mais tempo que a análise, como a orientação tinha previsto.

### Slide 6 — Depois, fazer o texto fazer sentido
| O problema | O que fizemos |
|---|---|
| A página tem várias colunas, e a leitura da imagem mistura as linhas de colunas vizinhas | Usamos a posição das palavras na página para separar as colunas e, dentro delas, cada anúncio |
| A grafia da época ("hum", "fugio", "annos") e erros de leitura ("luga" em vez de "aluga") | Padronizamos a grafia para a análise, só com correções seguras. O texto original fica guardado sem alteração |
| Nem tudo que a busca achava era anúncio de pessoa (notícias, navios, animais perdidos) | Regras para reconhecer o tipo de anúncio, conferidas por amostra até quase não sobrar engano |
| Ler todas as páginas levaria centenas de horas | Uma amostra planejada: cada tipo de anúncio em cada período, com páginas sorteadas |
| Não havia tempo de conferir milhares de anúncios à mão | Conferência por amostra, com um conjunto separado só para teste, conferido antes de rodar a versão nova |

- Fala: cada dificuldade virou uma decisão anotada. É isso que nos permite dizer, mais adiante, quanto cada número merece confiança.

### Slide 7 — Como a ferramenta funciona
- Diagrama em 6 passos, do jornal ao resultado:
  1. **Procurar**: busca a frase num jornal e anota as páginas onde ela aparece;
  2. **Ler a página**: abre a página (uma pessoa digita o código de verificação) e transforma a foto em texto;
  3. **Separar os anúncios**: divide a página em colunas e cada coluna em anúncios;
  4. **Extrair informações**: de cada anúncio, o tipo (fuga, venda, aluguel, ama de leite, compra), o sexo, a idade, a nação, se promete recompensa e se descreve marcas no corpo;
  5. **Preparar o texto**: fica só com os anúncios de pessoas e padroniza a grafia;
  6. **Encontrar os tópicos**: o programa agrupa as palavras que aparecem juntas (bloco 3).
- Fala:
  - Os passos 1 a 3 trazem o texto do jornal; os passos 4 a 6 analisam.
  - Tudo fica guardado num banco de dados do grupo, e a análise inteira pode ser refeita com um comando sempre que entram páginas novas.
  - Os detalhes técnicos ficam no relatório.

### Slide 8 — Trabalho em grupo sem retrabalho (opcional)
- O banco de dados lembra, página por página, o que já foi lido, o que está com alguém e o que falta.
- Assim três pessoas capturam ao mesmo tempo, nunca a mesma página, e a captura pode parar e continuar de onde parou.
- A foto da página é apagada depois que o texto é guardado.
- Fala: isso nos deixou dividir a coleta pelos períodos, como foi combinado no início do projeto.

### Slide 9 — As fontes
- **Hemeroteca Digital Brasileira** (Biblioteca Nacional).
- **Jornais:**
  - **Jornal do Commercio** (décadas de 1820 a 1880): a base principal, para que a diferença entre períodos venha do tempo e não da troca de jornal;
  - **Diário do Rio de Janeiro** (1821–1836);
  - **Império do Brasil: Diario Fluminense** (1826–1831).
- **Cobertura:** 299 páginas lidas, de 61 dos 68 anos entre 1821 e 1888. Faltam 1823, 1833, 1837, 1839, 1857, 1858 e **1888**.
- Visual: o mapa de cobertura (jornal × década) da seção de dados.
- Fala: antes de 1831 entram outros jornais além do Jornal do Commercio. Por isso todo resultado é conferido também "só com o Jornal do Commercio".

### Slide 10 — O que obtivemos
- Números grandes:
  - **34.693** textos separados nas páginas;
  - **2.564** anúncios de pessoas escravizadas;
  - **540** anúncios de fuga.
- Por tipo: aluguel 903 · venda 640 · fuga 540 · ama de leite 240 · aluguel duvidoso 198 · compra 43.
- Por período (anúncios de pessoas): antes de 1831: 169 · 1831–1850: 606 · 1850–1871: 1.250 · 1871–1888: 539.
- Visual: barras por período, empilhadas por tipo.
- Fala: a grande maioria dos textos são outros anúncios (casas, mercadorias, notícias). Os anúncios de pessoas são cerca de 7% do total, e foi sobre eles que trabalhamos.

---

## BLOCO 3 — Tópicos e insights (6 slides, ~5 min)

### Slide 11 — O que é a modelagem de tópicos
- Em uma frase: **o programa lê os anúncios sem saber o assunto, percebe quais palavras aparecem juntas e forma grupos; cada grupo é um tópico, e quem dá o nome somos nós.**
- Visual: matriz anúncio × palavra, embaralhada à esquerda e agrupada à direita (como na página explicativa do projeto).
- Fala: usamos o LDA, um método clássico. Ele também diz quanto de cada tópico há em cada anúncio, e assim comparamos os períodos.

### Slide 12 — Os 6 tópicos encontrados
Tabela com o **nome confirmado**, as palavras principais e o peso médio por período:

| Tópico | Nome | Palavras principais | <1831 | 1831–50 | 1850–71 | 1871–88 |
|---|---|---|---|---|---|---|
| T4 | **Fuga: aviso de captura e recompensa** ("quem o levar… será bem gratificado") | nome, fugiu, dia, escravo, nação, levar, corrente, será, bem | 31,4% | 14,7% | 11,9% | 15,4% |
| T1 | **Fuga: descrição da pessoa** (idade, nação, roupa) | dia, nome, corrente, fugiu, anos, idade, nação, camisa, vestido | 14,9% | 9,4% | 8,6% | 9,8% |
| T3 | **Mulheres no serviço doméstico** | preta, aluga, lava, lavar, cozinha, engomar, cozinhar, sabe | 22,7% | 25,6% | 29,9% | 25,8% |
| T0 | **Aluguel para todo o serviço** (homens e moleques) | aluga, preto, serviço, todo, precisa, alugão, moleque | 5,3% | 13,4% | 18,2% | 17,0% |
| T2 | **Venda: idade, ofício e qualidades** | vende, preto, anos, bom, cozinheiro, perfeito, forno, moleque | 8,3% | 22,5% | 18,6% | 20,7% |
| T5 | **Ama de leite** | leite, ama, aluga, boa, carinhosa, cria, parto, meses | 17,4% | 14,4% | 13,0% | 11,2% |

- Nota: os nomes foram dados lendo as 12 palavras de maior peso. O grupo confirma lendo os anúncios típicos de cada tópico.
- Fala: o modelo separou sozinho os tipos de anúncio que conhecíamos. E separou a fuga em duas partes: a descrição de quem fugiu e o aviso de captura com recompensa.

### Slide 13 — O que os tópicos não provam
- Selo: *não sustentado* (para "os temas mudam ao longo do tempo").
- **Os tópicos acompanham o tipo de anúncio.** Se um período tem mais fugas, os tópicos de fuga pesam mais ali. Igualando a mistura de tipos entre os períodos, a mudança dos tópicos some.
- **Os tópicos mudam a cada rodada.** Em 30 rodadas com pontos de partida diferentes, só "Fuga: aviso de captura e recompensa" se repete (93%). Os demais ficam entre 0% e 23%.
- Conclusão do slide: **os tópicos servem para explorar e ilustrar. Os achados vêm dos campos extraídos e conferidos à mão.**
- Visual: barra de estabilidade por tópico.
- Fala: é um resultado negativo importante, porque evita ler no modelo uma história que é só a composição da amostra.

### Slide 14 — Quem é anunciado
- Selo: *pista* (descritivo).
- Sexo, entre os anúncios que o dizem: **fuga 83% homens · aluguel 63% mulheres · venda 48% mulheres · ama de leite 98% mulheres**.
- Idade mediana: fuga 21,5 anos · venda 17 · aluguel 16.
- Ofícios mais citados:
  - aluguel: cozinheiro, cozinheira, copeiro;
  - venda: cozinheiro, lavadeira, mucama;
  - fuga: carpinteiro, pedreiro, cozinheiro, alfaiate.
- Visual: barras de % feminino por tipo.
- Fala: cada tipo de anúncio tem um rosto. Quem foge são sobretudo homens jovens, muitos com ofício. Quem é alugado são sobretudo mulheres para o trabalho da casa.

### Slide 15 — O anúncio de fuga fica menos descritivo
- Selos: recompensa *sustentado* · nação *sustentado* · marcas no corpo *parcial*.

| Nas fugas | <1831 | 1831–50 | 1850–71 | 1871–88 | Conferido à mão (1º → último) |
|---|---|---|---|---|---|
| Promete recompensa | 66,2% | 65,7% | 47,2% | 25,8% | 80% → 40% |
| Cita a nação africana | 63,2% | 50,0% | 27,5% | 0,0% | 63% → 0% |
| Descreve marcas no corpo | 58,8% | 33,3% | 25,3% | 22,6% | 62% → 26% |

- Visual: três linhas no mesmo gráfico, com os intervalos de 95%.
- Fala:
  - Do início ao fim, o anúncio de fuga perde informação: menos recompensa, quase nenhuma nação, menos descrição do corpo.
  - Conferimos à mão em 35 a 50 fugas por período, e as quedas se confirmam.
  - A das marcas é "parcial": só com o Jornal do Commercio, o intervalo encosta no zero.

### Slide 16 — Aluguel, idade e pistas
- **Aluguel mais feminino** (*sustentado*): de 55,8% (1831–1850) para 68,9% (1871–1888).
- **Idade dos fugidos** (*frágil*): a mediana sobe de 17,5 para 29 anos, mas com só 18 e 26 anúncios nos extremos.
- **Pistas** (sem conferência):
  - "pardo" aparece quase tanto quanto "preto" nas fugas de 1871–1888 (17% contra 13%), depois de "preto" dominar (41% em 1831–1850);
  - entre as vendas que dizem a idade, as de pessoas de até 14 anos chegam a 41% em 1850–1871 (só 76 vendas com idade).
- Fala: separamos o que está confirmado do que é pista para os historiadores investigarem.

---

## BLOCO 4 — Lendo os dados à luz da história (5 slides, ~5 min)
Cada período segue o mesmo formato: **o contexto** (duas linhas), **o que os anúncios mostram** (números e tópicos do bloco 3), **um anúncio real** e **uma pergunta**.

### Slide 17 — Antes de 1831 e 1831–1850: o tráfico em pleno vigor (Pesquisador 1)
- **Contexto:** chegada maciça de africanos pelo porto do Rio, legal até 1831 e ilegal depois da Lei Feijó, sem repressão efetiva. Africanos de "nações" da África Central (Congo, Angola, Benguela, Cabinda) e de Moçambique (conferir: Mary Karasch, *A vida dos escravos no Rio de Janeiro, 1808–1850*).
- **Nos anúncios:**
  - a fuga descreve a pessoa em detalhe: nação citada em 63% e 50%, marcas no corpo em 59%, recompensa em 66%;
  - nações mais citadas: Moçambique, Benguela, Cabinda (antes de 1831) e Cabinda, Moçambique, Benguela (1831–1850);
  - é o auge do tópico "Fuga: aviso de captura e recompensa".
- **Anúncio real** (anúncio 13822, antes de 1831): "…hum preto novo de Nação Quilimane, com o corpo nú com huma tanga na cintura… e os sinaes de chicote no peito".
- **Pergunta:** "preto novo" é o africano recém-chegado. A nação no anúncio é o rastro do tráfico?

### Slide 18 — 1850–1871: depois do fim do tráfico (Pesquisador 2)
- **Contexto:** a Lei Eusébio de Queirós encerra o tráfico atlântico. Os preços sobem, cresce o tráfico interno (do Nordeste e do Sul para o Sudeste) e aumenta a proporção de nascidos no Brasil ("crioulos") (conferir).
- **Nos anúncios:**
  - a recompensa cai (65,7% → 47,2%), assim como a nação (50,0% → 27,5%);
  - o degrau da recompensa é estimado por volta de **1853** (impreciso, 1851–1860);
  - pista: o maior peso de vendas de crianças e jovens.
- **Anúncio real** (anúncio 22667): "…o seu escravo de nome Luiz, crioulo Bahiano… tem signal de castigado ha pouco".
- **Pergunta:** o "crioulo baiano" no Rio é um sinal do tráfico interno?

### Slide 19 — 1871–1888: Ventre Livre, Sexagenários e o fim (Pesquisador 3)
- **Contexto:** o Ventre Livre cria a matrícula dos escravizados. Nos anos 1880 crescem o abolicionismo, as fugas em massa e o acoitamento de fugitivos (conferir: Sidney Chalhoub, *Visões da liberdade*; Maria Helena Machado, *O plano e o pânico*).
- **Nos anúncios:**
  - a nação desaparece (1 anúncio de fuga só a cita) e a recompensa cai a 25,8%;
  - o aluguel fica mais feminino (68,9%);
  - pista: "pardo" quase igual a "preto".
- **Anúncios reais:**
  - anúncio 21908: "…o pardo Antonio… **matriculado** na capital da provincia da Parahyba em 19 de Setembro de 1873…". A matrícula da lei de 1871 e o tráfico interno no mesmo anúncio;
  - anúncio 21314: "Consta que se intitula livre e muda de nome".
- **Pergunta:** fugir passa a ser também afirmar-se livre?

### Slide 20 — As datas das leis aparecem nos dados?
- Estimamos o ano do "degrau" de cada medida:
  - **Recompensa:** ~1853 (impreciso, 1851–1860). Não coincide com 1831, 1850 nem 1871.
  - **Nação:** ~1860 (impreciso), caindo por degraus até sumir.
  - **Marcas e parcela feminina:** não se deixam datar.
- **Leitura:** a mudança nos anúncios de fuga acontece na **década de 1850, logo depois da Lei Eusébio**, mas não no ano da lei. O Ventre Livre não aparece como degrau, embora a recompensa continue caindo.
- **Limite:** 1888 não tem páginas no que coletamos, então nada dizemos sobre a Abolição em si.
- Fala: os dados mostram **quando** os anúncios mudam, não **por quê**. O porquê é a pergunta para a historiografia.

### Slide 21 — Síntese do bloco (opcional)
- Uma frase por período, em linha do tempo:
  - antes de 1850: a pessoa descrita pela origem e pelo corpo;
  - década de 1850: o anúncio de fuga encolhe;
  - depois de 1871: crioulos, matrícula e afirmações de liberdade.
- Fala: amarrar os três períodos antes do fechamento.

---

## BLOCO 5 — Confiança, limites e conclusões (3 slides + referências, ~3 min)

### Slide 22 — Como sabemos que os números valem
- Os campos são lidos por regras. Cada regra foi corrigida olhando erros de um conjunto de desenvolvimento e **medida num conjunto novo, rotulado às cegas**.
- Cobertura antes → depois, em testes cegos:
  - nação 88% → 100%;
  - idade 68% → 86%;
  - marcas 48% → 79%;
  - recompensa 72% → 77%;
  - sexo 91% → 94%.
- Precisão de 93% a 100%: quando o código marca, quase sempre acerta.
- Todo achado é conferido em três visões: todos os jornais, só o Jornal do Commercio e, nos tópicos, com a mistura de tipos igualada.
- Visual: gráfico de antes e depois.
- Fala: os rótulos de conferência foram feitos pelo assistente de IA do projeto. A conferência pelo grupo é o próximo passo, e os arquivos estão no repositório.

### Slide 23 — Limites
- **Amostra por busca, não sorteio:** as proporções descrevem o que a busca encontrou.
- **Antes de 1831 há outros jornais**, mais ricos em fugas.
- **OCR:** perde parte dos campos nos anúncios recentes. Por isso o nível vale menos que a tendência.
- **1888 sem páginas.** Os anos 1850–1853 têm muito mais anúncios que os demais.
- **Os dados mostram o ponto de vista de quem anuncia**, não o das pessoas escravizadas.

### Slide 24 — Conclusões e próximos passos
- **Três conclusões:**
  1. O anúncio de fuga perde informação ao longo do século (recompensa, nação, corpo), e isso está conferido à mão.
  2. A mudança vem na década de 1850, depois do fim do tráfico, e não nas datas exatas das leis.
  3. Os tópicos do LDA descrevem a amostra, não a história. Ler bem um modelo é parte do resultado.
- **Próximos passos:**
  - conferência dos rótulos pelo grupo;
  - páginas de 1888;
  - mais anos do Jornal do Commercio dos anos 1860;
  - leitura dos anúncios típicos de cada tópico.
- **Referências** (conferir edições):
  - Gilberto Freyre, *O escravo nos anúncios de jornais brasileiros do século XIX* (1963);
  - Mary Karasch, *A vida dos escravos no Rio de Janeiro, 1808–1850*;
  - Sidney Chalhoub, *Visões da liberdade* (1990);
  - Luiz Carlos Soares, *O "povo de Cam" na capital do Brasil*;
  - Maria Helena Machado, *O plano e o pânico*;
  - Lilia Schwarcz, *Retrato em branco e negro* (1987);
  - Hemeroteca Digital Brasileira (BN).

---

## Reserva (para as perguntas)
- **R1 — Quadro das 9 afirmações:** veredito, diferença e intervalo (tabela abaixo).
- **R2 — Pontos de mudança por ano:** método (um degrau, intervalo por reamostragem) e resultados.
- **R3 — Perguntas esperadas:**
  - **A amostra é aleatória?** Não, é por busca. Comparamos períodos entre si e sempre com intervalo.
  - **E o efeito do jornal?** Visão só com o Jornal do Commercio.
  - **Há anúncios repetidos?** Procuramos e não encontramos nenhum grupo.
  - **Quem conferiu?** O assistente de IA; o grupo confere em seguida.
  - **Por que não há 1888?** Não há páginas desse ano no que coletamos.
- **R4 — Como rodar a ferramenta:** `hdb topicos --topicos 6 --semente auto` e `scripts/rodar_tudo.py`.

---

## Dados para os gráficos (usar exatamente)

**Por período** (fugas do corpus de análise: n = 68, 108, 178, 93):

| Medida | <1831 | 1831–50 | 1850–71 | 1871–88 |
|---|---|---|---|---|
| Recompensa (IC 95%) | 66,2 (54,3–76,3) | 65,7 (56,4–74,0) | 47,2 (40,0–54,5) | 25,8 (18,0–35,5) |
| Nação (IC 95%) | 63,2 (51,4–73,7) | 50,0 (40,7–59,3) | 27,5 (21,5–34,5) | 0,0 (0,0–4,0) |
| Marcas no corpo (IC 95%) | 58,8 (47,0–69,7) | 33,3 (25,2–42,7) | 25,3 (19,5–32,1) | 22,6 (15,3–32,1) |
| Idade mediana, anos (n) | 17,5 (18) | 20,8 (50) | 24,5 (56) | 29,0 (26) |
| % feminino no aluguel | 56,2 (só 16) | 55,8 | 63,4 | 68,9 |
| % dos anúncios que são fuga | 44,7 | 19,1 | 16,4 | 23,9 |
| Cor nas fugas: preto / pardo (% de todas as fugas) | 25 / – | 41 / 18 | 35 / 8 | 13 / 17 |
| Vendas de pessoas de até 14 anos (entre as com idade) | 27 (n=11) | 31 (n=83) | 41 (n=76) | 26 (n=19) |

**Conferido à mão** (rótulos do assistente):
- recompensa 80 / 80 / 66 / 40 (35 por período);
- nação 63 / 51 / 20 / 0 (35 por período);
- marcas 62 / 40 / 28 / 26 (50 por período);
- idade citada 23 / 49 / 31 / 51 (35 por período).

**Nações mais citadas nas fugas:**
- antes de 1831: Moçambique 23%, Benguela 18%, Cabinda 12% (60 anúncios com nação);
- 1831–1850: Cabinda 23%, Moçambique 18%, Benguela 16% (74);
- 1850–1871: Angola 18%, Benguela 14%, Moçambique 14% (51);
- 1871–1888: Congo, em 1 anúncio.

**Estabilidade dos tópicos** (30 rodadas): T4 93% · T3 23% · T0, T1, T2, T5 0%.

**Quadro das afirmações:**

| # | Afirmação | Veredito | Bruta | Só JC | Diferença (IC 95%) |
|---|---|---|---|---|---|
| 1 | Recompensa nas fugas diminui | sustentada | 66,2 → 25,8 | 65,7 → 25,8 | −40,4 (−55,0; −25,6) |
| 2 | Nação citada nas fugas diminui | sustentada | 63,2 → 0,0 | 50,0 → 0,0 | −63,2 (−75,0; −51,5) |
| 3 | Marcas no corpo diminuem | parcial | 58,8 → 22,6 | 33,3 → 22,6 | −36,2 (−50,6; −21,8) |
| 4 | Idade mediana dos fugidos aumenta | frágil | 20,8 → 29,0 | 20,8 → 29,0 | 8,2 anos (1,5; 14,0) |
| 5 | Parcela feminina dos aluguéis aumenta | sustentada | 55,8 → 68,9 | 55,6 → 68,9 | 13,1 (2,8; 23,3) |
| 6 | A fuga perde peso entre os anúncios | parcial | 44,7 → 23,9 | 28,8 → 23,9 | −20,8 (−29,9; −11,8) |
| 7 | Os temas de fuga perdem peso | não sustentada | 46,3 → 25,2 | 31,7 → 25,2 | −21,1 (−28,9; −13,5) |
| 8 | O serviço doméstico ganha peso | não sustentada | 28,0 → 42,8 | 35,5 → 42,8 | 14,8 (8,4; 21,4) |
| 9 | A ama de leite perde peso | não sustentada | 17,4 → 11,2 | 22,4 → 11,2 | −6,1 (−11,1; −1,4) |

**Cobertura de páginas** (jornal, década, páginas):
- Diário do Rio: 1820s 33, 1830s 2;
- Diario Fluminense: 1820s 4, 1830s 1;
- Jornal do Commercio: 1820s 15, 1830s 18, 1840s 30, 1850s 49, 1860s 51, 1870s 44, 1880s 52.

---

## Verificação (antes de usar)
- Os números acima conferem com `resumo_dados.md` e com os artefatos já publicados ("Anúncios do Rio: insights para a apresentação" e "Tópicos, passo a passo").
- O grupo confere os itens marcados "(conferir)" na bibliografia e confirma os nomes dos tópicos lendo os anúncios típicos.
- As citações de anúncios são trechos reais dos arquivos de conferência (`tests/fixtures/campos_*.json`). Os números identificam cada anúncio.
