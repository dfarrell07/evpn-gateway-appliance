"""Check the ES DF producer's output, with podman stubbed."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = (Path(__file__).resolve().parents[2]
          / "ansible/roles/evpn_monitoring/files/ega-es-df.sh")
ESI = "03:02:65:67:61:00:01:00:00:01"
ES = [{"esi": ESI, "flags": ["local", "df", "operUp", "readyForBgp"]}]


def run(es, site=None):
    with tempfile.TemporaryDirectory() as d:
        stub = Path(d, "podman")
        stub.write_text("#!/bin/sh\ncat \"$D/es\"\n")
        stub.chmod(0o755)
        Path(d, "es").write_text(json.dumps(es))
        env = dict(os.environ, PATH=f"{d}:{os.environ['PATH']}", D=d,
                   EGA_ES_DF_PROM=f"{d}/out.prom")
        env.pop("EGA_ES_DF_SITE", None)
        if site is not None:
            env["EGA_ES_DF_SITE"] = site
        result = subprocess.run(["sh", str(SCRIPT)], capture_output=True, text=True,
                                env=env, check=False)
        assert result.returncode == 0, result.stderr
        return Path(d, "out.prom").read_text().splitlines()


class EsDfProducer(unittest.TestCase):
    def test_site_label_is_added_to_the_segment_series_only(self):
        lines = run(ES, site="10.44.44.1-10.44.44.5")
        labels = f'esi="{ESI}",site="10.44.44.1-10.44.44.5"'
        self.assertIn("ega_evpn_es_df{" + labels + "} 1", lines)
        self.assertIn("ega_evpn_es_eligible{" + labels + "} 1", lines)
        self.assertIn("ega_evpn_es_probe_success 1", lines)

    def test_no_site_keeps_the_esi_only_series(self):
        lines = run(ES)
        self.assertIn(f'ega_evpn_es_df{{esi="{ESI}"}} 1', lines)
        self.assertIn(f'ega_evpn_es_eligible{{esi="{ESI}"}} 1', lines)


if __name__ == "__main__":
    unittest.main()
