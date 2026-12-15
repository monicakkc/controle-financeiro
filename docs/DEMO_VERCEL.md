# Demo pública no Vercel (portfólio)

O sistema roda no Vercel como função Python serverless, com banco **Postgres**
(Neon, gratuito) em vez do MySQL da VM. A VM doméstica continua intocada: sem
`DATABASE_URL`, o Django segue usando MySQL como antes.

## 1. Criar o banco no Neon (grátis, ~2 min)

1. Crie conta em <https://neon.tech> (pode entrar com o GitHub).
2. **New project** → copie a **connection string** (formato
   `postgresql://user:senha@ep-....aws.neon.tech/neondb?sslmode=require`).

## 2. Importar no Vercel

1. Crie conta em <https://vercel.com> (com o GitHub) → **Add New → Project**.
2. Selecione o repositório `monicakkc/controle-financeiro` → **Import**.
   O Vercel lê `vercel.json` e `index.py` da raiz — não precisa configurar
   framework nem comando manualmente.

## 3. Variáveis de ambiente (Settings → Environment Variables)

| Variável | Valor |
|---|---|
| `DJANGO_SECRET_KEY` | uma senha longa aleatória (gere uma e guarde) |
| `DATABASE_URL` | a connection string do Neon |
| `DJANGO_ALLOWED_HOSTS` | `.vercel.app` |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | `https://*.vercel.app` |
| `DJANGO_FORCE_HTTPS` | `true` |
| `DJANGO_SECURE_COOKIES` | `true` |
| `ALLOW_REGISTRATION` | `false` (demo fechada; só o usuário demo) |
| `DEMO_MODE` | `true` (mostra as credenciais na tela de login) |

## 4. Deploy

**Deploy**. O build (`vercel.json`) executa `collectstatic`, `migrate`,
`createcachetable` e `seed_demo`. Ao abrir a URL `*.vercel.app`, a tela de
login mostra a caixa **“Modo demonstração”** com o usuário fictício:

- Usuário: `demo`
- Senha: `Demo#2026Ficticia`

## Observações

- Os dados da demo são 100% fictícios e pertencem só ao usuário `demo`.
  Para recriar do zero: `python manage.py seed_demo --reset` via
  **Vercel → Deployments → ⋯ → Logs** não serve; rode o comando com a
  `DATABASE_URL` na sua máquina ou regenere pelo painel clicando em
  **Redeploy** após um push qualquer (o seed é idempotente e não duplica).
- O contador de tentativas de login usa a tabela `finapp_cache` no Postgres
  (criada no build) — funciona entre execuções serverless.
- Recorrências automáticas são geradas sob demanda no painel/listas; o cron
  mensal da VM não roda no Vercel (não faz diferença para a demonstração).
- Se o build falhar, abra **Build Logs** no Vercel e copie o erro: os pontos
  sensíveis são `DATABASE_URL` (copiada/colada inteira, com `sslmode=require`)
  e `DJANGO_ALLOWED_HOSTS`.
- Para desligar a demo: Vercel → Settings → Deployment Protection ou apenas
  apague o projeto; o banco Neon também pode ser apagado no painel do Neon.
