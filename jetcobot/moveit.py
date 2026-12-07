"""Planifica con MoveIt 2 (servicios IK, FK, camino cartesiano y validez); sirve de validador de poses, no ejecuta en el brazo real."""
from contextlib import contextmanager  # abrir_moveit se usa con `with`
from copy import deepcopy  # copias de estados articulares sin alterar el original
from dataclasses import dataclass
from math import ceil, cos, radians, sin  # ceil: pasos de interpolación; cos/sin: cuaternión
from time import monotonic

from app_equipo.geometria import finitos
from app_equipo.puerto import comprobar_envio  # plazo e interrupción antes de cada llamada


@dataclass(frozen=True)
# Un tramo planificado: destino, articulaciones, estados inicial/final y trayectoria.
# modo/fraccion: se anota si el tramo fue recto («cartesiano») o articular.
class TramoPlaneado:
    punto: object
    articulaciones: tuple
    inicio: tuple
    fin: tuple
    trayectoria: object
    modo: str = "cartesiano"   # "articular" si el camino recto no era alcanzable en una sola configuración
    fraccion: float = 1.       # fracción cartesiana que logró MoveIt (<1 solo en tramos articulares)


# Posiciones articulares (rad) de las articulaciones pedidas.
def posiciones(estado, nombres):
    j = estado.joint_state
    if len(j.name) != len(j.position) or len(set(j.name)) != len(j.name):
        raise ValueError("Estado articular incompleto o duplicado")
    q = dict(zip(j.name, j.position))
    if any(n not in q or not finitos(q[n]) for n in nombres):
        raise ValueError("Faltan posiciones finitas de las articulaciones del grupo")
    return tuple(q[n] for n in nombres)


# ¿Dos configuraciones articulares están a menos de `tolerancia`?
def cercanas(a, b, tolerancia):
    return len(a) == len(b) and all(abs(x-y) <= tolerancia for x,y in zip(a,b))


# Alarga los tiempos de la trayectoria por `factor` (escala de velocidad).
def temporizar(muestras, factor):
    anterior = -1
    for punto in muestras:
        t = punto.time_from_start
        nanos = t.sec * 10**9 + t.nanosec
        if nanos < 0 or nanos <= anterior:
            raise ValueError("MoveIt devolvió una trayectoria sin tiempos crecientes")
        anterior = nanos
        if factor != 1:
            t.sec, t.nanosec = divmod(round(nanos / factor), 10**9)
            punto.velocities = [v * factor for v in punto.velocities]
            punto.accelerations = [a * factor**2 for a in punto.accelerations]


# Tramos solo verticales (subir/bajar) nunca se resuelven por espacio articular.
def solo_z(a, b):
    """True si ir de `a` a `b` solo cambia la altura: esos tramos nunca deben cambiar de configuración del brazo."""
    return (a is not None and a.rx == b.rx and a.ry == b.ry
            and all(abs(u - v) < 1e-6 for u, v in ((a.x, b.x), (a.y, b.y), (a.yaw, b.yaw))))


# Punto del equipo -> mensaje Pose de ROS.
def pose_ros(punto, inclinacion, tipo):
    rx, ry = (punto.rx, punto.ry) if punto.rx is not None else inclinacion
    if not finitos(rx, ry):
        raise ValueError("Falta la inclinación del TCP")
    a, b, c = (radians(g) / 2 for g in (rx, ry, punto.yaw))
    cr, cp, cy = cos(a), cos(b), cos(c)
    sr, sp, sy = sin(a), sin(b), sin(c)
    p = tipo()
    p.position.x, p.position.y, p.position.z = punto.x, punto.y, punto.z
    p.orientation.x = sr*cp*cy - cr*sp*sy
    p.orientation.y = cr*sp*cy + sr*cp*sy
    p.orientation.z = cr*cp*sy - sr*sp*cy
    p.orientation.w = cr*cp*cy + sr*sp*sy
    return p


class _Pose:
    def __init__(self):
        self.position = type("P", (), {})()
        self.orientation = type("O", (), {})()


# Orientación (rx, ry, rz) -> cuaternión, igual que usa el firmware.
def cuaternion(punto, inclinacion):
    """(x, y, z, w) con el que se envía `punto` a MoveIt: la misma convención que usan IK y caminos cartesianos."""
    p = pose_ros(punto, inclinacion, _Pose)
    o = p.orientation
    return o.x, o.y, o.z, o.w


