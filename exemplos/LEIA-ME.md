# Exemplos

Rodam a partir da raiz do projeto, sem credenciais e sem rede. Use o ambiente virtual do projeto: com o pacote instalado
(`pip install -e ".[cadernos]"`) basta `python`; sem instalar, acrescente `PYTHONPATH=src`.

| Arquivo | O que mostra | Como rodar |
|---|---|---|
| `01_primeiros_passos.ipynb` | caderno que percorre o caminho em miniatura: texto de anúncio, tipo e campos, banco SQLite temporário, consulta, busca de texto e um gráfico (já traz as saídas; precisa do extra `cadernos`) | abra no VS Code (com o `ipykernel` do extra `cadernos`) ou no Jupyter (`pip install jupyterlab` e `jupyter lab exemplos/01_primeiros_passos.ipynb`) |
| `02_laboratorio_de_campos.py` | lê um texto (argumento ou entrada padrão) e imprime o tipo, os campos e as evidências | `PYTHONPATH=src .venv/bin/python exemplos/02_laboratorio_de_campos.py "Fugio um preto por nome Pedro, de nação Mina"` |
| `03_consultar_o_banco_local.py` | cria um mini-banco temporário e faz três consultas comentadas (por período, por campo, busca de texto); se `demo/hdb_demo.sqlite` existir, usa-o | `PYTHONPATH=src .venv/bin/python exemplos/03_consultar_o_banco_local.py` |
| `minibanco.py` | apoio do exemplo 03: cria o mini-banco com cinco anúncios | não se roda sozinho |

Os cinco anúncios são os exemplos reais do Laboratório da interface, com os erros do OCR. Os anos, o jornal e as páginas
atribuídos a eles nos exemplos são **inventados**, só para cair em períodos diferentes. O banco de demonstração
`demo/hdb_demo.sqlite` ainda não foi incluído no repositório.
