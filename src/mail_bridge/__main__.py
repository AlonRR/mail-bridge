"""python -m mail_bridge: the scheduled task runs this, not the uv console exe."""

import sys

from .cli import main

sys.exit(main())
