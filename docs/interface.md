# A interface

Uma interface web local, feita com Streamlit, para ver o que o banco tem, testar a extração de campos, buscar nos anúncios,
conferir o código à mão e capturar páginas. Roda no seu computador; nada é enviado a servidores além do que o banco
escolhido (e, na Captura, a Biblioteca Nacional) recebe.

## Como abrir

```bash
source .venv/bin/activate        # se ainda não estiver ativo
hdb app                          # usa o banco de HDB_BANCO (padrão: o SQLite local)
```

Opções (confira com `hdb app --help`):

| Opção | Efeito |
|---|---|
| `--banco {local,supabase,ambos}` | banco da interface; o mesmo que a opção global `--banco` |
| `--demo` | usa `demo/hdb_demo.sqlite`, sem credenciais. **O arquivo ainda não foi incluído no repositório**: hoje o comando avisa que ele não foi criado |
| `--porta PORTA` | porta do servidor local (padrão 8501) |

O navegador abre em `http://localhost:8501`. Para encerrar, volte ao terminal e use Ctrl+C. Precisa do extra `app`
(`pip install -e ".[app]"`).

## A barra lateral

Em todas as páginas, a barra lateral mostra o **banco ativo** (modo e arquivo), o número de **páginas** lidas e de
**anúncios**. Se o banco estiver vazio, aparece um aviso. A página Conferência acrescenta o campo "Seu nome".

## As páginas

| Página | O que faz | O que lê |
|---|---|---|
| **Início** | resume o projeto, explica as páginas, os selos de força e os limites | nada |
| **Painel** | andamento (páginas lidas, na fila, com erro, textos separados, anúncios de pessoas, fugas), anúncios por período e tipo, páginas lidas por jornal e década, anos sem página | páginas, anúncios e campos |
| **Laboratório** | você cola o texto de um anúncio (ou usa um dos exemplos, com erros de OCR) e vê o tipo, os campos e o trecho que justificou cada um | nada; é só o código de extração |
| **Explorador** | busca de texto (sem acento nem maiúsculas; todas as palavras têm de aparecer), com filtro de período, tipo e versão da segmentação; mostra o trecho e, ao abrir, o texto original, o padronizado e os campos. Só funciona no banco local | anúncios, campos e corpus |
| **Tópicos** | palavras de cada tópico, peso médio por período, anúncios típicos e estabilidade do modelo entre sementes | modelo de tópicos e `data/consenso_topicos.json`, se existir |
| **Achados** | o quadro das nove afirmações, com selo, intervalos de confiança e gráficos. O botão Calcular faz um bootstrap e leva dezenas de segundos | corpus padronizado e campos |
| **Conferência** | rotulagem às cegas por pessoa; compara o código com os rótulos do grupo | anúncios; grava em `conferencias` |
| **Captura** | busca páginas e captura, com o CAPTCHA digitado por uma pessoa | grava no banco ativo |

**Selos de força** (página Achados): *sustentada*, a mudança resiste a todas as comparações (bruta, só *Jornal do
Commercio* e, nos temas, com a mistura de tipos igualada); *parcial*, mesmo sinal em todas as visões, mas o intervalo
contém zero em alguma; *frágil*, menos de 30 anúncios na base ou no último período, então não dá para concluir; *não
sustentada*, o sinal muda ou some; *descritivo*, descreve a amostra e não é achado histórico.

Se uma página mostra "O banco está vazio", ainda não há dados: capture páginas (página Captura ou `hdb capturar`) ou
receba um banco do grupo e aponte `HDB_SQLITE` para ele.

## Conferência: passo a passo

A Conferência existe para o **grupo** refazer, à mão, os rótulos que até agora foram feitos com apoio de um agente
auxiliar de análise, e medir a precisão do código com eles. Você lê o anúncio original **sem ver o que o código extraiu**.

Uso em grupo: **cada pessoa usa o seu próprio nome**, sempre o mesmo (por exemplo `ana`). O nome é a chave dos rótulos:
os seus rótulos e os de outra pessoa para o mesmo anúncio ficam separados, e é isso que permite medir a concordância
entre conferentes. Cada pessoa percorre os anúncios numa ordem diferente.

1. Digite o seu nome em "Seu nome", na barra lateral.
2. Na aba **Conferir**, filtre se quiser (período, tipo segundo o código, "só anúncios que ninguém conferiu ainda").
3. Leia o texto. Confirme ou corrija o **tipo** do anúncio (fuga, aluguel, venda...).
4. Se o tipo é fuga, responda: oferece recompensa? Quais nações são citadas (vazio = nenhuma)? Qual a idade (`20`, ou
   `20-29`; vazio = não diz)? Cita marcas no corpo? Em qualquer tipo, marque o **sexo** da pessoa.
5. **Salvar e próximo** grava e passa ao seguinte; depois de salvar, um quadro mostra o que o código achou naquele anúncio
   e se confere. **Pular** deixa para depois. **Isto não é anúncio de pessoa** tira o item da sua fila e das métricas.
6. A aba **Progresso** mostra quantos anúncios você rotulou, por período e por tipo.
7. A aba **Resultado** aparece com 20 anúncios rotulados por você. Escolha comparar com os rótulos do grupo todo ou só os
   seus. A tabela traz, por campo, a **precisão** (dos casos em que o código afirmou o campo, quantos estavam certos) e a
   **cobertura** (dos casos em que o campo existe, quantos o código achou), com intervalo de 95%, no total e por período.
   Onde os valores são baixos, trate o campo como incerto. Havendo anúncios rotulados por mais de uma pessoa, a aba mostra
   também a **concordância** entre conferentes.

