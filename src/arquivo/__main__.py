"""Module entry point, so that ``python -m arquivo`` works.

Delegates to :func:`arquivo.cli.cli`, the Fire-generated command line, as the
``arquivo`` command installed by the package does.
"""

from arquivo.cli import cli

if __name__ == "__main__":
    cli()