# Campos de moveit.json que no pueden quedar sin medir.
CLAVES = ("grupo", "base", "tcp", "envolvente_adjunta")


# Revisa moveit.json sin ROS: grupo, articulaciones, TCP, envolvente y límites.
def validar_datos(datos):
    """Comprueba configuracion/moveit.json sin ROS; lanza ValueError si falta algo por completar o medir."""
    numeros = [datos[k] for k in ("paso_m", "salto_max_rad", "escala_velocidad", "plazo_s", "tolerancia_articular_rad")]
    reserva = datos.get("reserva_s", 0.)
    articulaciones = datos["articulaciones"]
    permitir = datos.get("permitir_articular", False)
    if not isinstance(permitir, bool):
        raise ValueError("permitir_articular debe ser true o false")
    if permitir:
        paso, velocidad = datos.get("paso_articular_rad"), datos.get("velocidad_articular_rad_s")
        if not finitos(paso, velocidad) or paso <= 0 or velocidad <= 0 or paso > datos["salto_max_rad"]:
            raise ValueError("Con permitir_articular hay que medir velocidad_articular_rad_s y fijar "
                             "0 < paso_articular_rad <= salto_max_rad")
    if (not all(isinstance(datos[k], str) and datos[k].strip() for k in CLAVES)
            or not datos["objetos_requeridos"] or len(articulaciones) != 6 or len(set(articulaciones)) != 6
            or not finitos(*numeros, reserva) or min(numeros) <= 0 or reserva < 0 or datos["escala_velocidad"] > 1):
        raise ValueError("Completar el grupo, TCP, articulaciones, escena y parámetros de MoveIt")


