# GestaoAxia

Sistema web de gestão do efetivo SST da Axia Nordeste. Substitui três planilhas:

| Planilha antiga | No sistema |
|---|---|
| `EFETIVO SST BV.xlsx` | **Colaboradores** — cadastro único do efetivo |
| `Faturamento Movimentacao Mensal.xlsx` → aba MOVIMENTAÇÃO | **Movimentações** — lançamento diário |
| `Faturamento Movimentacao Mensal.xlsx` → FECHAMENTO + dashboards | **Fechamento mensal** + **Painel** |
| `Controle Evidencias PRO.xlsx` | **Evidências PRO** |

Stack: **FastAPI + SQLite** (backend) e **React + Vite** (frontend). Em produção um único container
serve a API e as telas.

## Perfis de acesso

| Perfil | O que faz |
|---|---|
| Administrador | Tudo, inclusive usuários, fechar/reabrir mês, mesclar e excluir cadastros |
| Editor | Alimenta todas as áreas (sem gestão de usuários) |
| Coordenador | Vê **só a própria equipe e os próprios ativos**; edita o cadastro dos colaboradores da equipe (e cadastra novos), os dados dos seus ativos (menos nome, código e coordenador) e lança/edita as movimentações |
| Somente leitura | Consulta tudo, não altera nada |
| Técnico SST | Vê **só a obra em que está mobilizado** (Minha obra), sem alterar nada. Ver *Perfil técnico* |

Regras importantes:
- Quem é transferido para uma obra passa para a equipe do coordenador daquela obra.
- Coordenador só põe colaborador em obra dele; levar para obra de outra equipe é pela transferência.
- O que o coordenador grava no sistema vale sobre as planilhas: ao reimportar Gestão de Ativos, EFETIVO ou
  Faturamento, registros cuja última edição foi de um coordenador são mantidos (aparecem no relatório).
  Se a equipe interna editar o registro depois, a planilha volta a atualizá-lo.
- Depois de **fechar um mês**, só administradores alteram lançamentos daquele mês.
- Nomes de ativos, coordenadores e colaboradores não podem se repetir (acentos e espaços são ignorados).

## Rodar no computador (Windows)

Dê dois cliques em **`iniciar.bat`**. Ele instala o que faltar, compila as telas, importa as planilhas
na primeira vez e abre http://localhost:8000. Feche a janela preta para desligar.

Pré-requisitos: Python 3.12+ e Node.js LTS. A configuração local fica em `backend/.env`
(copiado de `backend/.env.example`, fora do git).

### Desenvolvimento (com recarga automática)

```bash
# terminal 1 — API em http://127.0.0.1:8000 (docs em /api/docs)
cd backend
pip install -r requirements-dev.txt
python -m uvicorn app.main:app --reload

# terminal 2 — telas em http://localhost:5173
cd frontend
npm install
npm run dev
```

Testes: `cd backend && python -m pytest -q`

## Importar / reimportar as planilhas

Coloque os `.xlsx` na raiz do projeto (eles nunca vão para o git — têm CPF e telefones) e rode:

```bash
cd backend
python -m app.importar --pasta ..              # só se o banco estiver vazio
python -m app.importar --pasta .. --substituir # apaga os dados (mantém usuários) e reimporta
```

O importador padroniza nomes (`RAFAEL BITU` → `RAFAEL COSTA LEANDRO BITU`, `BOM NOME` → `SE BOM NOME`)
e lista no final tudo que precisa de conferência (datas invertidas, nomes abreviados, linhas duplicadas).

### Atualizar os ativos pela planilha Gestao Ativos

A aba **Matriz** de `Gestao Ativos.xlsx` é a fonte do cadastro de obras/ativos (código AX, tipo, situação
da obra e TST, efetivo, construtora, gestores, engenheiro/técnico SST e datas). Pode ser rodado quantas
vezes quiser, sem apagar movimentações. Pela tela (admin/editor): campo **Atualizar ativos pela planilha** na aba
**Ativos e cadastros > Ativos / obras** (arraste o arquivo; fica registrado quem atualizou e quando). Ou pela linha de comando:

```bash
cd backend
python -m app.importar_ativos --pasta ..           # simula e mostra o que mudaria
python -m app.importar_ativos --pasta .. --gravar  # aplica
```

