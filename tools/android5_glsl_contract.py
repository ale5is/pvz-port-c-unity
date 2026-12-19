"""Prepare the two GLES2 GLSL ES 1.00 derivative capability variants."""


def prepare_fragment_shader(source: str, *, derivatives: bool) -> str:
    """Mirror Gles2TerrainRenderer's extension/fallback insertion after #version."""
    version_end = source.find("\n")
    if version_end < 0 or not source.startswith("#version "):
        raise ValueError("GLES2 fragment shader must begin with a #version directive")
    directive = (
        "#extension GL_OES_standard_derivatives : enable\n"
        if derivatives
        else "#define PAVO_NO_STANDARD_DERIVATIVES 1\n"
    )
    return source[: version_end + 1] + directive + source[version_end + 1 :]
