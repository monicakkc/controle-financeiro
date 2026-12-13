# Exportação dos dados financeiros

O menu **Exportar dados** baixa um ZIP com um CSV por cadastro/histórico do aplicativo, além de `manifesto.json` com a quantidade de registros exportados por arquivo e `LEIA-ME.txt` com orientações.

A exportação inclui somente os registros do usuário autenticado. Inclui previsões, itens cancelados, histórico de alterações, regras da memória de importação e lotes CSV importados; não exporta usuários, senhas nem sessões. Os arquivos de CSV usam UTF-8 com BOM para abrir corretamente no Excel e preservam relacionamentos com os campos `*_id`. Campos JSON são serializados como texto. Texto que poderia ser interpretado como fórmula ao abrir em planilha recebe um apóstrofo de segurança.

O arquivo baixado contém dados financeiros e extratos importados. Guarde-o em local privado e proteja-o como os próprios extratos. A exportação é um arquivo de consulta/intercâmbio; ainda não existe importador para restaurar esse ZIP no aplicativo. Para recuperação do banco, use os backups cifrados documentados em `RESTAURACAO_BACKUP.md`.
