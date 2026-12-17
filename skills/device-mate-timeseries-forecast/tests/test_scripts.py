"""general-timeseries-forecast 脚本回归：预检门禁 / 零值保留 / 两案交互 / 结果校验 / 宽表组装。"""
import csv
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def run_script(name, *args):
    proc = subprocess.run([sys.executable, str(SCRIPTS / name), *args],
                          capture_output=True, text=True, timeout=60)
    try:
        out = json.loads(proc.stdout)
    except ValueError:
        out = {"_raw": proc.stdout, "_stderr": proc.stderr}
    return proc.returncode, out


def write_history(tmp, rows=48, nan_row=None, zero_row=None, duplicate=False):
    path = Path(tmp) / "history.csv"
    start = datetime(2026, 6, 1)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["date", "load"])
        for i in range(rows):
            stamp = start + timedelta(minutes=15 * i)
            if duplicate and i == rows - 1:
                stamp = start + timedelta(minutes=15 * (i - 1))
            value = 100.0 + i
            if i == nan_row:
                value = "NaN"
            if i == zero_row:
                value = 0.0
            writer.writerow([stamp.strftime("%Y-%m-%d %H:%M:%S"), value])
    return str(path)


def base_args(history, horizon=4):
    return ["--history", history, "--time-column", "date", "--targets", "load",
            "--horizon", str(horizon), "--freq", "15min"]


def valid_response(horizon=4, quantiles=(0.1, 0.5, 0.9)):
    start = datetime(2026, 6, 1, 12, 0)
    timestamps = [(start + timedelta(minutes=15 * i)).strftime("%Y-%m-%d %H:%M:%S")
                  for i in range(horizon)]
    point = {"load": [100.0 + i for i in range(horizon)]}
    prediction = {"ts_id": "series-1", "point": point}
    if quantiles:
        prediction["quantiles"] = {"load": {str(q): [100.0 + i + (q - 0.5) * 10
                                                     for i in range(horizon)] for q in quantiles}}
    return {"mode": "siso", "horizon": horizon, "targets": ["load"],
            "future_timestamps": timestamps, "predictions": [prediction], "elapsed_ms": 10.0}


def valid_request(horizon=4, quantiles=(0.1, 0.5, 0.9)):
    start = datetime(2026, 6, 1)
    return {"targets": ["load"], "horizon": horizon, "past_covariates": [],
            "future_covariates": [], "freq": "15min",
            "quantiles": list(quantiles) if quantiles else [],
            "series": [{"ts_id": "series-1",
                        "history": {"ts": [(start + timedelta(minutes=15 * i)).strftime("%Y-%m-%d %H:%M:%S")
                                           for i in range(48)],
                                    "load": [100.0 + i for i in range(48)]}}]}


class PreflightTest(unittest.TestCase):
    def test_ready_spec(self):
        with tempfile.TemporaryDirectory() as tmp:
            history = write_history(tmp)
            code, out = run_script("preflight.py", *base_args(history),
                                   "--quantiles", "0.1,0.5,0.9")
            self.assertEqual(code, 0)
            self.assertEqual(out["status"], "READY")
            self.assertEqual(out["spec"]["targets"], ["load"])
            self.assertEqual(out["spec"]["horizon"], 4)
            self.assertFalse(out["network_call_made"])

    def test_nan_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            history = write_history(tmp, nan_row=10)
            code, out = run_script("preflight.py", *base_args(history))
            self.assertEqual(code, 2)
            self.assertEqual(out["status"], "BLOCKED")

    def test_zero_values_preserved_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            history = write_history(tmp, zero_row=20)
            code, out = run_script("preflight.py", *base_args(history))
            self.assertEqual(code, 0)  # 合法零值不阻断、不自动修复
            self.assertEqual(out["status"], "READY")

    def test_duplicate_timestamps_needs_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            history = write_history(tmp, duplicate=True)
            code, out = run_script("preflight.py", *base_args(history))
            self.assertEqual(code, 3)
            self.assertEqual(out["status"], "NEEDS_CONFIRMATION")

    def test_multi_target_covariates_two_alternatives(self):
        with tempfile.TemporaryDirectory() as tmp:
            history = write_history(tmp)
            code, out = run_script("preflight.py", *base_args(history),
                                   "--targets", "load,temperature",
                                   "--past-covariates", "humidity")
            self.assertEqual(code, 3)
            self.assertEqual(out["reason_code"], "UNSUPPORTED_MULTI_TARGET_WITH_COVARIATES")
            self.assertEqual([a["plan_id"] for a in out["alternatives"]],
                             ["split-single-target", "mimo-without-covariates"])

    def test_future_length_mismatch_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            history = write_history(tmp)
            future = Path(tmp) / "future.csv"
            future.write_text("date,temperature\n2026-06-01 12:00:00,25\n", encoding="utf-8")
            # 历史需含 temperature 列才能走到未来长度校验
            hist_path = Path(history)
            rows = hist_path.read_text(encoding="utf-8").splitlines()
            hist_path.write_text(rows[0] + ",temperature\n" +
                                 "\n".join(line + ",20" for line in rows[1:]) + "\n",
                                 encoding="utf-8")
            code, out = run_script("preflight.py", *base_args(history),
                                   "--future", str(future), "--future-covariates", "temperature")
            self.assertEqual(code, 2)
            self.assertEqual(out["status"], "BLOCKED")

    def test_weather_mode_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            history = write_history(tmp)
            code, out = run_script("preflight.py", *base_args(history),
                                   "--weather", "35.29,118.88,solar")
            self.assertEqual(code, 0)
            self.assertTrue(out["weather_server_merge"])
            weather = out["spec"]["weather"]
            self.assertEqual(weather["scenario"], "solar")
            self.assertAlmostEqual(weather["lat"], 35.29)

