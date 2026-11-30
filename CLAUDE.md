# BillWatch

App em Streamlit (Python) que lê extratos bancários portugueses (CSV, Excel, PDF) e mostra as contas fixas e as subscrições num "talão". Tem também os separadores Supermercado e Luz. É um projeto para o meu CV: o código deve ser simples, para eu o conseguir explicar numa entrevista.

* Online: https://billwatch-pt.streamlit.app (Streamlit Community Cloud, publica o `main`)
* No browser: https://tiagorodrigues04.github.io/billwatch/ (stlite; `.github/workflows/pagina.yml` publica-a a cada push no `main`)

## Comandos

```bash
pip install -r requirements-dev.txt            # o dev container só instala o requirements.txt
streamlit run app.py
ruff check .                                   # corre na CI e tem de passar
pytest -q                                      # corre na CI e tem de passar
python ferramentas/construir_pagina.py _site   # gera a versão do browser
```

## Onde está o quê

* `app.py`: tema, estilo e navegação entre as páginas de `paginas/`.
* `paginas/`: um ficheiro por separador: `subscricoes.py` (Contas fixas), `supermercado.py`, `luz.py` e `sobre.py` (Como funciona).
* `contas/`: a lógica, sem Streamlit. O que se pode testar à parte vai para aqui.
* `ui/`: interface partilhada: talão e componentes, estilo, leitura dos ficheiros, extratos partilhados entre páginas (`extratos.py`), telemetria (`telemetria.py`) e contas de utilizador (`conta.py`).
* `avaliacao/`: extratos fictícios rotulados e a medição da deteção (precisão e recall).
* `tests/`: pytest. `test_app.py` usa o `AppTest` do Streamlit; `cenarios.py` tem extratos pequenos; `armazem_falso.py` troca o Supabase por uma versão em memória.
* `dados/`: ofertas de luz (valores de exemplo) e índice de preços dos supermercados (DECO PROteste).
* `supabase/`: o SQL da tabela dos talões guardados, com Row Level Security (corre-se à mão no Supabase).

## Regras

* Tudo o que aparece na app é em português de Portugal, em linguagem simples e a tratar por "tu". Nomes no código, comentários, mensagens de commit e pull requests também em português.
* Uma alteração de comportamento leva testes. Para corrigir um erro, escreve primeiro o teste que falha.
* Antes de dizeres que está feito, corre `ruff check .` e `pytest -q`.
* Os extratos são dados pessoais: os ficheiros são lidos em memória e ficam só na sessão do Streamlit (`ui/extratos.py`). Nunca os escrevas em disco nem os envies para fora.
* A telemetria (PostHog) só envia erros e contagens anónimas, nunca descrições, valores, nomes ou datas (ver o topo de `ui/telemetria.py`). A chave fica nos Secrets; o `secrets.toml` não vai para o git.
* As contas (Supabase) guardam só o resumo do talão de `contas/talao_guardado.py`: nome, categoria, valor por mês e frequência de cada serviço, e o total. Nunca movimentos, descrições, ficheiros ou nomes de pessoas. Usa só a chave publicável, nunca a service_role, e os testes nunca vão à rede.
* Testes e README só com dados fictícios (`contas/exemplo.py`, `tests/cenarios.py`), nunca extratos reais.
* Uma escolha da pessoa que tem de ficar quando se muda de separador: widget com `key` e `persist_state="session"`. Os ficheiros não têm isso, por isso guardam-se na sessão, como em `ui/extratos.py`.
* A versão do browser corre o Streamlit 1.65 (stlite 1.12.3): não uses funcionalidades mais recentes. Um ficheiro novo fora de `contas/`, `ui/` e `paginas/` tem de entrar em FICHEIROS, em `ferramentas/construir_pagina.py`. Uma biblioteca nova ou entra em REQUISITOS, no mesmo ficheiro, ou a app tem de funcionar sem ela no browser (como o posthog e o supabase).
* Trabalha num ramo e abre um pull request. Nunca faças push direto para o `main`: cada push no `main` publica a app.
