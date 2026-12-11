
import urllib.request

BASE = (
    "https://raw.githubusercontent.com/"
    "Tylovesfood123/DOOM6-LIVE/"
)

PIN = "14f3cd6aa945584b7049cd8e6309aef39e1d2e49"

with urllib.request.urlopen(
    BASE + PIN + "/doom.py",
    timeout=45
) as response:
    launcher = response.read().decode("utf-8")

PATCH = r'''

# DOOM V10.3 scanner protection

import textwrap

replace_once(
    'VERSION = "DOOM V10.2"',
    'VERSION = "DOOM V10.3"'
)

NETWORK_PATCH = r"""
    if provider in blocked:
        raise RuntimeError("Provider cooling down")
"""

replace_once(
    "    original = fetch_original()",
    """    original = fetch_original()

    old = "if e.code in (401,403):"
    new = "if e.code in (401,403,429):"

    if original.count(old) != 1:
        raise RuntimeError(
            "Scanner rate-limit guard missing"
        )

    original = original.replace(old, new, 1)

    original = original.replace(
        'raise RuntimeError("Access denied")',
        'raise RuntimeError("Provider unavailable or rate limited")',
        1
    )

    original = original.replace(
        "for attempt in range(3):",
        "for attempt in range(2):",
        1
    )

    original = original.replace(
        "req,timeout=7",
        "req,timeout=5",
        1
    )

    original = original.replace(
        "delay=2**attempt",
        "delay=1",
        1
    )

    original = original.replace(
        "time.sleep(2**attempt)",
        "time.sleep(1)",
        1
    )

    print(
        "V10.3 provider protection enabled",
        flush=True
    )"""
)

replace_once(
    "    started = time.monotonic()",
    """    started = time.monotonic()

    print(
        VERSION,
        "starting market scan",
        now(),
        flush=True
    )"""
)

'''

marker = "program = compile("

if launcher.count(marker) != 1:
    raise RuntimeError(
        "V10.3 launcher compatibility failed"
    )

launcher = launcher.replace(
    marker,
    PATCH + "\n" + marker,
    1
)

program = compile(
    launcher,
    __file__,
    "exec"
)

print(
    "DOOM V10.3 launcher checks passed",
    flush=True
)

exec(program, globals())
