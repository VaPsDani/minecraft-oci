# Minecraft en OCI: dos servidores bajo demanda, eventos en tiempo real y un bot con RAG

Plataforma personal para alojar servidores de Minecraft en **Oracle Cloud Infrastructure** pagando solo cuando alguien juega. Se encienden desde Discord, se apagan solos cuando quedan vacíos, publican lo que pasa en el juego a un pipeline de eventos y el servidor con mods tiene un asistente en el chat (**Tincopa**) que responde preguntas sobre los mods usando **RAG**.

- **Servidor vanilla:** Paper 26.2.
- **Servidor con mods:** NeoForge 1.21.1 con 13 mods de contenido (Tinkers' Construct, L_Ender's Cataclysm, Mowzie's Mobs, Relics, Artifacts y otros).
- **Usuarios:** un grupo de unas 15 personas.

## Arquitectura

```mermaid
flowchart LR
    subgraph Discord
        U["/prender, /apagar<br/>/prender-mods, /apagar-mods"]
        N[Canal de avisos]
    end

    subgraph OCI["Oracle Cloud Infrastructure"]
        GW[API Gateway]
        ACK["control-ack-go<br/>(Function en Go)"]
        WK["control-worker<br/>(Function en Python)"]

        subgraph VMP["VM Paper"]
            P[Servidor Paper]
            SP[backup / producer / autoshutdown]
        end

        subgraph VMM["VM Mods"]
            M[Servidor NeoForge]
            SM[backup / producer / autoshutdown]
            RAG["mc-rag<br/>(bot Tincopa)"]
        end

        ST[(OCI Streaming)]
        SCH[Service Connector Hub]
        CE["consumer-eventos<br/>(Function)"]
        ADB[("Autonomous Database 26ai<br/>eventos + vectores")]
        OS[(Object Storage<br/>backups)]
        GAI[OCI Generative AI<br/>embeddings Cohere]
        STATS["stats-page<br/>(Function)"]
    end

    CL[Claude API<br/>Haiku 5.5]

    U --> GW --> ACK --> WK
    WK -- START / SOFTSTOP --> VMP & VMM
    SP & SM -- eventos del log --> ST --> SCH --> CE --> ADB
    CE -- logros --> N
    SP & SM -- backups --> OS
    RAG -- embedding de la pregunta --> GAI
    RAG -- busqueda vectorial --> ADB
    RAG -- generacion --> CL
    GW --> STATS --> ADB
```

## Componentes

| Carpeta | Qué hace |
|---|---|
| `servers/paper` | Docker Compose del servidor Paper y sus contenedores auxiliares. |
| `servers/mods` | Docker Compose del servidor NeoForge, con las versiones de cada mod fijadas. |
| `sidecars/backup` | Pausa el guardado por RCON, comprime el mundo, lo sube a Object Storage y borra los backups viejos. |
| `sidecars/producer` | Lee el log del servidor, clasifica eventos (entradas, salidas, muertes, logros, chat) y los publica en OCI Streaming marcados con el servidor de origen. |
| `sidecars/autoshutdown` | Consulta los jugadores conectados por RCON y apaga la VM con su propia identidad (instance principal) tras 15 minutos vacía. |
| `rag/` | Bot Tincopa: ingesta de documentación, búsqueda vectorial y respuestas en el chat del juego. |
| `functions/control-ack-go` | Recibe las interacciones de Discord, verifica la firma Ed25519 y responde dentro del límite de 3 segundos. |
| `functions/control-worker` | Enciende o apaga la VM que corresponda y, si OCI no tiene capacidad, reintenta rotando el fault domain. |
| `functions/consumer-eventos` | Guarda los eventos del stream en Autonomous Database y avisa de los logros en Discord. |
| `functions/stats-page` | Página web con rankings, jugadores conectados y un gráfico de actividad. |
| `tools/` | Generador del modpack para los jugadores, descarga de mods externos y vigilante de la pregeneración del mundo. |
| `docs/` | Detalle del RAG y de la configuración de OCI. |

## Decisiones técnicas

- **Pagar solo por uso.** Las VMs están apagadas casi todo el tiempo. Se encienden con un comando de Discord y se apagan solas al quedar vacías. El servidor con mods corre en una VM separada (E5.Flex, 4 OCPU y 24 GB) para que cada servidor tenga la memoria que necesita sin afectar al otro.
- **Discord exige responder en 3 segundos.** Por eso el flujo está partido en dos Functions. `control-ack-go` está escrita en Go para arrancar rápido, responde "pensando…" de inmediato y delega el trabajo lento a `control-worker`, que después edita el mensaje con el resultado. La primera versión de este paso estaba en Python y su arranque en frío superaba ese límite con frecuencia.
- **Sin claves guardadas en las VMs.** Las VMs usan *instance principals* y las Functions *resource principals*, con permisos por grupo dinámico y policies de IAM. Así se apagan solas, publican eventos y suben backups sin credenciales en disco.
- **Pipeline de eventos desacoplado.** El servidor no sabe nada de la base de datos. El producer publica en Streaming, Service Connector Hub entrega los lotes a una Function y esa Function guarda y notifica. Cada evento lleva el campo `server`, así que el historial de los dos servidores queda separado.
- **Backups consistentes.** Antes de comprimir se manda `save-off` y `save-all flush` por RCON, y `save-on` al terminar aunque el backup falle. El aviso de `tar` "file changed as we read it" se trata como no fatal.
- **Versiones fijas.** El servidor y el modpack de los jugadores usan exactamente las mismas versiones. El modpack (`.mrpack` y zip para TLauncher) se genera a partir de los mods instalados en el servidor.
- **Licencias respetadas.** El repositorio no incluye ningún mod ni paquete. Varios tienen licencias que prohíben redistribuirlos, así que se descargan de sus fuentes oficiales al desplegar.

## El bot Tincopa (RAG)

Un jugador escribe `!Tincopa como invoco al ignis` y el bot responde en el chat en unos segundos:

1. **Ingesta** (una vez): libros dentro del juego y descripciones de objetos extraídos de los propios `.jar` de los mods, en español e inglés, más una wiki de jefes y la guía del servidor. Se fragmentan, se convierten en vectores con `cohere.embed-v4.0` y se guardan en una columna `VECTOR` de Autonomous Database 26ai.
2. **Búsqueda:** la pregunta se convierte en vector y la base devuelve los 6 fragmentos más cercanos por distancia coseno.
3. **Umbral:** si el mejor fragmento está demasiado lejos, el bot responde que no tiene esa información sin llamar al modelo.
4. **Generación:** Claude Haiku 5.5 redacta una respuesta de máximo tres frases basada solo en esos fragmentos.

El costo es de alrededor de USD 0.0004 por pregunta. Las decisiones de fragmentación, la evaluación de la búsqueda y los resultados están en [`docs/rag.md`](docs/rag.md).

## Estructura

```
minecraft-oci/
├── servers/
│   ├── paper/          docker-compose.yml, .env.example
│   └── mods/           docker-compose.yml, .env.example, rag.env.example
├── sidecars/           backup, producer, autoshutdown
├── rag/                bot.py, ingesta.py, wiki.py, buscar.py, Dockerfile
├── functions/          control-ack-go, control-worker, consumer-eventos, stats-page
├── tools/              make_mrpack.py, make_zip.py, descargar-mods-extra.sh, chunky-auto.sh
└── docs/               rag.md, oci-setup.md
```

## Despliegue resumido

1. Crear los recursos de OCI (VMs, stream, Service Connector, Autonomous Database, bucket, Functions y API Gateway) con las policies descritas en [`docs/oci-setup.md`](docs/oci-setup.md).
2. En cada VM, instalar Docker, clonar el repositorio y copiar `.env.example` como `.env` con los valores reales.
3. En el servidor con mods, descargar los mods externos con `tools/descargar-mods-extra.sh` y colocar el wallet de la base de datos en `servers/mods/wallet/`.
4. Levantar con `docker compose up -d --build` desde la carpeta del servidor.
5. Desplegar las Functions con `fn deploy --app <aplicacion>` desde cada carpeta de `functions/` y registrar los comandos en Discord.

## Seguridad

El repositorio no contiene contraseñas, tokens, claves de API, wallets, OCIDs ni direcciones IP. Todo eso se lee de variables de entorno o de la configuración de cada Function. El `.gitignore` excluye los archivos `.env`, el wallet, los datos del mundo, los mods y el contenido descargado de terceros.

## Stack

OCI Compute, Functions (Go y Python), API Gateway, Streaming, Service Connector Hub, Autonomous Database 26ai (AI Vector Search), Object Storage, Generative AI, IAM con grupos dinámicos · Docker Compose · Python · Go · Claude API · Discord Interactions API · itzg/minecraft-server · NeoForge · Paper
