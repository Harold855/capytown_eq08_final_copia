"""Adaptador ROS 2 local. El enlace de mensajes propios se inyecta desde la plantilla."""
from collections import deque
from math import atan2, degrees
from threading import Condition, Event, Thread
from time import monotonic

from app_equipo.geometria import finitos
from ..nucleo.navegacion import Marco
from ..nucleo.plantilla import Estado
from ..nucleo.seguimiento import Seguimiento
from ..nucleo.tipos import FalloDeCarrera, SolicitudNoEnviada


class RosDelCurso:
    def __init__(self, nodo, equipo, conexion, vision, conectar_puente, reloj=monotonic):
        # Los módulos ROS se importan al levantar el adaptador físico.
        from cv_bridge import CvBridge
        from geometry_msgs.msg import Twist
        from nav_msgs.msg import Odometry
        from rclpy.qos import qos_profile_sensor_data
        from sensor_msgs.msg import Image
        from ..vision import CamaraDock, ObservadorAprilTag

        self.nodo, self.equipo, self.reloj = nodo, equipo, reloj
        self._cv, self._Twist = CvBridge(), Twist
        self._datos = Condition()
        self._pose = deque(maxlen=128)
        self._imagenes = deque(maxlen=30)
        self._sellos = {}
        self._odom, self._parar, self._imu, self._bateria = None, Event(), None, None
        self.mensajes, self.fallos_mensajes, self._ultimo_msg = None, 0, {}
        self.fallos_lazos, self.video = {}, None
        self._tanda, self._condiciones, self._enlace = None, (False, False, False), None
        self._tanda_admitida = None
        self._estaciones, self._ids = {}, set()
        self._pendiente, self._respuesta = None, None
        self._plazo = conexion["plazo_io_s"]
        self._plazo_cambio = conexion["plazo_intercambio_s"]
        self._plazo_enlace = conexion["plazo_enlace_s"]
        self._lineal_quieto = conexion["lineal_quieto_m_s"]
        self._angular_quieto = conexion["angular_quieto_rad_s"]
        valores = (self._plazo, self._plazo_cambio, self._plazo_enlace,
                   self._lineal_quieto, self._angular_quieto)
        if not finitos(*valores) or min(valores) <= 0:
            raise ValueError("Los plazos y umbrales de ROS deben ser positivos")
        for clave in ("odom", "imagen", "entrada_mux"):
            topico = conexion[clave]
            if not isinstance(topico, str) or not topico.startswith("/") or topico == "/":
                raise ValueError("Configurar el tópico ROS resuelto de " + clave)
        self._topico_twist = conexion["entrada_mux"]
        # "origen" usa el sello del mensaje; "llegada" la hora local de recepción (relojes distintos).
        self._sellos_de = conexion.get("sellos", "origen")
        if self._sellos_de not in ("origen", "llegada"):
            raise ValueError("sellos debe ser origen o llegada")
        self.descartes = {}

        camaras = {int(n[1:]): CamaraDock(**({k: v for k, v in vision.items()
                   if k not in ("estaciones", "rafaga")} | datos))
                   for n, datos in vision["estaciones"].items()}
        if set(camaras) != {1, 2, 3, 4}:
            raise ValueError("La cámara necesita configuración para las cuatro estaciones")
        self._observador = ObservadorAprilTag(camaras, self._capturas, **vision.get("rafaga", {}))
        self._publicador_twist = nodo.create_publisher(Twist, self._topico_twist, 10)
        nodo.create_subscription(Odometry, conexion["odom"], self._odometria, qos_profile_sensor_data)
        nodo.create_subscription(Image, conexion["imagen"], self._imagen, qos_profile_sensor_data)
        self._puente = conectar_puente(nodo, self)
        self._suscribir_sensores(nodo, conexion, qos_profile_sensor_data)
        self._evidencia = None
        if conexion.get("publicar_evidencia", True):
            from .publicaciones import PublicacionesEvidencia
            self._evidencia = PublicacionesEvidencia(nodo)
        self._reset_tf = None
        if conexion.get("reset", "tf") == "tf":
            from .tf_mapa_odom import PublicadorMapaOdom
            self._reset_tf = PublicadorMapaOdom(nodo, conexion["marcos"], verificar=conexion.get("verificar_tf", True))

    def _suscribir_sensores(self, nodo, conexion, qos):
        """IMU y batería son opcionales: sin tópico configurado, sensores.csv deja esas columnas vacías."""
        if conexion.get("imu"):
            from sensor_msgs.msg import Imu
            nodo.create_subscription(Imu, conexion["imu"], self._recibir_imu, qos)
        if conexion.get("bateria"):
            tipo = conexion.get("bateria_tipo", "BatteryState")
            if tipo == "BatteryState":
                from sensor_msgs.msg import BatteryState as Tipo
                leer = lambda m: m.percentage
            elif tipo == "UInt16":
                from std_msgs.msg import UInt16 as Tipo
                leer = lambda m: float(m.data)
            else:
                raise ValueError("bateria_tipo debe ser BatteryState o UInt16")
            nodo.create_subscription(Tipo, conexion["bateria"], lambda m: self._recibir_bateria(leer(m)), qos)

    def _recibir_imu(self, m):
        a, g = m.linear_acceleration, m.angular_velocity
        if finitos(a.x, a.y, a.z, g.z):
            with self._datos:
                self._imu = (self.reloj(), a.x, a.y, a.z, g.z)

    def _recibir_bateria(self, valor):
        if finitos(valor):
            with self._datos:
                self._bateria = (self.reloj(), valor)

    def _msg(self, direccion, topico, carga, solo_cambios=False):
        """Entrega un mensaje al registro (mensajes.csv y estado del tablero); nunca afecta al control."""
        if self.mensajes is None:
            return
        if solo_cambios and self._ultimo_msg.get(topico) == carga:
            return
        self._ultimo_msg[topico] = carga
        try:
            self.mensajes(direccion, topico, carga)
        except Exception:
            self.fallos_mensajes += 1

    def _captura_local(self, msg, fuente):
        sello = msg.header.stamp
        nanos = sello.sec * 10**9 + sello.nanosec
        if self._sellos_de == "llegada" or nanos == 0:  # sin sello fiable: hora de llegada
            return self.reloj()
        edad = (self.nodo.get_clock().now().nanoseconds - nanos) / 1e9
        if 0 <= edad <= self._plazo and nanos > self._sellos.get(fuente, 0):
            self._sellos[fuente] = nanos
            return self.reloj() - edad
        self.descartes[fuente] = self.descartes.get(fuente, 0) + 1
        return None

    def _agregar(self, cola, instante, valor):
        with self._datos:
            if instante is not None and (not cola or instante > cola[-1][0]):
                cola.append((instante, valor))
                self._datos.notify_all()

    def _odometria(self, msg):
        v = msg.twist.twist
        valores = (v.linear.x, v.linear.y, v.angular.z)
        if finitos(*valores):
            quieto = (abs(v.linear.x) <= self._lineal_quieto and abs(v.linear.y) <= self._lineal_quieto
                      and abs(v.angular.z) <= self._angular_quieto)
            instante = self._captura_local(msg, "odom")
            self._agregar(self._pose, instante, quieto)
            q, p = msg.pose.pose.orientation, msg.pose.pose.position
            yaw = degrees(atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z)))
            if instante is not None and finitos(p.x, p.y, yaw):
                with self._datos:
                    self._odom = (instante, p.x, p.y, yaw, v.linear.x, v.angular.z)

    def _imagen(self, msg):
        instante = self._captura_local(msg, "imagen")
        if self.video is not None:
            self.video.cuadro(self._cv.imgmsg_to_cv2(msg, "bgr8"), self.reloj() if instante is None else instante)
        if instante is not None:
            self._agregar(self._imagenes, instante, self._cv.imgmsg_to_cv2(msg, "mono8"))

    def actualizar_carrera(self, tanda, en_carrera, verde, turno):
        with self._datos:
            if self._tanda != tanda:
                self._estaciones.clear()
                self._invalidar_seguimiento()
            self._tanda, self._condiciones = tanda, (en_carrera, verde, turno)
            self._msg("rx", "granprix/carrera/bandera", {"bandera": "verde" if verde else "roja"}, True)
            self._msg("rx", f"granprix/eq{self.equipo:02d}/turno", {"autorizado": turno}, True)
            if not self.estado().habilitado():
                self._invalidar_seguimiento()
            self._datos.notify_all()

    def actualizar_enlace(self, conectado):
        with self._datos:
            vencido = self._enlace is not None and self.reloj() - self._enlace > self._plazo_enlace
            if conectado is not True or vencido:
                self._estaciones.clear()
                self._condiciones = (False, False, False)
                self._invalidar_seguimiento()
            self._enlace = self.reloj() if conectado is True else None
            self._msg("rx", "granprix/enlace", {"conectado": conectado is True}, True)
            self._datos.notify_all()

    def _invalidar_seguimiento(self):
        if self._pendiente is not None:
            self._pendiente.actualizar(None)

    def actualizar_estacion(self, tanda, estacion, estado):
        with self._datos:
            if tanda != self._tanda or tanda is None:
                return
            self._estaciones[estacion] = estado
            self._msg("rx", f"granprix/estacion/{estacion}/estado", {"estado": estado}, True)
            if self._pendiente is not None and estacion == self._pendiente.estacion:
                self._pendiente.actualizar(estado)
            self._datos.notify_all()

    def actualizar_resultado(self, tanda, estacion, equipo, ok, pieza, identificador,
                             *, historial_ordenado=False):
        """El puente deduplica por identidad de publicación y acredita causalidad si puede."""
        with self._datos:
            p = self._pendiente
            clave = (estacion, equipo, identificador)
            repetido = clave in self._ids
            if identificador is not None and equipo == self.equipo:
                self._ids.add(clave)
            if (p is None or self._respuesta is not None or tanda != self._tanda
                    or estacion != p.estacion or equipo != p.equipo or repetido):
                return
            completo = (historial_ordenado is True and identificador is not None
                        and self.estado().habilitado())
            self._respuesta = p.resultado(self.reloj(), ok, pieza, completo)
            self._msg("rx", f"granprix/estacion/{estacion}/resultado", {"equipo": equipo, "ok": ok, "pieza_dejo": pieza})
            self._datos.notify_all()

    def publicar_carrito(self, canal, carga):
        """Entrega al puente oficial un mensaje del carrito (evento, vuelta o telemetria)."""
        self._msg("tx", f"granprix/eq{self.equipo:02d}/{canal}", carga)
        self._puente.publicar_carrito(canal, carga)

    def _lazo(self, nombre, periodo_s, accion):
        def correr():
            while not self._parar.wait(periodo_s):
                try:
                    accion()
                except Exception:
                    self.fallos_lazos[nombre] = self.fallos_lazos.get(nombre, 0) + 1
        hilo = Thread(target=correr, name=nombre, daemon=True)
        hilo.start()
        return hilo

    def _odom_fresca(self):
        with self._datos:
            o = self._odom
        return o if o is not None and self.reloj() - o[0] <= self._plazo else None

    def iniciar_telemetria(self, comunicador, periodo_s=.25):
        """Publica la pose y la velocidad a ≤ 5 Hz; Race Control da por offline al carro tras 3 s sin telemetría."""
        if not finitos(periodo_s) or periodo_s < .2:
            raise ValueError("La telemetría no puede superar 5 Hz")
        self._parar.clear()

        def enviar():
            o = self._odom_fresca()
            if o is not None:
                with self._datos:
                    bateria = None if self._bateria is None else self._bateria[1]
                comunicador.telemetria({"x": o[1], "y": o[2], "yaw_deg": o[3], "w_rad_s": o[5]}, bateria=bateria, velocidad=o[4])
        self._lazo("telemetria", periodo_s, enviar)

    def iniciar_sensores(self, registro, periodo_s=.1):
        """Una fila de sensores.csv cada `periodo_s` (10 Hz por defecto) con odometría, IMU y batería."""
        self._parar.clear()

        def anotar():
            o = self._odom_fresca()
            if o is None:
                return
            with self._datos:
                imu, bat = self._imu, self._bateria
            registro.sensor(dict(ts=registro.pared(), x=o[1], y=o[2], th_deg=o[3], v=o[4], w=o[5],
                                 **({"ax": imu[1], "ay": imu[2], "az": imu[3], "gz": imu[4]} if imu else {}),
                                 **({"bateria": bat[1]} if bat else {})))
        self._lazo("sensores", periodo_s, anotar)

    def detener(self):
        self._parar.set()

    def estado(self):
        with self._datos:
            fresco = self._enlace is not None and self.reloj() - self._enlace <= self._plazo_enlace
            tanda_correcta = (self._tanda is not None
                              and self._tanda_admitida in (None, self._tanda))
            condiciones = self._condiciones if tanda_correcta else (False, False, False)
            return Estado(*condiciones, fresco)

    def estado_estacion(self, estacion):
        with self._datos:
            return self._estaciones.get(estacion) if self.estado().enlace_vigente else None

    def twist(self, topico, lineal, angular):
        if topico != self._topico_twist:
            raise ValueError("Mando fuera de la entrada configurada del mux")
        msg = self._Twist()
        msg.linear.x, msg.angular.z = float(lineal), float(angular)
        with self._datos:
            if (lineal or angular) and not self.estado().habilitado():
                raise FalloDeCarrera("Permiso revocado antes del mando")
            self._publicador_twist.publish(msg)

    def primer_movimiento_desde(self, instante):
        with self._datos:
            return next((t for t, quieto in self._pose if t >= instante and not quieto), None)

    def confirmado_quieto(self, desde):
        def confirmado():
            lecturas = [(t, quieto) for t, quieto in self._pose if t >= desde]
            if len(lecturas) >= 2 and all(quieto for _, quieto in lecturas[-2:]):
                inicio = next((i for i, (_, quieto) in enumerate(reversed(lecturas)) if not quieto),
                              len(lecturas))
                return lecturas[-inicio][0]
            return None
        return self._esperar(confirmado, self._plazo, "reposo")

    def _esperar(self, leer, plazo, detalle, *, exigir_permiso=True):
        limite = self.reloj() + plazo
        with self._datos:
            while True:
                if exigir_permiso and not self.estado().habilitado():
                    raise FalloDeCarrera("Permiso revocado durante " + detalle)
                restante = limite - self.reloj()
                if restante < 0:
                    raise TimeoutError("Sin confirmación de " + detalle)
                valor = leer()
                if valor is not None:
                    return valor
                if restante == 0:
                    raise TimeoutError("Sin confirmación de " + detalle)
                self._datos.wait(min(.05, restante))

    def _capturas(self, desde):
        limite = self.reloj() + self._plazo
        while limite > self.reloj():
            def siguiente():
                return next(((t, img) for t, img in self._imagenes if t > desde), None)
            try:
                desde, imagen = self._esperar(siguiente, limite - self.reloj(), "imagen")
            except TimeoutError:
                return
            yield desde, imagen

    def observacion(self, estacion, desde):
        try:
            lectura = self._observador.observacion(estacion, desde)
            if self._evidencia is not None:
                self._evidencia.tag_pose(estacion, lectura.pose)
            return lectura
        except Exception as error:
            if self.descartes:  # relojes desfasados o sello fuera de plazo
                raise type(error)(f"{error}. Mensajes descartados por sello: {self.descartes}") from error
            raise

    def cambio_en_turno(self, estacion, pose, trae, *, sin_estado=False):
        with self._datos:
            estado = self.estado_estacion(estacion)
            if not self.estado().habilitado() or not (estado == "ESPERANDO" or sin_estado and estado is None):
                raise SolicitudNoEnviada("Estación o permiso cambió antes de publicar")
            if self._pendiente is not None:
                raise FalloDeCarrera("Ya hay una solicitud en curso")
            self._pendiente = Seguimiento(estacion, self.equipo, self.reloj(), estado)
            self._respuesta = None
            # La publicación del puente es breve. Los callbacks entran al salir del candado.
            self._msg("tx", f"granprix/estacion/{estacion}/solicitud",
                      {"equipo": self.equipo, "dock": estacion, "pose": {"dx": pose.dx, "dy": pose.dy, "dth": pose.dth},
                       "pieza_trae": trae})
            try:
                self._puente.publicar_solicitud(estacion, self.equipo, pose, trae)
            except Exception:
                self._pendiente = None
                raise
        try:
            return self._esperar(lambda: self._respuesta, self._plazo_cambio, "intercambio")
        finally:
            with self._datos:
                self._pendiente = self._respuesta = None

    def _odom_en_reposo(self):
        """Última odometría con el robot quieto (dos muestras seguidas), tal como la usa el reset."""
        def leer():
            if self._odom is not None and len(self._pose) >= 2 and all(q for _, q in list(self._pose)[-2:]):
                return Marco(*self._odom[1:4])
        return self._esperar(leer, self._plazo, "odometría en reposo")

    def aplicar_reset(self, pose):
        if self._reset_tf is not None:
            return self._reset_tf.aplicar(pose, self._odom_en_reposo(), self._plazo)
        futuro = self._puente.reset(pose)
        if futuro is None:
            return None
        terminado = self._esperar(lambda: futuro if futuro.done() else None, self._plazo, "reset")
        return terminado.result() is True

    def esperar_inicio(self, plazo):
        with self._datos:
            self._tanda_admitida = self._esperar(
                lambda: self._tanda if self.estado().habilitado() else None, plazo,
                "inicio autorizado", exigir_permiso=False)
