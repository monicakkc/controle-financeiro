# HTTPS na rede local

O proxy Caddy termina o HTTPS na VM e encaminha as requisições à aplicação pela rede privada dos containers. A porta 8000 não fica publicada; as portas 80 e 443 ficam associadas ao IP atual da VM. A porta 80 só redireciona para HTTPS.

Como o servidor é privado, o Caddy gera uma autoridade certificadora local. O arquivo público exportado pelo `setup-vm.sh` é `app/finapp-local-ca.crt`; cada computador ou celular que acessar o app precisa confiar nele. O arquivo `.crt` não contém a chave privada da CA. A chave fica no volume persistente `caddy_data` da VM e não deve ser copiada para o Drive.

## Windows

1. Copie `finapp-local-ca.crt` para o computador.
2. Abra o arquivo e escolha **Instalar certificado**.
3. Selecione **Usuário atual** ou **Máquina local** e escolha manualmente o repositório **Autoridades de Certificação Raiz Confiáveis**.
4. Feche e reabra o navegador. Em alguns navegadores com repositório próprio, importe a CA também nas configurações do navegador.

Ao trocar o IP da VM, rode novamente `bash /mnt/hgfs/setup-vm.sh`. O Caddy passará a emitir certificado para o IP novo; a raiz local continuará sendo a mesma enquanto o volume `caddy_data` for preservado.

O endereço HTTPS funciona na rede doméstica. Acesso pela internet móvel, fora de casa, ainda exige uma VPN privada; não encaminhe as portas 80 ou 443 no roteador nesta configuração.
