# Instalación en el PC de la oficina

> Para la visita de instalación, con la carga de los datos de ZoftKrates y el acceso remoto, siga la lista paso a paso de
> [GUIA_VISITA_OFICINA.md](GUIA_VISITA_OFICINA.md). Para mandar una versión nueva a la oficina: `actualizar.bat`.

## 1. Base de datos (MariaDB)

ZoftKrates ya tiene su MariaDB en el **puerto 3305**. Para no tocarlo, instale una MariaDB aparte:

1. Ejecute `mariadb-10.11.10-winx64.msi` (carpeta *Instaladores*).
2. Ponga una contraseña de `root` (anótela en un lugar seguro), use el **puerto 3306** y marque **"Use UTF8 as default server's character set"**. Deje marcado "Install as service".
3. Abra **"MySQL Client (MariaDB 10.11)"** desde el menú Inicio y ejecute:

```sql
CREATE DATABASE asdar_facturacion CHARACTER SET utf8mb4 COLLATE utf8mb4_spanish_ci;
CREATE USER 'asdar_app'@'localhost' IDENTIFIED BY 'una_clave_segura';
GRANT ALL PRIVILEGES ON asdar_facturacion.* TO 'asdar_app'@'localhost';
```

> Si prefiere usar la misma MariaDB de ZoftKrates, ponga `DB_PORT=3305` en `.env` y cree la base allí. Se recomienda una instalación aparte para que un problema en uno no afecte al otro.

## 2. El programa

1. Copie la carpeta del proyecto a `C:\ASDAR\Facturacion` (desde GitHub con `git clone` o en una memoria USB, **sin** la carpeta `.venv`).
2. Instale Python 3.12 o superior desde python.org, marcando **"Add python.exe to PATH"**.
3. Doble clic en **`instalar.bat`**. Cuando se abra el Bloc de notas, escriba la clave de `asdar_app` en `DB_CLAVE`, guarde y cierre.
4. Abra **ASDAR Facturación** desde el escritorio y cree el usuario administrador.
5. En **Configuración**:
   - Cree los usuarios de la oficina (rol *facturacion*) y de los lectores Marisa, Alberto y Bernardo (rol *lector*).
   - Asigne lectores a rutas: Mansión y Retén → Marisa y Alberto; Villada → Bernardo.
   - Revise los parámetros (numeración de facturas, textos).
6. Copie el logo como `datos\logo.png`.

## 3. Que arranque solo al prender el PC

Programador de tareas de Windows → *Crear tarea básica*:
- Desencadenador: **Al iniciar sesión**.
- Acción: *Iniciar un programa* → `C:\ASDAR\Facturacion\iniciar.bat`, argumentos `--servidor`.

Así el servidor queda encendido para los celulares aunque nadie abra la ventana. El acceso directo del escritorio sigue sirviendo para abrir el programa.

Otros PCs de la oficina entran desde el navegador a `http://IP-DEL-PC:8000` (la IP aparece en la ventana negra al arrancar). Dele **IP fija** al PC desde el router, y la primera vez acepte el aviso del Firewall de Windows (red privada).

## 4. Copias de seguridad automáticas

Programador de tareas → *Crear tarea básica* → **Diariamente 9:00 p. m.**:
- Programa: `C:\ASDAR\Facturacion\.venv\Scripts\python.exe`
- Argumentos: `scripts\respaldo.py`
- Iniciar en: `C:\ASDAR\Facturacion`

Cada respaldo es un solo `.zip` con la base de datos **y los archivos** (fotos de medidores, logo y QR de pago).
Guarda en `datos\respaldos` y conserva los últimos 30. Una vez por semana copie esa carpeta a una memoria USB o a Google Drive.

Para restaurar (antes guarda solo un respaldo de lo actual, por si acaso):

    .venv\Scripts\python.exe scripts\respaldo.py --restaurar datos\respaldos\asdar_AAAAMMDD_HHMMSS.zip

La demostración (`demo.bat`) usa su propia base (`asdar_demo`) y su propia carpeta (`datos_demo`): cambiar el
logo o el QR en la demo no toca los de la oficina.

## 5. Cloudflare Tunnel (celulares y portal por internet, con HTTPS)

El dominio `acueducto-asdar.com` ya está en Cloudflare. El túnel publica **solo** la app de lecturas, la API y el portal: las pantallas de la oficina **no** quedan en internet.

1. Descargue `cloudflared` para Windows: <https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/>
   (o `winget install --id Cloudflare.cloudflared`)
2. En <https://dash.cloudflare.com> → **Tunnels** → **Crear túnel**, nombre `asdar`, Windows. Copie el comando
   `cloudflared.exe service install eyJ...` y péguelo en el PC de la oficina, en PowerShell como administrador.
   Lleva una clave: no lo comparta. Queda como servicio y arranca con Windows.
3. En el túnel → **Rutas** → **Agregar ruta** → **Aplicación publicada**: subdominio `lecturas`, dominio
   `acueducto-asdar.com`, servicio `http://127.0.0.1:8000`. Para el portal, otra igual con subdominio `app`.
   El programa bloquea las pantallas de la oficina a quien entre por internet.
4. Publique el **buzón de la nube** (una sola vez, y cada vez que cambie la carpeta `nube`), desde un PC con Node:

```powershell
npx wrangler@latest deploy --config nube/wrangler.jsonc
```

   Abre el navegador para entrar a Cloudflare. Con el buzón, si el PC de la oficina está apagado cuando un lector
   guarda una lectura, queda en la nube y se entrega sola a los pocos minutos de prenderlo.
5. En el celular de cada lector abra `https://lecturas.acueducto-asdar.com/app-lecturas/`, entre con su usuario y elija **"Agregar a pantalla de inicio"**.
6. En la página web agregue el botón "Consultar mi factura" → `https://app.acueducto-asdar.com/portal/`.

> Sin internet en la oficina, los lectores igual pueden trabajar: descargan la ruta cuando hay señal, leen sin señal y las lecturas llegan solas después.
