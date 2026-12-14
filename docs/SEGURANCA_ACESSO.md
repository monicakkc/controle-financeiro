# Segurança de acesso — admin, senha e limite de login

Atualizado em 2026-12-14 (Fase 2).

## 1. Admin do Django

O admin fica **desativado por padrão**. Com `ENABLE_ADMIN=false`, a rota
`/admin/` responde **404** e não existe caminho de edição fora das telas do
sistema.

Quando habilitado:

- somente superusuário ativo entra (`admin.site.has_permission`);
- todos os modelos do app `dashboard` ficam **somente leitura**
  (`ReadOnlyModelAdmin`): sem adicionar, alterar ou excluir;
- o admin serve para consulta e auditoria, não para corrigir dados financeiros.

Para habilitar temporariamente:

```bash
cd /opt/finapp
grep -q '^ENABLE_ADMIN=' .env || echo 'ENABLE_ADMIN=false' >> .env
sed -i 's/^ENABLE_ADMIN=.*/ENABLE_ADMIN=true/' .env
docker compose up -d web
```

Confira e depois volte para `false`:

```bash
curl -kI https://192.168.1.250/admin/ | head -n 1
sed -i 's/^ENABLE_ADMIN=.*/ENABLE_ADMIN=false/' .env
docker compose up -d web
```

Se precisar criar um superusuário:

```bash
cd /opt/finapp
docker compose exec web python manage.py createsuperuser
```

## 2. Troca de senha sem admin

A tela `/senha/` fica disponível para qualquer usuário autenticado, com link
**Alterar senha** na barra lateral.

- exige a senha atual;
- valida a nova senha com os validadores do Django;
- ao concluir, encerra as **outras sessões** e mantém a sessão atual válida;
- não depende do admin estar habilitado.

## 3. Limite de tentativas de login

O `LoginRateLimitMiddleware` cobre:

- `/entrar/`;
- `/admin/login/` (quando o admin estiver habilitado).

Limites padrão:

| Configuração | Padrão | Efeito |
|---|---:|---|
| `LOGIN_RATE_LIMIT_MAX_ATTEMPTS` | 5 | tentativas por IP + usuário na janela |
| `LOGIN_RATE_LIMIT_IP_MAX_ATTEMPTS` | 20 | tentativas por IP na janela, mesmo trocando o usuário |
| `LOGIN_RATE_LIMIT_WINDOW_SECONDS` | 300 | duração da janela (5 minutos) |

O contador fica na tabela `finapp_cache` (DatabaseCache), compartilhada pelos
dois workers do gunicorn. O container web executa
`python manage.py createcachetable` antes das migrações.

Resposta ao exceder o limite:

```text
HTTP 429
Retry-After: 300
```

Para liberar um acesso bloqueado antes da janela terminar:

```bash
cd /opt/finapp
docker compose exec web python manage.py shell -c \
  "from django.core.cache import cache; cache.clear(); print('cache limpo')"
```

O `cache.clear()` limpa apenas o cache (tentativas de login e afins); não toca
nos dados financeiros.

## 4. IP confiável atrás do Caddy

O Django lê o IP do cabeçalho `X-Forwarded-For`, usando a última entrada
confiável (`TRUSTED_PROXY_COUNT=1` por padrão).

O `Caddyfile` **sobrescreve** o cabeçalho com o IP real da conexão:

```caddyfile
reverse_proxy web:8000 {
    header_up X-Forwarded-For {http.request.remote.host}
}
```

Assim, um `X-Forwarded-For` forjado pelo cliente não altera o contador. O
container `web` não publica porta; o único caminho é pelo Caddy.

## 5. Logs

As tentativas são registradas no logger `finapp.security`, sem senha:

```bash
cd /opt/finapp
docker compose logs web --since=1h | grep 'finapp.security'
```

Eventos:

- `login falhou`;
- `login bloqueado`;
- `login aceito`.

## 6. Validação rápida na VM

