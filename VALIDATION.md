# Validação LX-Rescue 0.2.0

Data: 2026-12-02 (America/Sao_Paulo)
Status: **parcial; implantação PXE ativa, aceitação física pendente**

## Construção e artefatos

- Imagem x86_64 montada com componentes Alpine pré-compilados e verificados; nenhum kernel, toolchain ou componente foi recompilado.
- Kernel Alpine `6.18.60-0-lts`; SHA-256 `4b7fd8c62d98e10fec5cad572a2e5e4446ab8c83db06015521824556514581fc` (14.607.360 bytes).
- Initramfs público base: SHA-256 `79c73eccec95fd21d6c2338e7dd98ebef7da5bf758d2b21c93fce822208ccf8a` (32.083.166 bytes).
- Kernel + initramfs comprimidos: 46.690.526 bytes (aprox. 44,5 MiB), abaixo da meta de 64 MiB.
- Initramfs personalizado servido pelo PXE: 32.084.111 bytes. Esta cópia contém credencial e CA específicas da implantação, portanto não é publicada nem listada entre os checksums públicos.
- Mantidos 242 módulos Ethernet, 28 módulos de barramento, dois transportes de rede virtual, 305 módulos na árvore final e 101 arquivos de firmware, alinhados ao kernel Alpine usado.
- Imagem pública contém apk-tools `3.0.9-r0`, `/lib/apk/db/installed`, chaves oficiais `alpine-keys 2.6-r0` e repositórios Alpine v3.24 `main` e `community`. O banco parte do estado-base; índices e pacotes adicionados ficam somente na RAM.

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
| Alteração/reinício do DHCP upstream ou dos serviços de câmeras | Não realizado |

## Aceitação física ainda pendente

Nenhuma máquina virtual foi usada. O PXE e a pilha SSH foram testados localmente contra a imagem, mas a aceitação fim-a-fim depende de iniciar o PC físico pela rede. Ainda não foram observados nesse PC: boot automático via PXE, detecção da NIC, lease DHCP, callback de descoberta, login SSH pela LAN, uso com exatamente 256 MiB, ausência de armazenamento local e reboot PXE com `/tmp` e pacotes adicionados limpos. A limpeza foi verificada somente na imagem-base após o teste descartável; não se declara um reboot real como PASS.

A versão 0.2.0 está ativa no servidor PXE. Os endpoints verificados são `http://<PXE_SERVER>:8088/lx-rescue/0.2.0/boot.ipxe`, `.../bzImage` e `.../initramfs.cpio.gz`. A validação física deve usar o IP concedido pelo DHCP ao cliente; o endereço do gateway/offboard não é o IP do cliente LX-Rescue.