# Cliente de los servicios de move_group (IK, FK, camino cartesiano, validez de estado, escena).
class PlanificadorMoveIt:
    reserva = 0.   # segundos que se reservan al ejecutar para la pinza
    articular = False   # si MoveIt no halla el camino recto, ir por espacio articular (IK sembrada + muestras validadas)
    girar = None   # función(timeout_s) que deja avanzar a un executor ajeno; sin ella se usa rclpy.spin_once

    # nodo: nodo ROS 2; datos: moveit.json; inclinacion: (rx, ry) de la herramienta; girar: spin de un executor ajeno.
    def __init__(self, nodo, datos, inclinacion, girar=None):
        from geometry_msgs.msg import Pose
        from moveit_msgs.msg import PlanningSceneComponents, RobotTrajectory
        from moveit_msgs.srv import (GetCartesianPath, GetPlanningScene, GetPositionFK, GetPositionIK,
                                     GetStateValidity)
        from trajectory_msgs.msg import JointTrajectoryPoint

        validar_datos(datos)
        self.girar, self.reserva = girar, datos.get("reserva_s", 0.)
        self.nodo, self.inclinacion, self.pose = nodo, inclinacion, Pose
        self.grupo, self.base, self.tcp = (datos[k] for k in ("grupo", "base", "tcp"))
        self.objetos = frozenset(datos["objetos_requeridos"])
        self.envolvente = datos["envolvente_adjunta"]
        self.articulaciones = tuple(datos["articulaciones"])
        self.articular = datos.get("permitir_articular", False)
        self.paso_articular, self.velocidad_articular = (datos.get(k) for k in ("paso_articular_rad", "velocidad_articular_rad_s"))
        self._tipos_tray = (RobotTrajectory, JointTrajectoryPoint)
        self.paso_m, self.salto, self.escala, self.plazo, self.tolerancia = (
            datos[k] for k in ("paso_m", "salto_max_rad", "escala_velocidad", "plazo_s", "tolerancia_articular_rad"))
        self._componentes = (PlanningSceneComponents.ROBOT_STATE |
                            PlanningSceneComponents.ROBOT_STATE_ATTACHED_OBJECTS |
                            PlanningSceneComponents.WORLD_OBJECT_GEOMETRY |
                            PlanningSceneComponents.ALLOWED_COLLISION_MATRIX |
                            PlanningSceneComponents.LINK_PADDING_AND_SCALING |
                            PlanningSceneComponents.OCTOMAP |
                            PlanningSceneComponents.TRANSFORMS)
        servicios = {"escena": GetPlanningScene, "ik": GetPositionIK, "tramo": GetCartesianPath,
                     "estado": GetStateValidity, "fk": GetPositionFK}
        self._servicios = {k: (tipo, nodo.create_client(tipo, datos["servicios"][k]))
                           for k, tipo in servicios.items()}

    # Construye la petición vacía de un servicio.
    def _peticion(self, servicio):
        return self._servicios[servicio][0].Request()

    # Llama a un servicio con plazo y cancelación.
    def _servicio(self, servicio, peticion, limite, cancelar):
        import rclpy

        _, cliente = self._servicios[servicio]
        while True:
            restante = limite - monotonic()
            if restante <= 0:
                raise TimeoutError(f"Servicio MoveIt no disponible dentro del plazo: {servicio}")
            comprobar_envio(restante, cancelar)
            if cliente.wait_for_service(timeout_sec=min(.05, restante)):
                break
        comprobar_envio(limite - monotonic(), cancelar)
        futuro = cliente.call_async(peticion)
        try:
            while not futuro.done():
                restante = limite - monotonic()
                comprobar_envio(restante, cancelar)
                if self.girar is not None:
                    self.girar(min(.05, restante))
                else:
                    rclpy.spin_once(self.nodo, timeout_sec=min(.05, restante))
            comprobar_envio(limite - monotonic(), cancelar)
            return futuro.result()
        finally:
            if not futuro.done():
                cliente.remove_pending_request(futuro)

    @staticmethod
    # Resumen de la escena de colisión (huella de objetos).
    def geometria_escena(escena):
        return (escena.world, escena.robot_state.attached_collision_objects,
                escena.allowed_collision_matrix, escena.link_padding, escena.link_scale, escena.fixed_frame_transforms)

    # Lee la escena de move_group y comprueba los objetos requeridos y la envolvente.
    def leer_escena(self, limite, cancelar):
        req = self._peticion("escena")
        req.components.components = self._componentes
        escena = self._servicio("escena", req, limite, cancelar).scene
        presentes = {o.id for o in escena.world.collision_objects}
        adjuntos = {o.object.id for o in escena.robot_state.attached_collision_objects}
        if not self.objetos <= presentes or self.envolvente not in adjuntos:
            raise ValueError("Faltan objetos de la estación o la envolvente adjunta de pinza y pieza")
        posiciones(escena.robot_state, self.articulaciones)
        return escena

    # Pose del TCP del modelo para ángulos q (rad).
    def fk_tcp(self, escena, q, limite, cancelar=None):
        """Pose del TCP según el modelo para las articulaciones `q` (rad): ((x, y, z) en m, (x, y, z, w))."""
        estado = deepcopy(escena.robot_state)
        self._aplicar_articulaciones(estado, self.articulaciones, tuple(q))
        req = self._peticion("fk")
        req.header.frame_id = self.base
        req.fk_link_names = [self.tcp]
        req.robot_state = estado
        r = self._servicio("fk", req, limite, cancelar)
        if r.error_code.val != 1 or len(r.pose_stamped) != 1:
            raise ValueError("MoveIt no calculó la cinemática directa del TCP")
        p = r.pose_stamped[0]
        if p.header.frame_id not in ("", self.base):
            raise ValueError(f"La cinemática directa llegó en el marco {p.header.frame_id}, no en {self.base}")
        o = p.pose.orientation
        return (p.pose.position.x, p.pose.position.y, p.pose.position.z), (o.x, o.y, o.z, o.w)

    # ¿El estado es válido (sin colisión ni autocolisión)?
    def _valido(self, estado, limite, cancelar):
        req = self._peticion("estado")
        req.robot_state, req.group_name = estado, self.grupo
        if self._servicio("estado", req, limite, cancelar).valid is not True:
            raise ValueError("Estado articular inválido o en colisión")

    # Cinemática inversa sin colisiones, sembrada con el estado anterior.
    def _ik(self, semilla, punto, limite, cancelar):
        """Estado articular (RobotState) que alcanza `punto`, sin colisiones, partiendo de la semilla `semilla`."""
        req = self._peticion("ik")
        ik = req.ik_request
        ik.group_name, ik.ik_link_name, ik.robot_state = self.grupo, self.tcp, semilla
        ik.avoid_collisions = True
        ik.pose_stamped.header.frame_id = self.base
        ik.pose_stamped.pose = pose_ros(punto, self.inclinacion, self.pose)
        segundos = max(0, int(min(self.plazo, limite-monotonic()) * 1e9))
        ik.timeout.sec, ik.timeout.nanosec = divmod(segundos, 10**9)
        respuesta = self._servicio("ik", req, limite, cancelar)
        if respuesta.error_code.val != 1:
            raise ValueError("MoveIt no halló una IK libre de colisiones")
        return respuesta.solution

    # IK de la pose de reposo (inicio de cada secuencia).
    def resolver_reposo(self, escena, punto, limite, cancelar):
        try:
            solucion = self._ik(escena.robot_state, punto, limite, cancelar)
        except ValueError as error:
            raise ValueError(f"{error} para reposo") from None
        estado = deepcopy(escena.robot_state)
        nombres = self.articulaciones
        self._aplicar_articulaciones(estado, nombres, posiciones(solucion, nombres))
        return estado

    @staticmethod
    # Copia el estado con nuevas posiciones articulares.
    def _aplicar_articulaciones(estado, nombres, nuevas):
        cambios = dict(zip(nombres, nuevas))
        estado.joint_state.position = [cambios.get(n, q) for n,q in
                                       zip(estado.joint_state.name, estado.joint_state.position)]

    # Camino recto del TCP; devuelve trayectoria y fracción lograda (<1 = incompleto).
    def _cartesiano(self, estado, punto, limite, cancelar):
        req = self._peticion("tramo")
        req.header.frame_id = self.base
        req.group_name, req.link_name = self.grupo, self.tcp
        req.start_state = estado
        req.waypoints = [pose_ros(punto, self.inclinacion, self.pose)]
        req.max_step, req.avoid_collisions = self.paso_m, True
        req.jump_threshold = 0.
        if hasattr(req, "revolute_jump_threshold"):
            req.revolute_jump_threshold = self.salto
        escala_nativa = hasattr(req, "max_velocity_scaling_factor")
        if escala_nativa:
            req.max_velocity_scaling_factor = self.escala
            req.max_acceleration_scaling_factor = self.escala
        return self._servicio("tramo", req, limite, cancelar), escala_nativa

    # Alternativa por espacio articular: no conserva la orientación y valida muestra a muestra.
    def _articular(self, estado, punto, limite, cancelar):
        """RobotTrajectory por espacio articular: IK sembrada con `estado` e interpolación lineal en el espacio
        de articulaciones, con cada muestra validada contra colisiones. El TCP NO sigue una recta."""
        nombres = self.articulaciones
        inicio = posiciones(estado, nombres)
        fin = posiciones(self._ik(estado, punto, limite, cancelar), nombres)
        delta = max(abs(b - a) for a, b in zip(inicio, fin))
        pasos = ceil(delta / self.paso_articular) if delta > 1e-8 else 0
        tipo_tray, tipo_punto = self._tipos_tray
        tray = tipo_tray()
        tray.joint_trajectory.joint_names = list(nombres)
        muestras = []
        for k in range(max(1, pasos + 1)):
            q = tuple(a + (b - a) * k / pasos for a, b in zip(inicio, fin)) if pasos else inicio
            if k:
                intermedio = deepcopy(estado)
                self._aplicar_articulaciones(intermedio, nombres, q)
                self._valido(intermedio, limite, cancelar)
            m = tipo_punto()
            m.positions = list(q)
            m.time_from_start.sec, m.time_from_start.nanosec = divmod(round(k * delta / max(pasos, 1) / self.velocidad_articular * 1e9), 10**9)
            muestras.append(m)
        tray.joint_trajectory.points = muestras
        return tray

    # Planifica toda la secuencia; la semilla de un tramo es el final del anterior.
    def planificar(self, estado, puntos, limite, cancelar=None):
        """Conserva cada destino. La semilla de un tramo es el final del anterior.

        Cada tramo va en línea recta cartesiana; si MoveIt no la completa (p. ej. porque el destino exige otra
        configuración del brazo) y `permitir_articular` está activo, se resuelve por espacio articular, salvo los
        tramos que solo cambian la altura, que no pueden cambiar de configuración."""
        estado = deepcopy(estado)
        self._valido(estado, limite, cancelar)
        tramos, anterior = [], None
        for i, punto in enumerate(puntos, 1):
            r, escala_nativa = self._cartesiano(estado, punto, limite, cancelar)
            modo, fraccion, escala = "cartesiano", 1., 1. if escala_nativa else self.escala
            if r.error_code.val == 1 and finitos(r.fraction) and r.fraction >= 1.:
                solucion = r.solution
            else:
                mensaje = f"Tramo {i} incompleto. Comprobar colisión o alcance ({r.fraction:.1%})"
                if not self.articular or r.error_code.val != 1 or not finitos(r.fraction):
                    raise ValueError(mensaje)
                if solo_z(anterior, punto):
                    raise ValueError(f"{mensaje}; es un tramo vertical y no se resuelve por articulaciones")
                try:
                    solucion = self._articular(estado, punto, limite, cancelar)
                except ValueError as error:
                    raise ValueError(f"{mensaje}; tampoco hay ruta articular: {error}") from None
                modo, fraccion, escala = "articular", r.fraction, 1.
            trayectoria = solucion.joint_trajectory
            nombres = tuple(trayectoria.joint_names)
            prev = inicio = posiciones(estado, nombres)
            muestras = trayectoria.points
            if (set(nombres) != set(self.articulaciones) or len(nombres) != len(self.articulaciones)
                    or not muestras or not cercanas(inicio, muestras[0].positions, self.tolerancia)):
                raise ValueError(f"Tramo {i} sin estado inicial articular coherente")
            for muestra in muestras:
                q = tuple(muestra.positions)
                if not finitos(*q) or not cercanas(prev, q, self.salto):
                    raise ValueError(f"Salto articular o dato inválido en tramo {i}")
                prev = q
            if len(muestras) == 1:
                # Un destino repetido se conserva como tramo, pero no se manda a ejecutar.
                if not cercanas(inicio, prev, 1e-8):
                    raise ValueError("Trayectoria de una sola muestra fuera del inicio")
            else:
                temporizar(muestras, escala)
            self._aplicar_articulaciones(estado, nombres, prev)
            self._valido(estado, limite, cancelar)
            tramos.append(TramoPlaneado(punto, nombres, inicio, prev, solucion, modo, fraccion))
            anterior = punto
        return tramos


