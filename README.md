# ASDAR Facturación

Sistema de facturación para la **Asociación de Suscriptores de Acueducto La Rápida (ASDAR)**, Caldas – Antioquia.
Reemplaza el uso de ZoftKrates para la facturación del acueducto con un sistema hecho a la medida.

## Qué hace

| Módulo | Qué resuelve |
|---|---|
| **Suscriptores y predios** | Una persona puede tener varios predios; cada predio tiene su historial de medidores. |
| **Tarifas** | Cargo fijo y rangos básico (0–20 m³), complementario (21–40) y suntuario (>40), con historial por fecha. |
| **Lecturas** | Se abre el periodo, los lectores toman las lecturas en el **celular** (sin señal, con foto y GPS) y la oficina las revisa. |
| **Liquidación** | Con un clic genera todas las facturas del mes, con saldo anterior y numeración consecutiva. |
| **Factura PDF** | Lo mejor de los dos formatos que usaba ASDAR, sin sus errores. Incluye historial de consumo y desprendible con código de barras. |
| **Pago por QR** | QR y datos de la cuenta de la asociación en la factura y el portal: pagan desde Nequi, Bancolombia o cualquier banco sin comisión de pasarela. |
| **Caja** | Pagos totales o abonos (se aplican a la factura más antigua), recibo de caja en PDF y anulaciones. |
| **Cartera social** | Morosos, **cartas de cobro automáticas** (3+ facturas vencidas sin acuerdo), acuerdos de pago. Suspensión y reconexión existen pero vienen **apagadas**. |
| **Reportes** | Facturación, recaudo, cartera por antigüedad, consumos altos y auditoría, exportables a Excel. |
| **Portal** | El usuario consulta y descarga su factura con el código del predio y su documento. |

> **Estado:** en desarrollo (versión 1.3). Todo el ciclo funciona con datos de demostración; falta instalarlo en la oficina y migrar los datos reales. Las capturas usan datos inventados.

![Tablero](docs/capturas/tablero.png)

| Pre-facturación | Portal del usuario | App de lecturas |
|---|---|---|
| ![Pre-facturación](docs/capturas/prefacturacion.png) | ![Portal](docs/capturas/portal.png) | ![App de lecturas](docs/capturas/app-lecturas.png) |

## Tecnología

- **Python + Flask** (aplicación), **MySQL 8 / MariaDB 10.11** (base de datos), **ReportLab** (PDF), **Waitress** (servidor).
- App de lecturas: **PWA** en HTML/CSS/JavaScript, con IndexedDB y service worker para funcionar sin internet.
- SQL escrito a mano. Las reglas importantes (un solo medidor activo, una factura por predio y periodo, valores positivos) están **en la base de datos** con `CHECK`, `UNIQUE` y llaves foráneas.

## Estructura

```
asdar-facturacion/
├── app/
│   ├── core/          Lógica pura (tarifas, crítica de lecturas, cartera). Sin base de datos: fácil de probar.
│   ├── servicios/     Lógica que usa la base (abrir periodo, liquidar, pagos, cartas, acuerdos).
│   ├── rutas/         Pantallas (un archivo por módulo) y la API del celular.
│   ├── pdf/           Factura, recibo de caja y carta de cobro.
│   ├── templates/     HTML de las pantallas.
│   └── static/        CSS y la app de lecturas (static/lecturas).
├── base_de_datos/     Migraciones 01..11 en orden. demo/ = datos inventados.
├── scripts/           migrar.py, cargar_demo.py, respaldo.py, configurar_env.py
├── pruebas/           Pruebas automáticas (pytest)
├── docs/              Progreso, instalación en la oficina, manual
├── iniciar.py         Arranca el programa (ventana propia)
├── instalar.bat       Instalación en Windows con doble clic
└── iniciar.bat        Abre el programa (lo usa el acceso directo)
```

## Instalar en tu PC (desarrollo)

1. Tener la base `asdar_facturacion` y el usuario `asdar_app` (ya los creaste en la Lección 1).
2. Doble clic en **`instalar.bat`**. Crea el `.venv`, instala las librerías, crea el `.env` (escribe ahí la clave de `asdar_app`), aplica las migraciones y crea el acceso directo en el escritorio.
3. Abre **ASDAR Facturación** desde el escritorio. La primera vez te pide crear el usuario administrador.

O desde la terminal de VS Code:

```powershell
pip install -r requirements.txt
python scripts/migrar.py
python iniciar.py
```

## Base de demostración (para la presentación)

Como `root` en MySQL:

```sql
CREATE DATABASE asdar_demo CHARACTER SET utf8mb4 COLLATE utf8mb4_spanish_ci;
GRANT ALL PRIVILEGES ON asdar_demo.* TO 'asdar_app'@'localhost';
GRANT ALL PRIVILEGES ON asdar_prueba.* TO 'asdar_app'@'localhost';  -- para las pruebas automáticas
```

Luego, en PowerShell:

```powershell
$env:DB_NOMBRE="asdar_demo"; python scripts/cargar_demo.py
$env:DB_NOMBRE="asdar_demo"; python iniciar.py
```

Entra con `admin` / `asdar2026`. Los lectores de demo son `lector1` y `lector2`, con la misma clave.

## Pruebas

```powershell
python -m pytest pruebas -q
```

Son 37 pruebas: con **casos reales** de las facturas de sep-2026 (8 m³ → $19.800, 121 m³ → $208.700, Contex 235 m³ → $1.060.000), además de pruebas de punta a punta: todas las pantallas, PDF, abonos, anulaciones, API del celular y 11 de seguridad (bloqueo de contraseñas, cabeceras, acceso desde internet, tokens).

## Documentación

- [docs/PROGRESO.md](docs/PROGRESO.md): decisiones tomadas, estado y próximos pasos.
- [docs/INSTALACION_OFICINA.md](docs/INSTALACION_OFICINA.md): montaje en el PC de la oficina, respaldos y Cloudflare Tunnel.
- [docs/MANUAL_OFICINA.md](docs/MANUAL_OFICINA.md): el ciclo de cada mes, paso a paso.
- [docs/SEGURIDAD.md](docs/SEGURIDAD.md): qué protege el sistema y qué debe configurar la oficina.
- [docs/APIS_PAGOS_Y_SINCRONIZACION.md](docs/APIS_PAGOS_Y_SINCRONIZACION.md): análisis de pagos por Nequi/Bancolombia y conexión con la web.
