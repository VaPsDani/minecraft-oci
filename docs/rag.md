# Tincopa: RAG para el chat del servidor con mods

## Cómo funciona

```
INGESTA (rag/ingesta.py, se corre cuando cambian los mods o la documentación)
  .jar de los mods + wiki + Modrinth + guía  →  limpieza  →  fragmentos
  →  embeddings (cohere.embed-v4.0, OCI Generative AI)  →  tabla MOD_DOCS (columna VECTOR)

CONSULTA (rag/bot.py, en cada "!Tincopa <pregunta>")
  log del servidor  →  embedding de la pregunta  →  6 fragmentos más cercanos (VECTOR_DISTANCE coseno)
  →  ¿el mejor está a más de 0.80?  →  sí: "No tengo esa información" (sin llamar al modelo)
                                    →  no: Claude Haiku 5.5 redacta la respuesta  →  tellraw por RCON
```

El bot no abre puertos. Lee el log del servidor como `tail -f` y responde con RCON, que solo escucha en `127.0.0.1`.

## Fuentes de documentación

| Fuente | Qué aporta | Cómo se obtiene |
|---|---|---|
| Libros dentro del juego (Tinkers' Construct) | Guías paso a paso, como la construcción de la smeltery | JSON dentro del `.jar`, una página por documento |
| Archivos de idioma de los mods | Nombre y descripción de cada objeto y habilidad | `assets/<mod>/lang/*.json` dentro del `.jar` |
| Wiki no oficial de Cataclysm y Mowzie's Mobs | Cómo invocar jefes, dónde aparecen y qué sueltan | `rag/wiki.py`, con pausa de 1 s entre páginas, guardado en `wiki_cache.json` |
| Modrinth | Descripción general de cada mod | API pública |
| Guía del servidor | Cómo encenderlo, instalar el modpack y usar el bot | Texto en `ingesta.py` |

Leer la documentación desde los `.jar` garantiza que corresponde exactamente a la versión instalada. Las wikis suelen describir versiones antiguas.

## Decisiones de fragmentación

1. **Fragmentos de unos 1200 caracteres con 200 de solape.** El solape repite el final del fragmento anterior para no perder ideas que quedan en el borde, y corta en un espacio para no partir palabras.
2. **Un documento por objeto.** Las claves de idioma comparten el identificador del objeto (`tooltip.relics.amphibian_boot.ability.*`), así que se agrupan y cada objeto queda como un fragmento propio con todas sus habilidades. Antes se mezclaban varios objetos en un mismo fragmento y su vector no se parecía a ninguna pregunta concreta.
3. **Español e inglés.** Cada página y descripción se guarda en los dos idiomas. Los jugadores usan términos en inglés ("smeltery") aunque la traducción oficial diga "Gran Fundición".
4. **Prefijo con el nombre del mod** en cada fragmento, para que el vector incluya de qué mod habla, y una columna `mod_name` para filtrar y depurar.

## Evaluación de la búsqueda

`rag/buscar.py` muestra los 10 fragmentos más cercanos a cualquier pregunta sin llamar al modelo. Permite revisar la búsqueda por separado de la generación, porque un RAG puede fallar en cualquiera de las dos.

Resultados con las mismas preguntas en cada versión (distancia coseno del primer resultado, menor es mejor):

| Pregunta | v1: solo Modrinth | v2: .jar en un idioma | v3: bilingüe y por objeto | v4: + wiki |
|---|---|---|---|---|
| como hago una smeltery | 0.615 (mod correcto, sin pasos) | 0.458 (páginas del melter) | 0.428 (smeltery) | 0.428 |
| para que sirven las aletas | sin resultado útil | 0.772 (fragmento mezclado) | 0.482 (Bota Anfibia) | 0.482 |
| como invoco al ignis | sin resultado útil | 0.582 (objetos de fuego de Tinkers) | 0.570 (objetos de Cataclysm) | 0.454 (página del jefe) |

## Generación

- Modelo: Claude Haiku 5.5, con `max_tokens=1500` porque el modelo razona antes de responder y ese razonamiento cuenta dentro del límite.
- La instrucción de sistema pide responder en máximo tres frases, basarse en los fragmentos, dar respuestas parciales cuando corresponda y no inventar recetas, números ni nombres.
- Espera de 15 segundos por jugador entre preguntas para controlar el costo.

Primero se intentó usar Gemini en OCI Generative AI, pero las cuentas de prueba tienen en cero el límite de los modelos de chat de terceros. Como las piezas de un RAG son intercambiables, solo se reemplazó el paso de generación y la búsqueda siguió en OCI.

## Uso

```bash
# Vista previa de la ingesta (no calcula embeddings)
docker run --rm --network host -v $PWD/rag:/rag -v ~/mc-mods/data/mods:/mods:ro \
  --env-file servers/mods/rag.env -v $PWD/servers/mods/wallet:/rag/wallet:ro -e VISTA_PREVIA=1 \
  python:3.12-slim bash -c "pip install -q oci oracledb requests && python -u /rag/ingesta.py"

# Descargar la wiki (opcional) y luego correr la ingesta completa: el mismo comando sin VISTA_PREVIA
docker run --rm --network host -v $PWD/rag:/rag python:3.12-slim \
  bash -c "pip install -q requests beautifulsoup4 && python -u /rag/wiki.py"

# Diagnóstico de la búsqueda
docker run --rm --network host -v $PWD/rag:/rag -v $PWD/servers/mods/wallet:/rag/wallet:ro \
  --env-file servers/mods/rag.env mods-rag python -u /rag/buscar.py "como hago una smeltery"
```

## Próximos pasos

- **Grid search:** generar un conjunto de preguntas a partir de los propios fragmentos y medir *recall@k* con distintos tamaños de fragmento y solape.
- **Búsqueda híbrida:** combinar los vectores con búsqueda por palabras clave para nombres exactos de objetos.
