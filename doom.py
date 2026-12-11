
import urllib.request

BASE = (
    "https://raw.githubusercontent.com/"
    "Tylovesfood123/DOOM6-LIVE/"
)

PIN = "bc6e614a4a7106b0fdbdb527b87d418aa5d28e4e"

with urllib.request.urlopen(
    BASE + PIN + "/doom.py",
    timeout=45
) as response:
    launcher = response.read().decode("utf-8")

RECOVERY = r'''

replace_once(
    'VERSION = "DOOM V10.3"',
    'VERSION = "DOOM V10.4"'
)

'''

PROVIDER_GUARD = r'''
          from pathlib import Path as CooldownPath

          cooldown_file = CooldownPath(
              ".doom6/provider_cooldowns.json"
          )

          def read_cooldowns():
              try:
                  data = json.loads(
                      cooldown_file.read_text()
                  )
                  return data if isinstance(
                      data, dict
                  ) else {}
              except Exception:
                  return {}

          def provider_ready(provider):
              until = read_cooldowns().get(
                  provider, 0
              )
              return time.time() >= until

          def provider_pause(provider, seconds):
              data = read_cooldowns()

              data[provider] = max(
                  data.get(provider, 0),
                  time.time() + seconds
              )

              cooldown_file.parent.mkdir(
                  parents=True,
                  exist_ok=True
              )

              temporary = cooldown_file.with_suffix(
                  ".tmp"
              )

              temporary.write_text(
                  json.dumps(data)
              )

              temporary.replace(cooldown_file)

              print(
                  "Provider cooldown:",
                  provider,
                  seconds,
                  "seconds",
                  flush=True
              )

'''

RECOVERY += (
    "\nPROVIDER_GUARD = "
    + repr(PROVIDER_GUARD)
    + "\n"
)

RECOVERY += r'''

anchor = "    original = fetch_original()"

if source.count(anchor) != 1:
    raise RuntimeError(
        "V10.4 scanner anchor missing"
    )

source = source.replace(
    anchor,
    anchor + "\n" + r"""
    boundary = "          def get(url,provider):"

    if original.count(boundary) != 1:
        raise RuntimeError(
            "Provider guard boundary missing"
        )

    original = original.replace(
        boundary,
        PROVIDER_GUARD + "\n" + boundary,
        1
    )

    old = (
        '              if provider in blocked:\n'
        '                  raise RuntimeError("Provider blocked")'
    )

    new = (
        '              if provider in blocked or not provider_ready(provider):\n'
        '                  raise RuntimeError("Provider cooling down")'
    )

    if original.count(old) != 1:
        raise RuntimeError(
            "Provider readiness boundary missing"
        )

    original = original.replace(old, new, 1)

    old = "                      if e.code in (401,403):"

    if original.count(old) != 1:
        raise RuntimeError(
            "HTTP protection boundary missing"
        )

    original = original.replace(
        old,
        '                      if e.code == 429:\n'
        '                          seconds = 300\n'
        '                          try:\n'
        '                              seconds = max(300, int(e.headers.get("Retry-After", 300)))\n'
        '                          except Exception:\n'
        '                              pass\n'
        '                          provider_pause(provider, seconds)\n'
        '                          blocked.add(provider)\n'
        '                          raise RuntimeError("Provider rate limited")\n'
        + old,
        1
    )

    old = "                                  blocked.add(provider)"

    if original.count(old) != 1:
        raise RuntimeError(
            "API protection boundary missing"
        )

    original = original.replace(
        old,
        old + '\n'
        '                                  if code == 429:\n'
        '                                      provider_pause(provider, 300)',
        1
    )

    print(
        "V10.4 persistent provider recovery enabled",
        flush=True
    )
""",
    1
)

'''

marker = "program = compile("

# Inject the recovery patch after the V10.3
# scanner modifications, before V10.2 executes.

outer_marker = "marker = "

if launcher.count(outer_marker) != 1:
    raise RuntimeError(
        "V10.4 launcher boundary missing"
    )

# Insert recovery before the existing V10.3 patch.
# This preserves the original HTTP guard anchor.

launcher = launcher.replace(
    outer_marker,
    "PATCH = " + repr(RECOVERY) + " + PATCH\n\n"
    + outer_marker,
    1
)

# Make the V10.3 version replacement compatible
# with the V10.4 version transition.

launcher = launcher.replace(
    """'VERSION = "DOOM V10.3"'""",
    """'VERSION = "DOOM V10.4"'"""
)

# Apply the version transition directly to
# the original V10.3 patch.

launcher = launcher.replace(
    "replace_once(\\n    'VERSION = \"DOOM V10.4\"',"
    "\\n    'VERSION = \"DOOM V10.4\"'\\n)",
    ""
)

program = compile(
    launcher,
    __file__,
    "exec"
)

print(
    "DOOM V10.4 recovery launcher checks passed",
    flush=True
)

exec(program, globals())