Célula vazia ou "Não informado" não apaga dado existente; grafias antigas do mesmo ativo são mescladas
(lista `APELIDOS` em `importar_ativos.py`); ativos fora da Matriz não são tocados. Na VPS:
`docker cp "Gestao Ativos.xlsx" gestaoaxia:/dados/` e
`docker exec gestaoaxia python -m app.importar_ativos --pasta /dados --gravar`.
O `app.importar` completo também aplica a Matriz no final, se a planilha estiver na pasta.

### Atualizar os registros de PRO pela planilha

Pela tela (admin/editor): campo **Atualizar PRO pela planilha** em **Evidências do PRO**. Ou pela linha de comando, com a
versão nova de `Controle Evidencias PRO*.xlsx` na pasta (vale a mais recente):

```bash
cd backend
python -m app.importar_pro --pasta ..           # simula
python -m app.importar_pro --pasta .. --gravar  # aplica
```

Casa cada linha com o registro existente (ativo + data + atividade), atualiza documentos e textos,
inclui os novos e exclui os que saíram da planilha — exceto os criados/editados no sistema. Na VPS:
`docker exec gestaoaxia python -m app.importar_pro --pasta /dados --gravar`.

### Atualizar colaboradores, veículo/hospedagem e movimentações (EFETIVO e Faturamento)

Campos de importação (admin/editor):

- **EFETIVO SST BV** (tela **Colaboradores**) — nome, CPF, matrícula, função, e-mails, telefones, cidade, admissão/demissão e
  situação, além das férias programadas (colunas Férias início/fim viram movimentação). Cadastra quem é novo; célula vazia não apaga dado; quem não está na planilha é mantido.
  As colunas de coordenador e obra/ativo do EFETIVO são ignoradas: equipe e obra vêm da Gestão de Ativos
  (Matriz, coluna TÉCNICO SST) e das movimentações/transferências. Nunca cria ativo nem coordenador.
- **Faturamento Movimentação Mensal** (tela **Movimentações**) — aba **FECHAMENTO MENSAL**: tipo
  de veículo (V0–V4) e hospedagem (H0–H2), corrigidos também no fechamento dos meses abertos; aba
  **MOVIMENTAÇÃO**: histórico de obra, folga, férias, transferências, afastamentos e desmobilizações.
  Cada linha casa por colaborador + tipo + data de início: nada é duplicado, as lançadas no sistema não
  são alteradas e nada é apagado. Não muda a situação atual do colaborador (é histórico).

Pela linha de comando (as duas de uma vez):

```bash
cd backend
python -m app.importar_colaboradores --pasta ..           # simula
python -m app.importar_colaboradores --pasta .. --gravar  # aplica
```

### Ligar técnicos a ativo e coordenador pela Matriz

A coluna **TÉCNICO SST** da Gestão de Ativos diz quem está em cada obra. O sistema usa essa coluna para
preencher **ativo atual** e **coordenador** de quem está em branco (o coordenador vem do dono do ativo):

- automaticamente, ao importar a Gestão de Ativos e o EFETIVO (que, sozinho, não preenche equipe nem obra);
- na hora, pelo botão **Vincular pela Matriz de ativos** em Colaboradores;
- pela linha de comando: `python -m app.vincular_equipe [--gravar]`.

O que já está preenchido e diverge da Matriz não é trocado: aparece no relatório para conferir. Técnico listado em
mais de uma obra recebe só o coordenador (se for o mesmo); obras fora de uso ou com TST desmobilizado não contam.

## Movimentações: de onde saiu → para onde foi

Cada mobilização/transferência mostra **Saiu de → Foi para**. A planilha de Faturamento (aba MOVIMENTAÇÃO) traz em
cada linha o ativo em que a pessoa ficou naquele período; o sistema ordena as linhas de cada colaborador pelas datas
e usa como origem o ativo do registro anterior dela (obra, folga na base, outra transferência). Isso é recalculado
a cada importação, a cada lançamento/edição/exclusão e na inicialização.

- Sem registro anterior: "origem não informada" (transferência) ou "1ª mobilização". Dá para informar à mão em
  *Editar › Saiu de (ativo de origem)*.
- O filtro **Ativo (entrou ou saiu)** traz quem chegou e quem saiu de uma obra.
- **⬇ Exportar Excel** (com os filtros da tela): abas *Resumo por ativo* (entradas, saídas e saldo),
  *Movimentações* (lista completa com origem, destino, datas e dias) e *Transferências*.