@contextmanager
# Contexto que crea el planificador (y el nodo si no se da) y lo cierra al salir.
def abrir_moveit(datos, inclinacion, nodo=None, girar=None):
    """Planificador sobre `nodo` (si se da) o sobre un nodo propio. Solo inicia y cierra rclpy si lo inició él.

    Dentro de un proceso con su propio executor, pasar `nodo` y `girar` (p. ej. time.sleep): el futuro lo
    completa ese executor y aquí no se llama a spin_once."""
    import rclpy
    from rclpy.node import Node
    inicio = propio = False
    creado = None
    try:
        if not rclpy.ok():
            rclpy.init()
            inicio = True
        if nodo is None:
            nodo = creado = Node("granprix_jetcobot_moveit")
        yield PlanificadorMoveIt(nodo, datos, inclinacion, girar)
    finally:
        if creado is not None:
            creado.destroy_node()
        if inicio:
            rclpy.shutdown()


# Segundos que tardaría la secuencia planificada.
def duracion_s(tramos):
    """Segundos que tardará en ejecutarse la secuencia planificada (suma del tiempo final de cada trayectoria)."""
    total = 0.
    for t in tramos:
        puntos = t.trayectoria.joint_trajectory.points
        if len(puntos) > 1:
            u = puntos[-1].time_from_start
            total += u.sec + u.nanosec / 1e9
    return total


