import os, sys
from mcrcon import MCRcon
with MCRcon(os.environ.get("RCON_HOST", "localhost"), os.environ["RCON_PASSWORD"],
            port=int(os.environ.get("RCON_PORT", "25575")), timeout=30) as m:
    print(m.command(" ".join(sys.argv[1:])))
