#!/usr/bin/env python3
"""Canales de Telegram de Adrian (@chollofino y @precioridiculo): publica solo lo de cada día.

Lo ejecuta el taller .github/workflows/telegram.yml cada 10 minutos, de 10:00 a 22:45 (hora de Canarias), en un
bucle que se encadena solo (el cron de GitHub fallaba: solo lo lanzaba 2-4 veces al día). Necesita la variable de
entorno TELEGRAM_BOT_TOKEN (secreto del repo chollofino). Desde la raíz del repo:

  python3 _herramientas/telegram.py comprobar
      Dice si el bot existe y si puede publicar en los dos canales. No publica nada.

  python3 _herramientas/telegram.py publicar CARPETA [COLA_PR] [WEB_PR]
      CARPETA es la rama «telegram» de este repo: cola.json (vídeos de Chollo Fino que apunta la tarea diaria de
      redes) y publicado.json (lo ya publicado, lo escribe este script). COLA_PR es cola.json de la rama «telegram»
      del repo Precioridiculo- (vídeos de Precio Ridículo).

Qué se publica:
  · Vídeos de la cola (los mismos que van a las redes), a su hora o en cuanto pase, solo los del día.
  · @precioridiculo: los cupones de AliExpress en vigor (cupones.json de la web), en un mensaje a las 12:30 los días
    en que la lista de códigos cambia (con enlace a elprecioridiculo.com/cupones/).
  · Mensajes sueltos de la cola (piezas con "tipo": "mensaje"): {"id", "fecha", "hora", "tipo": "mensaje",
    "texto" (HTML de Telegram), "fijar": true (opcional: lo fija arriba del canal)}. Para avisos como el del 11.11.
  · @precioridiculo: cada oferta de hoy de elprecioridiculo.com (y las de ayer que aún no hayan salido), AliExpress
    con precio ≈ y Hacoo; nunca las que llevan "solo_web": true, como las de Joom; con su pin de Ridi
    o la foto de la tienda y, mientras PR_ENLACE_DIRECTO sea False, el enlace a su ficha en la web (#oferta-N);
    con True, el enlace de Admitad con subid=tg; WEB_PR es index.html de esa web (rama main).
  · @chollofino: además, cada oferta de hoy de la web (OFERTAS de index.html) con su foto de Fino (el pin de
    public/chollofino/pines/AAAA-MM-DD-cf-pines/n<numero>.jpg) y el enlace con el ID chollofinotg-21. Las ofertas de
    los dos canales se reparten por igual de 11:00 a 22:30 (hora de Canarias): a cada hora le toca su parte del total
    del día. Una oferta que ya sale sola en un vídeo «chollo» de hoy no se repite, y un
    mismo ASIN no se publica dos veces en 5 días.

Canal grande (2 dic 2026): el canal de chollos que compró Adrian (unos 6.000 miembros; antes «Dop Bets», desde el
  3 dic 2026 «Chollos Ridículos 🔥 Ofertas Amazon y AliExpress», @chollosridiculos) recibe además una copia de
  todo lo que sale en @chollofino y @precioridiculo (vídeos, ofertas y cupones; no los mensajes sueltos), con una
  línea arriba que dice la tienda (🟢 Amazon / 🟡 AliExpress o Hacoo, con aviso de envío). Las copias van a una cola
  (grande_cola en publicado.json) y salen como mucho MAX_GRANDE_POR_VEZ por pase, para no soltar diez de golpe.
  Los dos canales de siempre funcionan igual que antes. Se enciende poniendo su @ en CANAL_GRANDE (vacío = apagado);
  el bot tiene que ser administrador del canal con permiso para publicar.
  Resumen semanal (3 dic 2026): los domingos desde las 20:30, un mensaje solo en el canal grande con los 5 chollos
  de Amazon y los 5 de AliExpress con más descuento de los últimos 7 días que salieron en su canal y siguen en la web
  (como mucho 2 por categoría). Amazon sin precio (se mira el de hoy); AliExpress con el ≈ del día y enlace a la web.
Temu (3 dic 2026): el código de afiliado de Adrian (TEMU_CODIGO) sale en el canal grande y en @precioridiculo el día
  del alta y después los miércoles desde las 18:00, con el aviso de publicidad arriba (regla de Temu).

Formato de cola.json: {"piezas": [{"id": "2026-11-11-cf-dia-rowenta", "fecha": "2026-11-11", "hora": "13:30",
  "url": "https://shorts.todo-picks-academy.pages.dev/chollofino/shorts/<id>.mp4", "titulo": "<gancho>",
  "numeros": [31]}]}. En Precio Ridículo, en vez de "numeros", "texto" (1-2 frases) y, solo en fase 2, "enlace"
  (enlace de afiliado de Hacoo). Precio, enlace con ID, #publi y pie los pone este script.

Con la variable SIMULAR=1 no se manda nada: enseña los mensajes (para probar).
"""
import datetime
import html
import json
import math
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
from paginas import RAIZ, leer_datos, euros, dto  # noqa: E402

CANALES = {"chollofino": "@chollofino", "precioridiculo": "@precioridiculo"}
TAG = "chollofinotg-21"
PINES = "https://shorts.todo-picks-academy.pages.dev/chollofino/pines/{fecha}-cf-pines/n{numero}.jpg"
PINES_PR = "https://shorts.todo-picks-academy.pages.dev/precioridiculo/pines/{fecha}-pr-pines/n{numero}.jpg"
INICIO_OFERTAS, FIN_OFERTAS = 11 * 60, 22 * 60 + 30   # minutos del día, hora de Canarias
MAX_OFERTAS_POR_VEZ = 4   # el taller pasa cada 10 minutos (bucle de telegram.yml); esto solo limita los acelerones
PASO_MIN = 10             # cada cuánto pasa el taller: sirve para repartir las ofertas a lo largo del día
ESPERAR_FOTO_HASTA = 13 * 60  # si el pin aún no está, la oferta espera; desde las 13:00 sale sin él
MAX_VIDEOS_POR_VEZ = 2
DIAS_SIN_REPETIR_ASIN = 5
ZONA = ZoneInfo("Atlantic/Canary")
# Canal grande: su @ (o su id -100…, si es privado). Vacío = apagado. La variable de entorno es solo para pruebas.
CANAL_GRANDE = os.environ.get("TELEGRAM_CANAL_GRANDE", "").strip() or "@chollosridiculos"  # encendido el 3 dic 2026
MAX_GRANDE_POR_VEZ = 3    # copias al canal grande en cada pase de 10 minutos (lo que sobra espera al siguiente)
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
E = lambda s: html.escape(str(s if s is not None else ""), quote=False)  # noqa: E731


# ---------- Telegram ----------