class ValidateResultTest(unittest.TestCase):
    def _files(self, tmp, response, request):
        req_path, resp_path = Path(tmp) / "request.json", Path(tmp) / "response.json"
        req_path.write_text(json.dumps(request), encoding="utf-8")
        resp_path.write_text(json.dumps(response), encoding="utf-8")
        return str(req_path), str(resp_path)

    def test_validated_with_stats(self):
        with tempfile.TemporaryDirectory() as tmp:
            req, resp = self._files(tmp, valid_response(), valid_request())
            code, out = run_script("validate_result.py", "--request", req, "--response", resp)
            self.assertEqual(code, 0)
            self.assertEqual(out["status"], "VALIDATED")
            self.assertEqual(out["stats"][0]["target"], "load")
            self.assertIn("peak_time", out["stats"][0])

    def test_quantile_stats_per_level(self):
        with tempfile.TemporaryDirectory() as tmp:
            req, resp = self._files(tmp, valid_response(), valid_request())
            code, out = run_script("validate_result.py", "--request", req, "--response", resp)
            self.assertEqual(code, 0)
            quantiles = out["stats"][0]["quantiles"]
            self.assertEqual(sorted(quantiles), ["0.1", "0.5", "0.9"])
            # q0.5 与点预测同源；q0.1 均值更低、q0.9 更高，层级不得错位
            self.assertEqual(quantiles["0.5"]["mean"], out["stats"][0]["mean"])
            self.assertLess(quantiles["0.1"]["mean"], quantiles["0.5"]["mean"])
            self.assertGreater(quantiles["0.9"]["mean"], quantiles["0.5"]["mean"])
            self.assertIn("peak_time", quantiles["0.9"])

    def test_point_only_stats_without_quantiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            req, resp = self._files(tmp, valid_response(quantiles=None),
                                    valid_request(quantiles=None))
            code, out = run_script("validate_result.py", "--request", req, "--response", resp)
            self.assertEqual(code, 0)
            self.assertNotIn("quantiles", out["stats"][0])

    def test_crossed_quantiles_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            response = valid_response()
            response["predictions"][0]["quantiles"]["load"]["0.1"] = [999.0] * 4
            req, resp = self._files(tmp, response, valid_request())
            code, out = run_script("validate_result.py", "--request", req, "--response", resp)
            self.assertEqual(code, 2)
            self.assertEqual(out["status"], "REJECTED")
            self.assertTrue(any(i["code"] == "CROSSED_QUANTILES" for i in out["issues"]))

    def test_short_horizon_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            response = valid_response()
            response["predictions"][0]["point"]["load"] = [100.0, 101.0]
            response["future_timestamps"] = response["future_timestamps"][:2]
            req, resp = self._files(tmp, response, valid_request())
            code, out = run_script("validate_result.py", "--request", req, "--response", resp)
            self.assertEqual(code, 2)
            self.assertEqual(out["status"], "REJECTED")


class AssembleOutputTest(unittest.TestCase):
    def test_wide_csv_with_total(self):
        with tempfile.TemporaryDirectory() as tmp:
            response = valid_response(quantiles=None)
            second = {"ts_id": "series-2", "point": {"load": [200.0 + i for i in range(4)]}}
            response["predictions"].append(second)
            resp_path = Path(tmp) / "response.json"
            resp_path.write_text(json.dumps(response), encoding="utf-8")
            out_path = Path(tmp) / "wide.csv"
            code, out = run_script("assemble_output.py", "--response", str(resp_path),
                                   "--output", str(out_path), "--total")
            self.assertEqual(code, 0)
            with out_path.open(encoding="utf-8-sig") as handle:
                rows = list(csv.reader(handle))
            self.assertEqual(rows[0], ["timestamp", "series-1:load", "series-2:load", "load:total"])
            self.assertEqual(float(rows[1][3]), float(rows[1][1]) + float(rows[1][2]))
            self.assertEqual(len(rows), 5)


if __name__ == "__main__":
    unittest.main()
