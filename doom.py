
# DOOM V10.5 - Provider Protection
import os
import io
import urllib.request

BASE = (
    "https://raw.githubusercontent.com/"
    "Tylovesfood123/DOOM6-LIVE/"
)

# Existing V10 launcher
PIN = "12310dd"

SCANNER_PIN = (
    "4ec80e363da9f4f47281cd9ddc4f65632050516d"
)

os.environ["DOOM_SHADOW_MODE"] = "1"

original_urlopen = urllib.request.urlopen


def replace_checked(source, old, new):
    if source.count(old) != 1:
        raise RuntimeError(
            "V10.5 compatibility check failed"
        )
    return source.replace(old, new, 1)


def patch_scanner(source):

    marker = "          def get(url,provider):"

    protection = '''
          COOLDOWN_FILE = ".doom6/provider_cooldowns.json"

          def provider_cooldown(provider, headers=None):
              import email.utils

              delay = 300 if provider == "twelvedata" else 120

              if headers:
                  retry = headers.get("Retry-After")
                  if retry:
                      try:
                          delay = max(delay, float(retry))
                      except (ValueError, TypeError):
                          try:
                              stamp = email.utils.parsedate_to_datetime(
                                  retry
                              ).timestamp()
                              delay = max(delay, stamp-time.time())
                          except Exception:
                              pass

              cooldowns = load(COOLDOWN_FILE)

              if not isinstance(cooldowns, dict):
                  cooldowns = {}

              cooldowns[provider] = max(
                  float(cooldowns.get(provider, 0)),
                  time.time() + delay
              )

              save(COOLDOWN_FILE, cooldowns)
              blocked.add(provider)

              print(
                  "V10.5 cooldown:",
                  provider,
                  round(delay),
                  "seconds",
                  flush=True
              )

'''

    source = replace_checked(
        source,
        marker,
        protection + marker
    )

    source = replace_checked(
        source,
        marker + "\n",
        marker + "\n" + '''
              cooldowns = load(COOLDOWN_FILE)

              if not isinstance(cooldowns, dict):
                  cooldowns = {}

              if float(cooldowns.get(provider, 0)) > time.time():
                  blocked.add(provider)
                  error(provider + ": cooldown active")
                  raise RuntimeError("Provider cooling down")

'''
    )

    marker = (
        "                  except "
        "urllib.error.HTTPError as e:\n"
    )

    source = replace_checked(
        source,
        marker,
        marker + '''
                      if e.code == 429:
                          error(provider + ": HTTP 429")
                          provider_cooldown(provider, e.headers)
                          raise RuntimeError("Provider rate limited")

'''
    )

    marker = '                              code=data.get("code")'

    source = replace_checked(
        source,
        marker,
        marker + '''

                              if str(code) == "429":
                                  error(provider + ": API 429")
                                  provider_cooldown(provider)
                                  raise ValueError("Provider rate limited")
'''
    )

    print(
        "DOOM V10.5 scanner protection installed",
        flush=True
    )

    return source


def protected_urlopen(request, *args, **kwargs):

    url = getattr(request, "full_url", request)

    target = (
        BASE + SCANNER_PIN
        + "/.github/workflows/blank.yml"
    )

    if url != target:
        return original_urlopen(
            request, *args, **kwargs
        )

    with original_urlopen(
        request, *args, **kwargs
    ) as response:
        source = response.read().decode("utf-8")

    patched = patch_scanner(source)

    return io.BytesIO(
        patched.encode("utf-8")
    )


urllib.request.urlopen = protected_urlopen

with original_urlopen(
    BASE + PIN + "/doom.py",
    timeout=45
) as response:
    launcher = response.read().decode("utf-8")

print(
    "DOOM V10.5 | SHADOW MODE",
    flush=True
)

print(
    "Persistent provider protection enabled",
    flush=True
)

exec(
    compile(launcher, __file__, "exec"),
    globals()
)