### Histórico por colaborador (ativo e período)

*Movimentações › 🕒 Por colaborador*: para cada pessoa, a sequência de períodos — ativo, situação, de, até, dias e
de onde veio —, uma linha do tempo e o total de dias em cada ativo. Vem da aba MOVIMENTAÇÃO do Faturamento (cada
linha é um período num ativo) e dos lançamentos do sistema.

- Sem data fim: vale até o dia anterior ao próximo registro da pessoa (marcado com *); o último em aberto está
  "em andamento" e conta até hoje. A linha DESMOBILIZADO conta o tempo na obra até a desmobilização.
- Filtros De/Até mostram quem esteve em obra no período; a coluna "No período" e os totais por ativo contam só os
  dias dentro do filtro. Folga/férias/afastamento sobrepostos a um período na obra contam uma vez, como "fora".
- **⬇ Exportar Excel**: abas *Períodos por ativo* (uma linha por período) e *Dias por ativo* (por colaborador).

### Fechamento mensal › Medição por colaborador

*Fechamento mensal › 📋 Medição por colaborador*: para cada profissional do mês, o ativo atual (cadastro),
veículo, hospedagem e **por onde passou no mês**: cada período (ativo, mobilizado/transferido, folga, férias,
afastado, desmobilizado) com as datas recortadas no mês, uma barra do dia 1 ao último dia, as trocas de ativo
e os dias na obra / folga / férias / afastado (cada dia contado uma vez). Usa a mesma linha do tempo do
histórico — e o **Gerar / atualizar do mês** passou a calcular os dias de folga/férias/afastamento por ela.

O **⬇ Exportar Excel** do fechamento ganhou as abas **MEDIÇÃO DO MÊS** (uma linha por colaborador, com a
trajetória corrida e os dias por ativo) e **PERÍODOS DO MÊS** (um período por linha, com de onde saiu).

## Administrador de lote (gestão separada)

Perfil **Administrador de lote** (`gestor_lote`): uma gestão completa recortada nas obras de um coordenador —
ex.: **Lote 03 = todos os ativos de AMERICO DOS SANTOS**. Crie em *Usuários e acessos › + Novo usuário*,
perfil "Administrador de lote", e escolha o coordenador do lote.

- Vê Painel, Ativos, Colaboradores, Movimentações, Fechamento, Plano de Ação, Evidências PRO, Pendências e
  Ocorrências — **só do lote** (os números, dashboards e exportações Excel também).
- Alimenta tudo do lote: cria/edita ativos (sempre no lote), colaboradores, movimentações, registros e
  documentos do PRO (e aprova), pendências e o fechamento mensal (gera e edita só as linhas do lote).
- Recebe os e-mails de pendência do coordenador do lote.
- Não vê os outros lotes, Ações de incidentes, Usuários nem as importações de planilhas gerais (elas
  alimentam todos os lotes e ficam com a equipe interna). Fechar/reabrir o mês continua com o administrador.

## Perfil técnico (Minha obra)

O técnico SST entra com o próprio e-mail e vê uma única tela, **Minha obra**, com abas:
- **Ativo:** resumo (efetivo, planos, PRO, pendências), dados do ativo, contatos, técnicos SST da obra e
  próximas visitas do coordenador (60 dias). O **efetivo da obra** ele mesmo atualiza ("Atualizar efetivo").
- **Planos de ação**, **PRO** e **Pendências** — só do ativo dele, cada um com dashboard e lista.
- **Atualizar plano de ação:** no detalhe do plano, o técnico envia o novo status (Execução, Verificação ou
  Concluído). Para **concluir**, informa a **data da conclusão** e anexa o **print da tela do Obrasoft** (PNG, JPG
  ou WEBP até 10 MB; dá para colar com Ctrl+V). O envio vira uma **solicitação para o coordenador do ativo**
  (e-mail + pendência "Plano de ação a aprovar" + card em *Plano de Ação*), que confere o print e aprova ou recusa
  com motivo. **Nada muda no plano nem nos dashboards gerais antes da aprovação.** Aprovado, o plano fica
  "atualizado no sistema" (a planilha do dia seguinte não desfaz) e a data de conclusão vai para o campo próprio
  `data_conclusao` (a planilha também não mexe nele). Os prints ficam em `prints_plano_acao/`, ao lado do banco
  (volume `/dados`). Enquanto aguarda, o técnico pode corrigir ou cancelar o envio.
