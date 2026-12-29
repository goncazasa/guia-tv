"""Junta en un solo archivo XMLTV la programación de los canales de canales.json.

  python3 guia.py publico
"""
import gzip
import io
import json
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

EPGSHARE = "https://epgshare01.online/epgshare01/epg_ripper_{}.xml.gz"
MJH = "https://raw.githubusercontent.com/matthuisman/i.mjh.nz/master/{}/{}.xml.gz"


def url_de(fuente):
    if fuente == "tdt":
        return "https://www.tdtchannels.com/epg/TV.xml.gz"
    if fuente.startswith("mjh_"):
        _, plataforma, pais = fuente.split("_")
        return MJH.format(plataforma, pais)
    return EPGSHARE.format(fuente)


def fecha(texto):
    try:
        return datetime.strptime(texto.strip(), "%Y%m%d%H%M%S %z")
    except ValueError:
        return datetime.strptime(texto[:14], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)


def programas(datos, deseados, desde, hasta):
    """Devuelve {id de origen: [programa]} leyendo sin cargar el XML entero."""
    if datos[:2] == b"\x1f\x8b":
        datos = gzip.decompress(datos)
    if b"<!ENTITY" in datos[:10000]:
        raise ValueError("XML con entidades")
    salida = {}
    for _, el in ET.iterparse(io.BytesIO(datos)):
        if el.tag == "programme":
            canal = el.get("channel")
            if canal in deseados and el.get("stop"):
                if fecha(el.get("stop")) > desde and fecha(el.get("start")) < hasta:
                    p = {"start": el.get("start"), "stop": el.get("stop")}
                    for campo in ("title", "sub-title", "desc"):
                        hijo = el.find(campo)
                        if hijo is not None and hijo.text:
                            p[campo] = hijo.text.strip()[:240]
                    if "title" in p:
                        salida.setdefault(canal, []).append(p)
            el.clear()
        elif el.tag == "channel":
            el.clear()
    return salida


def main():
    destino = Path(sys.argv[1])
    destino.mkdir(parents=True, exist_ok=True)
    canales = json.loads(Path(__file__).with_name("canales.json").read_text(encoding="utf-8"))
    ahora = datetime.now(timezone.utc)
    hallados, avisos = {}, []
    for fuente in sorted({c["fuente"] for c in canales.values()}):
        mios = {n: c for n, c in canales.items() if c["fuente"] == fuente}
        try:
            peticion = urllib.request.Request(url_de(fuente), headers={"User-Agent": "guia-tv/1.0"})
            with urllib.request.urlopen(peticion, timeout=180) as r:
                datos = r.read()
            por_origen = programas(datos, {c["origen"] for c in mios.values()},
                                   ahora - timedelta(hours=6), ahora + timedelta(days=3))
        except Exception as e:  # una fuente caída no debe dejar sin guía a las demás
            avisos.append(f"fuente {fuente} no disponible: {e}")
            continue
        for nombre, c in mios.items():
            if c["origen"] in por_origen:
                hallados[nombre] = por_origen[c["origen"]]

    raiz = ET.Element("tv", {"generator-info-name": "guia-tv"})
    escritos = set()
    for nombre, c in canales.items():
        if nombre in hallados and c["id"] not in escritos:
            canal = ET.SubElement(raiz, "channel", id=c["id"])
            ET.SubElement(canal, "display-name").text = nombre
            escritos.add(c["id"])
    escritos = set()
    for nombre, c in canales.items():
        if nombre not in hallados or c["id"] in escritos:
            continue
        escritos.add(c["id"])
        for p in sorted(hallados[nombre], key=lambda p: fecha(p["start"])):
            e = ET.SubElement(raiz, "programme", start=p["start"], stop=p["stop"], channel=c["id"])
            for campo in ("title", "sub-title", "desc"):
                if campo in p:
                    ET.SubElement(e, campo).text = p[campo]

    sin = [n for n in canales if n not in hallados]
    resumen = [f"Generada: {ahora:%Y-%m-%d %H:%M} UTC", f"Canales con programación: {len(hallados)} de {len(canales)}"]
    resumen += avisos + [f"sin programas hoy: {n}" for n in sin]
    print("\n".join(resumen))
    if len(hallados) < len(canales) * 0.6:
        sys.exit("demasiados canales sin programación: se conserva la guía anterior")
    xml = ET.tostring(raiz, encoding="utf-8", xml_declaration=True)
    (destino / "guia.xml").write_bytes(xml)
    (destino / "guia.xml.gz").write_bytes(gzip.compress(xml, 9))
    (destino / "estado.txt").write_text("\n".join(resumen) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
