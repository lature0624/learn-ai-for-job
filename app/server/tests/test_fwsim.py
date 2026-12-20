"""用途：M11-5 固件題模擬判分測試（參考答案通過、常見錯誤不通過、沙箱隔離）。日期：2026-12-06。"""
import random
import shutil
from pathlib import Path

import pytest

from pathpilot.fwsim import sandbox, tasks

REF = Path(__file__).parent / "fwsim_ref"
pytestmark = pytest.mark.skipif(not shutil.which("bwrap") or not shutil.which("g++"), reason="需要 bwrap 與 g++")


def src(name):
    return (REF / name).read_text(encoding="utf-8")


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_alarm_reference_passes(seed):
    r = tasks.grade("fw_sensor_alarm", src("alarm_ok.ino"), seed)
    assert r["passed"], r


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_button_reference_passes(seed):
    r = tasks.grade("fw_button_modes", src("button_ok.ino"), seed)
    assert r["passed"], r


def test_alarm_common_bugs_fail():
    ok = src("alarm_ok.ino")
    bugs = [
        ok.replace("v > 700", "v >= 700"),          # 邊界錯
        ok.replace("lo >= 3", "lo >= 1"),           # 無遲滯計數
        ok.replace("hi >= 3", "hi >= 2"),           # 尖峰誤報
        ok.replace("s / 10", "(s + 5) / 10"),       # 平均值四捨五入
    ]
    for b in bugs:
        r = tasks.grade("fw_sensor_alarm", b, 7, n_cases=5)
        assert r["compiled"] and not r["passed"], b


def test_button_common_bugs_fail():
    ok = src("button_ok.ino")
    bugs = [
        ok.replace("now - rawAt >= 30", "now - rawAt >= 0"),   # 不去抖
        ok.replace("held >= 800 ? 0 :", ""),                    # 無長按
        ok.replace("mode == 1 ? 500 : 100", "mode == 1 ? 250 : 100"),  # 節奏錯
    ]
    for b in bugs:
        r = tasks.grade("fw_button_modes", b, 7, n_cases=5)
        assert r["compiled"] and not r["passed"], b


def test_hidden_inputs_deterministic_and_vary():
    a1, _ = tasks.TASKS["fw_button_modes"].make_case(random.Random("k:1:0"))
    a2, _ = tasks.TASKS["fw_button_modes"].make_case(random.Random("k:1:0"))
    b, _ = tasks.TASKS["fw_button_modes"].make_case(random.Random("k:2:0"))
    assert a1 == a2 and a1 != b


def test_alarm_model_rules():
    s = [701, 701, 701] + [600, 600, 660, 600, 600, 600, 600]
    lines, states = tasks.alarm_model(s)
    assert lines[:2] == ["READY", "ALARM ON"]
    assert "ALARM OFF" in lines and states[2] == 1 and states[5] == 1 and states[8] == 0


def test_static_check_rejects():
    for bad in ["int main(){}", '#include <stdio.h>\nvoid setup(){} void loop(){}',
                'extern "C" int system(const char*); void setup(){} void loop(){}',
                'void setup(){ asm("nop"); } void loop(){}']:
        assert sandbox.check_source(bad)
    assert sandbox.check_source('void setup(){ Serial.println("main read open"); } void loop(){ digitalWrite(13,1); }') is None


def test_compile_error_reported():
    r = tasks.grade("fw_sensor_alarm", "void setup() { int x = ; } void loop() {}", 1)
    assert not r["compiled"] and "编译失败" in r["error"] and "/home" not in r["error"]


def test_infinite_loop_killed():
    r = tasks.grade("fw_sensor_alarm", "void setup(){} void loop(){ volatile int i=0; for(;;) i++; }", 1, n_cases=1)
    assert r["compiled"] and not r["passed"] and r["cases"][0]["msg"]


def test_sandbox_cannot_see_home_or_network(tmp_path):
    # 繞過靜態檢查直接編譯運行，驗證沙箱本身的隔離（縱深防禦第二層）
    b, err = sandbox.compile_sketch("void setup(){} void loop(){}")
    assert b, err
    probe = tmp_path / "p.sh"
    import subprocess
    cmd = sandbox._bwrap(b.workdir, rw=False) + ["/bin/sh", "-c", "ls /home; ls /etc; cat /proc/net/route | wc -l"]
    p = subprocess.run(cmd, capture_output=True, text=True)
    b.close()
    assert "ubuntu" not in p.stdout and "passwd" not in p.stdout
    assert p.stdout.strip().endswith("1")  # 只有表頭，無網絡路由
