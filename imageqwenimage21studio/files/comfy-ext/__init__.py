# comfyapp studio extension. Registers the studio backend's routes
# (/studio/api/...) on ComfyUI's server, and web/comfyapp.js opens a studio
# flow in the ComfyUI editor.
from pathlib import Path

from . import ts_idle  # noqa: F401
from .studio import setup

NODE_CLASS_MAPPINGS = {}
if (Path(__file__).parent / "studio" / "outpaint.py").is_file():
    from .studio.outpaint import NODE_CLASS_MAPPINGS

setup()

WEB_DIRECTORY = "./web"