Limite atual: a tabela `conferencias` ainda não existe no Supabase (aplicar `db/schema.sql` lá é decisão do grupo). Por ora,
a Conferência funciona no banco local; os rótulos de cada pessoa ficam no arquivo SQLite dela.

## Captura: passo a passo

A página Captura traz páginas da Hemeroteca para o banco ativo. Ela só inicia o comando `hdb capturar --modo app` e conversa
com ele; **ela não resolve o CAPTCHA, nem tenta**. Quem o digita é você. Precisa dos extras e programas de captura
(`captura`, Tesseract com português, Chromium); se faltarem, a página diz quais e desativa o botão.

1. **Buscar páginas.** Informe o código do acervo (`bib`, por exemplo `364568_04`) e o termo, e clique em Buscar páginas.
   Isso registra no banco quais páginas contêm o termo, com pausas fixas entre os pedidos à Biblioteca Nacional; pode
   demorar. A saída do comando aparece abaixo do botão.
2. **Capturar.** Informe quem captura (o nome identifica a reserva das páginas), o acervo (vazio = todos), o termo, o
   máximo de páginas por execução (padrão 50) e se as páginas devem ser sorteadas. Clique em **Iniciar captura**.
3. **O CAPTCHA.** Quando o site pede um, a página mostra a imagem. Digite o código no campo e clique em **Enviar código**.
   Se a imagem estiver ilegível, **Trocar imagem** pede outra. O painel de andamento mostra, a cada 2 segundos, as
   páginas capturadas, os erros, a página atual e as últimas linhas do log.
4. **Parar.** O botão **Parar** equivale ao Ctrl+C no terminal: a captura termina e as páginas reservadas e não
   concluídas voltam para a fila.
5. **Se cair.** A captura é um processo à parte, iniciado pelo servidor da interface. Se você recarregar a página, o andamento
   e o CAPTCHA continuam aparecendo (lidos de `estado.json`), mas o botão **Parar** só existe na sessão que iniciou a
   captura. Se ninguém digitar o código em 15 minutos, a captura se encerra sozinha e as páginas não concluídas voltam
   para a fila. Se o estado ficar mais de 3 minutos sem atualizar, a página avisa que o processo pode ter parado. As páginas
   já gravadas continuam no banco, e basta iniciar de novo; a reserva de uma página não concluída expira em 30 minutos.

As imagens das páginas são apagadas depois de gravar o texto. No modo `supabase`, a reserva impede que duas pessoas capturem
a mesma página; no SQLite, o uso é individual.

### Apêndice: o protocolo de arquivos da captura

A interface e o processo de captura conversam por arquivos em `data/captura/`:

| Arquivo | Quem escreve | Conteúdo |
|---|---|---|
| `captcha.png` | a captura | a imagem do CAPTCHA, regravada a cada troca |
| `estado.json` | a captura (gravação atômica) | `rodando`, `aguardando_codigo`, `imagem`, `pagina`, `capturadas`, `erros`, `quem`, `atualizado_em` |
| `codigo.txt` | a interface | o código digitado, ou só uma quebra de linha para trocar a imagem; a captura lê e apaga |
| `captura.log` | a captura | a saída do processo; a página mostra as últimas linhas |

Passados 15 minutos sem código (`config.TIMEOUT_CODIGO_APP`), a captura encerra. Ao iniciar uma captura, a interface apaga
o `estado.json` e o `codigo.txt` anteriores, para que nada da execução passada valha para a nova.

## O que a interface não faz

- **Não exporta dados.** Para tirar dados, use a linha de comando, os scripts ou consultas ao banco (veja `exemplos/`).
- **Não resolve CAPTCHA.** Uma pessoa o digita.
- **As páginas de leitura não gravam.** Só a Conferência (na tabela `conferencias`) e a Captura (páginas, textos e anúncios)
  escrevem no banco. A página Início diz que a interface "só lê"; vale para as páginas de leitura, não para essas duas.
- Não roda as etapas do pipeline (`anuncios`, `campos`, `corpus`, `topicos`): isso é pela linha de comando.
- O Explorador não funciona com o banco no modo `supabase` (a busca de texto exige o SQLite).

## Problemas comuns

| Sintoma | O que fazer |
|---|---|
| `erro: o pacote streamlit não está instalado` | `pip install -e ".[app]"` |
| `erro: o banco de demonstração ainda não foi criado` | esperado hoje; rode `hdb app` com o seu banco |
| "O banco está vazio" nas páginas | não há dados no arquivo de `HDB_SQLITE`; capture páginas ou use um banco do grupo |
| "Não foi possível abrir o banco: ..." | modo `supabase` ou `ambos` sem as chaves no `.env`, ou arquivo SQLite ilegível; rode `hdb doctor` |
| Explorador: "A busca de texto exige o banco local" | rode com `--banco local` |
| Tópicos sem a seção de estabilidade | falta `data/consenso_topicos.json`; gere com `python scripts/consenso_topicos.py` (leva alguns minutos) |
| Captura: botão desativado | faltam pacotes ou programas; a página lista quais (veja `docs/instalacao.md`) |
| Porta ocupada | `hdb app --porta 8502` |
| O CAPTCHA não aparece | espere alguns segundos; confira as últimas linhas do log na própria página |
