"""Cold-start maintenance tasks from eight packages outside both primary samples."""

TASKS = [
    ("heading", "python-markdown--markdown", "markdown/extensions/attr_list.py", "isheader",
     "Make heading detection case-insensitive. Recognize only h1 through h6. Tags are strings."),
    ("base64", "jsvine--pdfplumber", "pdfplumber/convert.py", "to_b64",
     "Use the URL-safe base64 alphabet. Keep the ASCII string result and padding."),
    ("project", "pypa--installer", "src/installer/utils.py", "canonicalize_name",
     "Trim surrounding whitespace before normalizing a project name. Keep internal separators and case handling."),
    ("distribution", "pypa--wheel", "src/wheel/_metadata.py", "safe_name",
     "In the metadata helper, trim hyphens from both ends of the cleaned name. Preserve periods and case."),
    ("directory", "pypa--hatch", "backend/src/hatchling/builders/utils.py", "normalize_relative_directory",
     "An empty input path must produce an empty string. Preserve the usual normalization for other paths."),
    ("caption", "lepture--mistune", "src/mistune/directives/image.py", "render_figcaption",
     "Do not render a caption for empty or whitespace-only text. Preserve all other output exactly."),
    ("date", "psf--cachecontrol", "cachecontrol/heuristics.py", "datetime_to_header",
     "Format the HTTP date in GMT with the literal GMT suffix. Preserve the UTC timestamp."),
    ("tabs", "tqdm--tqdm", "tqdm/utils.py", "disp_len",
     "Count tabs at four-column tab stops after removing ANSI escapes. Keep wide character support."),
]
