import io
import os
import json
import logging
import oracledb
from fdk import response

DB_USER = os.environ.get("DB_USER")
DB_PASSWORD = os.environ.get("DB_PASSWORD")
DB_DSN = os.environ.get("DB_DSN")
WALLET_PASSWORD = os.environ.get("WALLET_PASSWORD")
WALLET_DIR = "/function/wallet"

CATEGORIAS = [
    ("death", "☠️ Más Muertes", "#c0392b"),
    ("keyword", "💬 Más Palabras Clave", "#8e44ad"),
    ("achievement", "🏆 Más Logros", "#f39c12"),
    ("login", "🔑 Más Entradas", "#27ae60"),
]

COLORES_GRAFICA = {
    "login": "#27ae60",
    "logout": "#7f8c8d",
    "death": "#c0392b",
    "achievement": "#f39c12",
    "chat": "#3498db",
    "keyword": "#8e44ad",
}

def handler(ctx, data: io.BytesIO = None):
    try:
        html = generar_html()
        return response.Response(
            ctx, status_code=200,
            response_data=html,
            headers={"Content-Type": "text/html; charset=utf-8"}
        )
    except Exception as e:
        logging.getLogger().error(f"ERROR stats-page: {e}")
        return response.Response(
            ctx, status_code=500,
            response_data=f"<h1>Error generando la página</h1><p>{e}</p>",
            headers={"Content-Type": "text/html; charset=utf-8"}
        )

def obtener_jugadores_online(cursor):
    cursor.execute(
        """
        SELECT player_name, event_type
        FROM (
            SELECT player_name, event_type,
                   ROW_NUMBER() OVER (PARTITION BY player_name ORDER BY event_timestamp DESC) as rn
            FROM minecraft_events
            WHERE event_type IN ('login', 'logout') AND player_name IS NOT NULL
        )
        WHERE rn = 1 AND event_type = 'login'
        ORDER BY player_name
        """
    )
    return [fila[0] for fila in cursor.fetchall()]

def obtener_datos_grafica(cursor):
    cursor.execute(
        """
        SELECT TO_CHAR(TRUNC(event_timestamp), 'YYYY-MM-DD') as dia, event_type, COUNT(*) as total
        FROM minecraft_events
        WHERE event_timestamp >= SYSDATE - 14
        GROUP BY TRUNC(event_timestamp), event_type
        ORDER BY TRUNC(event_timestamp) ASC
        """
    )
    filas = cursor.fetchall()

    dias = sorted(set(fila[0] for fila in filas))
    tipos = sorted(set(fila[1] for fila in filas))

    datasets = {tipo: {dia: 0 for dia in dias} for tipo in tipos}
    for dia, tipo, total in filas:
        datasets[tipo][dia] = total

    return dias, datasets

