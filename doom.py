
# ==================================================
# DOOM V10.6 - API OPTIMIZATION
# SHADOW TESTING ONLY
# ==================================================

import os
import io
import urllib.request

BASE = (
    "https://raw.githubusercontent.com/"
    "Tylovesfood123/DOOM6-LIVE/"
)

V105_PIN = (
    "1e5b1d15d639d25daf99ee594f8f4716524adcf6"
)

SCANNER_PIN = (
    "4ec80e363da9f4f47281cd9ddc4f65632050516d"
)

# Mandatory shadow mode
os.environ["DOOM_SHADOW_MODE"] = "1"

v106_network_open = urllib.request.urlopen


def v106_replace(source, old, new):

    if source.count(old) != 1:
        raise RuntimeError(
            "V10.6 compatibility check failed"
        )

    return source.replace(old, new, 1)


def v106_patch_scanner(source):

    marker = "          settle_signals()\n"

    optimization = '''
          V106_SERIES_CACHE = ".doom6/v106_series.json"
          V106_CACHE_TTL = 1800

          V106_LIMITS = {
              "kalshi": 6,
              "twelvedata": 2
          }

          V106_COUNTS = {}
          V106_LAST = {}

          v106_original_get = get

          def get(url, provider):

              now = time.time()

              is_series = (
                  provider == "kalshi"
                  and url.rstrip("/") ==
                  API.rstrip("/") + "/series"
              )

              # Cache directory metadata only.
              # Never cache executable quotes.

              if is_series:

                  cached = load(V106_SERIES_CACHE)

                  if isinstance(cached, dict):

                      age = now - float(
                          cached.get("time", 0)
                      )

                      data = cached.get("data")

                      if (
                          0 <= age < V106_CACHE_TTL
                          and isinstance(data, dict)
                          and isinstance(
                              data.get("series"), list
                          )
                          and data["series"]
                      ):

                          print(
                              "V10.6 series cache hit",
                              flush=True
                          )

                          return data

              limit = V106_LIMITS.get(provider)

              if limit is not None:

                  used = V106_COUNTS.get(
                      provider, 0
                  )

                  if used >= limit:

                      error(
                          provider +
                          ": V10.6 budget reached"
                      )

                      raise RuntimeError(
                          "Request budget reached"
                      )

                  if provider == "kalshi":

                      elapsed = (
                          time.monotonic()
                          - V106_LAST.get(provider, 0)
                      )

                      delay = max(
                          0, 1.0 - elapsed
                      )

                      if delay:

                          if (
                              time.monotonic() + delay
                              >= DEADLINE
                          ):

                              raise RuntimeError(
                                  "Scan deadline reached"
                              )

                          time.sleep(delay)

                  V106_COUNTS[provider] = used + 1

                  V106_LAST[provider] = (
                      time.monotonic()
                  )

                  print(
                      "V10.6 request budget:",
                      provider,
                      V106_COUNTS[provider],
                      "/",
                      limit,
                      flush=True
                  )

              data = v106_original_get(
                  url, provider
              )

              if (
                  is_series
                  and isinstance(data, dict)
                  and isinstance(
                      data.get("series"), list
                  )
                  and data["series"]
              ):

                  save(
                      V106_SERIES_CACHE,
                      {
                          "time": time.time(),
                          "data": data
                      }
                  )

                  print(
                      "V10.6 series cache saved",
                      flush=True
                  )

              return data

          print(
              "DOOM V10.6 API optimization active",
              flush=True
          )

'''

    source = v106_replace(
        source,
        marker,
        optimization + marker
    )

    print(
        "DOOM V10.6 scanner optimization installed",
        flush=True
    )

    return source


def v106_protected_urlopen(
    request, *args, **kwargs
):

    url = getattr(
        request, "full_url", request
    )

    target = (
        BASE + SCANNER_PIN
        + "/.github/workflows/blank.yml"
    )

    if url != target:

        return v106_network_open(
            request, *args, **kwargs
        )

    with v106_network_open(
        request, *args, **kwargs
    ) as response:

        source = response.read().decode("utf-8")

    patched = v106_patch_scanner(source)

    return io.BytesIO(
        patched.encode("utf-8")
    )


# Load the verified V10.5 launcher.

with v106_network_open(
    BASE + V105_PIN + "/doom.py",
    timeout=45
) as response:

    v105_launcher = response.read().decode("utf-8")


# Install V10.6 before V10.5 installs its
# existing persistent cooldown protection.

urllib.request.urlopen = v106_protected_urlopen


print(
    "========================================",
    flush=True
)

print(
    "DOOM V10.6 | SHADOW MODE",
    flush=True
)

print(
    "Persistent provider protection enabled",
    flush=True
)

print(
    "Market series caching enabled",
    flush=True
)

print(
    "API request budgeting enabled",
    flush=True
)

print(
    "Kalshi request pacing enabled",
    flush=True
)

print(
    "========================================",
    flush=True
)


# Execute inherited V10.5 engine.

exec(
    compile(
        v105_launcher,
        __file__,
        "exec"
    ),
    globals()
)