- **PRO novo e documentos do PRO:** na aba PRO, **+ Novo PRO** cadastra a atividade (contratada, data, descrição) com
  os arquivos; no detalhe de um PRO existente, **Enviar documentos** completa o que está pendente ou manda nova
  versão. O técnico **não exclui nada**. Tudo vai para o coordenador do ativo (e-mail + pendência + *Evidências PRO ›
  Documentos*), inclusive o "não se aplica". O **PRO novo fica fora da base geral** (listas, painéis, pendências de
  documentação e planilha) até o coordenador avaliar cada documento e aprovar o PRO. Recusado, volta com o motivo e
  o técnico corrige e reenvia. Um documento reprovado não impede aprovar o PRO: ele entra como pendente.
- **Novidades:** um sino com número aparece na aba (e no menu) quando chega algo que o técnico ainda não viu: PRO ou
  documento aprovado/reprovado, atualização de plano aprovada/recusada, plano novo e pendência nova. Fica vermelho se
  houver recusa. A aba *Ativo* lista tudo; ao abrir a aba, o topo mostra o que mudou e o aviso some. A tela confere a
  cada minuto. O "visto" é por usuário, ativo e aba, na tabela `novidades_vistas`.
- **Meus dados:** edita telefones, e-mail pessoal, estado e cidade de origem. Nome, CPF, matrícula, função,
  e-mail corporativo, situação, coordenador e obra só aparecem (vêm do RH/coordenador).
- **Minhas alterações:** tudo o que ele alterou, com data, hora, antes e depois.

Todas as outras rotas da API recusam o perfil.

**Histórico de alterações (rastreabilidade):** toda alteração de ativo ou colaborador feita no sistema — pelo
técnico, coordenador, lote ou equipe interna — grava uma linha por campo na tabela `alteracoes` (quem, perfil,
quando, registro, campo, valor anterior e novo). A tela *Histórico de alterações* mostra tudo para a equipe interna
e só a própria equipe para coordenador/lote, com busca e filtro "só técnicos". As importações de planilha não
entram aqui (cada importação já tem o seu relatório). O que o **técnico** gravou vale sobre as planilhas: o EFETIVO
não sobrescreve o contato que ele atualizou e a Gestão de Ativos não sobrescreve o efetivo que ele informou
(aparece no relatório da importação), até alguém da equipe alterar o mesmo campo no sistema.

- **Quem libera:** o coordenador, em *Minha equipe › coluna Acesso › Liberar acesso* (e-mail + senha inicial).
  Pelo mesmo botão ("Gerenciar") troca a senha ou **bloqueia** o acesso. A equipe interna faz o mesmo na aba
  Colaboradores, ou em *Usuários e acessos* com o perfil "Técnico SST" ligado ao colaborador.
- **Logins de todos de uma vez:** em *Usuários e acessos › Logins dos técnicos*, o administrador informa uma
  senha padrão, vê a prévia (quem recebe login, quem já tem, quem está sem e-mail corporativo ou com e-mail já
  usado) e cria um login para cada colaborador **mobilizado** com o e-mail corporativo do EFETIVO. A senha padrão
  não fica no código nem gravada em claro. Rodar de novo só cria os que faltam.
- **Senha provisória:** toda senha definida por outra pessoa (lote, coordenador ou administrador) é provisória:
  no primeiro acesso o técnico é obrigado a criar a própria senha. Depois troca quando quiser pelo ícone de chave.
- **Técnico em mais de um ativo:** em *Minha equipe › Ativo / obra › Vincular ativos*, o coordenador marca os outros
  ativos **dele** que o técnico também atende (a equipe interna faz o mesmo em Colaboradores). A **obra principal**
  continua sendo a do cadastro: é dela que saem as movimentações e o fechamento. Na *Minha obra*, o técnico escolhe
  qual ativo quer ver e atualizar (efetivo, planos, PRO). Ele conta como técnico SST em cada ativo, mas **uma vez só
  nos totais**. Os vínculos caem ao desmobilizar ou quando o técnico passa para outra equipe, e ficam no histórico.