def api(metodo, **datos):
    if os.environ.get("SIMULAR"):
        print(f"--- {metodo} {datos.get('chat_id', '')} {datos.get('photo') or datos.get('video') or ''}")
        print(datos.get("caption") or datos.get("text") or "")
        return {"ok": True, "result": {"message_id": 0, "id": 0, "username": "simulado", "status": "administrator",
                                       "can_post_messages": True}}
    peticion = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/{metodo}",
                                      data=json.dumps(datos).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(peticion, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:  # Telegram explica el error en el cuerpo (nunca sale el token)
        try:
            return json.load(e)
        except Exception:
            return {"ok": False, "description": f"HTTP {e.code}"}
    except Exception as e:
        return {"ok": False, "description": type(e).__name__}


def api_archivo(metodo, campo, url, **datos):
    """Si Telegram no puede bajar el archivo por su cuenta, lo bajamos aquí y se lo subimos (máx. 50 MB)."""
    r = api(metodo, **{campo: url}, **datos)
    if r.get("ok") or os.environ.get("SIMULAR"):
        return r
    print(f"   Telegram no pudo bajar {url} ({r.get('description')}): lo subo desde aquí")
    try:
        with urllib.request.urlopen(url, timeout=120) as f:
            contenido, tipo = f.read(), f.headers.get("Content-Type", "application/octet-stream")
    except Exception as e:
        return {"ok": False, "description": f"no se pudo bajar el archivo ({type(e).__name__})"}
    limite = "----cf" + os.urandom(8).hex()
    cuerpo = b""
    for k, v in datos.items():
        v = json.dumps(v) if isinstance(v, (dict, list, bool)) else str(v)
        cuerpo += f"--{limite}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
    nombre = url.rsplit("/", 1)[-1]
    cuerpo += (f"--{limite}\r\nContent-Disposition: form-data; name=\"{campo}\"; filename=\"{nombre}\"\r\n"
               f"Content-Type: {tipo}\r\n\r\n").encode() + contenido + f"\r\n--{limite}--\r\n".encode()
    peticion = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/{metodo}", data=cuerpo,
                                      headers={"Content-Type": f"multipart/form-data; boundary={limite}"})
    try:
        with urllib.request.urlopen(peticion, timeout=180) as r2:
            return json.load(r2)
    except urllib.error.HTTPError as e:
        try:
            return json.load(e)
        except Exception:
            return {"ok": False, "description": f"HTTP {e.code}"}
    except Exception as e:
        return {"ok": False, "description": type(e).__name__}


