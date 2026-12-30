"""Check a Milky Way or Orion Stars agent login. Read-only: changes no player or credit."""
import getpass
import os
import sys
import tempfile
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
from lib.agent_portal import AgentPortal, PortalError  # noqa: E402

GAMES = {"1": ("Milky Way", "MILKY_WAY", "https://milkywayapp.xyz:8781"),
         "2": ("Orion Stars", "ORION_STARS", "https://orionstars.vip:8781")}


def main():
    choice = GAMES.get(input("1 = Milky Way, 2 = Orion Stars: ").strip())
    if not choice:
        return "Enter 1 or 2."
    name, prefix, url = choice
    portal = AgentPortal(os.environ.get(prefix + "_BASE_URL") or url,
                         input(f"{name} agent username: ").strip(),
                         getpass.getpass("Agent password (hidden): "))
    try:
        image = portal.start_login()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "captcha.png"
            path.write_bytes(image)
            webbrowser.open(path.as_uri())
            code = input(f"Type the code from the picture ({path}): ")
        portal.finish_login(code)
    except PortalError as exc:
        return f"FAILED: {exc}"
    print(f"OK: logged in to {name}")


if __name__ == "__main__":
    sys.exit(main())
