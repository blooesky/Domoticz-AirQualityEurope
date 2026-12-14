# -*- coding: utf-8 -*-
"""
<plugin key="AirQualityEurope" name="Air Quality Europe - Open-Meteo / CAMS" author="Everpro" version="1.0.3" externallink="https://github.com/blooesky/Domoticz-AirQualityEurope">
    <description>
        <h2>Calitatea aerului în Europa / Air Quality Europe</h2>
        <p>AQI european și poluanți estimați de modelul CAMS Europe prin Open-Meteo. Nu sunt măsurători de la o stație locală.</p>
        <p>Introduceți ambele coordonate sau lăsați ambele câmpuri goale pentru locația din Domoticz. Fără cheie API, pentru utilizare necomercială.</p>
    <p>European AQI and pollutant estimates from CAMS Europe via Open-Meteo. Enter both coordinates or leave both blank to use the Domoticz location. No API key is required for non-commercial use.</p>
        <p><a href="https://github.com/blooesky/Domoticz-AirQualityEurope">GitHub: Domoticz-AirQualityEurope</a></p>
        <p>Dacă toate valorile sunt zero, se încearcă CAMS Global. / If all values are zero, the plugin tries CAMS Global.</p>
    </description>
    <params>
        <param field="Mode1" label="Latitudine / Latitude (gol / blank = Domoticz)" width="220px" required="false" default=""/>
        <param field="Mode2" label="Longitudine / Longitude (gol / blank = Domoticz)" width="220px" required="false" default=""/>
        <param field="Mode3" label="Actualizare / Refresh (minute: 15-1440)" width="100px" required="true" default="60"/>
        <param field="Mode4" label="Limba senzorilor / Sensor language" width="150px">
            <options>
                <option label="Română" value="ro" default="true"/>
                <option label="English" value="en"/>
            </options>
        </param>
        <param field="Mode6" label="Debug" width="100px">
            <options>
                <option label="Nu / No" value="0" default="true"/>
                <option label="Da / Yes" value="1"/>
            </options>
        </param>
    </params>
</plugin>
"""

import datetime
import json
import math
import os
import signal
import tempfile
import time
from urllib.parse import urlencode

import Domoticz

VERSION = "1.0.3"
HOST = "air-quality-api.open-meteo.com"
CURL = "/usr/bin/curl"
MAX_BODY = 1024 * 1024
REQUEST_TIMEOUT = 30


