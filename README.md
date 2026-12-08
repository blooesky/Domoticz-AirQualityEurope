# Air Quality Europe for Domoticz

Display the current European Air Quality Index (AQI) and six pollutant concentrations for a location of your choice. Each hardware instance monitors one location. Sensor names and status messages are available in English and Romanian.

Version **1.0.0** uses CAMS ENSEMBLE estimates supplied by Open-Meteo. The regional model covers grid cells of roughly 11 km, so readings may differ from a nearby monitoring station, especially near traffic or smoke.

## Installation

You need Domoticz with Python 3 plugin support, internet access over HTTPS and an accurate system clock. Python 3.9 or later is recommended. The plugin uses the Python standard library and requires no additional packages.

1. From your Domoticz plugins directory, clone the repository. Adjust the path if you installed Domoticz elsewhere.

   ```bash
   cd ~/domoticz/plugins
   git clone https://github.com/blooesky/Domoticz-AirQualityEurope.git AirQualityEurope
   ```

   For a ZIP installation, extract the files so that the plugin is located at `~/domoticz/plugins/AirQualityEurope/plugin.py`.

2. Restart Domoticz with `sudo systemctl restart domoticz`.
3. In **Setup → Settings**, temporarily enable **Accept new Hardware Devices** if necessary.
4. In **Setup → Hardware**, select **Air Quality Europe - Open-Meteo / CAMS**, give the hardware a name and configure it using the settings below. Select **English** for English sensor names on first creation.
5. Click **Add**. The plugin creates nine devices and marks them as used. Find them under **Utility** or **Setup → Devices**.

Leave the hardware **Data Timeout** set to **Disabled**. The plugin handles connection failures and stale data itself. A hardware timeout shorter than the refresh interval can cause unnecessary restarts.

## Settings

| Field | Description |
|---|---|
| Latitude and longitude | Enter both WGS84 coordinates, or leave both blank to use **Setup → Settings → Location**. Decimal points and commas are accepted. Longitude is positive east of Greenwich and negative west of it. |
| Refresh interval | 15 to 1,440 minutes. Default is 60 minutes. |
| Sensor language | Romanian (default) or English. Changing the language updates status text. Existing device names are preserved and can be renamed manually. |
| Debug | Enables additional diagnostic logging. |

Coordinates are sent to Open-Meteo. The plugin has no default coordinates and does not infer a location from your IP address. If it cannot read the Domoticz location, enter both coordinates manually. The supported bounds are 30°–72° N and 25° W–45° E. For example, use latitude `44.4268` and longitude `26.1025` for central Bucharest.

## Devices

| Unit ID | Reading | Domoticz type | Value |
|---|---|---|---|
| 1 | Air quality | Alert | Category and AQI value |
| 2 | European AQI | Custom | Numeric index |
| 3 | PM2.5 | Custom | µg/m³ |
| 4 | PM10 | Custom | µg/m³ |
| 5 | Nitrogen dioxide (NO₂) | Custom | µg/m³ |
| 6 | Ozone (O₃) | Custom | µg/m³ |
| 7 | Sulphur dioxide (SO₂) | Custom | µg/m³ |
| 8 | Carbon monoxide (CO) | Custom | µg/m³ |
| 9 | Air quality details | Text | Summary, sample time in UTC and data source |

The sensors report estimates for the current hour. Use the numeric readings for graphs, notifications and automations in Domoticz. Check sensor availability before acting on a reading.

## Understanding the alert

The plugin uses the European AQI returned by Open-Meteo. The number is an index, not a percentage. The alert text reports the full category even when two categories share a Domoticz colour.

| European AQI | Category | Domoticz alert |
|---|---|---|
| 0–20 | Good | 1 · Green |
| >20 to 40 | Fair | 1 · Green |
| >40 to 60 | Moderate | 2 · Yellow |
| >60 to 80 | Poor | 3 · Orange |
| >80 to 100 | Very poor | 4 · Red |
| >100 | Extremely poor | 4 · Red |

## Refresh and availability

The first request starts when the hardware is enabled. Subsequent requests use the configured interval and the native asynchronous Domoticz connection. The European model provides hourly values, so polling more frequently can return the same sample.

- Changed readings update the device. Identical readings receive a Domoticz `Touch()` to refresh activity without generating a change event.
- A failed request retains the previous readings and marks devices as timed out. Treat retained readings as historical. A missing value or unexpected unit marks only the affected reading unavailable.
- The plugin rejects samples older than two hours or more than 15 minutes in the future. With long refresh intervals, check the UTC sample time on the text device.
- Requests retry after approximately 5, 10, 20, 40 and then 80 minutes, capped at the configured refresh interval. Available sensors recover automatically after a valid response.
- Restarting the hardware preserves existing devices and recreates any missing ones.

## Updating

For an installation made with the clone command above, run these commands as the user who owns the plugin directory:

```bash
cd ~/domoticz/plugins/AirQualityEurope
git pull --ff-only
sudo systemctl restart domoticz
```

For a ZIP installation, replace `plugin.py` in the same directory and restart Domoticz. Keep the existing hardware entry to preserve device IDs and history.

## Troubleshooting

| Symptom | What to check |
|---|---|
| Hardware type missing | Verify the location of `plugin.py`, Python plugin support and the Domoticz log after restart. |
| Missing coordinates | Enter both coordinates or configure the Domoticz location. |
| HTTP 429 | Increase the refresh interval and allow time for the service to accept requests again. |
| Stale data | Check the system clock and NTP synchronisation. |
| Connection failure | Verify DNS and HTTPS access to `air-quality-api.open-meteo.com` on port 443. |
| Devices missing | Enable new hardware devices, restart the hardware and check the log. |

## Testing

Run the offline tests from the plugin directory:

```bash
python3 -m unittest discover -s tests -v
```

The tests use a simulated Domoticz interface and cover coordinates, AQI thresholds, missing values, invalid responses, timeouts, recovery and device preservation. Verify operation on your own Domoticz installation.

## Data sources and terms

Air quality data is provided by **CAMS ENSEMBLE** through **Open-Meteo**. This version uses the public endpoint for non-commercial use without an API key. For commercial use, consult the provider's terms and endpoint requirements.

- [Open-Meteo Air Quality API](https://open-meteo.com/en/docs/air-quality-api)
- [CAMS European air quality forecasts](https://ads.atmosphere.copernicus.eu/datasets/cams-europe-air-quality-forecasts)
- [Open-Meteo terms](https://open-meteo.com/en/terms)
- [Domoticz Python plugin documentation](https://wiki.domoticz.com/Developing_a_Python_plugin)
