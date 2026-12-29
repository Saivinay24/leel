"""Exercise the phone's real event handlers with a delayed microphone grant."""
from pathlib import Path
import re
import shutil
import subprocess

import pytest


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
@pytest.mark.parametrize("early", [True, False])
def test_release_closes_microphone_even_during_permission_prompt(early):
    ui = Path(__file__).resolve().parents[1] / "leel/voice/ui/phone.js"
    subprocess.run(["node", "-e", """
const assert = require("node:assert/strict");
const els = {};
function element(id) {
  return els[id] ||= {
    addEventListener(type, fn) { this[type] = fn; },
    classList: {add(){}, remove(){}}, pause(){}
  };
}
global.document = {hidden:true, getElementById:element, querySelector:element, addEventListener(){}};
global.window = {Orb:class {}, addEventListener(){}};
global.location = {};
global.WebSocket = class {};
global.setInterval = () => {};
let grant, starts = 0, stops = 0;
global.navigator ||= {};
navigator.mediaDevices = {getUserMedia: () => new Promise(resolve => {grant = resolve;})};
global.MediaRecorder = class {
  constructor(stream) { this.stream = stream; }
  start() { starts++; }
  stop() { this.onstop(); }
};
require(process.argv[1]);
(async () => {
  const early = process.argv[2] === "True";
  const mic = element("mic");
  const down = mic.pointerdown({preventDefault(){}});
  if (early) await mic.pointerup();
  grant({getTracks: () => [{stop(){stops++;}}]});
  await down;
  if (!early) await mic.pointerup();
  assert.equal(starts, early ? 0 : 1);
  assert.equal(stops, 1);
})();
""", str(ui), str(early)], check=True, timeout=5)


def test_phone_and_mac_use_the_same_access_names():
    """"Free" is an AI you can choose, so it cannot also name an access level."""
    ui = Path(__file__).resolve().parents[1] / "leel/voice/ui"
    names = [re.findall(r'data-lv="(\w+)"[^>]*>([^<]+)<', (ui / page).read_text())
             for page in ("index.html", "phone.html")]
    assert names[0] == names[1] and len(names[0]) == 4
