# Instalação

Este guia leva do repositório recém-clonado até a interface aberta. Para o resumo, veja o [README](../README.md).

## Requisitos

- **Python 3.10 ou mais** (a integração contínua usa 3.12).
- **Tesseract com o idioma português** e o navegador **Chromium** (via Playwright): só para **capturar** páginas e fazer
  OCR. Quem só vai consultar um banco já preenchido não precisa deles.
- **Git**, para clonar o repositório.
- Espaço em disco: o banco local cresce com o número de páginas lidas; as imagens são apagadas depois do OCR.

## Passos por sistema

### Linux e WSL (testado)

```bash
sudo apt update
sudo apt install python3-venv git
# só para capturar:
sudo apt install tesseract-ocr tesseract-ocr-por

git clone https://github.com/DiegoSamim/projetoDadosCompSoc.git
cd projetoDadosCompSoc
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[app]"
# só para capturar:
pip install -e ".[captura,app]"
python -m playwright install chromium
hdb init
hdb doctor
```

### macOS (não testado)

Os passos devem ser os mesmos do Linux; no lugar do `apt`, use o Homebrew: `brew install tesseract tesseract-lang`
(o pacote `tesseract-lang` traz o português). Confira com `hdb doctor`.

### Windows (não testado)

Instale o Python, o Git e o Tesseract (com o idioma português), crie o ambiente virtual
(`py -m venv .venv` e `.venv\Scripts\activate`), instale com `pip install -e ".[app]"` e, para capturar,
`pip install -e ".[captura,app]"` e `python -m playwright install chromium`. O botão Parar da página Captura usa o sinal
SIGINT e pode não funcionar fora do Linux. Se algo falhar, o WSL (Linux dentro do Windows) é o caminho testado.

## Extras

O `pip install -e .` traz só o mínimo para rodar a linha de comando sobre um banco já preenchido. Acrescente o que for usar,
entre colchetes e separado por vírgula (`pip install -e ".[captura,app]"`):

| Extra | Pacotes | Para quê |
|---|---|---|
| `captura` | playwright, opencv-python-headless, pytesseract, jiwer | capturar e fazer OCR (exige o Tesseract) |
| `supabase` | supabase | banco compartilhado do grupo |
| `cadernos` | nbformat, nbclient, ipykernel | gerar e executar os cadernos |
| `app` | streamlit | a interface web (`hdb app`) |
| `dev` | pytest | rodar os testes |
| `tudo` | todos os anteriores | |

## O arquivo `.env`

`hdb init` cria o `.env` a partir de `.env.example` (nunca sobrescreve um `.env` existente). O `.env` **nunca vai para o
git**: ele guarda a chave do banco compartilhado. Variáveis:

| Variável | Para que serve | Quando é obrigatória |
|---|---|---|
| `HDB_BANCO` | qual banco usar: `local`, `supabase` ou `ambos` (padrão `local`) | nunca |
| `HDB_SQLITE` | caminho do arquivo SQLite, relativo à pasta do projeto (padrão `data/hdb.sqlite`) | nunca; pode apontar para outro banco, como o de demonstração |
| `SUPABASE_URL` | endereço do banco compartilhado | modos `supabase` e `ambos` |
| `SUPABASE_SECRET_KEY` | chave de acesso ao banco compartilhado | modos `supabase` e `ambos` |

No modo `local`, o `.env` não precisa ter nenhuma chave. As chaves do Supabase vêm de quem administra o banco, por um
canal privado; não as coloque em mensagens, no git nem em capturas de tela.

## `hdb init` e `hdb doctor`

`hdb init` prepara o primeiro uso: cria o `.env`, a pasta `data/` e o banco SQLite vazio, e avisa o que já existia.
Rodar de novo não estraga nada.

`hdb doctor` confere o ambiente e termina com o número de erros e avisos. Esta é a saída de uma instalação completa
com banco local vazio (os caminhos variam):

```
[ok]   Python: 3.12.2
[ok]   Pacotes base: todos instalados
[ok]   Extra «captura»: instalado
[ok]   Extra «supabase»: instalado
[ok]   Extra «cadernos»: instalado
[ok]   Extra «app»: instalado
[ok]   Extra «dev»: instalado
[ok]   Tesseract (OCR): instalado, com português
[ok]   Navegador (Playwright): Chromium instalado
[ok]   Arquivo .env: existe
[ok]   Modo do banco: local
[ok]   Banco local (SQLite): .../data/hdb.sqlite: 0 páginas, 0 anúncios

0 erro(s), 0 aviso(s). Tudo pronto.
```

O que cada linha diz:

