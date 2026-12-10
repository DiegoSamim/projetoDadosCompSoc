# Anúncios de pessoas escravizadas na Hemeroteca Digital Brasileira

Ferramenta e análise sobre anúncios de pessoas escravizadas em jornais do Rio de Janeiro do século XIX, consultados na
[Hemeroteca Digital Brasileira](https://memoria.bn.gov.br) (HDB, Biblioteca Nacional). O projeto captura páginas, lê o
texto por OCR, separa os anúncios, extrai campos por regras (tipo, sexo, idade, nação, recompensa, marcas no corpo),
padroniza a grafia e aplica modelagem de tópicos (LDA).

Autores: João Galetti, Diego Samim e Luís Rafael Sena. Código sob licença MIT.

## A pergunta

Como o conteúdo dos anúncios de fuga, venda, aluguel e ama de leite muda entre a Lei Feijó (1831) e a Lei Áurea (1888)?
Os anúncios são divididos em quatro períodos, delimitados pelos marcos legais de 1831 (Feijó), 1850 (Eusébio de Queirós),
1871 (Ventre Livre), 1885 (Sexagenários) e 1888 (Áurea):

| Período | Intervalo |
|---|---|
| antes de 1831 | até a Lei Feijó |
| 1831–1850 | Feijó até Eusébio de Queirós |
| 1850–1871 | Eusébio de Queirós até o Ventre Livre |
| 1871–1888 | Ventre Livre até a Áurea |

## O que o corpus mostra

A base tem 34.693 textos separados em 299 páginas lidas, cobrindo 61 dos 68 anos entre 1821 e 1888 (faltam 1823, 1833,
1837, 1839, 1857, 1858 e 1888), e 2.564 anúncios de pessoas: aluguel 903, venda 640, fuga 540, ama de leite 240, aluguel
duvidoso 198 e compra 43. O jornal de base é o *Jornal do Commercio*; entram também o *Diário do Rio de Janeiro* e o
*Império do Brasil: Diario Fluminense*. (Números de `resumo_dados.md`, versões de campos `c7`, corpus `corp3`, tópicos `t5`.)

Nos anúncios de fuga, a recompensa e a menção à nação de origem diminuem muito entre o primeiro e o último período. A
mudança acontece na década de 1850; o ano exato é impreciso (cerca de 1853, com intervalo de 1851 a 1860). Já os temas
do modelo de tópicos acompanham o tipo de anúncio e variam entre treinos: não provam mudança histórica.

O projeto escreveu nove afirmações antes de olhar os resultados e deu a cada uma um selo (sustentada, parcial, frágil,
não sustentada). As principais:

| Afirmação | Primeiro período → último | Selo |
|---|---|---|
| Recompensa nas fugas | 66,2% → 25,8% | sustentada |
| Nação citada nas fugas | 63,2% → 0,0% | sustentada |
| Parcela feminina dos aluguéis | 55,8% → 68,9% | sustentada |
| Marcas no corpo nas fugas | 58,8% → 22,6% | parcial: só com o *Jornal do Commercio* o intervalo inclui zero |
| Idade mediana nas fugas | 20,8 → 29,0 anos | frágil: poucos anúncios nos extremos |
| Temas do LDA mudam entre os períodos | em 30 treinos, um tópico reaparece em 28, outro em 7, os demais em 0 | os temas acompanham o tipo de anúncio e mudam entre treinos: não provam mudança histórica |

O quadro completo, com intervalos de confiança, está na página **Achados** da interface (`hdb app`). Sobre o que o selo
quer dizer, veja [docs/interface.md](docs/interface.md).

## Instalação

Precisa de Python 3.10 ou mais. Para **capturar** páginas, precisa também do programa Tesseract (com português) e do
navegador Chromium; para só consultar um banco já preenchido, não.

```bash
git clone https://github.com/DiegoSamim/projetoDadosCompSoc.git
cd projetoDadosCompSoc
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[app]"            # o mínimo, mais a interface
hdb init                           # cria .env, a pasta data/ e o banco local vazio
hdb doctor                         # confere o ambiente e diz o que falta
hdb app                            # abre a interface no navegador
```

O comando `hdb` só existe com o ambiente virtual ativado. Extras (combine como `".[captura,app]"`):

| Extra | Para que serve |
|---|---|
| `captura` | capturar páginas e fazer OCR (Playwright, OpenCV, pytesseract, jiwer); exige também o Tesseract |
| `supabase` | usar o banco compartilhado do grupo |
| `cadernos` | gerar e executar os cadernos de análise |
| `app` | a interface web local (Streamlit) |
| `dev` | rodar os testes (pytest) |
| `tudo` | todos os anteriores |

Para capturar, no Linux: `sudo apt install tesseract-ocr tesseract-ocr-por` e `python -m playwright install chromium`.
Passos por sistema, o arquivo `.env` e problemas comuns: [docs/instalacao.md](docs/instalacao.md).

O banco de demonstração (`demo/hdb_demo.sqlite`, aberto por `hdb app --demo`) está previsto, mas **ainda não foi
incluído** no repositório. Hoje, `hdb app --demo` avisa que o arquivo não existe. Sem ele, a interface abre vazia até que
você capture páginas ou receba um banco do grupo.

## Três formas de usar

1. **Interface** (`hdb app`): painel do banco, laboratório de campos, busca de texto, tópicos, quadro de achados, e as
   páginas de Conferência e Captura. Não exige escrever código. Veja [docs/interface.md](docs/interface.md).
2. **Linha de comando** (`hdb <comando>`): cada etapa do pipeline é um comando. Veja a tabela abaixo e
   [docs/referencia_da_ferramenta.md](docs/referencia_da_ferramenta.md).
3. **Cadernos e scripts**: os cadernos de análise ficam em `notebooks/` e são gerados por `scripts/notebooks/`;
   `scripts/rodar_tudo.py` refaz a análise e os cadernos. Para aprender a usar a biblioteca em Python, comece pelos
   [exemplos](exemplos/LEIA-ME.md), que rodam sem credenciais e sem rede.

## O caminho dos dados

```
 HDB (Biblioteca Nacional)
        |  buscar: registra as páginas em que cada termo aparece
        v
 páginas na fila ----> capturar: imagem da página (uma PESSOA digita o CAPTCHA) + OCR (Tesseract)
                              |   a imagem é apagada depois de gravar o texto
                              v
                       texto da página
                              |  anuncios: colunas e anúncios, pela posição das palavras
                              v
                       anúncios
                              |  campos: tipo, sexo, idade, nação, cor, nome, ofício, recompensa, valor   (c7)
                              v
                       anúncios com campos
                              |  corpus: seleciona anúncios de pessoas e padroniza a grafia              (corp3)
                              v
                       corpus padronizado
                              |  topicos: LDA (scikit-learn), 6 tópicos                                    (t5)
                              v
                       tópicos por anúncio  ----> relatório, cadernos, interface
```

Cada etapa grava no banco uma versão (`c7`, `corp3`, `t5`...). Regravar a mesma versão a substitui; uma versão nova
convive com as antigas. O corpus usa o tipo da versão de campos `c6` (`config.VERSAO_CAMPOS_CORPUS`), congelada para o
modelo de tópicos dar os mesmos temas; a `c7` só mudou sexo e marcas no corpo.

## Comandos

`hdb --help` lista todos; `hdb <comando> --help` mostra as opções. A opção global `--banco {local,supabase,ambos}` vem
antes do comando.

| Comando | O que faz |
|---|---|
| `init` | prepara o primeiro uso: cria `.env` (de `.env.example`), a pasta `data/` e o banco local vazio; nunca sobrescreve |
| `doctor` | confere Python, pacotes, Tesseract, navegador, `.env` e banco, e diz o que falta |
| `acervos` | descobre os periódicos de um estado e década na HDB e grava o código (`bib`) de cada um |
| `panorama` | conta em quantas páginas de cada periódico aparece um termo e mostra o ranking |
| `buscar` | registra no banco as páginas com ocorrência de um termo num acervo (`--bib`, `--termo`) |
| `capturar` | captura as páginas pendentes e grava o texto do OCR; uma pessoa digita o CAPTCHA (`--modo terminal`, `janela` ou `app`) |
| `anuncios` | separa as páginas lidas em colunas e anúncios (heurístico) |
| `campos` | classifica os anúncios (fuga, venda, aluguel...) e extrai sexo, idade, nação, nome etc. (versão `c7`) |
| `corpus` | seleciona os anúncios de pessoas e grava o texto padronizado (versão `corp3`) |
| `topicos` | modelagem de tópicos (LDA) sobre o corpus (versão `t5`; o padrão do comando é 8 tópicos, e a análise usa `--topicos 6`) |
| `relatorio` | gera o relatório metodológico em Markdown a partir do banco |
| `status` | andamento: páginas por status, acervo e termo, e erros |
| `importar` | carrega no banco os CSVs de `data/ocorrencias/`, as contagens por acervo e o OCR das imagens de `data/imagens/` |
| `reprocessar` | refaz o OCR de imagens que já estão no disco e compara com a leitura anterior |
| `palavras` | envia ao banco as palavras do OCR guardadas em disco (`--subir`) |
| `app` | abre a interface web local (`--banco`, `--demo`, `--porta`) |
| `sync` | sincroniza o banco local com o Supabase: `status`, `enviar`, `baixar` |

## Bancos e sincronização

`HDB_BANCO` (no `.env`) ou `--banco` escolhem onde os dados ficam:

| Modo | O que é | Exige |
|---|---|---|
| `local` (padrão) | arquivo SQLite no seu computador (`HDB_SQLITE`, padrão `data/hdb.sqlite`) | nada; é de uso individual |
| `supabase` | o banco compartilhado do grupo | `SUPABASE_URL` e `SUPABASE_SECRET_KEY` no `.env` |
| `ambos` | trabalha no SQLite e sincroniza com o Supabase | as duas chaves, e o comando `hdb sync` |

`hdb sync status` mostra, por tabela, as linhas dos dois bancos e quantas são novas em cada direção; `hdb sync enviar` e
`hdb sync baixar` copiam o que é novo ou mudou (`--simular` só conta; `--tabelas` limita; `--tudo` compara as tabelas
inteiras; `--sim` não pergunta antes de gravar). `sync` precisa das duas conexões, qualquer que seja o `HDB_BANCO`.

A reserva de páginas sem repetição entre pessoas (para duas pessoas não capturarem a mesma página) exige o modo
`supabase`; no SQLite o uso é individual. A tabela `conferencias` (rótulos do grupo) ainda não existe no Supabase:
aplicar `db/schema.sql` lá é decisão do grupo.

## A interface

`hdb app` abre uma página local (Streamlit, porta 8501) com oito páginas:

| Página | O que faz |
|---|---|
| Início | o que é o projeto, como usar as páginas, os selos e os limites |
| Painel | o que o banco tem hoje: páginas lidas, anúncios, cobertura por jornal e década, anos sem página |
| Laboratório | cole um anúncio e veja o tipo e os campos, com o trecho que justificou cada um (não usa o banco) |
| Explorador | busca de texto nos anúncios (só no banco local), com filtros de período, tipo e versão |
| Tópicos | palavras de cada tópico, peso por período, anúncios típicos e estabilidade entre sementes |
| Achados | o quadro das nove afirmações, com selos e intervalos de confiança |
| Conferência | o grupo rotula anúncios às cegas; o app mede a precisão do código com esses rótulos |
| Captura | busca páginas e captura; o CAPTCHA aparece na página e uma pessoa o digita |

Só Conferência e Captura gravam no banco; as demais só leem. Detalhes em [docs/interface.md](docs/interface.md).

## Mapa de pastas

| Pasta ou arquivo | Conteúdo |
|---|---|
| `src/hdb/` | o código: captura, OCR, anúncios, campos, corpus, tópicos, bancos, sincronização |
| `src/hdb/app/` | a interface (Streamlit) |
| `tests/` | os testes |
| `scripts/` | `rodar_tudo.py` (refaz a análise e os cadernos), `amostra.py`, `resumo_dados.py`, `sortear_campos.py` e outros |
| `scripts/notebooks/` | geradores dos cadernos |
| `notebooks/` | cadernos de análise gerados |
| `exemplos/` | exemplos de uso, sem credenciais nem rede |
| `docs/` | instalação, interface e a referência antiga da ferramenta |
| `db/` | `schema.sql` (Postgres/Supabase); o esquema do SQLite está em `src/hdb/schema_sqlite.sql` |
| `relatorios/` | relatórios metodológicos gerados por `hdb relatorio` |
| `data/` | dados locais (banco SQLite, caches); ignorada pelo git |
| `.env.example` | modelo do `.env` |
| `DADOS.md`, `LICENSE`, `CITATION.cff` | sobre os dados, licença, como citar |

## Qualidade, limites e cuidados

**Qualidade da extração.** Em testes cegos, a cobertura de cada campo (parcela dos casos presentes que o código achou)
subiu depois da correção: nação de 88% para 100%, idade de 68% para 86%, marcas no corpo de 48% para 79%, recompensa de
72% para 77% e sexo de 91% para 94%. A precisão ficou entre 93% e 100%. **Esses rótulos foram feitos pelo assistente de
IA do projeto, não por historiadores.** A página Conferência existe para o grupo refazê-los.

**Limites.**
- A amostra vem de buscas por frases, não de um sorteio dos jornais: as proporções descrevem o que a busca encontrou.
- O OCR perde campos; a recompensa é o que mais se perde.
- O ano de 1888 não tem páginas, e antes de 1831 entram outros jornais.
- Os anúncios têm o ponto de vista de quem anunciava: cor, marcas e "qualidades" são argumentos de venda ou de captura.

**Cuidados éticos e com o site.**
- O CAPTCHA da Hemeroteca é digitado por uma pessoa; a ferramenta nunca tenta resolvê-lo. Sem ele, as imagens não carregam.
- As pausas entre pedidos são fixas e não devem ser reduzidas; se o site pedir espera, a ferramenta espera e, se preciso, para.
- As imagens das páginas são apagadas depois de gravar o texto e não fazem parte do repositório.
- O `.env` guarda a chave do banco compartilhado e nunca vai para o git.
- Sobre uso e citação dos dados: [DADOS.md](DADOS.md).

## Testes

```bash
pip install -e ".[captura,supabase,cadernos,app,dev]"
pytest -q
```

Sem instalar o pacote, use `PYTHONPATH=src .venv/bin/python -m pytest -q`. Os testes não precisam do `.env` nem de `data/` (um teste é pulado quando falta `data/consenso_topicos.json`). A
integração contínua (`.github/workflows/testes.yml`) roda a mesma suíte a cada `push` e `pull_request`.

## Documentação do projeto

Documentos escritos durante o desenvolvimento; podem citar versões antigas (`c4`, `corp2`, `t2`...) e etapas já
concluídas.

| Documento | O que contém |
|---|---|
| [docs/instalacao.md](docs/instalacao.md) | instalação por sistema, `.env`, `hdb init` e `hdb doctor`, bancos, problemas comuns |
| [docs/interface.md](docs/interface.md) | a interface página por página, Conferência, Captura e o protocolo de arquivos |
| [docs/referencia_da_ferramenta.md](docs/referencia_da_ferramenta.md) | o README antigo: referência detalhada de comandos e do fluxo de trabalho do grupo |
| [exemplos/](exemplos/LEIA-ME.md) | um caderno e dois scripts de uso |
| [DADOS.md](DADOS.md) | de onde vêm os dados, o que fica fora do git, licença e cuidados no uso |
| [projeto.md](projeto.md) | objetivos e contexto do projeto |
| [planejamento.md](planejamento.md) | objetivo, etapas e o que faltava fazer |
| [plano_dados.md](plano_dados.md) | plano do trabalho com os dados: coleta, correções e categorização |
| [termos_busca.md](termos_busca.md) | quais termos buscar e quantas páginas há para cada um, por acervo |
| [guia_ferramenta.md](guia_ferramenta.md) | como a ferramenta funciona e como usá-la, passo a passo |
| [linguagem_natural.md](linguagem_natural.md) | limpeza do texto e modelagem de tópicos, em linguagem simples |
| [tutorial_captura.md](tutorial_captura.md) | tutorial curto para quem só vai ajudar a capturar páginas |
| [contexto.md](contexto.md) | links e notas de reunião |
| [resumo_dados.md](resumo_dados.md) | os números do corpus, gerados por `scripts/resumo_dados.py` |

## Créditos e licença

A ferramenta se inspirou na **pyHDB**, de Eric Brasil (licença MIT): BRASIL, Eric. pyHDB: Ferramenta Heurística para a
Hemeroteca Digital Brasileira. *História da Historiografia*, v. 15, n. 40, p. 186–217, 2022.

O código é licenciado sob a [licença MIT](LICENSE). Para citar este projeto, veja [CITATION.cff](CITATION.cff). Os textos
dos jornais são fontes históricas; as condições de uso do acervo digitalizado são as da Biblioteca Nacional.
