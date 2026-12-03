# Programa de Excelência Operacional | 5S

Aplicativo **mobile-first** para auditorias cruzadas da Shopee (RJ4), com cadastro de equipes e prefeitos 5S, checklists por macroárea, fotos, planos de ação, ranking e sincronização opcional com a **planilha oficial**.

> **Status:** versão inicial funcional para implantação piloto. O conteúdo do checklist é a proposta consolidada em 01/12/2026. Critérios, riscos críticos, listas de líderes e regras de premiação ainda exigem validação interna com Liderança/HSE/RH antes do uso oficial.

## Funcionalidades incluídas

- Login exclusivamente pelo Google com sessão de cookie segura e perfis: coordenação (`admin`), auditor, prefeito e liderança.
- Cadastro de equipes por macroárea, setor e turno; associação de prefeito 5S após a indicação oficial.
- Auditorias pelo celular com **10 perguntas por macroárea** (Inbound, Processamento, Outbound), nota 0–4 e status **OK / Não OK** em cada questão.
- **Proibição de autoauditoria**: a macroárea do auditor deve ser diferente da macroárea auditada.
- Perguntas-chave: **Inbound nº 4; Processamento nº 10; Outbound nº 7**. Se a pergunta-chave é `Não OK`, a nota final é **0**, independentemente da soma dos outros critérios.
- Nota bruta /40 e conversão /100: `nota_convertida = soma_notas * 2,5`. Cada auditoria preserva os detalhes e as perguntas utilizadas.
- Para cada resposta `Não OK`, plano de ação obrigatório com desvio, correção, responsável, prazo e classificação do senso. Foto ou observação são exigidas; conclusão de ação exige foto de comprovação.
- Upload de fotos autenticado, compactação de imagens e armazenamento em volume persistente recomendado.
- Resultados: histórico de auditorias, cartões zerados, ações pendentes, reincidências, ranking por mês e evolução.
- Novas auditorias admitem somente `diagnostico` (treinamento, fora do ranking) e `cruzada` (válida no ranking). Registros históricos de tipo `oficial` mantêm sua validade; os de tipo `preparatoria` continuam fora do ranking.
- Integração **opcional** com as abas `Controle de Auditorias`, `Planos de Ação` e `Ranking` do Google Sheets oficial.
- Interface responsiva, instalável como atalho de aplicativo no celular (PWA de interface; **não** possui modo offline para registrar auditorias).

## 1. Subir no GitHub

1. Baixe o arquivo ZIP desta entrega e **extraia** a pasta `programa-5s-railway`.
2. Crie um repositório privado no GitHub, por exemplo `programa-5s-rj4`.
3. No repositório existente `amomferreira-tech/programa_5s_ursula`, substitua os arquivos **dentro da pasta `programa-5s-railway/`**. Mantenha `Dockerfile`, `railway.json`, `app/` e `tests/` nessa pasta; não envie somente o ZIP. Se criar um repositório novo, você poderá colocar esses arquivos na raiz.
4. Faça o commit. No Railway do repositório existente, mantenha **Root Directory = `/programa-5s-railway`**. **Nunca coloque** `.env` com segredos, senhas, JSON da conta de serviço ou dados de funcionários em commits.

## 2. Publicar no Railway