- **Qual obra ele vê:** sempre a obra atual do cadastro dele, a mesma que as Movimentações e a Minha equipe
  atualizam. Não existe vínculo separado: mobilizou ou transferiu o técnico, o acesso muda junto, e a planilha de
  ativos (coluna Técnicos SST e a aba de equipe da exportação) já conta o técnico na obra nova. Desmobilizado ou
  sem obra, ele vê o aviso de que não está vinculado a nenhuma obra.

## Documentos do PRO (arquivamento e aprovação)

Na aba **Evidências PRO › Documentos**, quem lança (equipe interna ou coordenador, este só nas próprias obras) usa
**+ Arquivar documentos**: ativo, coordenador responsável, data, atividade do PRO (existente ou nova) e um arquivo
por documento (APR, PEX, CR, Lista do fórum, Lista RPAC, Fórum de aprovação) — PDF, imagem, Office ou ZIP até 25 MB;
o que não se aplica é marcado como N/A.

- Cada arquivo fica **Aguardando avaliação** e o documento passa a *A validar* no registro. O coordenador do ativo
  recebe **e-mail** (se o SMTP estiver configurado) e uma **pendência** "Documento PRO a aprovar".
- **Visualizar** mostra PDF e imagem (JPG/PNG) numa janela, sem baixar, já com aprovar/reprovar. Word, Excel,
  PowerPoint e ZIP o navegador não exibe: só **Baixar**.
- O coordenador (ou admin/editor) abre o arquivo e **aprova** ou **reprova** (com motivo). Aprovado, o documento
  vira **OK** e status documental, aderência, painéis e pendências do PRO se recalculam na hora.
- A planilha Controle Evidências PRO não rebaixa documento aprovado ou aguardando avaliação no sistema.
- Os arquivos ficam em `/dados/documentos_pro` (mesmo volume do banco na stack): inclua essa pasta no backup.

## Tipo de engenharia (Geração, Transmissão, Projetos Estratégicos)

Seletor no topo de todas as abas (equipe interna), lembrado no navegador: filtra Painel, Ativos, Colaboradores,
Movimentações, Fechamento, PRO, Pendências, Plano de Ação e Ocorrências. Cada dashboard tem a tabela
**Por tipo de engenharia** (clicar numa linha aplica o filtro) e o Painel compara os três tipos lado a lado.

Regra única (`backend/app/engenharia.py`): registro ligado a ativo usa o tipo do ativo; colaborador usa o da obra onde
está mobilizado; sem ativo, o tipo predominante nas obras do coordenador. O remapeamento roda ao iniciar e a cada
importação da Matriz/EFETIVO: ativo sem tipo recebe pelo nome (SE/LT = Transmissão, UHE/EOL/UFV = Geração) ou pelo
coordenador, e o colaborador mobilizado passa a ter o tipo da obra (exceto o que o coordenador gravou).

## Aba Ativos e exportação em Excel

A aba **Ativos** reúne cadastro, filtros (coordenador, situação, UF, uso), dashboard com efetivo × técnicos SST por obra
e a lista. **Exportar Excel** gera a planilha com os filtros da tela: aba *Dashboard* (indicadores, resumos por
engenharia, coordenador, situação e UF, gráficos, próximas energizações e obras sem técnico), aba *Ativos* (tabela
com filtro) e aba *Equipe SST* (sem CPF nem contato pessoal). O cadastro de coordenadores técnicos fica em
**Usuários e acessos**.

## Dashboards em cada aba

Colaboradores, Ativos / obras, Evidências do PRO, Movimentações, Pendências, Fechamento mensal e Plano de Ação têm
um seletor **Dashboard | Lista** no topo. O dashboard usa os mesmos dados e filtros da lista (o coordenador vê só a
parte dele) e a escolha fica guardada por aba no navegador. Gráficos e indicadores ficam em
`frontend/src/components/Graficos.jsx` e `Dashboards.jsx`.

## Ações de incidentes

Aba **Ações de incidentes** (só equipe interna), com Dashboard e Lista: total, concluídas (no prazo / fora do prazo),
em andamento e em atraso, com quantitativos **por responsável** e **por mês** (pelo prazo previsto, pela conclusão ou
pela data do incidente), tipo de incidente e potencial alto.

- Atualização: export **Detalhamento de Ações** (aba Export) no campo *Atualizar pela planilha do dia*
  (ou `python -m app.importar_acoes_incidente --pasta .. [--gravar]`). Chave: **ID Ação**.
