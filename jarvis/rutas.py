"""rutas.py — todas las rutas del proyecto, en un solo sitio.

    jarvis/      este código          interfaz/orbe/     la esfera
    cerebro/     cwd del cerebro      interfaz/ajustes/  ventana de ajustes (React)
    data/        datos locales        .env · sitios_permitidos.txt  ajustes del usuario
"""
from pathlib import Path

CODIGO = Path(__file__).resolve().parent
RAIZ = CODIGO.parent

ENV = RAIZ / ".env"
ENV_EJEMPLO = RAIZ / ".env.example"
SITIOS = RAIZ / "sitios_permitidos.txt"

DATA = RAIZ / "data"
AVISOS = DATA / "avisos"            # la app y el motor se avisan con archivos aquí

CEREBRO = RAIZ / "cerebro"          # cwd de `claude -p`: CLAUDE.md (+ mcp.json y .claude/ generados)
ORBE_HTML = RAIZ / "interfaz" / "orbe" / "index.html"
AJUSTES_HTML = RAIZ / "interfaz" / "ajustes" / "dist" / "index.html"
NOTAS_HTML = RAIZ / "interfaz" / "notas" / "index.html"   # grabadora de notas de voz

CONTROL = CODIGO / "control.py"     # la app
MOTOR = CODIGO / "motor.py"         # esfera + oído + cerebro
ACCIONES = CODIGO / "acciones_mcp.py"
FILTRO_BUSQUEDA = CODIGO / "limitar_busqueda.py"
FILTRO_ESCRITURA = CODIGO / "limitar_escritura.py"   # hook: escrituras y confirmación física

# Paquetes de capacidad (manifiesto + SKILL.md + herramientas.py por carpeta)
PAQUETES = RAIZ / "paquetes"
PAQUETES_ACTIVOS = DATA / "paquetes.json"            # lo escribe la ventana de ajustes

# Datos de las capacidades nuevas
PROYECTOS = DATA / "proyectos.json"                  # registro de proyectos (paquete Desarrollo)
ATAJOS = DATA / "atajos.json"                        # atajos de Apple permitidos
MEMORIA = DATA / "memoria.json"                      # lo que Jarvis recuerda del usuario
AVISOS_PROGRAMADOS = DATA / "avisos_programados.json"
LIMITES = DATA / "limites.jsonl"                     # lo que Jarvis no pudo hacer (registrar_limite)
ACTIVIDAD = DATA / "actividad.jsonl"
BUSQUEDAS = DATA / "busquedas.log"
NOTAS_CONFIG = DATA / "notas_voz.json"                # última carpeta donde se guardó una nota
CONFIRMAR = AVISOS / "confirmar.json"                # confirmación física pendiente (doble clic)