1. Em [Railway](https://railway.com/), crie um **New Project** e conecte seu repositório privado em **Deploy from GitHub Repo**.
2. No mesmo projeto, clique em **+ New → Database → PostgreSQL**.
3. No serviço do APP, abra **Variables** e configure:

| Variável | Valor / como obter |
|---|---|
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}`, referenciando seu serviço PostgreSQL |
| `SESSION_SECRET` | String aleatória forte com no mínimo 32 caracteres |
| `APP_PUBLIC_URL` | URL pública HTTPS do Railway sem barra final |
| `GOOGLE_CLIENT_ID` | OAuth Web Application Client ID no Google Cloud |
| `GOOGLE_CLIENT_SECRET` | Client Secret do mesmo OAuth Client |
| `GOOGLE_ADMIN_EMAILS` | `amom.ferreira@shopee.com,ursula.fragata@shopee.com`. As duas contas recebem acesso admin no primeiro login Google verificado. |
| `GOOGLE_SPREADSHEET_ID` | `1MNQjqSDrCFxvznAVWt2whnlDIUEfUO63oRM1LGpRnwQ` |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | JSON privado da conta de serviço, com acesso Editor à planilha (necessário para sincronizar, pode configurar depois do primeiro login) |
| `GOOGLE_ALLOWED_DOMAIN` | `shopee.com,shopeemobile-external.com` — aceita ambos os domínios corporativos. O valor legado `shopee.com` também aceita ambos nesta versão. |

Não são necessárias as variáveis `BOOTSTRAP_EMAIL`, `BOOTSTRAP_PASSWORD`, `BOOTSTRAP_MACROAREA` nem `COOKIE_SECURE` nesta versão. Os dois administradores fazem login com os e-mails em `GOOGLE_ADMIN_EMAILS`. A coordenação cadastra os demais e-mails e perfis; outras contas Google não são cadastradas automaticamente.

As fotos são gravadas por padrão em `/data/uploads`, sem variável adicional. Monte um volume persistente em `/data` no Railway para não perder as imagens em deploys. O navegador usa cookie `Secure` obrigatório nesta versão, por isso o app deve rodar em HTTPS.

Configure no Google Cloud Console um cliente OAuth do tipo **Aplicativo Web** e a URI de redirecionamento `https://SEU-DOMINIO.up.railway.app/auth/google/callback`. O ID e o segredo OAuth são diferentes da credencial de conta de serviço usada na planilha. A API de login por senha foi removida do aplicativo.


4. No serviço do APP, vá em **Settings → Networking → Generate Domain**. Configure o domínio gerado em `APP_PUBLIC_URL` (sem barra no final).
5. Para **preservar fotos entre deploys**, adicione um **Volume** ao serviço do APP, montado em `/data`. **Não monte sobre `/app`**. O PostgreSQL mantém os dados de auditoria, mas as fotos são arquivos no volume.
6. Faça **Redeploy**, abra a URL e entre pelo botão **Entrar com Google**, usando uma das contas definidas em `GOOGLE_ADMIN_EMAILS`.
7. Em **Administração**, crie as equipes reais, cadastre os usuários e associe os prefeitos às equipes. O app não inventa nomes ou o total de líderes.

> O repositório usa `Dockerfile` e `railway.json`; normalmente o Railway reconhece automaticamente o build. A rota de saúde é `/health`. `DATABASE_URL` é obrigatória quando o aplicativo roda no Railway, evitando usar SQLite temporário sem perceber.

## 3. Regras aplicadas nas auditorias

| Macroárea | Pergunta-chave | Consequência de `Não OK` |
|---|---:|---|
| Inbound (Line Haul / First Mile) | 4 | Cartão recebe nota final 0 |
| Processamento (Esteiras A/B/C / Termoplástica) | 10 | Cartão recebe nota final 0 |
| Outbound (Stage Out / Expedição) | 7 | Cartão recebe nota final 0 |

A escala 0–4 permanece conforme a conversa consolidada:

`0 = não atende · 1 = atende muito pouco · 2 = atende parcialmente · 3 = atende com pequenos desvios · 4 = atende integralmente`.

Novas auditorias podem ser `diagnostico` ou `cruzada`. O ranking considera `cruzada` e preserva a validade de registros históricos `oficial`. Data e semana são calculadas automaticamente no horário de São Paulo.

**Premiação:** o ranking mensal é ordenado pela maior média das notas oficiais; a coluna “Elegível mensal” segue o critério mínimo de 80 para **maior evolução**, não deve ser interpretada como exigência mínima da campeã mensal. A elegibilidade trimestral exige trimestre calendário encerrado, 3 meses com auditorias oficiais e média de médias ≥90, sem crítico pendente. Critérios de desempate, tratamento de auditorias invalidadas e regras finais de reconhecimento ainda devem ser homologados.

## 4. Conectar a planilha Google de outra conta

A planilha **oficial** é:

`https://docs.google.com/spreadsheets/d/1MNQjqSDrCFxvznAVWt2whnlDIUEfUO63oRM1LGpRnwQ/edit`

Este aplicativo **não utiliza** a cópia de planilha gerada em outra conversa.

