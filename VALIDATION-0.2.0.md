# Validação LX-Rescue 0.2.0

Data: 2026-12-02 (America/Sao_Paulo)
Status: **parcial; implantação PXE ativa; fluxo físico passou em RAM nativa, teste de 256 MiB não passou**

## Construção e artefatos

- Imagem x86_64 montada com componentes Alpine pré-compilados e verificados; nenhum kernel, toolchain ou componente foi recompilado.
- Kernel Alpine `6.18.60-0-lts`; SHA-256 `4b7fd8c62d98e10fec5cad572a2e5e4446ab8c83db06015521824556514581fc` (14.607.360 bytes).
- Initramfs público base: SHA-256 `79c73eccec95fd21d6c2338e7dd98ebef7da5bf758d2b21c93fce822208ccf8a` (32.083.166 bytes).
- Kernel + initramfs comprimidos: 46.690.526 bytes (aprox. 44,5 MiB), abaixo da meta de 64 MiB.
- Initramfs personalizado servido pelo PXE: 32.084.111 bytes. Esta cópia contém credencial e CA específicas da implantação, portanto não é publicada nem listada entre os checksums públicos.
- Mantidos 242 módulos Ethernet, 28 módulos de barramento, dois transportes de rede virtual, 305 módulos na árvore final e 101 arquivos de firmware, alinhados ao kernel Alpine usado.
- Imagem pública contém apk-tools `3.0.9-r0`, `/lib/apk/db/installed`, chaves oficiais `alpine-keys 2.6-r0` e repositórios Alpine v3.24 `main` e `community`. O banco parte do estado-base; índices e pacotes adicionados ficam somente na RAM.

## Release publicada

- Commit da release 0.2.0: `3ba0a4ad2f4c15830f2a1324552a311d1b63e733`.
- GitHub: [LX-Rescue v0.2.0](https://github.com/themrsbusta/LX-Rescue/releases/tag/v0.2.0).
- Pacote x86_64: 51.641.587 bytes; SHA-256 `1c29031572e0b9a0d0ca33b7a2864f4cea46f21ffef15a89f4fed445f02e4644`.
- Fontes GPL: 181.106.541 bytes; SHA-256 `4a89299316b6930439386f9bfc50d8eb0cdbfba26f447138267bc72e88f91589`.

## Testes executados

| Verificação | Resultado |
|---|---|
| Verificação de assinatura Alpine e checksums dos componentes pré-compilados | PASS |
| Presença do APK, banco, chaves oficiais e URLs dos repositórios na imagem base | PASS |
| `apk update` em chroot descartável da imagem montada | PASS; 28.682 pacotes distintos listados |
| `apk add lscpu`, confirmação do pacote e execução de `lscpu` | PASS em chroot descartável; `lscpu` identificou x86_64 e 4 CPUs do host de compilação |
| Imagem base limpa após o teste de instalação descartável | PASS; `lscpu` não está na imagem-base e a cópia temporária foi removida |
| Dropbear no initramfs servido, login de senha root, comando remoto e upload/leitura SCP via SFTP | PASS em chroot local, limitado a `127.0.0.1`; não é teste de boot físico |
| Callback HTTPS de descoberta roteada com IP do cliente diferente do peer | PASS em serviço temporário local; registrou ambos os endereços e marcou MAC de enlace/chave SSH como não verificados |
| Ativação dos três serviços LX-Rescue e HTTP 200 para boot script, kernel e initramfs de 0.2.0 | PASS |
| Caminhos PXE antigos encadeiam para o boot script ativo 0.2.0; imagens antigas permanecem | PASS |
| Boot PXE BIOS no computador físico `00:e0:4c:69:30:82`, kernel 6.18.60-0-lts e Alpine 3.24.4 | PASS; DHCP atribuiu `192.168.0.5` nesta execução |
| Detecção automática da Ethernet física e carregamento de `r8169` | PASS; `eth0` ficou operacional |
| Callback HTTPS de descoberta após boot físico | PASS; servidor recebeu o callback do cliente em `192.168.0.5` |
| SSH administrativo root por senha, comandos remotos e `apk update` físico | PASS; 28.682 pacotes disponíveis |
| `apk add --no-progress lscpu`, confirmação do pacote e execução física | PASS; identificou x86_64, Intel Core i5-2400 e quatro CPUs |
| Envio de arquivo por SCP usando subsistema SFTP e execução remota do arquivo | PASS; teste de fluxo SSH também passou. SCP legado forçado com `scp -O` não está disponível no servidor |
| Reboot físico após instalar pacote e criar arquivos em `/tmp`; retorno automático via PXE e SSH | PASS; `lscpu`, sentinela e arquivo temporário não existiam após o reboot |
| Ausência de montagem automática de armazenamento local | PASS; nenhum dispositivo de bloco ou filesystem local foi montado |
| Boot físico com `mem=256M` | **FAIL / causa não determinada**; o servidor entregou kernel e initramfs, mas não recebeu callback nem SSH após esse boot |
| Alteração/reinício do DHCP upstream ou dos serviços de câmeras | Não realizado |

## Limitações da validação física

Nenhuma máquina virtual foi usada. O boot normal, DHCP, driver Ethernet, callback, SSH, instalação de pacote, transferência de arquivos e reboot limpo foram observados no PC físico com `MemTotal` de 16.266.804 kB. O teste limitado a 256 MiB não completou: apesar da entrega do kernel e initramfs, não houve retorno de rede. O servidor voltou aos scripts PXE normais; a causa não foi confirmada sem console local. Portanto a execução com 256 MiB continua sem validação.

No teste SSH, a verificação da chave do host foi desativada no cliente conforme instrução do operador. O fingerprint reportado pelo callback não foi tratado como identidade verificada nem usado para autorizar o acesso.

A versão 0.2.0 está ativa no servidor PXE. Os endpoints verificados são `http://<PXE_SERVER>:8088/lx-rescue/0.2.0/boot.ipxe`, `.../bzImage` e `.../initramfs.cpio.gz`. A validação física deve usar o IP concedido pelo DHCP ao cliente; o endereço do gateway/offboard não é o IP do cliente LX-Rescue.