def generar_html():
    connection = oracledb.connect(
        user=DB_USER, password=DB_PASSWORD, dsn=DB_DSN,
        config_dir=WALLET_DIR, wallet_location=WALLET_DIR, wallet_password=WALLET_PASSWORD,
    )
    cursor = connection.cursor()

    jugadores_online = obtener_jugadores_online(cursor)
    dias, datasets = obtener_datos_grafica(cursor)

    secciones_html = ""
    for event_type, titulo, color in CATEGORIAS:
        cursor.execute(
            """
            SELECT player_name, COUNT(*) as total
            FROM minecraft_events
            WHERE event_type = :event_type AND player_name IS NOT NULL
            GROUP BY player_name
            ORDER BY total DESC
            FETCH FIRST 5 ROWS ONLY
            """,
            event_type=event_type,
        )
        filas = cursor.fetchall()

        filas_html = ""
        if not filas:
            filas_html = "<tr><td colspan='3' style='text-align:center;color:#888;'>Sin datos aún</td></tr>"
        else:
            medallas = ["🥇", "🥈", "🥉", "4°", "5°"]
            for i, (jugador, total) in enumerate(filas):
                filas_html += f"""
                <tr>
                    <td>{medallas[i]}</td>
                    <td>{jugador}</td>
                    <td><b>{total}</b></td>
                </tr>"""

        secciones_html += f"""
        <div class="card">
            <h2 style="color:{color};">{titulo}</h2>
            <table>
                <tr><th>#</th><th>Jugador</th><th>Total</th></tr>
                {filas_html}
            </table>
        </div>"""

    cursor.close()
    connection.close()

    online_html = ""
    if jugadores_online:
        for jugador in jugadores_online:
            online_html += f"<li>🟢 {jugador}</li>"
    else:
        online_html = "<li style='color:#888;'>Nadie conectado ahora mismo</li>"

    datasets_js = {
        tipo: [datasets[tipo][d] for d in dias]
        for tipo in datasets
    }
    grafica_data_json = json.dumps({
        "labels": dias,
        "datasets": datasets_js,
        "colores": COLORES_GRAFICA,
    })

    return f"""
    <!DOCTYPE html>
    <html lang="es">
    <head>
        <meta charset="UTF-8">
        <title>Ranking del Servidor</title>
        <meta http-equiv="refresh" content="30">
        <script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.0/chart.umd.min.js"></script>
        <style>
            body {{
                background: #1e1e2f;
                color: #eee;
                font-family: 'Segoe UI', sans-serif;
                display: flex;
                flex-wrap: wrap;
                gap: 20px;
                padding: 30px;
                justify-content: center;
            }}
            h1 {{
                width: 100%;
                text-align: center;
                color: #fff;
            }}
            .card {{
                background: #2a2a3d;
                border-radius: 12px;
                padding: 20px;
                width: 280px;
                box-shadow: 0 4px 10px rgba(0,0,0,0.4);
            }}
            .card-grafica {{
                background: #2a2a3d;
                border-radius: 12px;
                padding: 20px;
                width: 100%;
                max-width: 900px;
                box-shadow: 0 4px 10px rgba(0,0,0,0.4);
            }}
            table {{
                width: 100%;
                border-collapse: collapse;
                margin-top: 10px;
            }}
            th, td {{
                padding: 8px;
                text-align: left;
                border-bottom: 1px solid #444;
            }}
            th {{
                color: #aaa;
                font-weight: normal;
                font-size: 0.85em;
            }}
            ul {{
                list-style: none;
                padding: 0;
                margin-top: 10px;
            }}
            li {{
                padding: 6px 0;
                border-bottom: 1px solid #444;
            }}
        </style>
    </head>
    <body>
        <h1>📊 Ranking del Servidor Minecraft</h1>
        <div class="card" style="border: 2px solid #27ae60;">
            <h2 style="color:#27ae60;">🟢 Jugadores Online</h2>
            <ul>{online_html}</ul>
        </div>
        {secciones_html}

        <div class="card-grafica">
            <h2>📈 Actividad de los últimos 14 días</h2>
            <canvas id="graficaActividad"></canvas>
        </div>

        <script>
            const datosGrafica = {grafica_data_json};
            const ctx = document.getElementById('graficaActividad');

            const datasets = Object.keys(datosGrafica.datasets).map(tipo => ({{
                label: tipo,
                data: datosGrafica.datasets[tipo],
                borderColor: datosGrafica.colores[tipo] || '#999',
                backgroundColor: (datosGrafica.colores[tipo] || '#999') + '33',
                tension: 0.3,
            }}));

            new Chart(ctx, {{
                type: 'line',
                data: {{
                    labels: datosGrafica.labels,
                    datasets: datasets,
                }},
                options: {{
                    responsive: true,
                    plugins: {{
                        legend: {{ labels: {{ color: '#eee' }} }},
                    }},
                    scales: {{
                        x: {{ ticks: {{ color: '#aaa' }}, grid: {{ color: '#444' }} }},
                        y: {{ ticks: {{ color: '#aaa' }}, grid: {{ color: '#444' }}, beginAtZero: true }},
                    }},
                }},
            }});
        </script>
    </body>
    </html>
    """
