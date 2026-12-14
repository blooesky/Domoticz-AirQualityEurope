"""Offline integration tests using the Domoticz callback contract."""
import copy
import importlib.util
import json
import pathlib
import sys
import types
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.modules['Domoticz'] = types.SimpleNamespace()
spec = importlib.util.spec_from_file_location('air_plugin', ROOT / 'plugin.py')
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)
NOW = 1791220500


def payload():
    return {'current_units': dict(time='unixtime', european_aqi='EAQI', **{key: 'μg/m³' for _, key, _ in p.POLLUTANTS}),
            'current': dict(time=NOW - 900, european_aqi=58, pm2_5=29.5, pm10=41.8,
                            nitrogen_dioxide=56.1, ozone=32, sulphur_dioxide=6.2, carbon_monoxide=396)}


class Device:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.nValue, self.sValue, self.TimedOut = 0, '', 0
        self.updates, self.touches = [], 0

    def Create(self):
        p.Devices[self.Unit] = self

    def Update(self, **kwargs):
        self.updates.append(kwargs)
        self.__dict__.update(kwargs)

    def Touch(self):
        self.touches += 1


class Job:
    def __init__(self, url):
        self.url = url
        self.result = None
        self.closed = False
    def poll(self):
        if isinstance(self.result, Exception):
            raise self.result
        return self.result
    def close(self):
        self.closed = True


