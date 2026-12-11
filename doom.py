
import urllib.request

URL = (
    "https://raw.githubusercontent.com/"
    "Tylovesfood123/DOOM6-LIVE/"
    "bc6e614a4a7106b0fdbdb527b87d418aa5d28e4e/"
    "doom.py"
)

with urllib.request.urlopen(
    URL, timeout=45
) as response:
    source = response.read().decode("utf-8")

program = compile(
    source,
    __file__,
    "exec"
)

print(
    "Restoring working DOOM V10.3",
    flush=True
)

exec(program, globals())
