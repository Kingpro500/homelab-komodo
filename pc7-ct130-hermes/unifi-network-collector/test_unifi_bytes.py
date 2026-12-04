import importlib.util
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

ROOT = os.path.dirname(__file__)

def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

collector = load("unifi_network_collector")
exporter = load("wan_flap_metrics")


class UniFiBytesTests(unittest.TestCase):
    def run_collector(self, schema="new", port=None):
        with tempfile.TemporaryDirectory() as directory:
            db = os.path.join(directory, "test.db")
            connection = sqlite3.connect(db)
            if schema == "old":
                connection.execute("""CREATE TABLE unifi_port_snapshots (
                    observed_at TEXT NOT NULL, device_name TEXT NOT NULL, port_index INTEGER NOT NULL,
                    port_name TEXT, up INTEGER, speed_mbps INTEGER, rx_errors INTEGER, tx_errors INTEGER,
                    rx_dropped INTEGER, tx_dropped INTEGER, sample_error TEXT,
                    PRIMARY KEY (observed_at, device_name, port_index))""")
            connection.commit(); connection.close()
            with patch.object(collector, "DB", db), patch.object(collector, "api", return_value=([
                {"name": "USW Flex 2.5G 5", "type": "usw", "state": 1,
                 "port_table": [port or {"port_idx": 2, "name": "Port 2", "up": True,
                                      "speed": 2500, "rx_bytes": 0, "tx_bytes": 1234}]}
            ], [])):
                collector.main()
            connection = sqlite3.connect(db)
            columns = {row[1] for row in connection.execute("PRAGMA table_info(unifi_port_snapshots)")}
            row = connection.execute("SELECT rx_bytes,tx_bytes FROM unifi_port_snapshots").fetchone() if "rx_bytes" in columns else None
            connection.close()
            return columns, row

    def test_new_schema_preserves_zero_and_valid_bytes(self):
        columns, row = self.run_collector()
        self.assertIn("rx_bytes", columns); self.assertIn("tx_bytes", columns)
        self.assertEqual(row, (0, 1234))

    def test_old_schema_still_collects_existing_ports(self):
        columns, row = self.run_collector("old")
        self.assertIn("rx_bytes", columns); self.assertEqual(row, (0, 1234))

    def test_missing_and_invalid_bytes_are_null(self):
        _, row = self.run_collector(port={"port_idx": 2, "name": "Port 2", "up": True,
                                          "speed": 2500, "rx_bytes": "bad", "tx_bytes": None})
        self.assertEqual(row, (None, None))

    def test_exporter_omits_null_but_keeps_zero(self):
        with tempfile.TemporaryDirectory() as directory:
            db = os.path.join(directory, "test.db")
            c = sqlite3.connect(db)
            c.executescript("""
                CREATE TABLE outages (duration_s INTEGER, ended_at TEXT, started_at TEXT, gateway_status TEXT, gateway_loss_pct REAL, gateway_delay_ms REAL);
                CREATE TABLE interface_snapshots (observed_at TEXT,received_packets INTEGER,sent_packets INTEGER,received_bytes INTEGER,sent_bytes INTEGER,received_errors INTEGER,dropped_packets INTEGER,send_errors INTEGER,collisions INTEGER);
                CREATE TABLE probe_events (id INTEGER,target TEXT,state TEXT,observed_at TEXT,latency_ms REAL);
                CREATE TABLE unifi_device_snapshots (observed_at TEXT,name TEXT,device_type TEXT,state INTEGER,sample_error TEXT);
                CREATE TABLE unifi_port_snapshots (observed_at TEXT,device_name TEXT,port_index INTEGER,port_name TEXT,up INTEGER,speed_mbps INTEGER,rx_errors INTEGER,tx_errors INTEGER,rx_dropped INTEGER,tx_dropped INTEGER,rx_bytes INTEGER,tx_bytes INTEGER);
            """)
            c.execute("INSERT INTO unifi_device_snapshots VALUES ('2026-01-01T00:00:00','USW Flex 2.5G 5','usw',1,NULL)")
            c.execute("INSERT INTO unifi_port_snapshots VALUES ('2026-01-01T00:00:00','USW Flex 2.5G 5',2,'Port 2',1,2500,0,0,0,0,0,NULL)")
            c.commit()
            with patch.object(exporter, "DB", db):
                text = exporter.metrics()
            self.assertIn('unifi_network_switch_port_rx_bytes_total{device="USW Flex 2.5G 5",port_index="2",port_name="Port 2"} 0', text)
            c.execute("INSERT INTO unifi_port_snapshots VALUES ('2026-01-01T00:00:00','USW Flex 2.5G 5',2,'Port 2',1,2500,0,0,0,0,0,NULL)")
            now = datetime.now()
            c.execute("CREATE TABLE edgeswitch_port_snapshots (observed_at TEXT,port TEXT,link_up INTEGER,speed TEXT,rx_errors INTEGER,tx_errors INTEGER,dropped INTEGER,poe_w REAL,sample_error TEXT)")
            c.executemany("INSERT INTO edgeswitch_port_snapshots VALUES (?,?,?,?,?,?,?,?,?)", [
                ((now - timedelta(minutes=1)).isoformat(), "0/7", 1, "1000-full", 0, 0, 10949, 0.0, None),
                ((now - timedelta(minutes=1)).isoformat(), "collector", 1, None, 0, 0, 0, None, None),
                ((now - timedelta(minutes=1)).isoformat(), "lag1", 1, None, 0, 0, 0, None, None),
                ((now - timedelta(minutes=1)).isoformat(), "0/8", 1, "1000-full", 0, 0, 1, 0.0, "read failed"),
                ((now - timedelta(hours=1)).isoformat(), "0/9", 1, "1000-full", 0, 0, 2, 0.0, None),
            ])
            c.commit(); c.close()
            with patch.object(exporter, "DB", db):
                text = exporter.metrics()
            self.assertIn('edgeswitch_port_link_up{port="0/7"} 1', text)
            self.assertIn('edgeswitch_port_dropped_total{port="0/7"} 10949', text)
            self.assertIn('edgeswitch_port_rx_errors_total{port="0/7"} 0', text)
            self.assertIn('edgeswitch_port_tx_errors_total{port="0/7"} 0', text)
            self.assertIn('edgeswitch_port_poe_watts{port="0/7"} 0.0', text)
            self.assertNotIn('port="collector"', text)
            self.assertNotIn('port="lag1"', text)
            self.assertNotIn('port="0/8"', text)
            self.assertNotIn('port="0/9"', text)

    def test_missing_edgeswitch_table_keeps_existing_metrics(self):
        with tempfile.TemporaryDirectory() as directory:
            db = os.path.join(directory, "test.db")
            c = sqlite3.connect(db)
            c.executescript("""
                CREATE TABLE outages (duration_s INTEGER, ended_at TEXT, started_at TEXT, gateway_status TEXT, gateway_loss_pct REAL, gateway_delay_ms REAL);
                CREATE TABLE interface_snapshots (observed_at TEXT,received_packets INTEGER,sent_packets INTEGER,received_bytes INTEGER,sent_bytes INTEGER,received_errors INTEGER,dropped_packets INTEGER,send_errors INTEGER,collisions INTEGER);
                CREATE TABLE probe_events (id INTEGER,target TEXT,state TEXT,observed_at TEXT,latency_ms REAL);
            """)
            c.commit(); c.close()
            with patch.object(exporter, "DB", db):
                text = exporter.metrics()
            self.assertIn("opnsense_wan_flaps_total", text)
            self.assertNotIn("edgeswitch_port_link_up{", text)

if __name__ == "__main__":
    unittest.main()
