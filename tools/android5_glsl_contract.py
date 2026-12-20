"""Mirror GLES2 runtime shader-source capability defines for host GLSL links."""


def _insert_after_version_and_extensions(source: str, directive: str) -> str:
    lines = source.splitlines(keepends=True)
    if not lines or not lines[0].startswith("#version "):
        raise ValueError("GLES2 shader must begin with a #version directive")
    insert_at = 1
    while insert_at < len(lines) and lines[insert_at].startswith("#extension"):
        insert_at += 1
    lines.insert(insert_at, directive)
    return "".join(lines)


def prepare_precision_shader(source: str, *, fragment_highp: bool) -> str:
    """Inject the same precision capability define used for vertex and fragment stages."""
    return _insert_after_version_and_extensions(
        source, "#define PAVO_FRAGMENT_HIGHP " + ("1\n" if fragment_highp else "0\n")
    )


def prepare_fragment_shader(
    source: str, *, derivatives: bool, fragment_highp: bool = True
) -> str:
    """Insert derivative and precision defines in the runtime's preprocessor order."""
    directive = (
        "#extension GL_OES_standard_derivatives : enable\n"
        if derivatives
        else "#define PAVO_NO_STANDARD_DERIVATIVES 1\n"
    )
    return prepare_precision_shader(
        _insert_after_version_and_extensions(source, directive),
        fragment_highp=fragment_highp,
    )
