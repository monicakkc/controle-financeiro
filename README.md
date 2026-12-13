# Aplicativo de Organização Financeira

Versão funcional inicial: autenticação por sessão, painel responsivo com saldo atual e projeção explicável de caixa, contas, categorias, orçamento pontual e recorrente, movimentações com edição/cancelamento e histórico, lançamento assistido por texto e voz local com prévia em **Lançar por IA**, cartões de crédito e pré-pagos, compras à vista ou parceladas, faturas, pagamentos integrais, recargas, consumo pré-pago, importação assistida de CSV bancário, objetivos com caixinha e transferências, relatórios mensais por categoria, cadastro manual de dívidas e exportação autenticada de todos os registros do usuário em ZIP/CSV. Compras parceladas realizadas aparecem também como dívidas derivadas do saldo das parcelas ainda não pagas; não é criada outra despesa ou pagamento, e pagar a fatura reduz o saldo derivado. Compras futuras permanecem previsões até serem realizadas. O pagamento de uma dívida manual gera uma única despesa vinculada. Os saldos, condições e pagamentos das dívidas manuais são informados pela usuária; estimativas opcionais usam os dados inseridos e não são atualizadas nem verificadas com credores. O esquema mantém os registros vinculados ao usuário conectado. Não há lançamentos demonstrativos nem dados pessoais carregados. As regras atuais de saldo e painel são provisórias e estão documentadas em `docs/REGRAS_SALDOS_E_PAINEL.md`; orçamento está descrito em `docs/REGRAS_ORCAMENTO_MENSAL.md`; cartões em `docs/REGRAS_CARTOES.md`. Nenhum desses documentos afirma paridade célula a célula com a planilha. A validação funcional por etapa e as pendências de conferência estão em `docs/PLANO_DE_IMPLEMENTACAO.md`.

## Arquitetura inicial

- Django 5.2 LTS para interface e autenticação.
- MySQL 8.4 no mesmo ambiente isolado da aplicação.
- Docker Compose spec para separar aplicação e banco dentro da VM Ubuntu Server LTS no VMware; com Podman, é necessário ter um provedor Compose instalado.
- O banco e o serviço web não publicam portas diretamente. O proxy Caddy publica HTTP/HTTPS apenas no IP atual da VM; HTTP redireciona para HTTPS e o Django usa cookies seguros.
- O núcleo de contas, categorias e movimentações já está representado no esquema inicial; datas de competência, vencimento e liquidação permanecem separadas.

Django mantém suporte oficial ao MySQL. A série 5.2 é LTS e recebe suporte estendido até abril de 2028. [Bancos suportados](https://docs.djangoproject.com/en/5.2/topics/install/) · [Ciclo de suporte](https://www.djangoproject.com/download/)

## Execução na VM Ubuntu

1. Continue editando o código neste workspace do Windows. Quando formos executar, copie a pasta `app` para o disco local da VM Ubuntu pelo recurso de pastas compartilhadas do VMware.
2. Confirme que `docker ps` consegue falar com o Podman e que `docker compose version` responde; o comando `docker` é fornecido por `podman-docker` e Compose usa um provedor externo. [Documentação do Podman Compose](https://docs.podman.io/en/latest/markdown/podman-compose.1.html)
3. Publique a versão atual a partir da pasta compartilhada com `bash /mnt/hgfs/setup-vm.sh`. Na primeira execução, o script cria o `.env` privado com senhas aleatórias; o arquivo fica em `/opt/finapp` dentro da VM, fora do Drive.
4. Crie o primeiro usuário de acesso com `cd /opt/finapp && docker compose exec web python manage.py createsuperuser`.
5. Abra `https://<IP exibido pelo script>/entrar/`. Na primeira implantação, o script exporta a CA pública para `app/finapp-local-ca.crt`; instale esse certificado como raiz confiável em cada dispositivo. Consulte `docs/HTTPS_ACESSO_LOCAL.md`.

O volume MySQL, o `.env` e a chave privada da autoridade certificadora local permanecem nos volumes/disco Linux da VM. O backup criptografado do banco é separado dos arquivos ativos. O HTTPS atual é destinado à rede local; acesso de fora de casa exige VPN. Não encaminhe portas no roteador.

## Estado da descoberta

Uma primeira leitura estrutural da exportação `.xlsx` foi registrada em `docs/MAPEAMENTO_PLANILHA.md`. Ela mostra a distribuição e os tipos de fórmulas, sem armazenar valores pessoais. A revisão semântica e os casos de conciliação continuam antes de implementar as regras de saldo, orçamento, cartões, dívidas e metas.

## Publicar alterações na VM

O código fica na pasta compartilhada. Para copiar as alterações ao disco local da VM e reconstruir os containers, execute como `root` na VM:

```bash
bash /mnt/hgfs/setup-vm.sh
```

O script preserva o `.env` e o volume MySQL. O arquivo `.env` e o banco permanecem no disco da VM, fora do Drive.
