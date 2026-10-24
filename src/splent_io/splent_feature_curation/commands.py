"""
CLI commands contributed by splent_feature_curation.

These commands are auto-discovered by the framework and exposed in the
SPLENT CLI under the ``feature:curation`` group.

Usage::

    splent feature:curation hello
"""

import click


@click.command("hello")
def hello():
    """An example command. Replace it with your own."""
    click.echo("  Hello from splent_feature_curation!")


cli_commands = [hello]
