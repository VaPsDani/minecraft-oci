# Configuración de OCI

Todos los recursos viven en un compartimento propio (aquí `Minecraft`). Los nombres son los usados en el proyecto y se pueden cambiar.

## Recursos

| Recurso | Uso |
|---|---|
| 2 VMs E5.Flex | Paper (12 GB) y NeoForge (4 OCPU y 24 GB), cada una con Docker |
| VCN con subred pública | Entrada TCP 25565 (juego) y 22 (SSH). RCON (25575) no se expone |
| Grupo dinámico `dg-minecraft-vm` | Agrupa las dos VMs para darles permisos sin claves |
| OCI Streaming | Stream de eventos del juego |
| Service Connector Hub | Lleva los mensajes del stream a la Function `consumer-eventos` |
| Autonomous Database 26ai (Always Free) | Tabla de eventos y tabla de vectores del RAG |
| Object Storage | Bucket `minecraft-backups`, con prefijos `backups/` (Paper) y `backups-mods/` (mods) |
| Functions | `control-ack-go`, `control-worker`, `consumer-eventos`, `stats-page` |
| API Gateway | Punto de entrada para Discord y para la página de estadísticas |
| Generative AI | Modelo de embeddings `cohere.embed-v4.0` |
| Budgets | Alertas de gasto real y proyectado |

## Grupo dinámico

```
Any {instance.id = '<OCID VM Paper>', instance.id = '<OCID VM Mods>'}
```

## Policies (ejemplos, ajustar a los nombres propios)

```
Allow dynamic-group dg-minecraft-vm to use instance-family in compartment Minecraft
Allow dynamic-group dg-minecraft-vm to use stream-push in compartment Minecraft
Allow dynamic-group dg-minecraft-vm to manage objects in compartment Minecraft where target.bucket.name = 'minecraft-backups'
Allow dynamic-group dg-minecraft-vm to use generative-ai-family in compartment Minecraft
Allow dynamic-group <grupo-de-functions> to use instance-family in compartment Minecraft
Allow any-user to use fn-function in compartment Minecraft where ALL {request.principal.type = 'ApiGateway'}
Allow any-user to use fn-invocation in compartment Minecraft where ALL {request.principal.type = 'serviceconnector'}
```

## Configuración de las Functions

Se guardan con `fn config function <aplicacion> <funcion> <VARIABLE> <valor>` y nunca en el código.

| Function | Variables |
|---|---|
| `control-ack-go` | `DISCORD_PUBLIC_KEY`, `WORKER_URL`, `STATS_WORKER_URL`, `INTERNAL_SHARED_SECRET` |
| `control-worker` | `INSTANCE_OCID`, `INSTANCE_OCID_MODS`, `DISCORD_APP_ID`, `INTERNAL_SHARED_SECRET` |
| `consumer-eventos` | `DB_USER`, `DB_PASSWORD`, `DB_DSN`, `WALLET_PASSWORD`, `DISCORD_BOT_TOKEN`, `NOTIFY_CHANNEL_ID` |
| `stats-page` | `DB_USER`, `DB_PASSWORD`, `DB_DSN`, `WALLET_PASSWORD` |

`consumer-eventos` y `stats-page` esperan el wallet de la base de datos en una carpeta `wallet/` junto a `func.py` al momento de desplegar. Esa carpeta está excluida del repositorio.

## Base de datos

Tabla de eventos (columnas principales):

```sql
-- minecraft_events: event_type, player_name, raw_message, metadata_json, server_name
ALTER TABLE minecraft_events ADD (server_name VARCHAR2(20) DEFAULT 'paper' NOT NULL);
```

Usuario propio para el bot, con los permisos mínimos:

```sql
CREATE USER mc_rag IDENTIFIED BY "<clave>";
GRANT CREATE SESSION, CREATE TABLE, CREATE SEQUENCE TO mc_rag;
ALTER USER mc_rag QUOTA 1G ON DATA;
```

`CREATE SEQUENCE` es necesario porque la tabla `mod_docs` usa una columna `GENERATED ALWAYS AS IDENTITY`, que crea una secuencia interna.

## Comandos de Discord

Se registran una vez con la API de Discord, usando el token del bot solo en ese momento:

```bash
curl -X POST "https://discord.com/api/v10/applications/$APP_ID/commands" \
  -H "Authorization: Bot $TOKEN" -H "Content-Type: application/json" \
  -d '{"name":"prender-mods","description":"Enciende el servidor con mods","type":1}'
```

`control-ack-go` reenvía el nombre del comando y `control-worker` elige la VM según el sufijo `-mods`.

## Evitar que Discord falle por arranque en fr�o

Discord exige respuesta en 3 segundos. Si la Function control-ack-go lleva minutos sin usarse, su arranque en fr�o supera ese l�mite. Se resuelve con un Health Check de OCI (HTTP GET cada minuto a la ruta /discord/interactions del API Gateway), que obliga a permitir GET en esa ruta. Adem�s, el aviso al worker se env�a antes de responder, porque OCI congela el contenedor al terminar la respuesta y un env�o en segundo plano puede perderse.