class PluginTests(unittest.TestCase):
    def setUp(self):
        p.Devices = {}
        p.Parameters = {'Mode1': '44.43', 'Mode2': '26.10', 'Mode3': '60', 'Mode4': 'ro'}
        p.Settings = {}
        self.logs = []
        p.Domoticz = types.SimpleNamespace(Device=Device,
                    Heartbeat=lambda n: None, Log=self.logs.append, Error=self.logs.append)
        self.clock = patch.object(p.time, 'time', return_value=NOW)
        self.clock.start()
        self.jobs = patch.object(p, "HttpJob", Job)
        self.jobs.start()
        self.plugin = p.BasePlugin()

    def tearDown(self):
        self.clock.stop()
        self.jobs.stop()

    def deliver(self, data=None):
        job = self.plugin.job
        job.result = json.dumps(data or payload()).encode()
        self.plugin.onHeartbeat()
        return job

    def test_lifecycle_api_contract(self):
        self.plugin.onStart()
        self.assertEqual(set(p.Devices), set(range(1, 10)))
        self.assertTrue(all(d.TimedOut for d in p.Devices.values()))
        conn = self.deliver()
        self.assertIn('domains=cams_europe', conn.url)
        self.assertTrue(conn.url.startswith('https://'))
        self.assertEqual(p.Devices[1].nValue, 2)
        self.assertEqual(p.Devices[2].sValue, '58')
        self.assertEqual(p.Devices[3].sValue, '29.5')
        self.assertEqual(p.Devices[8].sValue, '396')
        self.assertFalse(any(d.TimedOut for d in p.Devices.values()))
        self.assertIn('UTC', p.Devices[9].sValue)
        self.assertTrue(conn.closed)
        self.assertEqual(self.plugin.failures, 0)

    def test_all_zero_sample_preserves_values_and_recovers(self):
        self.plugin.onStart()
        self.deliver()
        previous = [d.sValue for d in p.Devices.values()]
        self.plugin.request()
        data = payload()
        for key in p.VARIABLES:
            data['current'][key] = 0
        self.deliver(data)
        self.assertIn("domains=cams_global", self.plugin.job.url)
        self.deliver(data)
        self.assertEqual(previous, [d.sValue for d in p.Devices.values()])
        self.assertTrue(all(d.TimedOut for d in p.Devices.values()))
        self.assertEqual(self.plugin.failures, 1)
        self.plugin.request()
        self.deliver()
        self.assertFalse(any(d.TimedOut for d in p.Devices.values()))

    def test_global_fallback_then_europe(self):
        self.plugin.onStart()
        data = payload()
        data["current"].update(dict.fromkeys(p.VARIABLES, 0))
        self.deliver(data)
        self.assertIn("domains=cams_global", self.plugin.job.url)
        data["current"].update(dict(zip(p.VARIABLES, [28, 8.8, 9.2, 9.3, 50, 2.1, 234])))
        self.deliver(data)
        self.assertIn("CAMS Global", p.Devices[9].sValue)
        self.assertEqual(p.Devices[2].sValue, "28")
        self.plugin.next_poll = 0
        self.plugin.onHeartbeat()
        self.assertIn("domains=cams_europe", self.plugin.job.url)
        self.deliver()
        self.assertIn("CAMS Europe", p.Devices[9].sValue)

    def test_coordinates(self):
        self.assertEqual(p.coordinates({'Mode1': '44,43', 'Mode2': '26,1'}, {}), (44.43, 26.1))
        self.assertEqual(p.coordinates({}, {'LocationLatitude': '44.43', 'LocationLongitude': '26.1'}), (44.43, 26.1))
        self.assertEqual(p.coordinates({}, {'Location': '44.43;26.1'}), (44.43, 26.1))
        self.assertEqual(p.coordinates({}, {'Location': {'Latitude': '44.43', 'Longitude': '26.1'}}), (44.43, 26.1))
        for params in ({}, {'Mode1': '44.4'}, {'Mode1': 'nan', 'Mode2': '26'},
                       {'Mode1': '0', 'Mode2': '0'}, {'Mode1': '95', 'Mode2': '26'}):
            with self.subTest(params=params), self.assertRaises(ValueError):
                p.coordinates(params, {})

    def test_missing_coordinates_recover_on_settings_change(self):
        p.Parameters.update(Mode1='', Mode2='')
        self.plugin.onStart()
        self.assertTrue(self.plugin.enabled)
        self.assertIsNone(self.plugin.job)
        p.Settings.update(Location='44.43;26.10')
        self.plugin.next_poll = 0
        self.plugin.onHeartbeat()
        self.deliver()
        self.assertEqual(self.plugin.failures, 0)

    def test_null_pollutant_preserves_old_value_but_marks_unavailable(self):
        self.plugin.onStart()
        self.deliver()
        self.plugin.request()
        data = payload()
        data['current']['pm2_5'] = None
        self.deliver(data)
        self.assertEqual(p.Devices[3].sValue, '29.5')
        self.assertTrue(p.Devices[3].TimedOut)
        self.assertFalse(p.Devices[2].TimedOut)
        self.assertIn('Indisponibil: PM2.5', p.Devices[9].sValue)

    def test_missing_aqi_does_not_report_good(self):
        self.plugin.onStart()
        data = payload()
        data['current']['european_aqi'] = None
        self.deliver(data)
        self.assertTrue(p.Devices[1].TimedOut)
        self.assertTrue(p.Devices[2].TimedOut)
        self.assertFalse(p.Devices[3].TimedOut)

    def test_same_values_touch_without_events(self):
        self.plugin.onStart()
        self.deliver()
        counts = {u: len(d.updates) for u, d in p.Devices.items()}
        self.plugin.request()
        self.deliver()
        self.assertEqual(counts, {u: len(d.updates) for u, d in p.Devices.items()})
        self.assertTrue(all(d.touches == 1 for d in p.Devices.values()))

    def test_http_failure_timeout_late_response_and_recovery(self):
        self.plugin.onStart()
        self.deliver()
        self.plugin.request()
        conn = self.plugin.job
        conn.result = RuntimeError('HTTP 429')
        self.plugin.onHeartbeat()
        self.assertTrue(all(d.TimedOut for d in p.Devices.values()))
        self.assertGreater(self.plugin.next_poll, p.time.monotonic())
        conn.result = json.dumps(payload()).encode()
        self.plugin.onHeartbeat()
        self.assertTrue(p.Devices[2].TimedOut)
        self.plugin.request()
        self.deliver()
        self.assertFalse(p.Devices[2].TimedOut)
        self.plugin.request()
        self.plugin.started_at -= 31
        self.plugin.onHeartbeat()
        self.assertTrue(p.Devices[2].TimedOut)

    def test_pending_does_not_duplicate_and_stop_closes(self):
        self.plugin.onStart()
        job = self.plugin.job
        self.plugin.onHeartbeat()
        self.plugin.request()
        self.assertIs(self.plugin.job, job)
        self.plugin.onStop()
        self.assertTrue(job.closed)
        self.assertIsNone(self.plugin.job)

    def test_bad_json_recovery(self):
        self.plugin.onStart()
        self.plugin.job.result = b"{broken"
        self.plugin.onHeartbeat()
        self.assertEqual(self.plugin.failures, 1)
        self.assertTrue(all(d.TimedOut for d in p.Devices.values()))
        self.plugin.request()
        self.deliver()
        self.assertEqual(self.plugin.failures, 0)

    def test_bad_payloads(self):
        for key, value in [('time', NOW - 7201), ('time', NOW + 901), ('time', None)]:
            data = payload()
            data['current'][key] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                p.parse_current(data, NOW)
        for value in [None, -1, float('nan'), float('inf'), True, '42']:
            data = payload()
            data['current']['pm2_5'] = value
            self.assertIsNone(p.parse_current(data, NOW)[1]['pm2_5'])
        data = payload()
        data['current']['pm2_5'] = 0
        self.assertEqual(p.parse_current(data, NOW)[1]['pm2_5'], 0)
        data['current_units']['pm2_5'] = 'ppm'
        self.assertIsNone(p.parse_current(data, NOW)[1]['pm2_5'])

    def test_band_boundaries(self):
        for value, expected in [(0, 0), (20, 0), (20.01, 1), (40, 1), (40.01, 2),
                                (60, 2), (60.01, 3), (80, 3), (80.01, 4), (100, 4), (100.01, 5), (800, 5)]:
            self.assertEqual(p.category(value), expected)

    def test_stop_and_invalid_interval(self):
        self.plugin.onStart()
        conn = self.plugin.job
        self.plugin.onStop()
        self.plugin.next_poll = 0
        self.plugin.onHeartbeat()
        self.assertIsNone(self.plugin.job)
        self.assertTrue(conn.closed)
        p.Parameters['Mode3'] = '0'
        self.plugin = p.BasePlugin()
        self.plugin.onStart()
        self.assertFalse(self.plugin.enabled)

    def test_english_and_existing_devices_preserved(self):
        p.Parameters['Mode4'] = 'en'
        self.plugin.onStart()
        self.deliver()
        p.Devices[3].Name = 'My particles'
        old = p.Devices[3]
        self.plugin.create_devices()
        self.assertIs(p.Devices[3], old)
        self.assertEqual(p.Devices[3].Name, 'My particles')
        self.assertIn('Moderate', p.Devices[1].sValue)


if __name__ == '__main__':
    unittest.main()