class HttpJob:
    """One external HTTPS request; no Python worker threads or Domoticz transport."""
    def __init__(self, url):
        self.output = tempfile.TemporaryFile(mode="w+b")
        self.pid = None
        try:
            args = [CURL, "--disable", "--silent", "--show-error", "--fail",
                    "--proto", "=https", "--connect-timeout", "10",
                    "--max-time", "25", "--max-filesize", str(MAX_BODY),
                    "--header", "Accept: application/json",
                    "--user-agent", "Domoticz-AirQualityEurope/" + VERSION,
                    "--", url]
            self.pid = os.posix_spawn(CURL, args, os.environ.copy(), file_actions=[
                (os.POSIX_SPAWN_DUP2, self.output.fileno(), 1),
                (os.POSIX_SPAWN_OPEN, 2, os.devnull, os.O_WRONLY, 0),
                (os.POSIX_SPAWN_OPEN, 0, os.devnull, os.O_RDONLY, 0),
            ])
        except BaseException:
            self.output.close()
            raise

    def poll(self):
        if self.pid is None:
            raise RuntimeError("HTTP job already completed")
        try:
            pid, status = os.waitpid(self.pid, os.WNOHANG)
        except ChildProcessError:
            self.pid = None
            self.output.close()
            raise RuntimeError("HTTP child status unavailable")
        if not pid:
            return None
        self.pid = None
        try:
            code = os.waitstatus_to_exitcode(status)
            if code:
                raise RuntimeError("curl exit code %s" % code)
            self.output.seek(0)
            body = self.output.read(MAX_BODY + 1)
            if len(body) > MAX_BODY:
                raise ValueError("Response too large")
            return body
        finally:
            self.output.close()

    def close(self):
        try:
            if self.pid is not None:
                # Check ownership before signaling; a completed child may have
                # been reaped by the hosting application.
                try:
                    pid, _ = os.waitpid(self.pid, os.WNOHANG)
                except ChildProcessError:
                    pid = self.pid
                if pid:
                    self.pid = None
                    return
                try:
                    os.kill(self.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                # Reap the killed child; never wait for network completion.
                try:
                    os.waitpid(self.pid, 0)
                except ChildProcessError:
                    pass
                self.pid = None
        finally:
            self.output.close()

# Stable unit IDs: do not reorder when adding sensors.
POLLUTANTS = (
    (3, "pm2_5", "PM2.5"),
    (4, "pm10", "PM10"),
    (5, "nitrogen_dioxide", "NO₂"),
    (6, "ozone", "O₃"),
    (7, "sulphur_dioxide", "SO₂"),
    (8, "carbon_monoxide", "CO"),
)
VARIABLES = ("european_aqi",) + tuple(p[1] for p in POLLUTANTS)
LABELS = {
    "ro": ("Bună", "Acceptabilă", "Moderată", "Slabă", "Foarte slabă", "Extrem de slabă"),
    "en": ("Good", "Fair", "Moderate", "Poor", "Very poor", "Extremely poor"),
}


def valid_number(value):
    """Missing/negative/non-finite values never become a reassuring zero."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) and value >= 0 else None


def category(aqi):
    # API bands: 0..20, >20..40, >40..60, >60..80, >80..100, >100.
    for index, limit in enumerate((20, 40, 60, 80, 100)):
        if aqi <= limit:
            return index
    return 5


def number_text(value):
    return ("%.2f" % value).rstrip("0").rstrip(".")


def coordinates(parameters, settings):
    lat = str(parameters.get("Mode1", "")).strip()
    lon = str(parameters.get("Mode2", "")).strip()
    if bool(lat) != bool(lon):
        raise ValueError("Completați ambele coordonate / Enter both coordinates")
    if not lat:
        # Domoticz stores the Location preference as "latitude;longitude".
        location = settings.get("Location", "")
        if isinstance(location, str) and ";" in location:
            parts = location.split(";")
            if len(parts) != 2:
                raise ValueError("Locație Domoticz invalidă / Invalid Domoticz location")
            lat, lon = (part.strip() for part in parts)
        elif isinstance(location, dict):
            lat = str(location.get("Latitude", "")).strip()
            lon = str(location.get("Longitude", "")).strip()
        else:
            lat = str(settings.get("LocationLatitude", "")).strip()
            lon = str(settings.get("LocationLongitude", "")).strip()
    if not lat or not lon:
        raise ValueError("Lipsesc coordonatele. Completați latitudinea și longitudinea / Coordinates missing")
    try:
        lat, lon = float(lat.replace(",", ".")), float(lon.replace(",", "."))
    except ValueError:
        raise ValueError("Coordonate invalide / Invalid coordinates")
    if not math.isfinite(lat) or not math.isfinite(lon):
        raise ValueError("Coordonate invalide / Invalid coordinates")
    # Bounding domain of CAMS Europe, not political borders of Europe.
    if not (30 <= lat <= 72 and -25 <= lon <= 45):
        raise ValueError("În afara domeniului CAMS Europe (30..72 N, -25..45 E) / Outside CAMS Europe domain")
    return lat, lon


class AllZeroSample(ValueError):
    """The AQI and every pollutant are simultaneously zero."""


def parse_current(payload, now):
    if not isinstance(payload, dict) or payload.get("error"):
        raise ValueError("Răspuns API invalid / Invalid API response")
    current = payload.get("current")
    units = payload.get("current_units")
    if not isinstance(current, dict) or not isinstance(units, dict):
        raise ValueError("Lipsesc datele curente / Missing current data")
    stamp = valid_number(current.get("time"))
    if units.get("time") != "unixtime" or stamp is None:
        raise ValueError("Ora datelor este invalidă / Invalid data timestamp")
    if now - stamp > 7200 or stamp - now > 900:
        raise ValueError("Date expirate sau ora sistemului incorectă / Stale data or incorrect system clock")
    values = {}
    for key in VARIABLES:
        value = valid_number(current.get(key))
        unit = units.get(key)
        unit = unit.replace("μ", "µ") if isinstance(unit, str) else ""
        expected = "EAQI" if key == "european_aqi" else "µg/m³"
        values[key] = value if unit == expected else None
    if not any(value is not None for value in values.values()):
        raise ValueError("Nu există valori disponibile pentru coordonate / No data available for coordinates")
    if all(value == 0 for value in values.values()):
        raise AllZeroSample("Citire respinsă: AQI și toți poluanții sunt zero / Rejected all-zero air quality sample")
    return stamp, values


class BasePlugin:
    def __init__(self):
        self.job = None
        self.pending = False
        self.started_at = 0
        self.next_poll = 0
        self.failures = 0
        self.interval = 3600
        self.language = "ro"
        self.enabled = False
        self.debug = False
        self.location = None
        self.last_sample = None
        self.error_message = None

    def onStart(self):
        self.language = Parameters.get("Mode4", "ro")
        if self.language not in LABELS:
            self.language = "ro"
        self.debug = Parameters.get("Mode6", "0") == "1"
        Domoticz.Heartbeat(10)
        try:
            minutes = int(Parameters.get("Mode3", "60") or "60")
            if not 15 <= minutes <= 1440:
                raise ValueError("Interval permis: 15-1440 minute / Allowed interval: 15-1440 minutes")
            self.interval = minutes * 60
            self.create_devices()
            self.mark_unavailable()
            self.enabled = True
            self.request()
            Domoticz.Log("Air Quality Europe v%s; refresh %s min; Open-Meteo / CAMS Europe + CAMS Global" % (VERSION, minutes))
        except Exception as exc:
            self.enabled = False
            self.mark_unavailable()
            Domoticz.Error(str(exc))

    def create_devices(self):
        ro = self.language == "ro"
        definitions = [
            (1, "Calitatea aerului" if ro else "Air quality", "Alert", None),
            (2, "AQI european" if ro else "European AQI", "Custom", "AQI"),
        ]
        definitions.extend((unit, label, "Custom", "µg/m³") for unit, _, label in POLLUTANTS)
        definitions.append((9, "Detalii aer" if ro else "Air details", "Text", None))
        for unit, name, type_name, axis_unit in definitions:
            if unit not in Devices:
                kwargs = {"Name": name, "Unit": unit, "TypeName": type_name, "Used": 1}
                if axis_unit:
                    kwargs["Options"] = {"Custom": "1;" + axis_unit}
                Domoticz.Device(**kwargs).Create()
                if unit not in Devices:
                    raise RuntimeError("Nu se pot crea senzorii. Activați Accept new Hardware Devices / Enable Accept new Hardware Devices")

    def update(self, unit, nvalue, text):
        device = Devices.get(unit)
        if device is None:
            return
        if device.nValue != nvalue or device.sValue != text or device.TimedOut:
            device.Update(nValue=nvalue, sValue=text, TimedOut=0)
        else:
            # Refresh last-seen without firing events or changing the value.
            device.Touch()

    def mark_unavailable(self, units=None):
        for unit in (units if units is not None else range(1, 10)):
            device = Devices.get(unit)
            if device is not None and not device.TimedOut:
                device.Update(nValue=device.nValue, sValue=device.sValue, TimedOut=1, SuppressTriggers=True)

    def close_job(self):
        job, self.job = self.job, None
        self.pending = False
        if job is not None:
            job.close()

    def fail(self, message):
        self.close_job()
        self.mark_unavailable()
        self.failures += 1
        delay = min(self.interval, 300 * (2 ** min(self.failures - 1, 4)))
        self.next_poll = time.monotonic() + delay
        if message != self.error_message or self.debug:
            Domoticz.Error("Air Quality Europe: %s; retry %s s" % (message, delay))
        self.error_message = message

    def request(self, domain="cams_europe"):
        if self.pending or not self.enabled:
            return
        try:
            location = coordinates(Parameters, Settings)
            if self.location != location:
                self.mark_unavailable()
                self.last_sample = None
            self.location = location
            self.domain = domain
            query = urlencode({
                "latitude": location[0], "longitude": location[1],
                "current": ",".join(VARIABLES), "domains": domain,
                "timeformat": "unixtime", "timezone": "GMT",
            })
            self.job = HttpJob("https://" + HOST + "/v1/air-quality?" + query)
            self.pending = True
            self.started_at = time.monotonic()
        except Exception as exc:
            self.fail(str(exc))

    def collect(self):
        try:
            body = self.job.poll()
            if body is None:
                return
            self.close_job()
            try:
                stamp, values = parse_current(json.loads(body), time.time())
            except AllZeroSample:
                if self.domain == "cams_global":
                    raise
                Domoticz.Log("CAMS Europe: toate valorile zero / all values zero. Trying CAMS Global.")
                self.request("cams_global")
                return
            if self.domain == "cams_global" and not any(values.values()):
                raise ValueError("CAMS Global: date insuficiente / insufficient data")
            self.apply_values(stamp, values)
            self.last_sample = stamp
            if self.failures:
                Domoticz.Log("Air Quality Europe: conexiune restabilită / Connection restored")
            self.failures = 0
            self.error_message = None
            self.next_poll = time.monotonic() + self.interval
            if self.debug:
                Domoticz.Log("Air Quality Europe: date actualizate / Data updated")
        except Exception as exc:
            self.fail(str(exc))

    def apply_values(self, stamp, values):
        ro = self.language == "ro"
        aqi = values["european_aqi"]
        if aqi is None:
            self.mark_unavailable((1, 2))
            quality = "AQI indisponibil" if ro else "AQI unavailable"
        else:
            index = category(aqi)
            quality = LABELS[self.language][index]
            # Domoticz has five alert levels, AQI has six bands.
            severity = (1, 1, 2, 3, 4, 4)[index]
            self.update(1, severity, "%s | AQI %s" % (quality, number_text(aqi)))
            self.update(2, 0, number_text(aqi))
        details = [quality]
        if aqi is not None:
            details.append("AQI " + number_text(aqi))
        missing = []
        for unit, key, label in POLLUTANTS:
            value = values[key]
            if value is None:
                self.mark_unavailable((unit,))
                missing.append(label)
            else:
                self.update(unit, 0, number_text(value))
                details.append("%s: %s µg/m³" % (label, number_text(value)))
        if missing:
            details.append(("Indisponibil: " if ro else "Unavailable: ") + ", ".join(missing))
        stamp_text = datetime.datetime.fromtimestamp(stamp, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        details.append(("Ora datelor: " if ro else "Data time: ") + stamp_text)
        source = "CAMS Global" if self.domain == "cams_global" else "CAMS Europe"
        details.append(("Estimare" if ro else "Model estimate") + " | Open-Meteo / " + source)
        self.update(9, 0, " | ".join(details))

    def onHeartbeat(self):
        if not self.enabled:
            return
        if self.last_sample is not None and time.time() - self.last_sample > max(7200, self.interval + 3600):
            self.mark_unavailable()
        if self.pending:
            if time.monotonic() - self.started_at > REQUEST_TIMEOUT:
                self.fail("Timp de așteptare depășit / Request timeout")
            else:
                self.collect()
        elif time.monotonic() >= self.next_poll:
            self.request()

    def onStop(self):
        self.enabled = False
        self.close_job()


_plugin = BasePlugin()


def onStart():
    _plugin.onStart()


def onHeartbeat():
    _plugin.onHeartbeat()


def onStop():
    _plugin.onStop()