# HIPÓTESIS: ejecuta por un puerto autorizado las trayectorias que aprobó MoveIt (la API oficial no existe aún).
class PuertoConTrayectorias:
    """Ejecuta por el puerto autorizado las mismas trayectorias que aprobó MoveIt."""
    def __init__(self, planificador, puerto_autorizado, caja):
        if any(not callable(getattr(puerto_autorizado, n, None))
               for n in ("estado_articular", "ejecutar_trayectoria", "abrir", "cerrar")):
            raise ValueError("El puerto autorizado debe confirmar estado articular, trayectoria y pinza")
        self.plan, self.puerto, self.caja = planificador, puerto_autorizado, caja
        self._tramos, self._i, self._escena = [], 0, None
        self.duracion_estimada_s = None

    # Espera a que el estado articular sea estable.
    def _posicion_quieta(self, nombres, limite, cancelar):
        comprobar_envio(limite - monotonic(), cancelar)
        q = self.puerto.estado_articular(plazo_s=limite - monotonic(), cancelar=cancelar)
        if not isinstance(q, dict) or any(n not in q or not finitos(q[n]) for n in nombres):
            raise ValueError("El supervisor no confirmó posiciones recientes en reposo")
        comprobar_envio(limite - monotonic(), cancelar)
        return tuple(q[n] for n in nombres)

    # Planifica todo antes de mover y comprueba que cabe en el plazo (suma `reserva_s` de la pinza).
    def validar_recorrido(self, puntos, *, plazo_s=None, cancelar=None):
        self._tramos, self._i, self._escena = [], 0, None
        self.duracion_estimada_s = None
        disponible = self.plan.plazo if plazo_s is None else plazo_s
        plazo = min(disponible, self.plan.plazo)
        comprobar_envio(plazo, cancelar)
        if not self.caja.validar_recorrido(puntos):
            return False
        inicio = monotonic()
        limite = inicio + plazo
        escena = self.plan.leer_escena(limite, cancelar)
        estado = deepcopy(escena.robot_state)
        nombres = self.plan.articulaciones
        self.plan._aplicar_articulaciones(estado, nombres, self._posicion_quieta(nombres, limite, cancelar))
        tramos = self.plan.planificar(estado, puntos, limite, cancelar)
        self.duracion_estimada_s = duracion_s(tramos)
        restante = disponible - (monotonic() - inicio)
        if self.duracion_estimada_s + self.plan.reserva > restante:
            raise ValueError(f"Las trayectorias planificadas duran {self.duracion_estimada_s:.1f} s (más {self.plan.reserva:g} s de pinza) "
                             f"y a la maniobra le quedan {restante:.1f} s: no se mueve el brazo")
        self._tramos = tramos
        self._escena = deepcopy(self.plan.geometria_escena(escena))
        return True

    # Ejecuta el tramo ya planificado y confirma el estado final.
    def mover(self, punto, *, plazo_s=None, cancelar=None):
        plazo = self.plan.plazo if plazo_s is None else plazo_s
        comprobar_envio(plazo, cancelar)
        limite = monotonic() + plazo
        if self._i >= len(self._tramos) or punto != self._tramos[self._i].punto:
            raise ValueError("El punto no corresponde al siguiente tramo planificado")
        tramo = self._tramos[self._i]
        escena = self.plan.leer_escena(limite, cancelar)
        if self.plan.geometria_escena(escena) != self._escena:
            raise ValueError("Cambió la escena después de planificar")
        q = self._posicion_quieta(tramo.articulaciones, limite, cancelar)
        if not cercanas(q, tramo.inicio, self.plan.tolerancia):
            raise ValueError("El brazo se apartó del inicio de la trayectoria validada")
        comprobar_envio(limite - monotonic(), cancelar)
        if len(tramo.trayectoria.joint_trajectory.points) > 1:
            if self.puerto.ejecutar_trayectoria(tramo.trayectoria, plazo_s=limite-monotonic(),
                                               cancelar=cancelar) is not True:
                raise RuntimeError("La trayectoria no se confirmó")
        comprobar_envio(limite - monotonic(), cancelar)
        if not cercanas(self._posicion_quieta(tramo.articulaciones, limite, cancelar),
                        tramo.fin, self.plan.tolerancia):
            raise RuntimeError("El brazo no confirmó el estado articular final")
        self._i += 1
        return True

    # Delegan en el puerto autorizado.
    def abrir(self, **opciones):
        comprobar_envio(opciones.get("plazo_s"), opciones.get("cancelar"))
        return self.puerto.abrir(**opciones)

    def cerrar(self, **opciones):
        comprobar_envio(opciones.get("plazo_s"), opciones.get("cancelar"))
        return self.puerto.cerrar(**opciones)
