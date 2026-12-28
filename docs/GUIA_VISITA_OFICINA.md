# Guía para instalar ASDAR Facturación en la oficina

Siga los pasos en orden y vaya marcando cada uno. Instalarlo todo toma unas 2 horas.
Para detalles de cada parte vea [INSTALACION_OFICINA.md](INSTALACION_OFICINA.md).

---

## A. Antes de ir (en su PC)

- [ ] **El código está en GitHub** (rama `main`). La oficina lo baja de ahí y después se actualiza con `actualizar.bat`.
- [ ] **El paquete de datos va en una memoria USB:** es el archivo más reciente `datos\respaldos\datos_AAAAMMDD_HHMMSS.zip`.
      Para generarlo de nuevo:
      ```powershell
      .venv\Scripts\python.exe scripts\respaldo.py --solo-datos
      ```
      Trae las 3.073 facturas, los 296 predios, los pagos y el Excel para la oficina. Contiene datos personales,
      así que cuide la memoria y borre el archivo de ella al terminar.
- [ ] **Los instaladores van en la memoria USB** (descárguelos de las páginas oficiales):
  - MariaDB 10.11 para Windows, archivo `.msi`: <https://mariadb.org/download/>
  - Python 3.12 o más nuevo: <https://www.python.org/downloads/windows/>
  - Git para Windows: <https://git-scm.com/download/win>
  - Tailscale: <https://tailscale.com/download/windows>
  - RustDesk, para manejar el PC de la oficina desde el suyo: <https://rustdesk.com/>
- [ ] **Tailscale está instalado en su PC** y usted ya entró con su cuenta (Google o GitHub). La oficina va a usar esa misma cuenta.
- [ ] Si ya la tiene, la imagen "Vigilado Superservicios" en PNG. El logo de ASDAR ya viene en el programa.

---

## B. En la oficina

### 1. Revisar el PC

- [ ] Tiene internet y al menos 5 GB libres.
- [ ] **No toque ZoftKrates.** Su MariaDB usa el puerto **3305**. La nuestra va aparte, en el **3306**.

### 2. Instalar MariaDB

1. [ ] Ejecute el `.msi` de MariaDB y escoja estas opciones:
   - **Contraseña de root:** escoja una y anótela en un lugar seguro.
   - **NO** marque "Enable access from remote machines for 'root' user".
   - **Sí** marque "Use UTF8 as default server's character set".
   - **Puerto:** 3306.
   - Deje marcado "Install as service".
2. [ ] Desde el menú Inicio abra **"MySQL Client (MariaDB 10.11)"**, escriba la clave de root y pegue lo siguiente.
   Cambie `CLAVE_APP` **en las dos partes** por una clave nueva y anótela: es la de `asdar_app`.
   Use solo letras y números (sin `#`, comillas ni espacios), mínimo 12.
   ```sql
   CREATE DATABASE asdar_facturacion CHARACTER SET utf8mb4 COLLATE utf8mb4_spanish_ci;
   CREATE USER 'asdar_app'@'localhost' IDENTIFIED BY 'CLAVE_APP';
   GRANT ALL PRIVILEGES ON asdar_facturacion.* TO 'asdar_app'@'localhost';
   -- Acceso desde su PC por Tailscale (solo direcciones 100.x; el firewall del paso 9 cierra todo lo demás)
   CREATE USER 'asdar_app'@'100.%' IDENTIFIED BY 'CLAVE_APP';
   GRANT ALL PRIVILEGES ON asdar_facturacion.* TO 'asdar_app'@'100.%';
   ```

### 3. Instalar Python y Git

- [ ] Instale Python y marque **"Add python.exe to PATH"** en la primera pantalla.
- [ ] Instale Git dejando todas las opciones como vienen.

### 4. Bajar el programa

Abra **PowerShell** y escriba:
```powershell
git clone https://github.com/Toshtadita/asdar-facturacion.git C:\ASDAR\Facturacion
```
Si el repositorio es privado, se abre una ventana para entrar a GitHub: entre con su cuenta.

> **Sin GitHub:** copie la carpeta `Facturacion` de la memoria a `C:\ASDAR\Facturacion`. Con una copia así, `actualizar.bat` no sirve: cada actualización habría que llevarla de nuevo en la memoria.

### 5. Instalar el programa