- A situação das ações abertas é recalculada todo dia: prazo previsto vencido = **em atraso**.
- Data, potencial e tipo do incidente saem do título do plano (`20261109 - Potencial Alto - Região - Tipo - descrição`).
- Ação que sai do export continua no sistema; planilha com menos da metade das ações conhecidas é recusada.
- Data impossível por erro de digitação (ex.: `2206`, `20206506`) é corrigida trocando dois dígitos vizinhos, só
  quando há uma única data válida entre 2020 e 2030; cada correção aparece no relatório da importação.

## Plano de Ação

Aba **Plano de Ação**: painel com filtros (status, criticidade, prazo, coordenador, ativo, contratada, origem),
indicadores (em aberto, fora do prazo, criticidade alta, vencem em 7 dias, em verificação), gráficos clicáveis e a
lista com descrição e plano de cada P.A.

- **Atualização diária:** export “Plano de ação ABERTO DENTRO E FORA DO PRAZO” (aba Export) no campo
  *Atualizar pela planilha do dia* (ou `python -m app.importar_planos --pasta .. [--gravar]`). Cada plano é
  identificado pelo **ID P.A**; o **Projeto** é ligado ao ativo (e ao coordenador dele). Projeto que não casa
  sozinho aparece em *Projetos sem ativo vinculado* — o vínculo feito na tela vale para as próximas planilhas.
- **Coordenador:** vê só os planos dos seus ativos e atualiza **status** (Execução, Verificação, Concluído) e
  **andamento**. A partir daí a planilha só muda esse status quando traz um avanço **novo** (ex.: passou a
  Concluído); planilha atrasada não desfaz o que ele gravou.
- O export só traz planos abertos: plano que **some** dele passa a Concluído. Planilha com menos da metade dos
  planos abertos conhecidos é recusada (provável filtro) e nada é alterado.

## Painel de ocorrências

A aba **Ocorrências** (Visão geral) mostra quase acidentes, acidentes e desvios críticos a partir do
export **13.Ocorrências - Base de Dados** (aba Export): indicadores, ocorrências por mês, classificação,
grau de risco, instalações, fornecedores, Compromisso pela Vida e agente causador, com filtros e a lista
completa. Admin/editor atualizam pelo botão **Importar planilha** (cada importação substitui a base, pois
o export é sempre completo) ou pela linha de comando:

```bash
cd backend
python -m app.importar_ocorrencias --pasta ..           # simula
python -m app.importar_ocorrencias --pasta .. --gravar  # aplica
```

Instalações e fornecedores escritos de formas diferentes são padronizados (listas `INSTALACOES` e
`FORNECEDORES` em `importar_ocorrencias.py`) e, quando a instalação é um ativo do sistema, a ocorrência
fica ligada a ele e ao coordenador. Instalações que não são ativos (ex.: LOTE 03 – Nova Era Ceará) podem
ser atribuídas a um coordenador na lista `COORDENADOR_POR_INSTALACAO`. Cada coordenador vê no painel
só as ocorrências das suas obras.

## Cronograma de visitas e Folga / Férias

**Cronograma de visitas** é a agenda do coordenador nos próprios ativos, montada na mesma grade do mês:

- Uma linha por ativo do coordenador. Para programar visitas, clique no primeiro e no último dia na linha do ativo.
  Pode haver visita a mais de um ativo no mesmo dia.
- Só obras **em andamento**: quando um ativo fica com situação "Finalizado" ou "A iniciar" (na tela ou pela Matriz)
  ou é marcado como fora de uso, ele sai na hora do cronograma de todos os perfis. As visitas a ele deixam de aparecer (ficam
  guardadas no banco) e ninguém consegue programar visita nova. Se a obra voltar, as visitas reaparecem.
- A linha **Agenda**, no topo, guarda o que ocupa o dia inteiro: escritório, deslocamento, treinamento, folga,
  férias ou outro. Programar um desses substitui o que havia naqueles dias, inclusive visitas.
- Indicadores do mês: ativos com e sem visita programada, dias com visita, folga/férias e dias sem programação.
  Embaixo, as datas de visita de cada ativo.
- O coordenador vê só as linhas dos próprios ativos e informa só as visitas (onde vai estar). A linha Agenda
  (folga, férias, escritório…) é lançada pela equipe interna.
