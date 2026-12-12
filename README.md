# Enchentometro

Painel web com o nível do Rio Sapucaí em Santa Rita do Sapucaí/MG. Ele usa os dados públicos que a Prefeitura publica, vindos do sistema de monitoramento da Ativa Soluções. A coleta roda a cada 15 minutos, o histórico guarda 30 dias, e a página mostra um gauge com a última medida, um gráfico das últimas 24 horas e outro dos últimos 7 dias (médias de 8 em 8 horas).

Tudo roda de graça no GitHub. Não há servidor para manter.

```
 a cada 15 min                          a cada acesso
┌──────────────────┐   commit    ┌────────────────────┐   lê JSON   ┌──────────────┐
│ GitHub Actions   │ ──────────▶ │ repositório        │ ──────────▶ │ index.html   │
│ coletor/coletar  │  data/*.json│ (GitHub Pages)     │             │ gauge + linhas│
└────────┬─────────┘             └────────────────────┘             └──────────────┘
         │ GET
         ▼
 pmsrs.mg.gov.br/wp-admin/admin-ajax.php?action=rs_port_data_grouping
 (o servidor da Prefeitura consulta a API da Ativa e devolve a tabela em HTML)
```

---

## 1. Passo a passo: como o projeto foi criado

### Passo 1: Investigar a fonte antes de escrever código
- Abrir a página `nivel-do-rio-sapucai/` mostrou que a tabela não vem no HTML, porque um script a carrega depois.
- Inspecionando os scripts da página, apareceu a chamada `admin-ajax.php?action=rs_port_data_grouping`. Ela é feita ao **servidor da própria Prefeitura**, que faz login na API da Ativa e devolve a tabela pronta.
- Consequência: basta um `GET` simples, sem navegador automatizado e sem token. As credenciais da Ativa ficam do lado da Prefeitura.
- **Situação em 12/12/2026:** esse endpoint respondia `Erro no login da API.`, ou seja, a página da Prefeitura estava sem dados. Por isso o formato exato da tabela ainda não foi visto, e o coletor foi escrito para ser tolerante (passo 3).

### Passo 2: Transformar requisitos em decisões técnicas
| Requisito (especificação) | Decisão |
|---|---|
| 1.1 Coletar do site da Prefeitura ou da API da Ativa | Coleta do endpoint `admin-ajax` que a página usa |
| 1.2 "valor (m)" + "data/hora" | Parser localiza as colunas pelo **nome**, não pela posição |
| 1.3 Atualizar a cada 15 min | GitHub Actions com `cron: */15 * * * *` |
| 2.1 Guardar até 30 dias | Poda automática de leituras com mais de 30 dias a cada coleta |
| 3.1 Seguir o manual MIV | Paleta Purple Robot / Blue Skill / Electrical Orange / Black Industry; fonte grotesca |
| 3.2 Sem marca Exxer ou outra | Nenhum logotipo; só o título |
| 3.3 Rodapé obrigatório | Incluído (ver ajustes de digitação na seção 3) |
| 3.4 Título "Enchentometro" | Usado exatamente assim |
| 3.5 Responsivo | Grade de 2 colunas no computador e 1 no celular; gráficos em SVG que se redesenham |
| 4.2 Gauge 0–10 m com faixas de cor, valor e mensagem | SVG próprio; mostrador numérico e mensagem abaixo |
| 4.3 Linha 24 h | Todas as leituras das últimas 24 h |
| 4.4 Linha 7 dias, média a cada 8 h | Blocos fixos 00–08h, 08–16h, 16–24h (horário de Brasília) |

### Passo 3: Escrever o coletor (`coletor/coletar.py`)
1. Faz o `GET` no endpoint, com 3 tentativas e espera crescente entre elas.
2. Lê todas as `<table>` da resposta e escolhe a que tem colunas com "valor" e "data/hora". A comparação ignora acentos, espaços e parênteses, então "Valor (m)", "valor(m)" e "VALOR M" são reconhecidos.
3. Converte as datas: aceita `dd/mm/aaaa hh:mm[:ss]`, `aaaa-mm-dd hh:mm:ss`, `17h30` etc., sempre em UTC−3.
4. Converte os valores: aceita vírgula ou ponto decimal e descarta leituras fora de −1 a 20 m, que seriam erro de sensor ou de parsing.
5. Junta as leituras ao histórico **sem duplicar**, usando o timestamp como chave, e descarta as que têm mais de 30 dias.
6. Grava três arquivos:
   - `data/leituras.csv` é o histórico canônico, legível em qualquer planilha.
   - `data/leituras.json` é o que a página lê.
   - `data/status.json` registra o resultado da última tentativa (ok/erro, mensagem, horário).
7. Se a coleta falhar, **o histórico é preservado**, o erro vai para o `status.json` e o script sai com código 2. O GitHub marca a execução em vermelho e manda e-mail ao dono do repositório. Esse é o alarme de "fonte fora do ar".

Só usa a biblioteca padrão do Python, sem dependências para instalar.

### Passo 4: Construir a página (`index.html`)
- Um único arquivo HTML com CSS e JavaScript, sem framework e sem biblioteca de gráficos. Os gráficos são desenhados em SVG pelo próprio script.
- **Gauge:** semicírculo de 0 a 10 m com as faixas verde (0–3), amarela (3–4), laranja (4–5) e vermelha (>5), e um ponteiro. Abaixo ficam o valor numérico, a mensagem do nível num selo da cor da faixa (com ícone, para não depender só da cor) e o horário da leitura.
- **24 h:** linha roxa com grade discreta e linhas tracejadas de referência em 3, 4 e 5 m quando entram na escala. A linha é interrompida quando há um buraco de mais de 1 h na coleta, para não "inventar" dados.
- **7 dias:** médias de 8 h com marcadores. Passando o dedo ou o mouse aparece a média, o intervalo e quantas leituras entraram nela.
- **Avisos:** se a última leitura tiver mais de 1h30, aparece uma faixa laranja dizendo que a fonte pode estar fora do ar.
- **Acessibilidade:** tabela com as últimas 48 leituras em "Ver tabela".
- A página recarrega os dados sozinha a cada 5 minutos.
- As fontes ficam hospedadas no próprio site (`fontes/`), sem depender de CDN.