- [ ] Doble clic en `C:\ASDAR\Facturacion\instalar.bat`.
- [ ] Cuando se abra el Bloc de notas, escriba la clave de `asdar_app` en `DB_CLAVE=`, guarde y cierre.
- [ ] Espere a que diga **"Listo"**. Al final queda el acceso directo **ASDAR Facturación** en el escritorio.

### 6. Cargar los datos

1. [ ] Copie el paquete `datos_….zip` de la memoria a `C:\ASDAR\`.
2. [ ] En PowerShell escriba lo siguiente, cambiando el nombre por el del archivo que copió:
   ```powershell
   cd C:\ASDAR\Facturacion
   .venv\Scripts\python.exe scripts\respaldo.py --restaurar C:\ASDAR\datos_20261228_121937.zip
   ```
3. [ ] Al terminar tiene que decir exactamente esto:
   **`Quedaron 296 predios, 3073 facturas y una deuda total de $32.048.400`**
   Si las cifras son otras, no siga: tome una foto de la pantalla.

> Este paquete solo se carga en una base nueva. Si la base ya tiene predios, el programa no lo deja cargar.

### 7. Primer arranque

- [ ] Abra **ASDAR Facturación** desde el escritorio.
      La primera vez, Windows pregunta por el firewall: escoja **Redes privadas** y luego **Permitir**.
- [ ] Cree su usuario **administrador**. Anote la clave.
- [ ] En **Configuración**:
  - [ ] Cree los usuarios: las personas de facturación y de caja (rol *facturacion*) y los lectores
        Marisa, Alberto y Bernardo (rol *lector*).
  - [ ] Asigne las rutas: Mansión y Retén para Marisa y Alberto; Villada para Bernardo.
        **Ojo:** todos los predios empiezan en la ruta **"Sin asignar"**, hasta cargar el Excel que devuelva la oficina.
        Si van a tomar lecturas antes, marque también "Sin asignar" para los tres lectores; si no, el celular les sale vacío.
  - [ ] Revise los parámetros: el teléfono oficial y los textos de la factura.
  - [ ] Si la tiene, suba la imagen "Vigilado Superservicios".
- [ ] Abra un predio cualquiera y compare su deuda con la de la factura de noviembre de ZoftKrates.
- [ ] Corrija la factura **42915** (predio 0001) en **Corregir consumo (refacturar)**: el consumo correcto es **8 m³** (de 175 a 183). Pasa de $314.100 a $19.800.
- [ ] Pregunte por el predio **0279**: no tiene medidor, así que **no se factura en diciembre**. Parece ser la cuenta vieja
      del predio 0005 (mismo medidor). Debe $72.200.

### 8. Que arranque solo y saque respaldos cada noche

Abra el **Programador de tareas** de Windows y cree dos tareas con *Crear tarea básica*:

| Tarea | Cuándo | Programa | Argumentos | Iniciar en |
|---|---|---|---|---|
| ASDAR servidor | Al iniciar sesión | `C:\ASDAR\Facturacion\iniciar.bat` | `--servidor` | `C:\ASDAR\Facturacion` |
| ASDAR respaldo | Diariamente, 9:00 p. m. | `C:\ASDAR\Facturacion\.venv\Scripts\python.exe` | `scripts\respaldo.py` | `C:\ASDAR\Facturacion` |

- [ ] Pruebe el respaldo: clic derecho sobre la tarea, **Ejecutar**. Debe aparecer un `.zip` en `C:\ASDAR\Facturacion\datos\respaldos`.
- [ ] En el router, déle **IP fija** a este PC, para que los otros PCs de la oficina siempre lo encuentren.

### 9. Acceso remoto: Tailscale, RustDesk y firewall

1. [ ] Instale **Tailscale** y entre con **su misma cuenta**.
   - En el ícono de Tailscale (al lado del reloj) active **"Run unattended"**, para que siga conectado aunque nadie inicie sesión.
   - Desde su PC, en <https://login.tailscale.com/admin/machines>, busque el PC de la oficina y en el menú **…** escoja
     **"Disable key expiry"**. Si no lo hace, se desconecta solo a los 6 meses.
   - Anote la IP de Tailscale de la oficina (empieza por `100.`): `100.___.___.___`
2. [ ] Instale **RustDesk**:
   - Ajustes, Seguridad: ponga una **contraseña permanente**.
   - Anote el **ID** de RustDesk y la contraseña.
   - Déjelo arrancando con Windows (viene así por defecto).
3. [ ] Abra **PowerShell como administrador** y pegue lo siguiente. Esto deja entrar solo a los equipos de su Tailscale:
   ```powershell
   New-NetFirewallRule -DisplayName "ASDAR programa (Tailscale)" -Direction Inbound -Protocol TCP -LocalPort 8000 -RemoteAddress 100.64.0.0/10 -Action Allow
   New-NetFirewallRule -DisplayName "ASDAR MariaDB (Tailscale)" -Direction Inbound -Protocol TCP -LocalPort 3306 -RemoteAddress 100.64.0.0/10 -Action Allow
   ```

### 10. Probar desde su PC (antes de irse)

Hágalo con el celular como módem o desde otra red, no desde el wifi de la oficina:

- [ ] En el navegador, `http://100.x.x.x:8000` abre el programa.
- [ ] RustDesk conecta al PC de la oficina con el ID y la contraseña.
- [ ] Desde la carpeta del proyecto en su PC, este comando muestra las cifras de la oficina. Responde `296`:
  ```powershell
  $env:DB_HOST="100.x.x.x"; $env:DB_CLAVE="CLAVE_APP"; .venv\Scripts\python.exe -c "from app.config import Config as C; import pymysql; c=pymysql.connect(host=C.DB_HOST,port=C.DB_PORT,user=C.DB_USUARIO,password=C.DB_CLAVE,database=C.DB_NOMBRE).cursor(); c.execute('SELECT COUNT(*) FROM predio'); print(c.fetchone())"
  ```
  Cierre esa ventana de PowerShell al terminar: mientras siga abierta, todo lo que corra ahí trabaja sobre la base de la oficina.

