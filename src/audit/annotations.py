"""Messages that GitHub shows on the run."""


def escape(text: object) -> str:
    """Text for a workflow command, which would read %, CR and LF as its own."""
    return str(text).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def annotate(level: str, title: str, text: object) -> None:
    """Show `text` as an error, a warning or a notice."""
    print(f"::{level} title={title}::{escape(text)}")