```bash
cd /opt/finapp

# admin desativado
curl -kI https://192.168.1.250/admin/ | head -n 1
# esperado: HTTP/2 404

# troca de senha protegida por login
curl -kI https://192.168.1.250/senha/ | grep -iE '^HTTP|^location'
# esperado: 302 para /entrar/

# cache compartilhado existe
docker compose exec -T db sh -ec \
  'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot "$MYSQL_DATABASE" --batch --skip-column-names -e "SHOW TABLES LIKE \"finapp_cache\";"'

# suíte completa
PW=$(grep -m1 '^MYSQL_ROOT_PASSWORD=' .env | cut -d= -f2-)
docker compose run --rm --no-deps \
  -e MYSQL_USER=root -e MYSQL_PASSWORD="$PW" \
  web python manage.py test dashboard --verbosity=1
```

## 7. Critérios de aceite da Fase 2

- `/admin/` retorna 404 com `ENABLE_ADMIN=false`.
- Com o admin habilitado, somente superusuário entra e nenhum modelo financeiro
  pode ser adicionado, alterado ou excluído.
- A 6ª tentativa no mesmo IP + usuário recebe 429, inclusive com dois workers.
- A rotação de nomes de usuário no mesmo IP também é limitada.
- `/admin/login/` é limitado quando o admin está habilitado.
- A troca de senha funciona sem admin e encerra as outras sessões.
- Tentativas ficam registradas em log, sem senha.

## 8. Validação executada em 2026-12-14

| Verificação | Resultado |
|---|---|
| `/admin/` com `ENABLE_ADMIN=false` | `HTTP/2 404` |
| `/senha/` sem sessão | `302` para `/entrar/?next=/senha/` |
| `/entrar/` | `HTTP/2 200` com HSTS |
| Tabela `finapp_cache` | presente no banco `financas` |
| Suíte completa | 42 testes, todos `OK` |
| 6 tentativas erradas no mesmo IP/usuário | `200` nas 5 primeiras e `429` na 6ª |
| Log | `finapp.security` registrou falha, bloqueio e sucesso |

O teste manual foi feito com o container web rodando com dois workers e o
contador no MySQL. Depois do teste, o cache foi limpo com `cache.clear()`.

## 9. Cadastro de usuário e recuperação de senha (2026-12-14)

- A tela de login (`/entrar/`) tem links **Criar conta** (`/registrar/`) e
  **Esqueci minha senha** (`/senha/recuperar/`).
- O cadastro pede apenas nome de usuário, email de recuperação e senha
  (com confirmação e validadores de força do Django). O email é único por
  conta (comparação sem diferenciar maiúsculas) e o cadastro já entra
  logado na Visão do mês. Cada usuário vê somente os próprios dados,
  como já acontecia com as contas existentes.
- Dentro do sistema, **Meu cadastro** (`/minha-conta/`) permite alterar
  nome, sobrenome e o email de recuperação; o nome de usuário não é
  editável. A troca de senha continua em `/senha/`.
- A recuperação segue o fluxo padrão do Django (link pessoal, temporário
  e de uso único, sem revelar se o email existe).
- **Envio do email:** sem um provedor SMTP configurado, o padrão é o
  backend de console (`EMAIL_BACKEND` não definido): a mensagem com o
  link vai para o log do container, acessível com
  `docker compose logs web` (procurar por `/senha/recuperar/`). É uma
  simulação adequada ao ambiente local; o link sai no log somente para
  quem tem acesso à VM. Para envio real, defina no `.env`:
  `EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend`,
  `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`,
  `EMAIL_USE_TLS=true` e `DEFAULT_FROM_EMAIL` (ver `.env.example`).
- Atenção: com o cadastro público, qualquer dispositivo com acesso à rede
  local pode criar uma conta (isolada, sem acesso aos seus dados). Esse é
  o comportamento desejado no uso doméstico atual; se o sistema for
  exposto além da LAN, reavalie convites/fechamento do cadastro.