| Item | Significado |
|---|---|
| Python | versão em uso; erro se for anterior a 3.10 |
| Pacotes base | os pacotes que o `pip install -e .` traz; erro se faltar algum |
| Extra «...» | um item por extra; aviso se faltar pacote, com o comando `pip install -e ".[extra]"` para corrigir. Só importa para o uso daquele extra |
| Tesseract (OCR) | o programa existe e lista o idioma `por`; aviso se não (só importa para capturar) |
| Navegador (Playwright) | o Chromium do Playwright está instalado; aviso se não (só importa para capturar) |
| Arquivo .env | existe ou não; **o conteúdo nunca é mostrado** |
| Modo do banco | o valor de `HDB_BANCO`; erro se for diferente de `local`, `supabase` e `ambos` |
| Chaves do Supabase | só nos modos `supabase` e `ambos`: diz se as duas variáveis estão definidas (sem mostrar os valores); erro se faltar |
| Sincronização | só no modo `ambos`: lembra do `hdb sync status` |
| Banco local (SQLite) | o arquivo existe e abre como banco do projeto; mostra páginas e anúncios; erro se o arquivo não for um banco do projeto |

Erros impedem o uso; avisos só importam para o que a linha indica. Antes do `hdb init`, o `doctor` de uma instalação
nova mostra dois avisos: `.env` inexistente e banco local ainda inexistente.

## Escolher o banco

- **`local`** (padrão): tudo no arquivo SQLite. É o modo para consultar dados, rodar a análise e usar a interface sem
  conta nem rede. É de uso individual.
- **`supabase`**: o banco compartilhado do grupo. É o único modo em que a reserva de páginas evita que duas pessoas
  capturem a mesma. Exige as duas chaves no `.env` e o extra `supabase`.
- **`ambos`**: trabalha no SQLite e sincroniza com o Supabase pelo `hdb sync`.

A opção `--banco` vale para um comando (`hdb --banco supabase status`); `HDB_BANCO` vale para todos.

### Sincronizar

O `hdb sync` abre os dois bancos (precisa das chaves do Supabase, qualquer que seja o `HDB_BANCO`).

```bash
hdb sync status                  # linhas de cada tabela nos dois bancos e quantas são novas em cada direção
hdb sync enviar --simular        # só conta o que seria criado e atualizado no Supabase; nada é gravado
hdb sync enviar                  # mostra o plano e pergunta antes de gravar
hdb sync baixar --simular        # o mesmo, no sentido contrário
```

O `status` imprime uma tabela com as colunas `tabela`, `local`, `remoto`, `a enviar` e `a baixar`; o resumo de `enviar` e
`baixar` traz, por tabela, as linhas criadas, atualizadas, iguais e ignoradas. Outras opções: `--tabelas a,b` limita as
tabelas, `--tudo` ignora as marcas de sincronização e compara tudo, `--sim` dispensa a pergunta. **Enviar altera um banco
compartilhado**: use `--simular` primeiro. Sem as chaves, o comando termina com
`erro: faltam SUPABASE_URL e SUPABASE_SECRET_KEY no arquivo .../.env`.

## Atualizar o esquema do banco

- **SQLite**: o esquema (`src/hdb/schema_sqlite.sql`) é aplicado quando o programa abre um arquivo novo ou de versão antiga.
  O script é idempotente e não apaga dados; depois de um `git pull` com esquema novo, abrir o banco já o atualiza.
- **Supabase**: o esquema está em `db/schema.sql` e deve ser aplicado por quem administra o banco (é idempotente).
  A tabela `conferencias`, usada pela página Conferência, ainda não existe lá; aplicar o esquema é decisão do grupo.
  A página Conferência só grava no banco local.

## Problemas comuns

| Sintoma | O que fazer |
|---|---|
| `hdb: command not found` | o ambiente virtual não está ativo: `source .venv/bin/activate`. Sem instalar, use `PYTHONPATH=src .venv/bin/python -m hdb ...` |
| `hdb app` diz que falta o Streamlit | `pip install -e ".[app]"` |
| `doctor` avisa que o Tesseract está sem português | `sudo apt install tesseract-ocr-por` (macOS: `tesseract-lang`) |
| `doctor` avisa que falta o Chromium | `python -m playwright install chromium` (só para capturar) |
| `database is locked` ou banco bloqueado | outro processo (a interface, uma captura, um caderno) está gravando no mesmo arquivo; espere ou encerre-o. O banco local é de uma pessoa só |
| `erro: faltam SUPABASE_URL e SUPABASE_SECRET_KEY` | preencha as duas no `.env`, ou use `HDB_BANCO=local` |
| `HDB_BANCO tem um valor inválido` | use `local`, `supabase` ou `ambos`, sem aspas nem espaços |
| `Banco local ... não abriu como banco do projeto` | o `HDB_SQLITE` aponta para outro arquivo: corrija o caminho, ou apague o arquivo e rode `hdb init` |
| `hdb app --demo`: o banco de demonstração ainda não foi criado | é esperado hoje: o arquivo `demo/hdb_demo.sqlite` ainda não foi incluído. Use `hdb app` com o seu banco |
| a captura pede um CAPTCHA a toda hora ou o site responde com bloqueio | pare e espere: a ferramenta respeita o `Retry-After` do site e as pausas são fixas. Não tente contornar |