- A equipe interna escolhe o coordenador ou vê **Todos os coordenadores**: na visão **Semana**, onde cada um vai
  estar em cada dia, com o nome do ativo; na visão **Mês**, uma linha por coordenador. Clique no nome para abrir.

**Folga / Férias** é a programação antecipada das folgas e férias dos **técnicos** de cada coordenador, que ele mesmo
alimenta. É o planejado, separado das movimentações (o realizado): nada aqui altera movimentação, fechamento ou
situação do colaborador. Um técnico tem um único item por dia: programar um período substitui o que havia
naqueles dias.

### Confirmação de saída (folga/férias)

No dia em que uma folga ou férias programada começa, o sistema abre uma pendência **"Confirmar saída"** para o
coordenador, perguntando se o técnico saiu mesmo. O aviso por e-mail sai pelo mesmo ciclo das pendências
(a cada `PENDENCIAS_VERIFICAR_MINUTOS`, com lembrete a cada `EMAIL_LEMBRETE_DIAS` enquanto não for respondida).
Dentro do sistema, o menu Folga / Férias mostra um contador, e a aba traz o quadro "Aguardando confirmação".

- **Saiu** — confirma e a pendência fecha.
- **Não saiu** — já pode informar a nova data (a programação é remarcada; se a nova data for futura, a pergunta
  volta no novo início). Sem a nova data, a pendência vira **"Atualizar folga/férias"** e só fecha quando a
  programação for editada com a data certa ou excluída.

Folga/férias lançada depois de já ter começado (registro do que aconteceu) não gera a pergunta.

**Lançamento automático em Movimentações:** confirmada a saída, a folga/férias é lançada em Movimentações com as
mesmas regras do lançamento manual (ativo em que o técnico estava, situação do colaborador, origem) e passa a
contar no fechamento mensal. Se a mesma folga já tiver sido lançada à mão ou pela planilha de Faturamento
(mesmo colaborador, tipo e início), ela só é ligada, sem duplicar. Depois disso, mudar o fim ou a observação da
programação atualiza a movimentação; remarcar (outro início ou tipo) ou excluir a programação tira a
movimentação que a confirmação lançou. Em mês já fechado nada é lançado nem alterado, e a tela avisa
(só um administrador lança).

## Coordenadores e transferências entre equipes

Cada coordenador entra com login próprio (Usuários e acessos › perfil **Coordenador**, ligado ao
cadastro dele) e lança as movimentações da **própria equipe**. Para levar alguém a uma obra de
**outro coordenador**, o lançamento vira uma **solicitação de transferência**:

1. o coordenador de origem escolhe a obra de destino em Movimentações e envia a solicitação;
2. o coordenador de destino recebe uma pendência (e e-mail) e **aprova** ou **recusa** (com motivo);
3. só na aprovação a movimentação é lançada e a pessoa passa para a equipe de destino; quem pediu
   recebe a resposta por e-mail.

Admin e editor lançam direto e podem aprovar/recusar qualquer pedido. Movimentação vinda de
transferência aprovada só é alterada pelo administrador.

## Pendências e aviso por e-mail

A aba **Pendências** junta o que cada coordenador precisa resolver:

- **Automáticas** (regras em `backend/app/pendencias.py`): ativo em uso fora da Matriz, datas da obra
  inconsistentes, ativo sem cidade de apoio ou sem coordenador, colaborador com cadastro incompleto e
  registro de PRO com documentos em aberto. Fecham sozinhas quando o dado é corrigido. O botão
  **Corrigir** abre o cadastro de origem (ativo, colaborador ou registro de PRO) já preenchido, com o que
  falta em destaque: salvo ali, o dado muda em todo o sistema e a pendência fecha na hora. Se não se
  aplicar, use **Não se aplica? Justificar** (deixa de ser cobrada). A justificativa pode ser corrigida
  depois com **Editar justificativa**, sem reabrir a pendência.
- **Manuais**: lançadas por admin/editor, com responsável e prazo; concluídas à mão.

