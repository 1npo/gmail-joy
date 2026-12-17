"""Allow ``python -m gmail_joy``."""

import sys

from gmail_joy.cli import main

if __name__ == '__main__':
    sys.exit(main())
