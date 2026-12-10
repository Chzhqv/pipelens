"""Run the support_bot sample with the stand-in libraries of this folder.

Start it from the support_bot project folder:
    python ../support_bot_offline/run.py Where is my order 1234?

Python puts this file's folder first on sys.path, so the stand-ins win over any real
openai/anthropic/requests. The project folder (the current one) comes right after.
"""

import os
import sys

here = os.path.dirname(os.path.abspath(__file__))
if sys.path[0] != here:
    sys.path.insert(0, here)
sys.path.insert(1, os.getcwd())

from support_bot.main import main  # noqa: E402

if __name__ == "__main__":
    main()
