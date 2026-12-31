"""Messages that GitHub shows on the run."""


def escape(text: object) -> str:
    """Text for a workflow command, which would read %, CR and LF as its own."""
    return str(text).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def annotate(
    level: str, title: str, text: object, file: str | None = None, line: int | None = None
) -> None:
    """Show `text` as an error, a warning or a notice, on a line of a file if given."""
    place = f"file={file},line={line}," if file else ""
    print(f"::{level} {place}title={title}::{escape(text)}")