1. Na conta Google que pode administrar a planilha, crie ou solicite um projeto no [Google Cloud Console](https://console.cloud.google.com/), ative a **Google Sheets API** e crie uma **Service Account** (conta de serviço).
2. Baixe uma chave JSON da conta de serviço (se a política de segurança da empresa autorizar chaves; caso contrário, o modelo de autenticação deve ser adaptado).
3. **Na conta Google que é dona da planilha**, use **Compartilhar** e conceda acesso de **Editor** ao endereço indicado pelo `client_email` do JSON. Algumas empresas bloqueiam compartilhamento externo; nesse caso, solicite liberação ao administrador de TI. Não altere a visibilidade para “qualquer pessoa com o link”.
4. No Railway, cole o conteúdo **inteiro** do JSON numa variável privada `GOOGLE_SERVICE_ACCOUNT_JSON`. Não inclua aspas extras ou publique o JSON em arquivos versionados.
5. Mantenha `GOOGLE_SPREADSHEET_ID` com o ID acima.
6. No APP, acesse **Administração → Reenviar auditorias e ações** para sincronizar os registros ainda pendentes. No **Ranking**, selecione o mês e clique **Enviar ranking à planilha**.

### Mapeamento de escrita

| Aba da planilha oficial | Origem no aplicativo | Comportamento |
|---|---|---|
| **Controle de Auditorias** | Auditoria concluída, notas, pergunta-chave, evidência/link e resumo da primeira ação | Inserção/atualização conforme campos A:P. Nota convertida e nota final são calculadas pelo servidor; os valores gravados substituem fórmulas preexistentes **somente na linha de auditoria registrada**. |
| **Planos de Ação** | Uma linha por não conformidade, campo ID único | Inserção/atualização da mesma linha em cada alteração de status. |
| **Ranking** | Período selecionado, notas e indicadores consolidados | Sincronização manual pelo admin, uma linha por equipe e período. |

Não há autoatualização contínua do ranking no servidor: o painel calcula a classificação ao abrir, e a planilha de ranking atualiza quando a coordenação clicar para sincronizar o mês. Auditorias e ações tentam sincronizar **imediatamente** e ficam marcadas para reenvio em caso de falha.

A integração faz *upsert* (atualiza a linha existente quando identificada) e não cria abas novas. Evite apagar/renomear as três abas ou mudar os cabeçalhos sem atualizar `app/sheets.py`. Para manter o vínculo de auditorias após falhas parciais, configure `APP_PUBLIC_URL` antes de iniciar a sincronização. Como a planilha de controle não tem um ID exclusivo de auditoria, o link de evidência contém `?audit=ID`.

**Atenção sobre evidências:** o link no Sheets abre a auditoria no APP e exige login para visualizar as fotos; ele não torna as imagens públicas.

## 5. Desenvolvimento local

Requisitos: Python 3.12 ou superior.

```bash
python -m venv .venv
source .venv/bin/activate         # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Crie `.env` com base em `.env.example` e carregue as variáveis no seu terminal. Para desenvolvimento sem PostgreSQL, defina `DATABASE_URL=sqlite:///./5s-dev.db`. Como cookies são Secure, use HTTPS local para testar login ou testes automatizados com cliente HTTPS.

```bash
export SESSION_SECRET='uma-chave-local-de-teste-com-mais-de-32-caracteres'
export GOOGLE_ADMIN_EMAILS='amom.ferreira@shopee.com,ursula.fragata@shopee.com'
export GOOGLE_CLIENT_ID='id-do-cliente-google'
export GOOGLE_CLIENT_SECRET='segredo-do-cliente-google'
export APP_PUBLIC_URL='https://localhost:8000'
uvicorn app.main:app --reload
```

Acesse por HTTPS (em produção o Railway já disponibiliza HTTPS). As tabelas são criadas no início com SQLAlchemy. O código inicial ainda **não possui migrações Alembic**; futuras mudanças de esquema devem ter migrações antes do uso contínuo em produção.

Rodar os testes automatizados:

```bash
python -m pytest -q
```

## 6. Cuidados antes de ativar o ciclo oficial

- Validar formalmente as 30 perguntas e 3 perguntas-chave com Liderança e HSE, principalmente itens de segurança e padrões operacionais de Outbound.
- Confirmar relação atual de lideranças (material consolidado menciona 30; apresentação anterior cita 27); criar no APP apenas as equipes/turnos reais.
- Confirmar se T5 faz parte das equipes deste programa e manter **T4 fora do escopo**, conforme definições consolidadas.
- Definir datas de início, distribuição de auditores e escala cruzada. **Nenhum auditor pode auditar sua macroárea.**
- Fazer uma auditoria piloto para verificar pergunta-chave, pontuação /40 → /100, criação/fechamento de ação e escrita correta no Google Sheets.
- Homologar política de backup de banco, volume das fotos e acesso aos dados internos; usar repositório privado e autorizar a conta de serviço segundo políticas de TI.
- Evoluções futuras recomendadas: migrations, trilha de auditoria de ações e alterações, recuperação de acesso administrativo, agendamento automático do rodízio e sincronização do ranking por job agendado.

### Estrutura

```text
programa-5s-railway/
├── app/
│   ├── main.py          API FastAPI, autenticação e fluxos
│   ├── models.py        PostgreSQL / SQLAlchemy
│   ├── checklists.py    30 perguntas e perguntas-chave
│   ├── ranking.py       classificação e elegibilidade
│   ├── sheets.py        integração com planilha oficial
│   ├── security.py      utilitário legado não usado pelo login OAuth
│   └── static/          interface responsiva e ícones
├── tests/test_app.py    testes das regras críticas
├── Dockerfile
├── railway.json
├── requirements.txt
├── .env.example
└── README.md
```

## 7. Login com Google (único método nesta versão)

O aplicativo admite **apenas Google OAuth 2.0 / OpenID Connect**, sem login por e-mail/senha.
O login Sea fica para uma etapa futura.

1. Gere o domínio Railway em **Settings → Networking → Generate Domain**; salve-o como `APP_PUBLIC_URL` com `https://` e sem barra final.
2. Em [Google Cloud Console](https://console.cloud.google.com/apis/credentials), selecione um projeto e configure a **Tela de consentimento OAuth**. Escolha público interno somente se sua organização Google Workspace permitir; em modo de testes, cadastre os usuários de teste.
3. Crie um **ID de cliente OAuth → Aplicativo da Web**. Em **URIs de redirecionamento autorizados**, registre exatamente `https://SEU-DOMINIO.up.railway.app/auth/google/callback`. Em **Origens JavaScript autorizadas**, se necessário, use `https://SEU-DOMINIO.up.railway.app` (sem caminho).
4. No Railway, crie `GOOGLE_CLIENT_ID` com o ID do cliente, `GOOGLE_CLIENT_SECRET` com o segredo e, opcionalmente, `GOOGLE_ALLOWED_DOMAIN` para restringir o domínio do e-mail. Reinicie o serviço.
5. Para usuários não-administradores, a coordenação deve **cadastrar previamente** cada pessoa no aplicativo, com o **mesmo e-mail usado no Google**, perfil e macroárea. O Google **não cria usuários automaticamente** e não concede papel admin por conta própria. Os dois administradores configurados em `GOOGLE_ADMIN_EMAILS` são criados automaticamente após a primeira autenticação Google validada.
6. Verifique `GET /api/auth/providers`: `google: true` indica que ID, segredo e URL HTTPS estão definidos. Clique **Entrar com Google** na tela de login e teste com usuário já cadastrado.

**Atenção:** `GOOGLE_CLIENT_ID` e `GOOGLE_CLIENT_SECRET` são distintos de `GOOGLE_SERVICE_ACCOUNT_JSON`, que serve somente para escrever na planilha. Nunca publique segredos no GitHub. Não habilite a publicação de credenciais OAuth fora do ambiente privado do Railway.

### Atualização: Google-only (sem senha)
O login local por senha foi removido; `GOOGLE_ADMIN_EMAILS` declara os dois administradores verificados. O cadastro de usuários na Administração exige somente nome, e-mail, papel e macroárea. Os domínios corporativos autorizados são `@shopee.com` e `@shopeemobile-external.com`. Novos usuários devem completar o cadastro e aguardar aprovação da coordenação. O login Sea será considerado numa etapa futura.