### 11. Antes de irse

- [ ] Borre el `datos_….zip` de la memoria y de `C:\ASDAR\`.
- [ ] Guarde en un lugar seguro: la clave de root, la de `asdar_app`, la del administrador, el ID y la clave de RustDesk, y la IP de Tailscale.
- [ ] Entréguele a la oficina el Excel `datos\importacion\datos_para_la_oficina.xlsx`. También quedó en `C:\ASDAR\Facturacion\datos\importacion\`.
- [ ] **ZoftKrates sigue funcionando.** Se apaga solo cuando diciembre ya se haya facturado bien con el sistema nuevo.

---

## C. Después, desde su PC

### Mandar una versión nueva a la oficina

1. Suba los cambios a GitHub (rama `main`).
2. Entre por RustDesk al PC de la oficina y cierre la ventana negra del programa.
3. Doble clic en `C:\ASDAR\Facturacion\actualizar.bat`. Hace cuatro cosas en orden: saca un respaldo, baja la versión nueva,
   instala librerías y actualiza la base.
4. Abra de nuevo **ASDAR Facturación**.

### Corregir datos o cargar el Excel que devuelva la oficina

- **Lo más fácil:** por RustDesk, copie el Excel al PC de la oficina y ejecute allá:
  ```powershell
  cd C:\ASDAR\Facturacion
  .venv\Scripts\python.exe scripts\respaldo.py
  .venv\Scripts\python.exe scripts\completar_datos_oficina.py ruta\al\excel.xlsx
  ```
- **Desde su PC:** abra una PowerShell nueva con `$env:DB_HOST` y `$env:DB_CLAVE` apuntando a la oficina (como en el paso 10),
  y corra ahí los scripts. Antes de cualquier cambio, saque un respaldo en la oficina.

### Plan B: Claude Code en el PC de la oficina

También se puede instalar Claude Code allá, abrir `C:\ASDAR\Facturacion` y trabajar sobre los datos reales.
Esa sesión no tendrá esta conversación. Lo que necesita saber está en `docs/PROGRESO.md` y en esta guía.

---

## Si algo falla

| Problema | Qué hacer |
|---|---|
| `instalar.bat` dice que no encuentra Python | Reinstale Python marcando "Add python.exe to PATH" y abra de nuevo la ventana. |
| Error de acceso a la base (1045) | La clave en `C:\ASDAR\Facturacion\.env` (`DB_CLAVE`) no es la de `asdar_app`. |
| "No se encontró mysqldump" | Verifique que MariaDB quedó instalada en `C:\Program Files\MariaDB 10.11`. |
| Desde su PC no abre `100.x.x.x:8000` | Revise que Tailscale esté conectado en los dos PCs y que el programa esté abierto en la oficina. |
| Las cifras del paso 6 no coinciden | No siga. Mande una foto. |
