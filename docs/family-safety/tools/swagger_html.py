"""Shared Swagger-UI HTML wrapper used by every BEFE spec in this directory.

One wrapper for every spec so the pages look and behave the same. Pinned to
swagger-ui-dist 5.17.14, the version the Layer-1 / Layer-2 pages already use.
"""
import io
import json

TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>%(title)s</title>
  <link rel="stylesheet" href="https://unpkg.com/swagger-ui-dist@5.17.14/swagger-ui.css" />
  <style>
    html { box-sizing: border-box; overflow-y: scroll; }
    *, *:before, *:after { box-sizing: inherit; }
    body { margin: 0; background: #fafafa; }
  </style>
</head>
<body>
  <div id="swagger-ui"></div>
  <script src="https://unpkg.com/swagger-ui-dist@5.17.14/swagger-ui-bundle.js" crossorigin></script>
  <script src="https://unpkg.com/swagger-ui-dist@5.17.14/swagger-ui-standalone-preset.js" crossorigin></script>
  <script>
    window.onload = function() {
      const spec = %(spec)s;
      window.ui = SwaggerUIBundle({
        spec: spec,
        dom_id: '#swagger-ui',
        deepLinking: true,
        presets: [ SwaggerUIBundle.presets.apis, SwaggerUIStandalonePreset ],
        plugins: [ SwaggerUIBundle.plugins.DownloadUrl ],
        layout: "StandaloneLayout",
        docExpansion: "list",
        filter: true,
        tryItOutEnabled: true
      });
    };
  </script>
</body>
</html>
"""


def write_html(spec, html_path, title=None):
    """Render `spec` (a dict) into a self-contained Swagger-UI page."""
    title = title or "%s - Swagger UI" % spec["info"]["title"]
    body = TEMPLATE % {"title": title,
                       "spec": json.dumps(spec, indent=2, ensure_ascii=False)}
    io.open(html_path, "w", encoding="utf-8").write(body)
    # The page must parse as JSON *and* be embeddable as a JS literal.
    for bad in (" ", " "):
        assert bad not in body, "raw line separator would break the script block"
    return len(body)