def es_imagen(url, contar=False):
    """Cloudflare Pages contesta 200 con la portada si el archivo no existe: hay que mirar el tipo."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; CholloFinoBot/1.0)"})
        with urllib.request.urlopen(req, timeout=30) as r:
            tipo = r.headers.get("Content-Type", "")
            r.read(1)
            ok = r.status == 200 and tipo.startswith("image/")
            motivo = f"HTTP {r.status}, {tipo}"
    except urllib.error.HTTPError as e:
        ok, motivo = False, f"HTTP {e.code}"
    except Exception as e:
        ok, motivo = False, type(e).__name__
    if contar:
        print(f"   {'✅' if ok else '❌'} foto {url.rsplit('/', 2)[-2]}/{url.rsplit('/', 1)[-1]}: {motivo}")
    return ok


def visible(t):
    return len(html.unescape(re.sub(r"<[^>]+>", "", t)))


# ---------- textos ----------

def con_tag(enlace):
    u = urllib.parse.urlsplit(enlace)
    q = dict(urllib.parse.parse_qsl(u.query))
    q["tag"] = TAG
    return urllib.parse.urlunsplit((u.scheme, u.netloc, u.path, urllib.parse.urlencode(q), ""))


def asin(o):
    m = re.search(r"/dp/([A-Z0-9]{10})", o.get("enlace") or "")
    return m.group(1) if m else None


def precio_linea(o):
    d, a = dto(o), ("≈" if o.get("aprox") else "")
    t = f"💶 <b>{a}{E(euros(o['precio']))}</b>"
    if o.get("antes") and d:
        t += f"   <s>{a}{E(euros(o['antes']))}</s>   −{d} %"
    return t


# Admitad (13 nov 2026): los enlaces de afiliado solo pueden ir en espacios publicitarios dados de alta y unidos al
# programa. Mientras @precioridiculo no sea un espacio propio en Admitad, los mensajes del canal llevan a la oferta en
# la web (elprecioridiculo.com/#oferta-N), que es el espacio aprobado. Cuando lo sea, se pone True con sus enlaces.
PR_ENLACE_DIRECTO = False
WEB_PR_URL = "https://elprecioridiculo.com/?d=tg"


def enlace_pr(o):
    """Enlace de una oferta de Precio Ridículo en Telegram: a la ficha de la web, o directo si el canal ya es espacio."""
    if PR_ENLACE_DIRECTO:
        return con_subid(o["enlace"])
    return f"{WEB_PR_URL}#oferta-{o['numero']}"


def boton_pr(o):
    return f"Ver en {tienda(o)}" if PR_ENLACE_DIRECTO else "Ver la oferta en la web"


def con_subid(enlace, subid="tg"):
    """Enlaces de Admitad: subid dice en el informe de Admitad de dónde vino la venta (web, tg…)."""
    u = urllib.parse.urlsplit(enlace)
    q = [(k, v) for k, v in urllib.parse.parse_qsl(u.query, keep_blank_values=True) if k != "subid"] + [("subid", subid)]
    return urllib.parse.urlunsplit((u.scheme, u.netloc, u.path, urllib.parse.urlencode(q), ""))


def tienda(o):
    return str(o.get("tienda") or "la tienda").strip()


def pie_pr(fecha, aprox, con_publi=True, nombre_tienda="la tienda"):
    f = datetime.date.fromisoformat(fecha)
    t = "🛍️ <a href=\"https://elprecioridiculo.com\">Más chollos en elprecioridiculo.com</a>"
    if con_publi:
        nota = (f"Precio aproximado del {f.day}/{f.month} (pasado de dólares); el final, en {E(nombre_tienda)}."
                if aprox else f"Precio del {f.day}/{f.month}, puede cambiar.")
        afiliado = "Enlace de afiliado." if PR_ENLACE_DIRECTO else "La web usa enlaces de afiliado."
        t += f"\n<i>#publi · {afiliado} {nota}</i>"
    return t


def texto_oferta_pr(o, con_descripcion=True):
    partes = [f"🔥 <b>{E(o['producto'])}</b>", "", precio_linea(o)]
    if con_descripcion and o.get("descripcion"):
        partes.append(E(o["descripcion"]))
    partes += ["", f"👉 <a href=\"{E(enlace_pr(o))}\">{E(boton_pr(o))}</a>", "",
               f"Nº {E(o['numero'])} en la web", pie_pr(o["fecha"][:10], o.get("aprox"), True, tienda(o))]
    return "\n".join(partes)


def pie_cf(fecha):
    f = datetime.date.fromisoformat(fecha)
    return (f"🏷️ <a href=\"https://chollofino.com/?d=tg\">Más chollos en chollofino.com</a>\n"
            f"<i>#publi · Enlace de afiliado. Precio del {f.day}/{f.month}, puede cambiar.</i>")


def texto_oferta(o, con_descripcion=True):
    partes = [f"🔥 <b>{E(o['producto'])}</b>", "", precio_linea(o)]
    if con_descripcion and o.get("descripcion"):
        partes.append(E(o["descripcion"]))
    partes += ["", f"👉 <a href=\"{E(con_tag(o['enlace']))}\">Ver en Amazon</a>", "",
               f"Nº {E(o['numero'])} en la web", pie_cf(o["fecha"][:10])]
    return "\n".join(partes)


def texto_video_cf(p, por_numero):
    productos = [por_numero[n] for n in p.get("numeros", []) if n in por_numero]
    partes = [f"🎬 <b>{E(corto(p.get('titulo'), 120) or 'Chollo Fino')}</b>", ""]
    if len(productos) == 1:
        o = productos[0]
        partes += [f"🔥 <b>{E(o['producto'])}</b>", precio_linea(o), "",
                   f"👉 <a href=\"{E(con_tag(o['enlace']))}\">Ver en Amazon</a> · Nº {E(o['numero'])}", ""]
    elif productos:
        for i, o in enumerate(productos, 1):
            partes.append(f"{i}. {E(o['producto'])}: <b>{E(euros(o['precio']))}</b> → "
                          f"<a href=\"{E(con_tag(o['enlace']))}\">Ver en Amazon</a>")
        partes.append("")
    partes.append(pie_cf(p["fecha"]))
    return "\n".join(partes)


def texto_video_pr(p, por_numero=None):
    productos = [por_numero[n] for n in p.get("numeros", []) if por_numero and n in por_numero]
    partes = [f"🎬 <b>{E(corto(p.get('titulo'), 120) or 'Precio Ridículo')}</b>"]
    if p.get("texto"):
        partes += ["", E(corto(p["texto"], 600))]
    if productos:
        for o in productos:
            partes += ["", f"🔥 <b>{E(o['producto'])}</b>", precio_linea(o),
                       f"👉 <a href=\"{E(enlace_pr(o))}\">{E(boton_pr(o))}</a> · Nº {E(o['numero'])}"]
        o = productos[0]
        partes += ["", pie_pr(p["fecha"], any(x.get("aprox") for x in productos), True, tienda(o))]
        return "\n".join(partes)
    directo = p.get("enlace") and PR_ENLACE_DIRECTO      # enlace de Hacoo solo si el canal ya es espacio de Admitad
    if directo:
        partes += ["", f"👉 <a href=\"{E(p['enlace'])}\">Ver en Hacoo</a>"]
    partes += ["", "🛍️ <a href=\"https://elprecioridiculo.com\">Más en elprecioridiculo.com</a>"]
    if directo:
        f = datetime.date.fromisoformat(p["fecha"])
        partes.append(f"<i>#publi · Enlace de afiliado. Precio del {f.day}/{f.month}, puede cambiar.</i>")
    return "\n".join(partes)


def corto(t, n):
    t = str(t or "").strip()
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


# ---------- estado ----------

def leer_json(ruta, vacio):
    try:
        return json.loads(Path(ruta).read_text(encoding="utf-8"))
    except Exception:
        return vacio


MAX_FALLOS = 3  # una pieza que falla 3 veces se deja (y el taller deja de dar error por ella)


def ya(estado, canal, clave):
    return (any(x["clave"] == clave for x in estado.get(canal, []))
            or estado.get("fallos", {}).get(f"{canal}:{clave}", 0) >= MAX_FALLOS)


def fallo(estado, canal, clave):
    f = estado.setdefault("fallos", {})
    f[f"{canal}:{clave}"] = f.get(f"{canal}:{clave}", 0) + 1


def apuntar(estado, canal, clave, ahora, r, extra=None):
    d = {"clave": clave, "fecha": ahora.date().isoformat(), "hora": ahora.strftime("%H:%M"),
         "message_id": r["result"]["message_id"]}
    d.update(extra or {})
    estado.setdefault(canal, []).append(d)


# ---------- canal grande (copia de los dos canales) ----------

def etiqueta_grande(canal, nombre_tienda="", ahora=None, con_envio=True):
    """Primera línea de cada copia en el canal grande: de qué tienda es y, en lo que viene de fuera, aviso de envío."""
    if canal == "chollofino":
        return "🟢 <b>AMAZON</b>"
    t = str(nombre_tienda or "").strip()
    linea = f"🟡 <b>{E(t.upper() if t and t != 'la tienda' else 'ALIEXPRESS · HACOO')}</b>"
    if con_envio:
        linea += "\n📦 <i>Envío desde el extranjero: suele tardar más que Amazon."
        hoy = (ahora or datetime.datetime.now(ZONA)).date()
        if (hoy.month == 12) or (hoy.month == 1 and hoy.day <= 5):
            linea += " Si es para Reyes, pídelo cuanto antes."
        linea += "</i>"
    return linea


def etiqueta_video_pr(p, por_numero, ahora):
    productos = [por_numero[n] for n in p.get("numeros", []) if por_numero and n in por_numero]
    if productos:
        return etiqueta_grande("precioridiculo", tienda(productos[0]), ahora)
    con_producto = bool(p.get("enlace"))  # vídeo de Hacoo con enlace; los «consejo» no llevan producto
    return etiqueta_grande("precioridiculo", "Hacoo" if con_producto else "", ahora, con_envio=con_producto)


def a_grande(estado, canal, clave, ahora, r, texto, etiqueta, media=True, texto_corto=None, preview=None):
    """Tras publicar algo en @chollofino o @precioridiculo, lo deja en la cola del canal grande con la tienda marcada.
    Las fotos y vídeos se copian del canal de origen (copyMessage, sin volver a subirlos) con el texto nuevo; los
    mensajes de solo texto se vuelven a mandar. Nunca rompe lo de los canales de siempre: si algo falla, solo avisa."""
    if not CANAL_GRANDE:
        return
    try:
        k = f"{canal}-{clave}"
        if ya(estado, "grande", k) or any(x.get("clave") == k for x in estado.get("grande_cola", [])):
            return
        cuerpo = f"{etiqueta}\n\n{texto}"
        if media and visible(cuerpo) > 1024 and texto_corto:  # el pie de foto admite 1024 caracteres
            cuerpo = f"{etiqueta}\n\n{texto_corto}"
        item = {"clave": k, "fecha": ahora.date().isoformat(), "hora": ahora.strftime("%H:%M")}
        if media:
            datos = {"from_chat_id": CANALES[canal], "message_id": r["result"]["message_id"]}
            if visible(cuerpo) <= 1024:
                datos.update(caption=cuerpo, parse_mode="HTML")  # si no cabe, se copia con su texto de siempre
            item.update(metodo="copyMessage", datos=datos)
        else:
            datos = {"text": cuerpo, "parse_mode": "HTML"}
            if preview:
                datos["link_preview_options"] = preview
            item.update(metodo="sendMessage", datos=datos)
        estado.setdefault("grande_cola", []).append(item)
    except Exception as e:
        print(f"   ⚠️ canal grande: no se pudo apuntar {clave} ({type(e).__name__})")


def publicar_grande(estado, ahora):
    """Saca de la cola del canal grande lo de hoy, como mucho MAX_GRANDE_POR_VEZ por pase y en orden de llegada.
    Lo de días anteriores se tira (los precios cambian) y lo que falla 3 veces se deja."""
    if not CANAL_GRANDE:
        return 0
    hoy, errores = ahora.date().isoformat(), 0
    cola = [x for x in estado.get("grande_cola", []) if x.get("fecha") == hoy and not ya(estado, "grande", x["clave"])]
    for x in cola[:MAX_GRANDE_POR_VEZ]:
        r = api(x["metodo"], chat_id=CANAL_GRANDE, **x["datos"])
        if r.get("ok"):
            apuntar(estado, "grande", x["clave"], ahora, r)
            print(f"✅ grande: {x['clave']}")
        else:
            errores += 1
            fallo(estado, "grande", x["clave"])
            print(f"❌ grande: {x['clave']}: {r.get('description')}")
    estado["grande_cola"] = [x for x in estado.get("grande_cola", [])
                             if x.get("fecha") == hoy and not ya(estado, "grande", x["clave"])]
    if estado["grande_cola"]:
        print(f"Canal grande: {len(estado['grande_cola'])} en cola para los próximos pases")
    return errores


# ---------- modos ----------

def comprobar():
    if not TOKEN:
        print("❌ Falta el secreto TELEGRAM_BOT_TOKEN en el repo.")
        return 1
    yo = api("getMe")
    if not yo.get("ok"):
        print("❌ El token no funciona:", yo.get("description"))
        return 1
    bot = yo["result"]
    print(f"✅ Bot: @{bot.get('username')} ({bot.get('first_name')})")
    fallo = 0
    canales = list(CANALES.values()) + ([CANAL_GRANDE] if CANAL_GRANDE else [])
    if not CANAL_GRANDE:
        print("ℹ️ Canal grande: apagado (CANAL_GRANDE vacío)")
    for canal in canales:
        m = api("getChatMember", chat_id=canal, user_id=bot["id"])
        if not m.get("ok"):
            print(f"❌ {canal}: {m.get('description')}")
            fallo = 1
            continue
        r = m["result"]
        puede = r.get("status") == "creator" or (r.get("status") == "administrator" and r.get("can_post_messages", False))
        fija = r.get("status") == "creator" or (r.get("status") == "administrator" and r.get("can_edit_messages", False))
        print(f"{'✅' if puede else '❌'} {canal}: {r.get('status')}, puede publicar: {'sí' if puede else 'no'}, "
              f"puede fijar: {'sí' if fija else 'no'}")
        fallo |= not puede
    hoy = datetime.datetime.now(ZONA).date().isoformat()
    ofertas = leer_datos((RAIZ / "index.html").read_text(encoding="utf-8"))["OFERTAS"]
    for o in [o for o in ofertas if str(o.get("fecha", ""))[:10] == hoy][:3]:
        es_imagen(PINES.format(fecha=hoy, numero=o["numero"]), contar=True)
    return fallo


def publicar_videos(estado, canal, cola, ahora, crear_texto, etiquetar=None):
    hoy, ahora_txt, errores = ahora.date().isoformat(), ahora.strftime("%H:%M"), 0
    pendientes = sorted((p for p in cola.get("piezas", []) if p.get("fecha") == hoy and p.get("url")
                         and p.get("hora", "99:99") <= ahora_txt and not ya(estado, canal, "video-" + p["id"])),
                        key=lambda p: p["hora"])
    for p in pendientes[:MAX_VIDEOS_POR_VEZ]:
        texto = crear_texto(p)
        r = api_archivo("sendVideo", "video", p["url"], chat_id=CANALES[canal], caption=texto, parse_mode="HTML",
                        supports_streaming=True)
        if r.get("ok"):
            apuntar(estado, canal, "video-" + p["id"], ahora, r)
            print(f"✅ {canal}: vídeo {p['id']}")
            if etiquetar:
                a_grande(estado, canal, "video-" + p["id"], ahora, r, texto, etiquetar(p))
        else:
            errores += 1
            fallo(estado, canal, "video-" + p["id"])
            print(f"❌ {canal}: vídeo {p['id']}: {r.get('description')}")
    return errores


def publicar_mensajes(estado, canal, cola, ahora):
    """Mensajes sueltos de la cola ("tipo": "mensaje"), a su hora; si llevan "fijar", se fijan en el canal."""
    hoy, ahora_txt, errores = ahora.date().isoformat(), ahora.strftime("%H:%M"), 0
    pendientes = sorted((p for p in cola.get("piezas", []) if p.get("tipo") == "mensaje" and p.get("fecha") == hoy
                         and p.get("texto") and p.get("hora", "99:99") <= ahora_txt
                         and not ya(estado, canal, "mensaje-" + p["id"])), key=lambda p: p["hora"])
    for p in pendientes[:2]:
        r = api("sendMessage", chat_id=CANALES[canal], text=p["texto"], parse_mode="HTML")
        if not r.get("ok"):
            errores += 1
            fallo(estado, canal, "mensaje-" + p["id"])
            print(f"❌ {canal}: mensaje {p['id']}: {r.get('description')}")
            continue
        extra = {}
        if p.get("fijar"):
            f = api("pinChatMessage", chat_id=CANALES[canal], message_id=r["result"]["message_id"])
            extra["fijado"] = bool(f.get("ok"))
            if not f.get("ok"):
                errores += 1
                print(f"❌ {canal}: mensaje {p['id']} publicado, pero no se pudo fijar: {f.get('description')}")
        apuntar(estado, canal, "mensaje-" + p["id"], ahora, r, extra)
        print(f"✅ {canal}: mensaje {p['id']}{' (fijado)' if extra.get('fijado') else ''}")
    return errores


HORA_CUPONES = "12:30"


def publicar_cupones_pr(estado, cupones_ruta, ahora):
    """Cupones en vigor de elprecioridiculo.com en @precioridiculo: un mensaje cuando cambia la lista de códigos."""
    if not cupones_ruta or ahora.strftime("%H:%M") < HORA_CUPONES:
        return 0
    hoy = ahora.date()
    lista = []
    for c in leer_json(cupones_ruta, {}).get("cupones", []):
        try:
            if c.get("hasta") and datetime.date.fromisoformat(str(c["hasta"])[:10]) < hoy:
                continue
        except ValueError:
            continue
        if str(c.get("enlace", "")).startswith("https://") and c.get("titulo"):
            lista.append(c)
    if not lista:
        return 0
    huella = "|".join(sorted(str(c.get("codigo") or c.get("titulo")) for c in lista))
    ultimo = next((x for x in reversed(estado.get("precioridiculo", [])) if x.get("clave", "").startswith("cupones-")), None)
    if (ultimo and ultimo.get("huella") == huella) or ya(estado, "precioridiculo", f"cupones-{hoy.isoformat()}"):
        return 0
    partes = ["🎟️ <b>CUPONES DE ALIEXPRESS PARA HOY</b>", "",
              "Cópialo y ponlo al pagar, en la casilla del cupón:", ""]
    for c in lista[:8]:
        linea = f"• <b>{E(c['titulo'])}</b>"
        if c.get("codigo"):
            linea += f"\n   Código: <code>{E(c['codigo'])}</code>"
        else:
            destino = con_subid(c["enlace"]) if PR_ENLACE_DIRECTO else "https://elprecioridiculo.com/cupones/?d=tg"
            linea += f"\n   👉 <a href=\"{E(destino)}\">Sin código: entra desde aquí</a>"
        if c.get("hasta"):
            f = datetime.date.fromisoformat(str(c["hasta"])[:10])
            linea += f" · hasta el {f.day}/{f.month}"
        partes.append(linea)
    partes += ["", "👉 <a href=\"https://elprecioridiculo.com/cupones/?d=tg\">Todos los cupones en elprecioridiculo.com</a>",
               "<i>Los pone AliExpress y pueden agotarse antes de su fecha. "
               + ("Enlaces de afiliado." if PR_ENLACE_DIRECTO else "La web usa enlaces de afiliado.") + "</i>"]
    r = api("sendMessage", chat_id=CANALES["precioridiculo"], text="\n".join(partes), parse_mode="HTML",
            link_preview_options={"is_disabled": True})
    if r.get("ok"):
        apuntar(estado, "precioridiculo", f"cupones-{hoy.isoformat()}", ahora, r, {"huella": huella})
        print(f"✅ precioridiculo: {len(lista)} cupones")
        a_grande(estado, "precioridiculo", f"cupones-{hoy.isoformat()}", ahora, r, "\n".join(partes),
                 etiqueta_grande("precioridiculo", "AliExpress", ahora), media=False, preview={"is_disabled": True})
        return 0
    fallo(estado, "precioridiculo", f"cupones-{hoy.isoformat()}")
    print(f"❌ precioridiculo: cupones: {r.get('description')}")
    return 1


def cuantas_toca(estado, canal, hoy, pendientes, minuto):
    """Reparte las ofertas del día por igual entre INICIO y FIN, pase el taller cuando pase: a cada hora le toca la
    parte proporcional del total (lo ya publicado hoy + lo pendiente). Si el taller no ha pasado en un rato, se pone al
    día poco a poco (como mucho MAX_OFERTAS_POR_VEZ de golpe)."""
    hechas = sum(1 for x in estado.get(canal, []) if x.get("clave", "").startswith(f"oferta-{hoy}-"))
    total = hechas + pendientes
    progreso = min(1.0, max(0.0, (minuto - INICIO_OFERTAS + PASO_MIN) / (FIN_OFERTAS - INICIO_OFERTAS)))
    return hechas, max(0, min(MAX_OFERTAS_POR_VEZ, pendientes, math.ceil(total * progreso) - hechas))


def publicar_ofertas(estado, ofertas, cola, ahora):
    minuto = ahora.hour * 60 + ahora.minute
    if not (INICIO_OFERTAS <= minuto <= FIN_OFERTAS):
        print("Ofertas: fuera de horario (11:00-22:30).")
        return 0
    hoy = ahora.date().isoformat()
    hace = (ahora.date() - datetime.timedelta(days=DIAS_SIN_REPETIR_ASIN)).isoformat()
    asins_recientes = {x.get("asin") for x in estado.get("chollofino", []) if x.get("fecha", "") >= hace}
    en_video = {p["numeros"][0] for p in cola.get("piezas", []) if p.get("fecha") == hoy and len(p.get("numeros", [])) == 1}
    candidatas = [o for o in ofertas if not o.get("ejemplo") and str(o.get("fecha", ""))[:10] == hoy and asin(o)
                  and o.get("precio") is not None and o.get("numero") not in en_video
                  and asin(o) not in asins_recientes and not ya(estado, "chollofino", f"oferta-{hoy}-{o.get('numero')}")]
    candidatas.sort(key=lambda o: -(o.get("numero") or 0))
    hechas, cuantas = cuantas_toca(estado, "chollofino", hoy, len(candidatas), minuto)
    print(f"Ofertas: {hechas} publicadas hoy, {len(candidatas)} por publicar, ahora {cuantas}")
    errores = 0
    for o in candidatas[:cuantas]:
        foto = PINES.format(fecha=hoy, numero=o["numero"])
        con_foto = es_imagen(foto, contar=True)
        if not con_foto and minuto < ESPERAR_FOTO_HASTA:
            print(f"   Nº {o['numero']}: espero a que esté su foto de Fino (hasta las 13:00)")
            continue
        if con_foto:  # el pie de foto admite 1024 caracteres: si no cabe, sin descripción
            texto = texto_oferta(o)
            if visible(texto) > 1024:
                texto = texto_oferta(o, con_descripcion=False)
            r = api_archivo("sendPhoto", "photo", foto, chat_id=CANALES["chollofino"], caption=texto, parse_mode="HTML")
        else:  # sin pin: la vista previa de Amazon hace de foto
            r = api("sendMessage", chat_id=CANALES["chollofino"], text=texto_oferta(o), parse_mode="HTML",
                    link_preview_options={"url": con_tag(o["enlace"]), "prefer_large_media": True})
        if r.get("ok"):
            apuntar(estado, "chollofino", f"oferta-{hoy}-{o['numero']}", ahora, r, {"asin": asin(o)})
            print(f"✅ chollofino: oferta Nº {o['numero']}{'' if con_foto else ' (sin foto de Fino)'}")
            a_grande(estado, "chollofino", f"oferta-{hoy}-{o['numero']}", ahora, r, texto_oferta(o),
                     etiqueta_grande("chollofino"), media=con_foto, texto_corto=texto_oferta(o, con_descripcion=False),
                     preview=None if con_foto else {"url": con_tag(o["enlace"]), "prefer_large_media": True})
        else:
            errores += 1
            fallo(estado, "chollofino", f"oferta-{hoy}-{o['numero']}")
            print(f"❌ chollofino: oferta Nº {o['numero']}: {r.get('description')}")
    return errores


def publicar_ofertas_pr(estado, ofertas, cola, ahora):
    """Ofertas de hoy de elprecioridiculo.com en @precioridiculo, con su pin de Ridi o la foto de la tienda.
    También las de ayer que aún no hayan salido: la tarea de ofertas de la mañana usa la lista de candidatos de ayer
    (con la fecha de ayer) cuando la de hoy aún no está, y sin esto esas ofertas no salían nunca en el canal."""
    minuto = ahora.hour * 60 + ahora.minute
    if not (INICIO_OFERTAS <= minuto <= FIN_OFERTAS):
        return 0
    hoy = ahora.date().isoformat()
    ayer = (ahora.date() - datetime.timedelta(days=1)).isoformat()
    hace = (ahora.date() - datetime.timedelta(days=DIAS_SIN_REPETIR_ASIN)).isoformat()
    recientes = {x.get("producto_id") for x in estado.get("precioridiculo", []) if x.get("fecha", "") >= hace}
    en_video = {n for p in cola.get("piezas", []) if p.get("fecha") == hoy for n in p.get("numeros", [])[:1]
                if len(p.get("numeros", [])) == 1}
    pid = lambda o: str(o.get("ali_id") or o.get("joom_id") or o.get("enlace") or o.get("numero"))  # noqa: E731
    # solo_web: ofertas que van solo en la web (Joom, hasta que su gestor apruebe publicarlas en redes y Telegram)
    candidatas = [o for o in ofertas if not o.get("ejemplo") and not o.get("solo_web")
                  and str(o.get("fecha", ""))[:10] in (hoy, ayer)
                  and str(o.get("enlace", "")).startswith("https://") and o.get("precio") is not None
                  and o.get("numero") not in en_video and pid(o) not in recientes
                  and not ya(estado, "precioridiculo", f"oferta-{hoy}-{o.get('numero')}")]
    # primero las de hoy (si las hay) y, dentro de cada día, las mejores (número más alto)
    candidatas.sort(key=lambda o: (str(o.get("fecha", ""))[:10] != hoy, -(o.get("numero") or 0)))
    hechas, cuantas = cuantas_toca(estado, "precioridiculo", hoy, len(candidatas), minuto)
    print(f"Ofertas Precio Ridículo: {hechas} publicadas hoy, {len(candidatas)} por publicar, ahora {cuantas}")
    errores = 0
    for o in candidatas[:cuantas]:
        foto = ""
        for f in dict.fromkeys((hoy, str(o.get("fecha", ""))[:10])):  # el pin de Ridi lo hace la tarea de redes de hoy
            pin = PINES_PR.format(fecha=f, numero=o["numero"])
            if es_imagen(pin, contar=True):
                foto = pin
                break
        if not foto and str(o.get("imagen", "")).startswith("https://"):
            foto = o["imagen"]
        texto = texto_oferta_pr(o)
        if foto:
            if visible(texto) > 1024:
                texto = texto_oferta_pr(o, con_descripcion=False)
            r = api_archivo("sendPhoto", "photo", foto, chat_id=CANALES["precioridiculo"], caption=texto, parse_mode="HTML")
        else:
            r = api("sendMessage", chat_id=CANALES["precioridiculo"], text=texto, parse_mode="HTML",
                    link_preview_options={"is_disabled": True})
        if r.get("ok"):
            apuntar(estado, "precioridiculo", f"oferta-{hoy}-{o['numero']}", ahora, r, {"producto_id": pid(o)})
            print(f"✅ precioridiculo: oferta Nº {o['numero']}{'' if foto else ' (sin foto)'}")
            a_grande(estado, "precioridiculo", f"oferta-{hoy}-{o['numero']}", ahora, r, texto_oferta_pr(o),
                     etiqueta_grande("precioridiculo", tienda(o), ahora), media=bool(foto),
                     texto_corto=texto_oferta_pr(o, con_descripcion=False), preview={"is_disabled": True})
        else:
            errores += 1
            fallo(estado, "precioridiculo", f"oferta-{hoy}-{o['numero']}")
            print(f"❌ precioridiculo: oferta Nº {o['numero']}: {r.get('description')}")
    return errores


RESUMEN_DIA, RESUMEN_HORA = 6, "20:30"   # domingo a las 20:30 (hora de Canarias)
RESUMEN_POR_TIENDA = 5


def mejores_de_la_semana(estado, canal, ofertas, ahora, n):
    """Las n ofertas con más descuento de los últimos 7 días que siguen en la web y salieron en su canal.
    Como mucho 2 de la misma categoría, para que el resumen sea variado."""
    hace = (ahora.date() - datetime.timedelta(days=7)).isoformat()
    salieron = set()
    for x in estado.get(canal, []):
        m = re.match(r"oferta-\d{4}-\d{2}-\d{2}-(\d+)$", x.get("clave", ""))
        if m and x.get("fecha", "") >= hace:
            salieron.add(int(m.group(1)))
    validas = [o for o in ofertas if not o.get("ejemplo") and not o.get("solo_web") and o.get("numero") in salieron
               and str(o.get("fecha", ""))[:10] >= hace and o.get("precio") is not None and dto(o)
               and str(o.get("enlace", "")).startswith("https://")]
    validas.sort(key=lambda o: (-dto(o), -(o.get("numero") or 0)))
    elegidas, por_cat = [], {}
    for o in validas:
        c = str(o.get("categoria") or "")
        if por_cat.get(c, 0) >= 2:
            continue
        elegidas.append(o)
        por_cat[c] = por_cat.get(c, 0) + 1
        if len(elegidas) == n:
            break
    return elegidas


def texto_resumen(cf, pr):
    """Resumen semanal del canal grande. Amazon sin precio (los de hace días ya no valen: se mira el de hoy);
    AliExpress con el ≈ del día en que salió, enlazando a su ficha en la web (espacio aprobado en Admitad)."""
    partes = ["🏆 <b>LOS CHOLLOS MÁS BESTIAS DE LA SEMANA</b>", "",
              "Por si se te escapó alguno 👇 Los precios cambian: mira el de hoy antes de comprar."]
    i = 0
    if cf:
        partes += ["", "🟢 <b>AMAZON</b> · llegan rápido"]
        for o in cf:
            i += 1
            partes.append(f"{i}. <a href=\"{E(con_tag(o['enlace']))}\">{E(corto(o['producto'], 70))}</a>")
    if pr:
        partes += ["", "🟡 <b>ALIEXPRESS</b> · envío desde el extranjero"]
        for o in pr:
            i += 1
            f = datetime.date.fromisoformat(str(o["fecha"])[:10])
            a = "≈" if o.get("aprox") else ""
            partes.append(f"{i}. <a href=\"{E(enlace_pr(o))}\">{E(corto(o['producto'], 70))}</a>: "
                          f"{a}{E(euros(o['precio']))} el {f.day}/{f.month} (−{dto(o)} %)")
    partes += ["", "🔔 Cada día, de 11:00 a 22:30, salen chollos nuevos: activa las notificaciones.",
               "📲 Pásale el canal a quien le guste ahorrar: t.me/chollosridiculos", "",
               "<i>#publi · Enlaces de afiliado (los de AliExpress llevan a elprecioridiculo.com, que usa enlaces de "
               "afiliado). En calidad de Afiliado de Amazon, obtengo ingresos por las compras adscritas que cumplen "
               "los requisitos aplicables.</i>"]
    return "\n".join(partes)


def publicar_resumen_grande(estado, ofertas, ofertas_pr, ahora):
    """Domingo por la tarde: un mensaje en el canal grande con lo mejor de la semana de las dos webs (una vez por
    semana; idea de Adrian del 3 dic 2026 para que el canal enganche y crezca)."""
    if not CANAL_GRANDE or ahora.weekday() != RESUMEN_DIA or ahora.strftime("%H:%M") < RESUMEN_HORA:
        return 0
    a, s, _ = ahora.isocalendar()
    clave = f"resumen-{a}-S{s:02d}"
    if ya(estado, "grande", clave):
        return 0
    cf = mejores_de_la_semana(estado, "chollofino", [o for o in ofertas if asin(o)], ahora, RESUMEN_POR_TIENDA)
    pr = mejores_de_la_semana(estado, "precioridiculo", ofertas_pr, ahora, RESUMEN_POR_TIENDA)
    if len(cf) + len(pr) < 4:
        print("Resumen semanal: pocas ofertas con descuento esta semana; no se publica.")
        return 0
    r = api("sendMessage", chat_id=CANAL_GRANDE, text=texto_resumen(cf, pr), parse_mode="HTML",
            link_preview_options={"is_disabled": True})
    if r.get("ok"):
        apuntar(estado, "grande", clave, ahora, r)
        print(f"✅ grande: resumen semanal ({len(cf)} de Amazon y {len(pr)} de AliExpress)")
        return 0
    fallo(estado, "grande", clave)
    print(f"❌ grande: resumen semanal: {r.get('description')}")
    return 1


# Temu (3 dic 2026): Adrian se dio de alta en el programa de afiliados de Temu. Solo cuentan los usuarios que usan
# la app por primera vez, así que basta con recordarlo una vez por semana (y la primera vez, el mismo día del alta).
# Reglas de Temu: aviso de publicidad escrito y arriba del todo, nada de promesas que no dependan de nosotros.
TEMU_CODIGO = "rfb694824"
TEMU_PRIMERO = "2026-12-03"             # primer mensaje: ese día, en cuanto pase el taller
TEMU_DIA, TEMU_HORA = 2, "18:00"         # después, los miércoles desde las 18:00
TEMU_CANALES = {"grande": CANAL_GRANDE, "precioridiculo": CANALES["precioridiculo"]}


def texto_temu():
    return "\n".join([
        "📢 <b>Publicidad</b> · código de afiliado de Temu", "",
        "🆕 <b>¿Nunca has comprado en Temu?</b>", "",
        "1️⃣ Descarga la app de Temu",
        "2️⃣ Nada más registrarte, pon este código (tócalo y se copia):",
        f"<code>{E(TEMU_CODIGO)}</code>",
        "3️⃣ Verás las ofertas de bienvenida para usuarios nuevos que tenga Temu ese día", "",
        "⏱️ Ponlo en cuanto descargues la app: Temu solo deja usarlo en la primera hora.",
        "<i>Solo vale si es tu primera vez en Temu. Si lo usas, ganamos una comisión y a ti te cuesta lo mismo.</i>"])


def publicar_temu(estado, ahora):
    """Recordatorio del código de afiliado de Temu en el canal grande y en @precioridiculo: el día del alta y
    después una vez por semana. Nunca para lo demás: si falla, lo intenta en el pase siguiente (3 veces como mucho)."""
    minuto = ahora.hour * 60 + ahora.minute
    if not (INICIO_OFERTAS <= minuto <= FIN_OFERTAS + 15):
        return 0
    hoy = ahora.date().isoformat()
    if hoy == TEMU_PRIMERO:
        clave = f"temu-{hoy}"
    elif ahora.weekday() == TEMU_DIA and ahora.strftime("%H:%M") >= TEMU_HORA:
        a, s, _ = ahora.isocalendar()
        clave = f"temu-{a}-S{s:02d}"
    else:
        return 0
    errores = 0
    for canal, chat in TEMU_CANALES.items():
        if not chat or ya(estado, canal, clave):
            continue
        r = api("sendMessage", chat_id=chat, text=texto_temu(), parse_mode="HTML",
                link_preview_options={"is_disabled": True})
        if r.get("ok"):
            apuntar(estado, canal, clave, ahora, r)
            print(f"✅ {canal}: código de Temu ({clave})")
        else:
            errores += 1
            fallo(estado, canal, clave)
            print(f"❌ {canal}: código de Temu: {r.get('description')}")
    return errores


# Regalo del día (orden de Adrian del 4 dic 2026): de aquí a Reyes, cada tarde una oferta de hoy destacada como regalo
# en @chollofino y en @precioridiculo (y su copia en el canal grande), con el enlace a la página de regalos de cada web.
REGALO_DESDE, REGALO_HASTA = datetime.date(2026, 12, 4), datetime.date(2027, 1, 5)
REGALO_HORA = "19:45"
REGALO_PRIORIDAD_CF = {"Regalos": 20, "Juguetes": 20, "Tecnología": 10, "Deporte": 5}
DIAS_SIN_REPETIR_REGALO = 14


def texto_regalo_cf(o, con_descripcion=True):
    partes = ["🎁 <b>REGALO DEL DÍA</b> · Navidad y Reyes", "", f"<b>{E(o['producto'])}</b>", "", precio_linea(o)]
    if con_descripcion and o.get("descripcion"):
        partes.append(E(o["descripcion"]))
    partes += ["", f"👉 <a href=\"{E(con_tag(o['enlace']))}\">Ver en Amazon</a>", "",
               "🎄 <a href=\"https://chollofino.com/regalos-navidad/?d=tg\">Más regalos por presupuesto</a>",
               "🚚 Mira en Amazon la fecha de entrega antes de comprar.", "", pie_cf(o["fecha"][:10])]
    return "\n".join(partes)


def texto_regalo_pr(o, con_descripcion=True):
    partes = ["🎁 <b>REGALO DEL DÍA</b> · a precio ridículo", "", f"<b>{E(o['producto'])}</b>", "", precio_linea(o)]
    if con_descripcion and o.get("descripcion"):
        partes.append(E(o["descripcion"]))
    partes += ["", f"👉 <a href=\"{E(enlace_pr(o))}\">{E(boton_pr(o))}</a>", "",
               "🎄 <a href=\"https://elprecioridiculo.com/regalos-navidad/?d=tg\">Más regalos por presupuesto</a>",
               "📦 Viene de fuera y tarda: si es para Reyes, pídelo cuanto antes.", "",
               pie_pr(o["fecha"][:10], o.get("aprox"), True, tienda(o))]
    return "\n".join(partes)


def publicar_regalo(estado, ofertas, ofertas_pr, ahora):
    """Una vez al día, desde las 19:45 y hasta el 5 de enero: la mejor oferta de hoy para regalar en cada canal.
    Solo ofertas de hoy de la web (nunca las solo_web de Joom) y nunca un producto destacado en los últimos 14 días."""
    hoy_d = ahora.date()
    minuto = ahora.hour * 60 + ahora.minute
    if not (REGALO_DESDE <= hoy_d <= REGALO_HASTA) or ahora.strftime("%H:%M") < REGALO_HORA or minuto > FIN_OFERTAS:
        return 0
    hoy, clave = hoy_d.isoformat(), f"regalo-{hoy_d.isoformat()}"
    hace = (hoy_d - datetime.timedelta(days=DIAS_SIN_REPETIR_REGALO)).isoformat()
    errores = 0

    # Chollo Fino: oferta de hoy con descuento; suben las de regalos, juguetes, tecnología y belleza
    if not ya(estado, "chollofino", clave):
        usados = {x.get("asin") for x in estado.get("chollofino", [])
                  if x.get("clave", "").startswith("regalo-") and x.get("fecha", "") >= hace}
        cand = [o for o in ofertas if not o.get("ejemplo") and str(o.get("fecha", ""))[:10] == hoy and asin(o)
                and o.get("precio") is not None and dto(o) and asin(o) not in usados]
        cand.sort(key=lambda o: (-(dto(o) + REGALO_PRIORIDAD_CF.get(o.get("categoria"), 0)), -(o.get("numero") or 0)))
        if cand:
            o = cand[0]
            foto = PINES.format(fecha=hoy, numero=o["numero"])
            texto = texto_regalo_cf(o)
            if es_imagen(foto):
                if visible(texto) > 1024:
                    texto = texto_regalo_cf(o, con_descripcion=False)
                r = api_archivo("sendPhoto", "photo", foto, chat_id=CANALES["chollofino"], caption=texto, parse_mode="HTML")
                media, preview = True, None
            else:
                preview = {"url": con_tag(o["enlace"]), "prefer_large_media": True}
                r = api("sendMessage", chat_id=CANALES["chollofino"], text=texto, parse_mode="HTML", link_preview_options=preview)
                media = False
            if r.get("ok"):
                apuntar(estado, "chollofino", clave, ahora, r, {"asin": asin(o)})
                print(f"✅ chollofino: regalo del día Nº {o['numero']}")
                a_grande(estado, "chollofino", clave, ahora, r, texto_regalo_cf(o), etiqueta_grande("chollofino"),
                         media=media, texto_corto=texto_regalo_cf(o, con_descripcion=False), preview=preview)
            else:
                errores += 1
                fallo(estado, "chollofino", clave)
                print(f"❌ chollofino: regalo del día: {r.get('description')}")
        else:
            print("Regalo del día (Chollo Fino): hoy no hay ofertas con descuento sin repetir.")

    # Precio Ridículo: oferta de hoy (o de ayer) de menos de 10 €, la más rebajada
    if ofertas_pr and not ya(estado, "precioridiculo", clave):
        ayer = (hoy_d - datetime.timedelta(days=1)).isoformat()
        pid = lambda o: str(o.get("ali_id") or o.get("joom_id") or o.get("enlace") or o.get("numero"))  # noqa: E731
        usados = {x.get("producto_id") for x in estado.get("precioridiculo", [])
                  if x.get("clave", "").startswith("regalo-") and x.get("fecha", "") >= hace}
        cand = [o for o in ofertas_pr if not o.get("ejemplo") and not o.get("solo_web")
                and str(o.get("fecha", ""))[:10] in (hoy, ayer) and str(o.get("enlace", "")).startswith("https://")
                and o.get("precio") is not None and o["precio"] < 10 and pid(o) not in usados]
        cand.sort(key=lambda o: (str(o.get("fecha", ""))[:10] != hoy, -dto(o), o["precio"], -(o.get("numero") or 0)))
        if cand:
            o = cand[0]
            foto = ""
            for f in dict.fromkeys((hoy, str(o.get("fecha", ""))[:10])):
                pin = PINES_PR.format(fecha=f, numero=o["numero"])
                if es_imagen(pin):
                    foto = pin
                    break
            if not foto and str(o.get("imagen", "")).startswith("https://"):
                foto = o["imagen"]
            texto = texto_regalo_pr(o)
            if foto:
                if visible(texto) > 1024:
                    texto = texto_regalo_pr(o, con_descripcion=False)
                r = api_archivo("sendPhoto", "photo", foto, chat_id=CANALES["precioridiculo"], caption=texto, parse_mode="HTML")
            else:
                r = api("sendMessage", chat_id=CANALES["precioridiculo"], text=texto, parse_mode="HTML",
                        link_preview_options={"is_disabled": True})
            if r.get("ok"):
                apuntar(estado, "precioridiculo", clave, ahora, r, {"producto_id": pid(o)})
                print(f"✅ precioridiculo: regalo del día Nº {o['numero']}")
                a_grande(estado, "precioridiculo", clave, ahora, r, texto_regalo_pr(o),
                         etiqueta_grande("precioridiculo", tienda(o), ahora), media=bool(foto),
                         texto_corto=texto_regalo_pr(o, con_descripcion=False), preview={"is_disabled": True})
            else:
                errores += 1
                fallo(estado, "precioridiculo", clave)
                print(f"❌ precioridiculo: regalo del día: {r.get('description')}")
        else:
            print("Regalo del día (Precio Ridículo): hoy no hay ofertas de menos de 10 € sin repetir.")
    return errores


def publicar(carpeta, cola_pr_ruta=None, web_pr_ruta=None):
    if not TOKEN:
        print("❌ Falta TELEGRAM_BOT_TOKEN: no se publica nada.")
        return 1
    ahora = datetime.datetime.now(ZONA)
    carpeta = Path(carpeta)
    estado = leer_json(carpeta / "publicado.json", {})
    cola_cf = leer_json(carpeta / "cola.json", {"piezas": []})
    cola_pr = leer_json(cola_pr_ruta, {"piezas": []}) if cola_pr_ruta else {"piezas": []}
    ofertas = leer_datos((RAIZ / "index.html").read_text(encoding="utf-8"))["OFERTAS"]
    por_numero = {o.get("numero"): o for o in ofertas if not o.get("ejemplo") and asin(o)}
    ofertas_pr = []
    if web_pr_ruta and Path(web_pr_ruta).exists():
        try:
            ofertas_pr = leer_datos(Path(web_pr_ruta).read_text(encoding="utf-8"))["OFERTAS"]
        except Exception as e:
            print("No pude leer las ofertas de Precio Ridículo:", type(e).__name__)
    por_numero_pr = {o.get("numero"): o for o in ofertas_pr if not o.get("ejemplo") and o.get("enlace")}
    print(f"Hora de Canarias: {ahora:%d/%m %H:%M}")

    errores = publicar_videos(estado, "chollofino", cola_cf, ahora, lambda p: texto_video_cf(p, por_numero),
                              lambda p: etiqueta_grande("chollofino"))
    errores += publicar_videos(estado, "precioridiculo", cola_pr, ahora, lambda p: texto_video_pr(p, por_numero_pr),
                               lambda p: etiqueta_video_pr(p, por_numero_pr, ahora))
    errores += publicar_mensajes(estado, "chollofino", cola_cf, ahora)
    errores += publicar_mensajes(estado, "precioridiculo", cola_pr, ahora)
    if web_pr_ruta:
        errores += publicar_cupones_pr(estado, Path(web_pr_ruta).parent / "cupones.json", ahora)
    errores += publicar_ofertas(estado, ofertas, cola_cf, ahora)
    errores += publicar_ofertas_pr(estado, ofertas_pr, cola_pr, ahora)
    try:  # el regalo del día nunca debe parar lo demás
        errores += publicar_regalo(estado, [o for o in ofertas if asin(o)], ofertas_pr, ahora)
    except Exception as e:
        errores += 1
        print(f"❌ regalo del día: {type(e).__name__}: {e}")
    try:
        errores += publicar_grande(estado, ahora)
        errores += publicar_resumen_grande(estado, ofertas, ofertas_pr, ahora)
        errores += publicar_temu(estado, ahora)
    except Exception as e:  # el canal grande nunca debe parar los otros dos
        errores += 1
        print(f"❌ canal grande: {type(e).__name__}: {e}")

    limite = (ahora.date() - datetime.timedelta(days=30)).isoformat()
    hoy = ahora.date().isoformat()
    estado = {c: ([x for x in v if x.get("fecha", "") >= limite] if isinstance(v, list)
                  else {k: n for k, n in v.items() if hoy in k}) for c, v in estado.items()}
    (carpeta / "publicado.json").write_text(json.dumps(estado, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 1 if errores else 0


if __name__ == "__main__":
    modo = sys.argv[1] if len(sys.argv) > 1 else "comprobar"
    if modo == "comprobar":
        sys.exit(comprobar())
    sys.exit(publicar(sys.argv[2] if len(sys.argv) > 2 else ".", sys.argv[3] if len(sys.argv) > 3 else None,
                      sys.argv[4] if len(sys.argv) > 4 else None))