A cada `PENDENCIAS_VERIFICAR_MINUTOS` o sistema confere as regras e manda **um e-mail por coordenador**
com todas as pendências em aberto dele quando surge alguma nova, e um lembrete a cada
`EMAIL_LEMBRETE_DIAS` enquanto houver pendência. O e-mail sai para o campo **E-mail** do coordenador
(Usuários e acessos › Coordenadores técnicos) e para os logins de perfil coordenador ligados a ele.
Configuração SMTP na stack: `SMTP_HOST` (vazio = desligado), `SMTP_PORTA`, `SMTP_USUARIO`, `SMTP_SENHA`,
`SMTP_REMETENTE`, `SMTP_SEGURANCA` (STARTTLS/SSL/NENHUMA) e `APP_URL` (link no e-mail). Na aba há
"Testar e-mail" (admin) e o histórico dos últimos envios.

## Produção: VPS com Portainer (Docker Swarm + Traefik)

Toda a configuração fica no bloco `environment` da stack — nada no código.

| Endereço | O que responde |
|---|---|
| https://app.gestaoaxia.com.br | Telas do sistema |
| https://api.gestaoaxia.com.br | API — o Traefik acrescenta `/api` (ex.: `/colaboradores` → `/api/colaboradores`) |

As telas descobrem o endereço da API lendo `/config.js`, que o backend gera a partir da variável
`API_URL` da stack. Por isso o mesmo build serve para qualquer domínio.

1. **DNS**: registros tipo A de `app.gestaoaxia.com.br` e `api.gestaoaxia.com.br` para o IP da VPS
   (o Let's Encrypt do Traefik só emite o certificado depois que o DNS responde).
2. **Rede**: a stack usa a rede overlay externa `GestaoAxia`, a mesma do Traefik
   (`--providers.swarm.network=GestaoAxia`).
3. **Imagem**: a cada push na `main` o GitHub Actions roda os testes e publica
   `ghcr.io/fabriciojr28-lang/gestaoaxia:latest`; cada tag `vX.Y.Z` publica também `:vX.Y.Z`.
   Se o pacote for privado, cadastre `ghcr.io` no Portainer (*Registries*) com um token do GitHub
   com permissão `read:packages`.
4. **Stack**: Portainer → *Stacks* → *Add stack* → *Web editor* e cole o conteúdo de
   `stack.portainer.yml` (arquivo local com os valores reais, fora do git; o `docker-compose.yml`
   do repositório é o mesmo modelo com valores de exemplo).
5. **Atualizar**: em *Services* → `gestaoaxia_gestaoaxia` → *Update the service* marcando
   *Re-pull image*. O serviço para antes de subir o novo (`order: stop-first`) porque o SQLite
   não pode ter dois processos gravando.

No Swarm o nome do container muda a cada deploy. Para os comandos abaixo, pegue o nome atual com
`docker ps --filter name=gestaoaxia --format '{{.Names}}'` e use no lugar de `gestaoaxia`.
6. **Dados iniciais** — escolha um:
   - enviar o banco já importado (com o sistema local desligado):
     `docker cp dados/gestaoaxia.db gestaoaxia:/dados/`, depois
     `docker exec -u 0 gestaoaxia chown 1000:1000 /dados/gestaoaxia.db` e reiniciar o container; ou
   - importar lá: `docker cp "PLANILHA.xlsx" gestaoaxia:/dados/` (as três) e
     `docker exec gestaoaxia python -m app.importar --pasta /dados`
     (para reimportar por cima, acrescente `--substituir`; os usuários são mantidos).
7. **Backup**: o banco inteiro é o arquivo `/dados/gestaoaxia.db` do volume `gestaoaxia_dados`.

### Variáveis da stack

| Variável | Para que serve |
|---|---|
| `SECRET_KEY` | Assina os logins. 32+ caracteres aleatórios. Trocar derruba todas as sessões. |
| `TOKEN_EXPIRA_MINUTOS` | Quanto tempo o login dura |
| `DATABASE_PATH` | Caminho do SQLite (dentro do volume `/dados`) |
| `ADMIN_EMAIL` / `ADMIN_SENHA` / `ADMIN_NOME` | Administrador criado no primeiro start, se o e-mail ainda não existir. Mudar depois **não** altera a senha de um admin já criado — use "Trocar senha" na tela. |
| `API_URL` | Endereço público da API que as telas chamam (`https://api.gestaoaxia.com.br`). Vazio = mesmo endereço das telas |
| `CORS_ORIGINS` | Endereço das telas autorizado a chamar a API (`https://app.gestaoaxia.com.br`) |
| `FRONTEND_DIST` | Pasta das telas dentro da imagem (`/app/frontend_dist`) |
| `TZ` | Fuso horário do container |