### Passo 5: Agendar (`.github/workflows/coletar.yml`)
- Roda o coletor a cada 15 minutos e também tem o botão "Run workflow" para rodar na mão.
- Faz commit dos arquivos em `data/` sempre que mudam, inclusive quando a coleta falha, para o `status.json` refletir a falha.

### Passo 6: Testar
- `coletor/test_coletar.py` testa o parser com uma tabela simulada (formatos de data e valor variados, linhas inválidas), a resposta de erro da API, a deduplicação, a poda de 30 dias e a preservação do histórico em caso de falha.
- `ferramentas/gerar_demo.py` gera 30 dias de dados **simulados** (marcados como tal na página) para ver o painel funcionando antes de a fonte real voltar.
- A página foi verificada em tela de computador (1280 px) e de celular (390 px), com dados e sem dados.

### Passo 7: Publicar (próxima seção)

---

## 2. Como publicar (cerca de 10 minutos)

1. Crie uma conta em github.com, se ainda não tiver.
2. Crie um repositório **público** chamado, por exemplo, `enchentometro`. O GitHub Pages gratuito exige repositório público.
3. Envie todo o conteúdo desta pasta pelo botão **Add file → Upload files**, ou com `git push`. A pasta `.github/` precisa ir junto, porque é ela que liga a coleta automática.
4. Vá em **Settings → Pages → Build and deployment**, escolha **Deploy from a branch**, depois **main** e **/ (root)**, e clique em Save.
5. Vá em **Settings → Actions → General → Workflow permissions**, marque **Read and write permissions** e clique em Save.
6. Vá na aba **Actions**, abra **Coletar nível do rio** e clique em **Run workflow** para a primeira coleta.
7. O endereço fica `https://SEU-USUARIO.github.io/enchentometro/`.

Para ver a execução: na aba **Actions**, verde é coleta ok e vermelho é falha. O motivo da falha aparece no log e no `data/status.json`.

---

## 3. Interpretações e ajustes feitos na especificação

- **Faixas do gauge:** a especificação diz "3 a 4 amarelo" e "3 a 5 laranja", que se sobrepõem. Foi usado **4 a 5 m = laranja**, que é a leitura coerente com a sequência. Os limites ficam no início do script da página (`NIVEIS`).
- **Rodapé:** o texto da especificação tinha "utilizada" e "Ativa voluções". Na página está "Este dashboard **utiliza** dados fornecidos pela Prefeitura Municipal de Santa Rita do Sapucaí e pela Ativa **Soluções**."
- **Fonte:** o manual pede *Liber Grotesque*, que é uma fonte comercial. A página tenta usá-la primeiro e, se não houver, usa a **Figtree** (licença livre, OFL), que é parecida. Para usar a oficial, coloque os `.woff2` licenciados em `fontes/` e ajuste as duas regras `@font-face` no topo do `index.html`.
- **Cores verde e amarela:** não estão na paleta do manual, mas a especificação as exige no gauge. O laranja do nível 2 é o próprio Electrical Orange.
- **Horário:** tudo é tratado em UTC−3 fixo, já que o Brasil não tem horário de verão desde 2019.

---

## 4. Riscos conhecidos

- **A fonte está fora do ar hoje** (`Erro no login da API.`). Quando voltar, confira a primeira coleta. Se o formato da tabela tiver algo inesperado, o ajuste é no parser (`extrair_leituras`). Se vierem **várias estações** na resposta, a variável `ENCHENTOMETRO_TABELA` escolhe qual tabela usar.
- **Agendamento do GitHub:** o `cron` não é pontual e pode atrasar alguns minutos em horários de pico.
- **Bloqueio de IP:** os servidores do GitHub ficam no exterior. Se o site da Prefeitura bloquear esses acessos, a alternativa é rodar o mesmo `coletar.py` num Raspberry Pi ou VPS com `cron` e fazer `git push`.
- **Inatividade:** o GitHub desativa agendamentos em repositórios sem atividade por 60 dias. Os commits do próprio coletor devem manter o repositório ativo. Se ainda assim for desativado, basta reativar na aba Actions.
- **Dependência de terceiros:** o painel só é tão confiável quanto a página da Prefeitura. Um acesso oficial à API da Ativa seria a fonte mais robusta.

---

## 5. Estrutura

```
index.html                    página (gauge + gráficos)
fontes/                       Figtree 400/700 (OFL) + licença
data/leituras.csv|json        histórico (30 dias) — escrito pelo coletor
data/status.json              resultado da última coleta
coletor/coletar.py            coletor (Python, só biblioteca padrão)
coletor/test_coletar.py       testes
ferramentas/gerar_demo.py     gera dados simulados para pré-visualização
.github/workflows/coletar.yml agendamento a cada 15 min
```

## 6. Rodar localmente

```bash
python -m unittest coletor/test_coletar.py     # testes
python coletor/coletar.py                      # uma coleta real
python ferramentas/gerar_demo.py preview/data  # dados simulados
cp index.html preview/ && cp -r fontes preview/
python -m http.server -d preview 8000          # abrir http://localhost:8000
```
