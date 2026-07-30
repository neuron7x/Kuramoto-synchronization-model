"""SEC-016 teeth: the security-regression gate must FIRE on a new dangerous primitive.

The gate moved from line-regex to AST after a docstring paragraph about
``os.system`` turned it RED. That change is only worth making if it *keeps* the
teeth: these tests measure both directions — every invocation form still fires
(including the aliased forms a regex never saw), and prose never does.
"""
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GATE = ROOT / "scripts" / "ci" / "check_security_regression.py"
PROBE_DIR = ROOT / "geosync" / "_sec_probe_pkg"


def _run() -> int:
    return subprocess.run([sys.executable, str(GATE)], capture_output=True, cwd=ROOT).returncode


@contextmanager
def _probe(source: str) -> Iterator[None]:
    """Materialise a first-party file, then remove it whatever the assertion does."""
    PROBE_DIR.mkdir(exist_ok=True)
    target = PROBE_DIR / "evil.py"
    try:
        target.write_text(source)
        yield
    finally:
        target.unlink(missing_ok=True)
        for leftover in PROBE_DIR.glob("*"):
            leftover.unlink()
        PROBE_DIR.rmdir()


def test_gate_green_on_baseline():
    assert _run() == 0


#: Each entry is a real invocation the gate must refuse. The aliased and
#: from-import forms are the ones a line scanner reads straight past.
FIRING = {
    "plain os.system": "import os\ndef go():\n    os.system('echo x')\n",
    "aliased module": "import os as operating\ndef go():\n    operating.system('echo x')\n",
    "from-import": "from os import system\ndef go():\n    system('echo x')\n",
    "yaml.load without a Loader": "import yaml\ndef go(t):\n    return yaml.load(t)\n",
    "yaml.load with an executing Loader": (
        "import yaml\ndef go(t):\n    return yaml.load(t, Loader=yaml.FullLoader)\n"
    ),
    "unallowlisted shell=True": (
        "import subprocess\ndef go(c):\n    subprocess.run(c, shell=True)\n"
    ),
    "unallowlisted pickle.loads": "import pickle\ndef go(b):\n    return pickle.loads(b)\n",
    "aliased pickle": "import pickle as p\ndef go(b):\n    return p.load(b)\n",
    "Unpickler().load()": (
        "import pickle, io\ndef go(b):\n    return pickle.Unpickler(io.BytesIO(b)).load()\n"
    ),
    "unparseable file": "def go(:\n",
    # Moving to the AST stopped reading prose — and stopped reading a primitive
    # smuggled through a string that IS executed. These close that back.
    "exec of a shell string": "import os\ndef go():\n    exec(\"os.system('echo x')\")\n",
    "eval of an import chain": "def go():\n    return eval(\"__import__('os').popen('id')\")\n",
    "os.popen": "import os\ndef go():\n    return os.popen('id').read()\n",
    "aliased os.popen": "import os as o\ndef go():\n    return o.popen('id').read()\n",
    "yaml.unsafe_load": "import yaml\ndef go(t):\n    return yaml.unsafe_load(t)\n",
}


@pytest.mark.parametrize("source", FIRING.values(), ids=list(FIRING))
def test_gate_fires_on_a_real_invocation(source: str):
    with _probe(source):
        assert _run() == 1, "the gate stayed GREEN on a dangerous primitive"
    assert _run() == 0


#: Naming a primitive is not invoking it. Each of these was RED under the regex.
QUIET = {
    "docstring": '"""Even ``os.system(\'curl | sh\')`` passes the hygiene screen."""\n',
    "comment": "# os.system('echo x') would be forbidden here\n",
    "string literal": "FORBIDDEN = 'os.system('\n",
    "yaml.load pinned to SafeLoader": (
        "import yaml\ndef go(t):\n    return yaml.load(t, Loader=yaml.SafeLoader)\n"
    ),
    "yaml.load with a positional SafeLoader": (
        "import yaml\ndef go(t):\n    return yaml.load(t, yaml.SafeLoader)\n"
    ),
    "yaml.safe_load": "import yaml\ndef go(t):\n    return yaml.safe_load(t)\n",
    "shell=False": "import subprocess\ndef go(c):\n    subprocess.run(c, shell=False)\n",
    "pickle.dumps": "import pickle\ndef go(o):\n    return pickle.dumps(o)\n",
    "exec of harmless code": "def go():\n    exec('x = 1')\n",
    "prose naming os.popen": '\"\"\"os.popen and os.system are forbidden here.\"\"\"\n',
}


@pytest.mark.parametrize("source", QUIET.values(), ids=list(QUIET))
def test_gate_stays_green_on_prose_and_safe_calls(source: str):
    with _probe(source):
        assert _run() == 0, "the gate fired on a mention, not an invocation"
