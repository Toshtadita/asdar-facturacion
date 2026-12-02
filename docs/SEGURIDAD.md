# Seguridad de ASDAR Facturación

Resumen de lo que protege el sistema y de lo que la oficina debe configurar.
Verificado con 11 pruebas automáticas (`pruebas/test_seguridad.py`), el analizador `bandit` y `pip-audit`
(ninguna librería con vulnerabilidades conocidas a nov-2026).

## Lo que ya hace el programa

| Riesgo | Protección |
|---|---|
| Adivinar contraseñas | Bloqueo de 15 min tras 5 claves malas para un usuario o 20 desde una misma IP (también en el celular). Cada intento fallido queda en auditoría con la IP. |
| Revelar qué usuarios existen | Mismo mensaje y mismo tiempo de respuesta exista o no el usuario. |
| Contraseñas débiles | Mínimo 10 caracteres con letras y números; se rechazan las comunes y las que contienen el usuario. Se guardan con *hash* (scrypt), nunca en texto. |
| Robo de sesión | Cookie `HttpOnly` y `SameSite=Lax`, vence en 8 horas; se renueva el identificador al entrar. Un usuario desactivado pierde el acceso en su siguiente clic. |
| Formularios falsos desde otra página (CSRF) | Token secreto en cada formulario, comparado en tiempo constante. |
| Inyección de código en pantallas (XSS) | Plantillas que escapan todo; **Política de Seguridad de Contenido** estricta con *nonce*: el navegador solo ejecuta los scripts del propio sistema. |
| Inyección SQL | Todas las consultas usan parámetros (`%s`); nunca se pega texto del usuario en el SQL. |
| Que la página se meta dentro de otra (clickjacking) | `X-Frame-Options: DENY` y `frame-ancestors 'none'`. |
| Celular perdido | El token del celular se invalida al cambiar la contraseña del lector o desactivarlo. Vence a los 30 días. |
| Lector viendo otras rutas | La API solo entrega y acepta lecturas de las rutas asignadas a ese lector. |
| Cambiar el QR de pago por otra cuenta | Solo el administrador sube imágenes; cada cambio queda en auditoría. Las imágenes se validan y se vuelven a guardar limpias. |
| Registrar dos veces el mismo comprobante | Transferencias y consignaciones exigen el número del comprobante y no se acepta repetido. |
| Archivos maliciosos como "foto" | Solo se aceptan JPEG reales de hasta 5 MB; el nombre del archivo lo pone el sistema. |
| Exponer la oficina a internet | Aunque el túnel se configure mal, por el dominio público o con cabeceras de Cloudflare **solo** responden `/app-lecturas`, `/api` y `/portal`. Todo lo demás da 404. |
| Adivinar documentos en el portal | 10 intentos por IP cada 10 min y 5 por código de predio cada hora. Solo se ven las facturas del predio consultado. |
| Permisos de más | Roles: el lector solo usa el celular; *facturación* no cambia tarifas, usuarios ni parámetros; anular pagos y facturas es solo del administrador. |
| Datos personales en el navegador | `Cache-Control: no-store`: el navegador no guarda copias de las pantallas. |
| Errores que revelan detalles técnicos | Página de error genérica; el detalle solo queda en la consola del servidor. |
| Cambios sin rastro | Auditoría de entradas, pagos, anulaciones, refacturaciones, cambios de tarifas, parámetros y usuarios. |
| Mezclar facturas viejas al cambiar precios | Tarifas con fecha de vigencia y facturas que guardan su "foto". |

## Lo que debe configurar la oficina

1. **Contraseñas propias** para cada persona. Nada de usuarios compartidos. Los usuarios demo (`admin`, `asdar2026`) son **solo** para la base de demostración.
2. **MariaDB solo local:** en `my.ini` de MariaDB, `bind-address=127.0.0.1`. Así la base no se ve desde la red.
3. **Firewall de Windows:** permitir el puerto 8000 solo en red **privada**. Si nadie más usa el programa desde otro PC, ponga `ESCUCHAR_EN=127.0.0.1` en `.env`.
4. **Cloudflare Tunnel** con las reglas de `INSTALACION_OFICINA.md` (solo `/app-lecturas`, `/api`, `/portal`). Opcional pero recomendado: activar **Cloudflare WAF** y **Bot Fight Mode** (gratis) en el dominio.
5. **Respaldos cifrados:** la memoria USB de respaldos con **BitLocker To Go** (contienen datos personales). Pruebe restaurar un respaldo cada tres meses.
6. **Disco del PC** con BitLocker si el PC lo permite, y Windows actualizado.
7. **`.env` nunca** en GitHub, WhatsApp ni correo. Si se filtra, cambie `SECRET_KEY` (todos tendrán que volver a entrar) y la clave de la base.
8. **Actualizar librerías** cada pocos meses: `pip install -U -r requirements.txt` y `pip-audit -r requirements.txt`.
9. **Revisar la auditoría** (Reportes → Auditoría) una vez al mes: entradas fallidas, anulaciones, cambios de tarifas.

## Ley 1581 (protección de datos personales)

- El sistema solo pide los datos necesarios para facturar (documento, nombre, dirección, teléfono opcional).
- El portal muestra un aviso de tratamiento de datos; ASDAR debe tener su **política de tratamiento** publicada (puede ir en la página web).
- Las fotos de medidores quedan en `datos/fotos` dentro del PC de la oficina y no se publican.
- Para la demostración se usan **solo datos inventados**.
