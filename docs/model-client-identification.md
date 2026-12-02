# Instruções do modelo: identificar clientes LX-Rescue

Use este procedimento sempre que um computador iniciar pelo PXE e o modelo precisar saber com qual máquina está trabalhando. O endereço do servidor PXE, do gateway ou de um cliente observado anteriormente não identifica necessariamente a máquina atual.

## Procedimento obrigatório

1. **Detecte o cliente que acabou de iniciar.** Consulte o callback de descoberta ou os registros DHCP/PXE do servidor. Associe o evento ao MAC e ao horário do boot; não selecione um cliente apenas pelo IP antigo.
2. **Registre o endereço atual.** Anote no contexto da tarefa o IP DHCP atual, o MAC completo e o hostname reportado. O IP pode mudar depois de um reboot, então atualize-o pela descoberta antes de cada nova conexão.
3. **Acesse por SSH.** Conecte como `root` ao IP atual usando a credencial da implantação. Não exponha a senha em mensagens, histórico ou registros. A descoberta é informativa e não autoriza nem bloqueia uma sessão SSH.
4. **Leia o modelo do CPU e o MAC da interface PXE.** Use `lscpu` se já estiver disponível; caso contrário, leia `model name` em `/proc/cpuinfo`. Leia o MAC em `/sys/class/net/<interface>/address` para a interface que recebeu o DHCP. Confirme que ele corresponde ao MAC observado na descoberta.
5. **Monte o rótulo** como `<cpu-normalizado>-<mac-inicial>`:
   - CPU: converter para minúsculas e remover espaços e caracteres que não sejam letras ou números ASCII.
   - MAC: converter para minúsculas, remover `:` e `-`, e usar os quatro primeiros dígitos hexadecimais restantes.
6. **Associe o rótulo à máquina.** Registre juntos o rótulo, o nome original do CPU, o MAC completo, o IP atual e o hostname. Use o rótulo nas mensagens seguintes para deixar claro a qual PC elas se referem.

### Exemplo

- CPU: `Ryzen 5700G` → `ryzen5700g`
- MAC: `fe:80:12:34:56:78` → `fe80`
- Rótulo: **`ryzen5700g-fe80`**

O rótulo é uma forma curta de referência, não uma chave única garantida: CPUs iguais podem compartilhar o mesmo prefixo MAC. Se houver rótulos duplicados, mantenha-os sem alteração e desambigue a referência com o MAC completo. Não substitua o IP atual pelo rótulo ao abrir SSH; a conexão sempre usa o endereço DHCP mais recente.

Se o callback ainda não chegou, confira os registros PXE/DHCP e tente SSH no IP DHCP observado; uma falha de callback não impede o SSH. Se não for possível confirmar qual cliente iniciou, não atribua um rótulo por suposição.
